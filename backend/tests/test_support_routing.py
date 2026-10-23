from support_routing import ticket_is_claimable


def test_only_unassigned_open_work_with_matching_configured_skills_is_claimable():
    ticket = {
        "assigned_user_id": None,
        "status": "open",
        "technician_skills_configured": True,
        "required_technician_skills": ["ecu calibration", "bench work"],
    }
    assert ticket_is_claimable(
        ticket,
        {"technician_skills": ["ECU Calibration", "bench work", "diagnostics"]},
    )


def test_claim_is_denied_for_unconfigured_mismatched_or_already_assigned_work():
    base = {
        "assigned_user_id": None,
        "status": "open",
        "technician_skills_configured": True,
        "required_technician_skills": ["ecu calibration"],
    }
    tech = {"technician_skills": ["diagnostics"]}
    assert not ticket_is_claimable(base, tech)
    assert not ticket_is_claimable({**base, "technician_skills_configured": False}, tech)
    assert not ticket_is_claimable({**base, "assigned_user_id": "another-tech"}, tech)
    assert not ticket_is_claimable({**base, "status": "closed"}, {"technician_skills": ["ecu calibration"]})
