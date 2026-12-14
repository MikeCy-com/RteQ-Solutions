"""Staff notification API must enforce permissions again after dispatch."""
import os,asyncio
from types import SimpleNamespace
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_notifications_inbox_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
import notification_center


class Cursor:
    def __init__(self,items):self.items=items
    def sort(self,*args):return self
    def limit(self,*args):return self
    async def to_list(self,count):return self.items[:count]


class Collection:
    def __init__(self,items):self.items=items;self.updates=[]
    def find(self,*args,**kwargs):return Cursor(self.items)
    async def update_one(self,query,update,**kwargs):
        self.updates.append((query,update))
        return SimpleNamespace(matched_count=1,modified_count=1)
    async def find_one(self,query,projection=None):return self.items[0] if self.items else None


def user(role='technician',**kwargs):
    return {'id':'tech-1','status':'active','roles':[role],
            '_session':{'mfa_verified':True},**kwargs}


def make_db(assignment='tech-1',customer=True):
    events=Collection([
        {'id':'event-1','kind':'support.ticket.assigned','entity_id':'ticket-1',
         'customer_id':'customer-1','assigned_user_id':'tech-1',
         'recipient_roles':['customer_support','technician','admin','super_admin'],
         'summary':'New support assignment','created_at':'2026-11-24T08:00:00+00:00',
         'read_by':[],'recipient_user_ids':['tech-1']},
        {'id':'event-2','kind':'finance.payment.succeeded','entity_id':'payment-1',
         'recipient_roles':['finance','finance_manager','super_admin'],
         'summary':'Private finance event','created_at':'2026-11-24T08:01:00+00:00',
         'read_by':[],'recipient_user_ids':['tech-1']},
    ])
    notices=Collection([])
    tickets=Collection([{'assigned_user_id':assignment}] if assignment else [])
    customers=Collection([{'id':'customer-1'}] if customer else [])
    return SimpleNamespace(staff_event_notifications=events,
      staff_notifications=notices,tickets=tickets,customers=customers,
      file_orders=Collection([]),remote_sessions=Collection([]),
      users=Collection([]))


def test_staff_feed_filters_stale_recipient_roles_and_private_fields(monkeypatch):
    data=make_db()
    monkeypatch.setattr(notification_center,'db',data)
    async def allow(*args,**kwargs):return {}
    monkeypatch.setattr(notification_center,'customer_scope',allow)
    response=asyncio.run(notification_center.my_notifications(user()))
    assert response['unread']==1
    assert len(response['items'])==1
    item=response['items'][0]
    assert item['id']=='event-1'
    assert item['category']=='support'
    assert 'recipient_user_ids' not in item
    assert 'customer_id' not in item


def test_reassigned_ticket_is_not_visible_or_readable_to_old_technician(monkeypatch):
    data=make_db(assignment='technician-2')
    monkeypatch.setattr(notification_center,'db',data)
    async def allow(*args,**kwargs):return {}
    monkeypatch.setattr(notification_center,'customer_scope',allow)
    response=asyncio.run(notification_center.my_notifications(user()))
    assert response['unread']==0
    with pytest.raises(HTTPException) as exc:
        asyncio.run(notification_center.mark_read('event-1',user()))
    assert exc.value.status_code==404
    assert not data.staff_event_notifications.updates


def test_revoked_customer_scope_cannot_read_previously_delivered_notice(monkeypatch):
    data=make_db(customer=False)
    monkeypatch.setattr(notification_center,'db',data)
    async def allow(*args,**kwargs):return {}
    monkeypatch.setattr(notification_center,'customer_scope',allow)
    assert asyncio.run(notification_center.my_notifications(user()))['items']==[]


def test_mark_all_only_touches_visible_authorized_notifications(monkeypatch):
    async def no_rate(*args,**kwargs):return None
    monkeypatch.setattr(notification_center,'rate_limit',no_rate)
    data=make_db()
    monkeypatch.setattr(notification_center,'db',data)
    async def allow(*args,**kwargs):return {}
    monkeypatch.setattr(notification_center,'customer_scope',allow)
    result=asyncio.run(notification_center.mark_all_read(user()))
    assert result['marked']==1
    assert len(data.staff_event_notifications.updates)==1
    assert data.staff_event_notifications.updates[0][0]['id']=='event-1'


