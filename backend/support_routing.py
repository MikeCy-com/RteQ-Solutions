"""Pure support-ticket routing rules shared by the API and its tests."""

from tuning_skills import technician_is_qualified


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
