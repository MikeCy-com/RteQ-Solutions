"""WinOLS queue is opt-in, private and review-only; no WinOLS license needed."""
import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_winols_bridge_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import winols_bridge as wb


def valid_asset(**changes):
    return {
        'id':'asset-1','customer_id':'customer-1','order_id':'order-1',
        'role':'input','category':'original','status':'clean','is_deleted':False,
        'sha256':'a'*64,'size':2048,'created_at':'2026-11-20T00:00:00+00:00',
        **changes,
    }


def valid_order():
    return {'id':'order-1','customer_id':'customer-1','status':'submitted',
        'vehicle':'VW Golf 2.0','ecu':'EDC17',
        'technical_intake':{'customer_report':{'vehicle':{
            'hardware_number':'HW123','software_number':'SW004',
            'license_plate':'PRIVATE 123'}},
            'read_method':{'code':'flex'}},
        'items':[{'id':'item-1','service_id':'svc-1','state':'working',
                  'fitment':{'state':'confirmed'}}]}


def test_bridge_is_off_by_default_and_uses_constant_time_token_check(monkeypatch):
    monkeypatch.delenv('RTEQ_WINOLS_BRIDGE_ENABLED',raising=False)
    monkeypatch.setenv('RTEQ_WINOLS_AGENT_TOKEN','x'*48)
    assert wb.agent_is_configured() is False
    with pytest.raises(HTTPException) as disabled:
        wb.require_winols_agent('x'*48)
    assert disabled.value.status_code==503
    monkeypatch.setenv('RTEQ_WINOLS_BRIDGE_ENABLED','true')
    monkeypatch.setenv('RTEQ_WINOLS_AGENT_TOKEN','too-short')
    assert wb.agent_is_configured() is False
    monkeypatch.setenv('RTEQ_WINOLS_AGENT_TOKEN','safe-secret-'+'z'*38)
    with pytest.raises(HTTPException) as denied:
        wb.require_winols_agent('wrong-agent-secret')
    assert denied.value.status_code==401
    assert wb.require_winols_agent('safe-secret-'+'z'*38) is True


def test_reference_and_score_validation_never_suggests_auto_publish():
    valid={'source_ref':'OLS:4412','similarity_percent':99.9}
    candidate=wb.WinolsCandidate(**valid)
    assert candidate.checksum_verified is False
    assert candidate.rights_verified is False
    assert wb.WinolsMatchResult(status='candidates',candidates=[candidate]).status=='candidates'
    for bad in ('../private/calibration.bin','file:///etc/passwd','C:\\private\\x.ols',
                'https://somewhere','..', 'a/b'):
        with pytest.raises(ValidationError):
            wb.WinolsCandidate(source_ref=bad,similarity_percent=90)
    with pytest.raises(ValidationError):
        wb.WinolsCandidate(source_ref='OLS:4412',similarity_percent=101)
    with pytest.raises(ValidationError):
        wb.WinolsMatchResult(status='candidates',candidates=[])
    with pytest.raises(ValidationError):
        wb.WinolsMatchResult(status='no_match',candidates=[candidate])
    with pytest.raises(ValidationError):
        wb.WinolsMatchResult(status='candidates',candidates=[candidate,candidate])


def test_original_asset_matching_checks_scope_hash_cleanliness_and_size():
    assert wb.matches_original_asset(valid_asset(),valid_order()) is True
    for bad in [
        {'status':'quarantined'}, {'is_deleted':True}, {'customer_id':'other'},
        {'role':'output'}, {'order_id':'other'}, {'sha256':'0'}, {'size':0},
        {'category':'diagnostic_report'}, {'size':21*1024*1024},
    ]:
        assert not wb.matches_original_asset(valid_asset(**bad),valid_order())


def test_search_hints_do_not_export_personal_data():
    order=valid_order()
    order.update(customer_name='John Private',email='secret@example.com',
                 vehicle='REGISTRATION CY123 PRIVATE', ecu='PRIVATE DETAILS')
    item=order['items'][0]
    hints=wb.search_hints(order,item)
    assert hints['hardware_number']=='HW123'
    assert hints['software_number']=='SW004'
    assert hints['read_method']=='flex'
    assert 'license_plate' not in hints
    assert 'customer_name' not in hints
    assert 'email' not in hints
    assert 'PRIVATE 123' not in str(hints)
    assert 'REGISTRATION CY123 PRIVATE' not in str(hints)
    assert 'PRIVATE DETAILS' not in str(hints)
    assert wb.request_key('o','i','a','x')!=wb.request_key('o','i','a','y')


