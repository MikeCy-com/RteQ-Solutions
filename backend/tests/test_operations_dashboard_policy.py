from operations_dashboard_policy import (
    PREPARE_STATES,STOPPED_STATES,registration_review_query,shop_orders_to_prepare_query
)

def test_unverified_payment_is_never_preparation_ready():
    q=shop_orders_to_prepare_query({'assigned_user_id':'staff-1'})
    assert q['$and'][0]=={'assigned_user_id':'staff-1'}
    assert {'payment_status':'paid','verified_source':'provider_api'} in q['$and']
    assert {'fulfilment_status':{'$in':list(PREPARE_STATES)}} in q['$and']
    assert {'status':{'$nin':list(STOPPED_STATES)}} in q['$and']
    assert 'completed' not in PREPARE_STATES
    assert 'cancelled' not in PREPARE_STATES

def test_last_visit_uses_exact_ready_query_plus_payment_verification_date():
    window={'$gt':'2026-11-24T10:00:00Z','$lte':'2026-11-25T10:00:00Z'}
    allq=shop_orders_to_prepare_query({})
    delta=shop_orders_to_prepare_query({},window)
    assert delta['$and'][:-1]==allq['$and']
    assert delta['$and'][-1]=={'verified_at':window}

def test_registration_queue_counts_only_unexpired_pending_requests():
    from datetime import datetime,timezone
    at=datetime(2026,11,25,tzinfo=timezone.utc)
    assert registration_review_query(at=at)=={
        'status':'pending','purge_at':{'$gt':at}}
    assert registration_review_query({'$gte':'start'},at=at)=={
        'status':'pending','purge_at':{'$gt':at},'created_at':{'$gte':'start'}}