def test_staff_categories_update_never_allows_critical_or_other_role_preferences(monkeypatch):
    async def no_rate(*args,**kwargs):return None
    monkeypatch.setattr(notification_center,'rate_limit',no_rate)
    data=make_db()
    monkeypatch.setattr(notification_center,'db',data)
    async def no_audit(*args,**kwargs):return None
    monkeypatch.setattr(notification_center,'audit',no_audit)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(notification_center.update_staff_notification_preferences(
            notification_center.StaffNotificationSettings(categories={'finance':False}),user()))
    assert exc.value.status_code==422
    with pytest.raises(HTTPException):
        asyncio.run(notification_center.update_staff_notification_preferences(
            notification_center.StaffNotificationSettings(categories={'critical':False}),user()))
    updated=asyncio.run(notification_center.update_staff_notification_preferences(
        notification_center.StaffNotificationSettings(categories={'support':False}),user()))
    assert updated['categories']['support'] is False
    assert data.users.updates[0][0]=={'id':'tech-1','status':'active'}


def test_custom_sales_role_is_selected_by_its_authorized_scope_profile(monkeypatch):
    import auth
    recipients=[{'id':'custom-staff-1','status':'active','roles':['regional_sales'],
       'notification_preferences':{'in_app':True}}]
    class Roles:
        def find(self,query,projection):
            assert 'sales_rep' in query['scope_profile']['$in']
            return Cursor(recipients and [{'key':'regional_sales'}])
    class Users:
        def find(self,query,projection):
            assert 'regional_sales' in query['roles']['$in']
            return Cursor(recipients)
    stored=[]
    class Events:
        async def insert_one(self,row):stored.append(row)
    async def attach(recipient,database=None):
        return {**recipient,
            '_role_scope_profiles':['sales_rep'],
            '_role_capability_overrides':{'regional_sales':{'sales.view'}}}
    monkeypatch.setattr(auth,'attach_role_capability_overrides',attach)
    class Opportunities:
        async def find_one(self,query,projection):
            assert query['id']=='opportunity-1'
            return {'owner_user_id':'custom-staff-1'}
    monkeypatch.setattr(notification_center,'db',SimpleNamespace(
        users=Users(),roles=Roles(),staff_event_notifications=Events(),
        sales_opportunities=Opportunities()))
    result=asyncio.run(notification_center.notify('sales.opportunity.created',
        entity_id='opportunity-1'))
    assert result==stored[0]['id']
    assert stored[0]['recipient_user_ids']==['custom-staff-1']
    assert 'regional_sales' not in stored[0]['recipient_roles']
    assert 'sales_rep' in stored[0]['recipient_roles']


@pytest.fixture
def live_dispatch_db(monkeypatch):
    """Use the real auth role loader with query-aware, isolated collections."""
    import copy

    def matches(row,query):
        for key,value in query.items():
            actual=row.get(key)
            if isinstance(value,dict):
                assert set(value)=={'$in'}
                values=actual if isinstance(actual,list) else [actual]
                if not set(values)&set(value['$in']):return False
            elif isinstance(actual,list):
                if value not in actual:return False
            elif actual!=value:return False
        return True

    class Rows:
        def __init__(self,rows=()):
            self.rows=copy.deepcopy(list(rows))
            self.reads=[]
            self.error=None
        def find(self,query,projection):
            self.reads.append(copy.deepcopy(query))
            if self.error:raise self.error
            selected=[copy.deepcopy(row) for row in self.rows if matches(row,query)]
            included={key for key,value in projection.items() if value and key!='_id'}
            if included:
                selected=[{key:row[key] for key in included if key in row} for row in selected]
            return Cursor(selected)
        async def find_one(self,query,projection):
            rows=await self.find(query,projection).to_list(1)
            return rows[0] if rows else None
        async def insert_one(self,row):self.rows.append(copy.deepcopy(row))

    def build(recipients,policies=(),custom_roles=()):
        data=SimpleNamespace(users=Rows(recipients),roles=Rows(custom_roles),
            role_capability_policies=Rows(policies),staff_event_notifications=Rows(),queued=[])
        async def queue(notification_id,recipient_ids,strict=False):
            if recipient_ids:data.queued.append((notification_id,set(recipient_ids)))
        monkeypatch.setattr(notification_center,'db',data)
        monkeypatch.setattr(notification_center,'_queue_staff_email_notices',queue)
        return data
    return build