def test_queue_requires_clean_original_and_is_idempotent(monkeypatch):
    monkeypatch.setattr(wb,'agent_is_configured',lambda:True)
    async def allowed(*args,**kwargs):return None
    monkeypatch.setattr(wb,'require',allowed)
    monkeypatch.setattr(wb,'audit',allowed)
    async def scoped(*args,**kwargs):return [valid_order()]
    monkeypatch.setattr(wb,'scoped_rows',scoped)
    class Cursor:
        def sort(self,*args,**kwargs):return self
        def limit(self,*args,**kwargs):return self
        async def to_list(self,*args):return [valid_asset()]
    class Jobs:
        row=None
        inserts=0
        async def find_one(self,query,projection):
            return self.row
        async def insert_one(self,row):
            self.row=row
            self.inserts+=1
    jobs=Jobs()
    class Orders:
        async def find_one(self,query,projection):return valid_order()
    class Assets:
        def find(self,query,projection):return Cursor()
    monkeypatch.setattr(wb,'db',SimpleNamespace(file_orders=Orders(),
        file_assets=Assets(),winols_search_jobs=jobs))
    user={'id':'staff-1'}
    first=asyncio.run(wb.queue_winols_search('order-1','item-1',user))
    second=asyncio.run(wb.queue_winols_search('order-1','item-1',user))
    assert first['already_queued'] is False
    assert second['already_queued'] is True
    assert first['job']['id']==second['job']['id']
    assert jobs.inserts==1
    assert jobs.row['automatic_delivery'] is False
    assert jobs.row['hints']['read_method']=='flex'


def test_agent_result_is_only_a_review_queue_not_file_delivery(monkeypatch):
    audited=[]
    async def audit(actor, action, entity, entity_id, after=None, **kwargs):
        audited.append((action,entity,entity_id,after))
    monkeypatch.setattr(wb,'audit',audit)
    async def lease(job_id,token):
        assert job_id=='job-1' and token=='lease'
        return {'id':job_id,'order_id':'order-1','item_id':'item-1',
                'original_asset_id':'asset-1','original_sha256':'a'*64}
    monkeypatch.setattr(wb,'leased_job',lease)
    class Orders:
        async def find_one(self,query,projection):return valid_order()
    class Jobs:
        changed=None
        async def update_one(self,query,update):
            self.changed=update
            return SimpleNamespace(modified_count=1)
    class Assets:
        async def find_one(self,query,projection):return valid_asset()
    jobs=Jobs()
    monkeypatch.setattr(wb,'db',SimpleNamespace(file_orders=Orders(),
        file_assets=Assets(),winols_search_jobs=jobs))
    result=wb.WinolsMatchResult(status='candidates',candidates=[
        wb.WinolsCandidate(source_ref='PROJ:123',similarity_percent=100,
            original_sha256='a'*64,checksum_verified=True,rights_verified=True)])
    done=asyncio.run(wb.submit_winols_result('job-1',result,'lease',True))
    assert done=={'ok':True,'status':'review_required','automatic_delivery':False}
    assert jobs.changed['$set']['candidates'][0]['approved'] is False
    assert jobs.changed['$set']['status']=='review_required'
    assert audited==[('winols.agent.result_submitted','file_order','order-1',
        {'job_id':'job-1','status':'review_required','candidate_count':1})]



def test_agent_result_rejects_revoked_original(monkeypatch):
    async def lease(job_id,token):
        return {'id':job_id,'order_id':'order-1','item_id':'item-1',
                'original_asset_id':'asset-1','original_sha256':'a'*64}
    monkeypatch.setattr(wb,'leased_job',lease)
    class Orders:
        async def find_one(self,query,projection):return valid_order()
    class Assets:
        async def find_one(self,query,projection):return valid_asset(status='quarantined')
    monkeypatch.setattr(wb,'db',SimpleNamespace(file_orders=Orders(),file_assets=Assets()))
    result=wb.WinolsMatchResult(status='no_match',message='No match')
    with pytest.raises(HTTPException) as exc:
        asyncio.run(wb.submit_winols_result('job-1',result,'lease',True))
    assert exc.value.status_code==409


