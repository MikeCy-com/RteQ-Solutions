"""Pure support-ticket routing rules shared by the API and its tests."""

from tuning_skills import technician_is_qualified


def select_routing_policy(policies, category, vehicle_make_id=None, product_id=None):
    """Choose the most specific exact policy; ambiguous matches go to triage."""
    matches=[]
    for policy in policies:
        if not policy.get("enabled", True) or policy.get("category") != category:
            continue
        make_id=policy.get("vehicle_make_id") or None
        scoped_product=policy.get("product_id") or None
        if make_id and make_id != vehicle_make_id:
            continue
        if scoped_product and scoped_product != product_id:
            continue
        specificity=int(bool(make_id))+int(bool(scoped_product))
        matches.append((specificity,policy))
    if not matches:
        return None
    best=max(score for score,_ in matches)
    winners=[policy for score,policy in matches if score==best]
    if len(winners)!=1:
        return None
    return winners[0]


def choose_qualified_technician(required_skills, technicians):
    """Return a deterministic least-loaded technician satisfying every skill."""
    qualified=[row for row in technicians if technician_is_qualified(
        required_skills,row.get("technician_skills",[]),configured=True)]
    if not qualified:
        return None
    return min(qualified,key=lambda row:(row.get("workload_count",0),
        (row.get("name") or "").casefold(),row.get("id") or ""))


def ticket_is_claimable(ticket, technician):
    """Unassigned work is visible to technicians only when configured skills match."""
    return (
        ticket.get("assigned_user_id") is None
        and ticket.get("status") in ("open", "working", "waiting")
        and ticket.get("technician_skills_configured") is True
        and technician_is_qualified(
            ticket.get("required_technician_skills", []),
            technician.get("technician_skills", []),
            configured=True,
        )
    )