def dispatch_member(role='finance',channel='in_app',**changes):
    return {'id':'member','roles':[role],'status':'active','email':'member@example.test',
        'email_verified':True,'notification_preferences':{'in_app':channel=='in_app','email':channel=='email'},
        **changes}


@pytest.mark.parametrize('role,kind,permission',[
    ('finance','payment.received','finance.read'),
    ('customer_support','support.ticket.created','support.read'),
    ('marketing','cms.updated','cms.write'),
    ('sales_rep','sales.activity.created','sales.view'),
    ('technician','support.ticket.assigned','support.read'),
])
@pytest.mark.parametrize('channel',['in_app','email'])
@pytest.mark.parametrize('enabled',[True,False])
def test_dispatch_reloads_builtin_policy_instead_of_saved_overrides(live_dispatch_db,role,kind,permission,channel,enabled):
    member=dispatch_member(role,channel,
        _role_capability_overrides={role:[] if enabled else [permission]})
    data=live_dispatch_db([member],[{'role':role,'permissions':[permission] if enabled else []}])
    result=asyncio.run(notification_center.notify(kind,
        assigned_user_id='member' if role=='technician' else None))
    assert bool(result) is enabled
    assert len(data.role_capability_policies.reads)==1
    if enabled:
        assert data.staff_event_notifications.rows[0]['recipient_user_ids']==['member']
        assert data.queued==([(result,{'member'})] if channel=='email' else [])
    else:
        assert data.staff_event_notifications.rows==[] and data.queued==[]
    if role=='technician':
        assert any(query.get('id')=='member' for query in data.users.reads)


@pytest.mark.parametrize('channel',['in_app','email'])
def test_dispatch_removing_policy_restores_defaults_not_stale_denial(live_dispatch_db,channel):
    data=live_dispatch_db([dispatch_member(channel=channel,_role_capability_overrides={'finance':[]})])
    result=asyncio.run(notification_center.notify('payment.received'))
    assert result and data.staff_event_notifications.rows[0]['recipient_user_ids']==['member']
    assert data.role_capability_policies.reads==[{'role':{'$in':['finance']}}]


@pytest.mark.parametrize('channel',['in_app','email'])
@pytest.mark.parametrize('denied',[False,True])
def test_dispatch_live_role_policy_preserves_explicit_grants_and_denials(live_dispatch_db,channel,denied):
    member=dispatch_member(channel=channel,grants=['finance.read'],
        denials=['finance.read'] if denied else [])
    data=live_dispatch_db([member],[{'role':'finance','permissions':[]}])
    result=asyncio.run(notification_center.notify('payment.received'))
    assert bool(result) is not denied
    assert bool(data.staff_event_notifications.rows) is not denied
    assert bool(data.queued) is (not denied and channel=='email')


@pytest.mark.parametrize('channel',['in_app','email'])
def test_dispatch_combines_live_capabilities_across_multiple_roles(live_dispatch_db,channel):
    member=dispatch_member(channel=channel,roles=['finance','marketing'],
        _role_capability_overrides={'finance':['finance.read'],'marketing':[]})
    data=live_dispatch_db([member],[{'role':'finance','permissions':[]},
        {'role':'marketing','permissions':['cms.write']}])
    assert asyncio.run(notification_center.notify('payment.received')) is None
    assert asyncio.run(notification_center.notify('cms.updated'))
    assert len(data.staff_event_notifications.rows)==1
    assert data.staff_event_notifications.rows[0]['kind']=='cms.updated'
    assert data.staff_event_notifications.rows[0]['recipient_user_ids']==['member']