def test_retry_rechecks_order_scope_asset_and_resets_failed_job(monkeypatch):
    monkeypatch.setattr(wb,'agent_is_configured',lambda:True)
    async def allowed(*args,**kwargs):return None
    async def scoped(*args,**kwargs):return [valid_order()]
    monkeypatch.setattr(wb,'require',allowed)
    monkeypatch.setattr(wb,'audit',allowed)
    monkeypatch.setattr(wb,'scoped_rows',scoped)
    class Jobs:
        changes=None
        async def find_one(self,query,projection):
            return {'id':'job-1','order_id':'order-1','item_id':'item-1',
                'original_asset_id':'asset-1','original_sha256':'a'*64,'status':'failed'}
        async def update_one(self,query,changes):
            self.changes=changes
            return SimpleNamespace(modified_count=1)
    class Assets:
        async def find_one(self,query,projection):return valid_asset()
    jobs=Jobs()
    monkeypatch.setattr(wb,'db',SimpleNamespace(winols_search_jobs=jobs,file_assets=Assets()))
    result=asyncio.run(wb.retry_winols_search('job-1',{'id':'manager'}))
    assert result=={'ok':True,'status':'queued'}
    assert jobs.changes['$set']['attempts']==0
    assert jobs.changes['$set']['candidates']==[]
    assert jobs.changes['$inc']['alert_generation']==1
    assert jobs.changes['$set']['staff_alert_emitted'] is False


def test_status_is_offline_until_recent_agent_heartbeat(monkeypatch):
    monkeypatch.setattr(wb,'agent_is_configured',lambda:True)
    async def allowed(*args,**kwargs):return None
    monkeypatch.setattr(wb,'require',allowed)
    class Status:
        async def find_one(self,query,projection):
            return {'last_seen':'2001-01-01T00:00:00+00:00'}
    monkeypatch.setattr(wb,'db',SimpleNamespace(winols_agent_status=Status()))
    state=asyncio.run(wb.winols_status({'id':'staff'}))
    assert state['enabled'] is True
    assert state['agent_polling'] is False
    assert state['automatic_delivery_enabled'] is False


def test_global_job_queue_is_scoped_to_manager_visible_customer_orders(monkeypatch):
    async def allowed(*args,**kwargs):return None
    async def scoped(user,collection,permission,extra=None,limit=None):
        assert collection=='file_orders'
        assert permission=='file.read'
        assert limit==200
        return [{'id':'order-allowed','customer_id':'customer-visible'}]
    monkeypatch.setattr(wb,'require',allowed)
    monkeypatch.setattr(wb,'scoped_rows',scoped)
    class Cursor:
        def sort(self,*args):return self
        def limit(self,n):assert n==100;return self
        async def to_list(self,n):return [{'id':'job-allowed','order_id':'order-allowed','status':'review_required'}]
    class Collection:
        filter=None
        def find(self,query,projection):
            self.filter=query
            assert projection=={'_id':0}
            return Cursor()
    jobs=Collection()
    monkeypatch.setattr(wb,'db',SimpleNamespace(winols_search_jobs=jobs))
    result=asyncio.run(wb.recent_winols_jobs({'id':'manager-1'}))
    assert jobs.filter=={'order_id':{'$in':['order-allowed']}}
    assert result[0]['id']=='job-allowed'


def test_global_job_queue_empty_scope_returns_no_results(monkeypatch):
    async def allowed(*args,**kwargs):return None
    async def scoped(*args,**kwargs):return []
    monkeypatch.setattr(wb,'require',allowed)
    monkeypatch.setattr(wb,'scoped_rows',scoped)
    class NoAccess:
        def find(self,*args,**kwargs):
            raise AssertionError('Cross-customer job collection must not be queried.')
    monkeypatch.setattr(wb,'db',SimpleNamespace(winols_search_jobs=NoAccess()))
    assert asyncio.run(wb.recent_winols_jobs({'id':'manager-no-customers'}))==[]


def test_no_match_result_creates_actionable_internal_alert_without_customer_notice(monkeypatch):
    published=[]
    async def publish(job,order):published.append((job['id'],order['id']))
    monkeypatch.setattr(wb,'publish_winols_staff_alert',publish)
    async def lease(job_id,token):
        return {'id':job_id,'order_id':'order-1','item_id':'item-1',
                'original_asset_id':'asset-1','original_sha256':'a'*64}
    async def allowed(*args,**kwargs):return None
    monkeypatch.setattr(wb,'leased_job',lease)
    monkeypatch.setattr(wb,'audit',allowed)
    class Orders:
        async def find_one(self,query,projection):return valid_order()
    class Assets:
        async def find_one(self,query,projection):return valid_asset()
    class Jobs:
        update=None
        async def update_one(self,query,changes):
            self.update=changes
            return SimpleNamespace(modified_count=1)
    jobs=Jobs()
    monkeypatch.setattr(wb,'db',SimpleNamespace(file_orders=Orders(),
       file_assets=Assets(),winols_search_jobs=jobs))
    result=asyncio.run(wb.submit_winols_result('job-1',
        wb.WinolsMatchResult(status='no_match',message='No similar projects'),
        'lease',True))
    assert result=={'ok':True,'status':'no_match','automatic_delivery':False}
    assert jobs.update['$set']['action_required'] is True
    assert jobs.update['$set']['action_status']=='open'
    assert 'customer_message' not in jobs.update['$set']
    assert published==[('job-1','order-1')]


