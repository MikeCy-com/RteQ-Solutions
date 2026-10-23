from support_routing import choose_qualified_technician,select_routing_policy,ticket_is_claimable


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


def test_route_uses_the_most_specific_category_make_and_product_policy():
    policies=[
        {"id":"category","category":"technical","required_technician_skills":["general"]},
        {"id":"make","category":"technical","vehicle_make_id":"make-bmw","required_technician_skills":["bmw"]},
        {"id":"product","category":"technical","product_id":"product-1","required_technician_skills":["tool-x"]},
        {"id":"exact","category":"technical","vehicle_make_id":"make-bmw","product_id":"product-1","required_technician_skills":["bmw","tool-x"]},
        {"id":"sales","category":"sales","required_technician_skills":["sales"]},
    ]
    assert select_routing_policy(policies,"technical","make-bmw","product-1")["id"]=="exact"
    assert select_routing_policy(policies,"technical","make-bmw",None)["id"]=="make"
    assert select_routing_policy(policies,"technical",None,"product-1")["id"]=="product"
    assert select_routing_policy(policies,"sales")["id"]=="sales"
    assert select_routing_policy(policies,"technical","make-unknown","product-unknown")["id"]=="category"


def test_ambiguous_equal_specificity_routes_fall_back_and_least_loaded_qualified_tech_wins():
    assert select_routing_policy([
        {"category":"technical","vehicle_make_id":"bmw","required_technician_skills":["a"]},
        {"category":"technical","product_id":"tool","required_technician_skills":["b"]},
    ],"technical","bmw","tool") is None
    selected=choose_qualified_technician(["ecu","bench"],[
        {"id":"busy","name":"A","technician_skills":["ecu","bench"],"workload_count":3},
        {"id":"other","name":"B","technician_skills":["ecu"],"workload_count":0},
        {"id":"ready","name":"C","technician_skills":["bench","ecu"],"workload_count":1},
    ])
    assert selected["id"]=="ready"
    assert choose_qualified_technician(["ecu","bench"],[{"id":"none","technician_skills":["ecu"]}]) is None