@pytest.mark.parametrize('channel',['in_app','email'])
@pytest.mark.parametrize('invalid',[None,'finance.read',[42],['settings.write']])
def test_invalid_builtin_policy_skips_recipient_without_blocking_owner(live_dispatch_db,channel,invalid):
    owner=dispatch_member('super_admin',channel,id='owner')
    data=live_dispatch_db([dispatch_member(channel=channel),owner],
        [{'role':'finance','permissions':invalid}])
    result=asyncio.run(notification_center.notify('payment.received'))
    assert result and data.staff_event_notifications.rows[0]['recipient_user_ids']==['owner']
    assert data.queued==([(result,{'owner'})] if channel=='email' else [])


@pytest.mark.parametrize('channel',['in_app','email'])
def test_policy_database_failure_propagates_for_retry_without_partial_dispatch(live_dispatch_db,channel):
    data=live_dispatch_db([dispatch_member('super_admin',channel,id='owner'),
        dispatch_member(channel=channel)])
    data.role_capability_policies.error=ConnectionError('isolated policy lookup unavailable')
    with pytest.raises(ConnectionError,match='isolated policy lookup unavailable'):
        asyncio.run(notification_center.notify('payment.received'))
    assert data.staff_event_notifications.rows==[] and data.queued==[]
    data.role_capability_policies.error=None
    result=asyncio.run(notification_center.notify('payment.received'))
    assert result and data.staff_event_notifications.rows[0]['recipient_user_ids']==['member','owner']
    assert data.queued==([(result,{'member','owner'})] if channel=='email' else [])


@pytest.mark.parametrize('channel',['in_app','email'])
def test_locked_owner_role_clears_stale_overrides_without_policy_lookup(live_dispatch_db,channel):
    member=dispatch_member('super_admin',channel,_role_capability_overrides={'super_admin':[]})
    data=live_dispatch_db([member])
    data.role_capability_policies.error=AssertionError('Locked roles do not query capability policy')
    assert asyncio.run(notification_center.notify('payment.received'))
    assert data.staff_event_notifications.rows[0]['recipient_user_ids']==['member']
    assert data.role_capability_policies.reads==[]


@pytest.mark.parametrize('channel',['in_app','email'])
@pytest.mark.parametrize('enabled',[True,False])
def test_custom_dispatch_still_honors_live_scope_profile(live_dispatch_db,channel,enabled):
    data=live_dispatch_db([dispatch_member('regional_finance',channel)],
        [{'role':'finance','permissions':['finance.read'] if enabled else []}],
        [{'key':'regional_finance','role_type':'custom','status':'active',
          'scope_profile':'finance','permissions':['finance.read']}])
    result=asyncio.run(notification_center.notify('payment.received'))
    assert bool(result) is enabled
    if enabled:
        assert data.staff_event_notifications.rows[0]['recipient_user_ids']==['member']
    else:
        assert data.staff_event_notifications.rows==[] and data.queued==[]


def test_email_send_reloads_same_policy_after_dispatch(live_dispatch_db):
    data=live_dispatch_db([dispatch_member(channel='email')],
        [{'role':'finance','permissions':['finance.read']}])
    notice_id=asyncio.run(notification_center.notify('payment.received'))
    job={'user_id':'member','notification_id':notice_id}
    assert asyncio.run(notification_center.staff_event_email_context(job))['id']=='member'
    data.role_capability_policies.rows[0]['permissions']=[]
    assert asyncio.run(notification_center.staff_event_email_context(job)) is None
    assert len(data.role_capability_policies.reads)==3


def test_email_policy_database_failure_propagates_instead_of_cancelling_job(live_dispatch_db):
    data=live_dispatch_db([dispatch_member(channel='email')])
    notice_id=asyncio.run(notification_center.notify('payment.received'))
    job={'user_id':'member','notification_id':notice_id}
    data.role_capability_policies.error=ConnectionError('isolated policy lookup unavailable')
    with pytest.raises(ConnectionError,match='isolated policy lookup unavailable'):
        asyncio.run(notification_center.staff_event_email_context(job))
    data.role_capability_policies.error=None
    assert asyncio.run(notification_center.staff_event_email_context(job))['id']=='member'