def test_staff_alert_permissions_and_immutable_customer_isolation(monkeypatch):
    assert wb.can_act_on_winols_alert({'roles':['technician'],
         'grants':['tuning.files.work'],'id':'t1'},
         {'id':'order-1','assigned_user_id':'t1'})
    assert not wb.can_act_on_winols_alert({'roles':['technician'],
         'grants':['tuning.files.work'],'id':'t2'},
         {'id':'order-1','assigned_user_id':'t1'})
    assert wb.can_act_on_winols_alert({'roles':['tuning_manager'],
         'grants':['tuning.orders.manage'],'id':'manager'},
         {'id':'order-1','assigned_user_id':'t1'})


def test_no_match_alert_action_requires_reason_and_never_releases_output(monkeypatch):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        wb.WinolsAlertAction(action='resolve',reason='ok')
    async def allowed(*args,**kwargs):return None
    async def scoped(*args,**kwargs):return [{**valid_order(),'assigned_user_id':'t1'}]
    monkeypatch.setattr(wb,'require',allowed)
    monkeypatch.setattr(wb,'scoped_rows',scoped)
    monkeypatch.setattr(wb,'audit',allowed)
    class Jobs:
        changes=None
        async def find_one(self,query,projection):
            return {'id':'job-1','order_id':'order-1','item_id':'item-1',
                    'status':'no_match','action_status':'open'}
        async def update_one(self,query,update):
            self.changes=update
            return SimpleNamespace(modified_count=1)
    jobs=Jobs()
    monkeypatch.setattr(wb,'db',SimpleNamespace(winols_search_jobs=jobs))
    done=asyncio.run(wb.winols_alert_action('job-1',
        wb.WinolsAlertAction(action='resolve',reason='Manual review assigned'),
        {'id':'t1','roles':['technician'],'grants':['tuning.orders.read','tuning.files.work']}))
    assert done=={'ok':True,'action_status':'resolved'}
    assert jobs.changes['$set']['action_required'] is False
    assert 'delivery_asset_id' not in str(jobs.changes)
    assert 'wallet' not in str(jobs.changes)


def test_verified_match_requires_every_independent_check_and_never_delivers(monkeypatch):
    from pydantic import ValidationError
    checks=dict(hardware_verified=True,software_verified=True,
        flash_layout_verified=True,checksum_verified=True,
        rights_verified=True,fitment_verified=True)
    with pytest.raises(ValidationError):
        wb.WinolsMatchVerification(source_ref='MATCH:ABC:1',
            technical_note='Technician verified all compatibility details.',
            **{**checks,'checksum_verified':False})
    async def allowed(*args,**kwargs):return None
    async def scoped(*args,**kwargs):return [valid_order()]
    monkeypatch.setattr(wb,'require',allowed)
    monkeypatch.setattr(wb,'scoped_rows',scoped)
    monkeypatch.setattr(wb,'audit',allowed)
    class Jobs:
        changes=None
        async def find_one(self,query,projection):
            return {'id':'job-1','order_id':'order-1','item_id':'item-1',
                'status':'review_required','original_asset_id':'asset-1',
                'original_sha256':'a'*64,'candidates':[{'source_ref':'MATCH:ABC:1'}]}
        async def update_one(self,query,changes):
            self.changes=changes
            return SimpleNamespace(modified_count=1)
    class Assets:
        async def find_one(self,query,projection):return valid_asset()
    jobs=Jobs()
    monkeypatch.setattr(wb,'db',SimpleNamespace(winols_search_jobs=jobs,
        file_assets=Assets()))
    result=asyncio.run(wb.verify_winols_match('job-1',
        wb.WinolsMatchVerification(source_ref='MATCH:ABC:1',
            technical_note='Technician verified correct full original.',
            **checks),
        {'id':'manager-1','roles':['tuning_manager'],'grants':['tuning.orders.manage']}))
    assert result=={'ok':True,'status':'staff_verified','automatic_delivery':False}
    assert jobs.changes['$set']['match_verified'] is True
    assert 'delivery_asset_id' not in str(jobs.changes)
    assert 'wallet' not in str(jobs.changes)


def test_no_match_action_queue_finds_old_unresolved_orders_but_enforces_scope(monkeypatch):
    delivered=[]
    async def publish(job,order):delivered.append((job['id'],order['id']))
    monkeypatch.setattr(wb,'publish_winols_staff_alert',publish)
    async def allowed(*args,**kwargs):return None
    async def scoped(user,collection,permission,extra=None,limit=0):
        assert collection=='file_orders'
        assert permission=='file.read'
        assert set(extra['id']['$in'])=={'old-allowed','another-customer'}
        return [{'id':'old-allowed','order_no':'FS-OLD','customer_id':'c1',
                 'assigned_user_id':'staff-1'}]
    monkeypatch.setattr(wb,'require',allowed)
    monkeypatch.setattr(wb,'scoped_rows',scoped)
    class Cursor:
        def sort(self,*args):return self
        def limit(self,*args):return self
        async def to_list(self,*args):return [
            {'id':'a','order_id':'old-allowed','item_id':'i',
             'status':'no_match','action_status':'open'},
            {'id':'b','order_id':'another-customer','item_id':'i',
             'status':'no_match','action_status':'open'}
        ]
    class Jobs:
        def find(self,query,projection):
            assert query['action_status']=={'$ne':'resolved'}
            return Cursor()
    monkeypatch.setattr(wb,'db',SimpleNamespace(winols_search_jobs=Jobs()))
    result=asyncio.run(wb.winols_action_alerts({
        'id':'staff-1','roles':['technician'],
        'grants':['tuning.orders.read','tuning.files.work']}))
    assert len(result)==1
    assert result[0]['order_id']=='old-allowed'
    assert result[0]['action_title']=='No matching project found'
    assert delivered==[('a','old-allowed')]


def test_bell_publisher_uses_idempotent_retry_generation_and_assigned_recipient(monkeypatch):
    import notification_center
    outbound=[]
    async def notify(**kwargs):outbound.append(kwargs)
    monkeypatch.setattr(notification_center,'notify',notify)
    class Jobs:
        saved=[]
        async def update_one(self,query,updates):self.saved.append((query,updates))
    jobs=Jobs()
    monkeypatch.setattr(wb,'db',SimpleNamespace(winols_search_jobs=jobs))
    order=valid_order()
    order['assigned_user_id']='technician-1'
    first={'id':'job-1','alert_generation':0}
    second={'id':'job-1','alert_generation':1}
    asyncio.run(wb.publish_winols_staff_alert(first,order))
    asyncio.run(wb.publish_winols_staff_alert(second,order))
    assert [entry['source_event_id'] for entry in outbound]==[
        'winols-search-alert:job-1:0','winols-search-alert:job-1:1']
    assert all(entry['assigned_user_id']=='technician-1' for entry in outbound)
    assert all(entry['entity_id']=='order-1' for entry in outbound)
    assert all(entry['recipient_roles']==('tuning_manager','admin') for entry in outbound)
    assert all('WinOLS' not in entry['summary'] for entry in outbound)
    assert jobs.saved[0][1]['$set']['staff_alert_emitted'] is True


def test_alert_notification_failure_does_not_revert_actionable_no_match(monkeypatch):
    async def publish(*args):
        raise RuntimeError('notification service unavailable')
    monkeypatch.setattr(wb,'publish_winols_staff_alert',publish)
    async def lease(job_id,token):
        return {'id':job_id,'order_id':'order-1','item_id':'item-1',
                'original_asset_id':'asset-1','original_sha256':'a'*64}
    async def audit(*args,**kwargs):return None
    monkeypatch.setattr(wb,'leased_job',lease)
    monkeypatch.setattr(wb,'audit',audit)
    class Orders:
        async def find_one(self,*args):return valid_order()
    class Assets:
        async def find_one(self,*args):return valid_asset()
    class Jobs:
        saved=None
        async def update_one(self,query,changes):
            self.saved=changes
            return SimpleNamespace(modified_count=1)
    jobs=Jobs()
    monkeypatch.setattr(wb,'db',SimpleNamespace(
        file_orders=Orders(),file_assets=Assets(),winols_search_jobs=jobs))
    result=asyncio.run(wb.submit_winols_result('job-1',
       wb.WinolsMatchResult(status='no_match'), 'lease', True))
    assert result['status']=='no_match'
    assert jobs.saved['$set']['action_required'] is True
    assert jobs.saved['$set']['staff_alert_emitted'] is False
