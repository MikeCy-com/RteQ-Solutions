"""Portal projections, pagination and current access against disposable CI MongoDB."""
import asyncio
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException, Response
from motor.motor_asyncio import AsyncIOMotorClient


def test_portal_devices(monkeypatch):
    uri = os.environ.get('RTEQ_TEST_MONGO_URI', '')
    if not uri:
        pytest.skip('Requires disposable CI MongoDB')
    assert uri.startswith(('mongodb://127.0.0.1:', 'mongodb://localhost:')) and '@' not in uri

    async def run():
        import core
        import customer360_policy
        import customer360_records as records
        import portal_devices as portal
        import support

        client = AsyncIOMotorClient(uri)
        db = client['rteq_portal_devices_' + uuid4().hex]
        for module in (core, customer360_policy, records, portal, support):
            monkeypatch.setattr(module, 'db', db)
        try:
            user = dict(id='me', roles=['customer'], customer_ids=['a','b','c','d','e'])
            await db.customers.insert_many([
                dict(id=i, name=i.upper(), status='blocked' if i=='d' else 'active',
                     portal_enabled=i!='e', internal_notes='private') for i in 'abcdef'])
            await db.customer_contacts.insert_many([
                dict(customer_id=i, portal_user_id='me', portal_enabled=True, portal_permissions=[grant])
                for i,grant in [('b','licenses.read'), ('c','tools.read')]])
            response = Response()
            accounts = await portal.device_accounts(response,user)
            assert 'no-store' in response.headers['cache-control']
            assert accounts == [
                dict(id='a',name='A',tools=True,licences=True,support=True),
                dict(id='b',name='B',tools=False,licences=True,support=False),
                dict(id='c',name='C',tools=True,licences=False,support=False)]
            stamp = datetime.now(timezone.utc)
            def date(days):
                return (stamp + timedelta(days=days)).isoformat()

            await db.dealer_contracts.insert_one(dict(id='contract',status='active',dealer_org_id='org',
                                                      starts_at=date(-1),ends_at=date(2)))
            await db.dealer_grants.insert_one(dict(dealer_org_id='org',customer_id='f',contract_id='contract',
                                                  permissions=['licenses.read'],active=True,ends_at=date(1)))
            dealer = dict(id='dealer',roles=['dealer'],organization_id='org')
            assert await portal.device_accounts(Response(),dealer) == [
                dict(id='f',name='F',tools=False,licences=True,support=False)]
            await db.dealer_grants.update_one({}, {'$set':{'active':False}})
            assert await portal.device_accounts(Response(),dealer) == []

            async def renew(cid,kind='',record='',skip=0):
                return await portal.licence_renewals(cid,Response(),30,kind,record,skip,user)

            for cid in 'cdef':
                with pytest.raises(HTTPException) as exc:
                    await renew(cid)
                assert exc.value.status_code == 404

            await db.customer_tools.insert_one(dict(customer_id='a',id='tool',name='Bench',
                                                    serial_number='PRIVATE-SERIAL-1234'))
            def licence(key, days, **extra):
                return {**dict(customer_id='a',id=key,name=key,status='active',
                               starts_at=date(-120),ends_at=date(days)), **extra}
            await db.entitlements.insert_many([
                licence('cover',2,type='support',tool_id='tool',renewal_price_minor=12500,currency='EUR'),
                licence('moved',1,type='support',migrated_to='other'),
                licence('scheduled',8,type='support',starts_at=date(2)),
                licence('cancelled',1,type='support',status='cancelled')])
            await db.subscriptions.insert_many([licence('soon',1),licence('past',-3,status='expired'),
                                                licence('later',32),licence('old',-92)])
            actions = ['shop_activation','shop_renewal','shop_refund_restore_prior_term','shop_refund_cancel_grant']
            await db.update_licenses.insert_many([licence('elapsed',-1),
                licence('hidden',3,customer_id='b',tool_id='tool',activation_reference='private',
                        history=[dict(action=key,at=date(-1),reason='private',actor='private') for key in actions])])
            result = await renew('a')
            assert [r['id'] for r in result['items']] == ['soon','cover','elapsed','past']
            assert result['items'][2]['state']=='expired' and not result['has_more']
            cover = (await renew('a','support-licenses','cover'))['items'][0]
            assert cover['estimate']=={'amount_minor':12500,'currency':'EUR'}
            assert 'estimate' not in result['items'][0]
            assert cover['tool_name']=='Bench' and cover['serial_hint'] and 'PRIVATE' not in str(cover)
            assert not (await renew('a','updates','cover'))['items']
            hidden = (await renew('b'))['items'][0]
            assert hidden['device_bound'] and 'tool_id' not in hidden and 'Bench' not in str(hidden)
            views = await records.list_records('b','updates',0,200,user)
            assert 'private' not in str(views) and 'tool_id' not in views[0]
            assert [e['action'] for e in views[0]['licence_events']] == actions
            with pytest.raises(HTTPException):
                await records.list_records('b','updates',0,200,user,'tool')
            await db.update_licenses.insert_many([licence('page-%02d'%i,5) for i in range(25)])
            first, second = await renew('a'), await renew('a',skip=25)
            assert first['has_more'] and not second['has_more']
            assert len({r['id'] for r in first['items'] + second['items']}) == 29
            await check_support_preview(db, support, user, date)
            async def eligible(cid, tool_id):
                return cid == 'a' and tool_id == 'tool'
            monkeypatch.setattr(support, 'entitlement', eligible)
            detail = await support.ticket_detail('second', user)
            assert detail['customer_name']=='A' and 'assigned_user_id' not in detail
            assert support.ticket_view({'assigned_user_id':'staff'}, {'roles':['admin']})['assigned_user_id']=='staff'
            await check_account_operations(monkeypatch,db,user)
            await db.customer_contacts.update_one({'customer_id':'b','portal_user_id':'me'},{'$set':{'portal_enabled':False}})
            assert [a['id'] for a in await portal.device_accounts(Response(),user)] == ['a','c']
            with pytest.raises(HTTPException):
                await renew('b')
        finally:
            await client.drop_database(db.name)
            client.close()

    asyncio.run(run())


async def check_support_preview(db, support, user, date):
    def ticket(key, age=0, **extra):
        return {**dict(id=key, ticket_no='RT-'+key, customer_id='a', tool_id='tool',
                       subject='Request '+key, description='private', status='open', created_at=date(-age),
                       assigned_user_id='private', ai_request_key='private'), **extra}

    await db.tickets.insert_many([
        ticket('first',1), ticket('second',2,status='working'), ticket('third',3,status='waiting'),
        ticket('older',4), ticket('closed',status='closed'), ticket('resolved',status='resolved'),
        ticket('different-tool',tool_id='other'), ticket('different-account',customer_id='b')])
    response = Response()
    result = await support.check_tool_coverage('a','tool',user,response)
    assert 'no-store' in response.headers['cache-control']
    assert result['state']=='active' and result['more_open_requests']
    assert [r['id'] for r in result['open_requests']] == ['first','second','third']
    assert all(set(r)=={'id','ticket_no','subject','status'} for r in result['open_requests'])
    assert 'private' not in str(result)
    with pytest.raises(HTTPException) as denied:
        await support.check_tool_coverage('b','tool',user,Response())
    assert denied.value.status_code == 404
    await db.tickets.update_many({'status':'open'},{'$set':{'status':'closed'}})
    result = await support.check_tool_coverage('a','tool',user,Response())
    assert not result['more_open_requests']
    assert [r['id'] for r in result['open_requests']] == ['second','third']
    queue = await support.tickets(user)
    assert len(queue) == 7
    assert {row['customer_name'] for row in queue} == {'A'}
    assert all('ai_request_key' not in row and 'assigned_user_id' not in row for row in queue)


async def check_account_operations(monkeypatch,db,user):
    import core
    import account_activity as activity
    import customer360_finance as finance
    import customer360_notifications as notices
    import operational_alerts as alerts
    import quality_report as quality
    import shop_inventory
    import shop_policy
    from unittest.mock import AsyncMock

    for module in (activity,finance,quality,shop_policy,alerts,shop_inventory,notices):
        monkeypatch.setattr(module,'db',db)
    admin={'id':'staff','name':'Reviewer','roles':['super_admin'],'_session':{'mfa_verified':True},
           'grants':['shop.orders.manage','shop.products.view']}
    buyer=dict(user,grants=['shop.orders.view'])
    contact=dict(user,id='read-limited',customer_ids=['a','b'])
    await db.customer_contacts.insert_one(dict(customer_id='b',portal_user_id=contact['id'],portal_enabled=True,
                                              portal_permissions=['message.read']))
    await db.notifications.insert_many([
        core.document(id='expiry-'+cid,customer_id=cid,kind='license_expiry',channel='in_app',
                      title='Renew',read_by=['other'],internal_note='private') for cid in ('a','b')])
    web=await notices.portal_notifications(contact)
    assert [row['id'] for row in web]==['expiry-a'] and web[0]['read_by']==[] and 'internal_note' not in web[0]
    assert [row['id'] for row in await notices.mobile_portal_notifications(contact)]==['expiry-a']
    assert await notices.notifications('b',contact)==[]
    with pytest.raises(HTTPException) as unavailable:
        await notices.mark_read('b','expiry-b',contact)
    assert unavailable.value.status_code==404
    assert (await notices.portal_mark_all_notifications_read(contact))['marked']==1
    assert (await db.notifications.find_one({'id':'expiry-b'}))['read_by']==['other']
    credit=finance.CreditPolicy(currency='EUR',limit_minor=85000,revision=0)
    with pytest.raises(HTTPException):
        await finance.set_credit('a',credit,buyer)
    assert (await finance.set_credit('a',credit,admin))['limits']=={'EUR':85000}
    with pytest.raises(HTTPException) as conflict:
        await finance.set_credit('a',credit,admin)
    assert conflict.value.status_code==409
    await db.invoices.insert_many([
        dict(id='eu',customer_id='a',status='issued',currency='EUR',amount_total_minor=10000,paid_minor=1000,due_date='2000-01-01'),
        dict(id='en',customer_id='a',status='paid',currency='GBP',total_minor=5000,paid_minor=5000),
        dict(id='draft',customer_id='a',status='draft',currency='EUR',total_minor=12000)])
    await db.payment_allocations.insert_many([
        dict(invoice_id='eu',customer_id=cid,status=status,amount_minor=1500)
        for cid,status in [('a','posted'),('a','confirmed'),('a','draft'),('b','confirmed')]])
    await db.credit_notes.insert_many([
        dict(invoice_id='eu',customer_id=cid,status=status,amount_total_minor=500)
        for cid,status in [('a','issued'),('a','draft'),('b','issued')]])
    totals=await finance.accounting_totals('a')
    assert totals['EUR']==dict(invoiced_minor=10000,paid_minor=3000,outstanding_minor=6500,overdue_minor=6500,credit_notes_minor=500)
    assert totals['GBP']['outstanding_minor']==0
    assert await finance.accounting_totals('b')=={}
    await db.customer_documents.insert_many([
        dict(id=key,customer_id='a',original_filename=key+'.pdf',category='manual',is_deleted=False,
             status=state,visibility=scope,storage_path='private')
        for key,state,scope in [('manual','clean','customer'),('secret','clean','staff'),('waiting','quarantined','customer')]])
    await db.checkout_orders.insert_one(core.document(id='order',customer_id='a',payment_status='paid',verified_source='provider_api'))
    for url in ('http://example.org','https://example.org/path?key=private','https://a@example.org','https://localhost'):
        assert not activity.vendor_page(url)
    delivery=activity.DeliveryPage(url='https://supplier.example.org/downloads',revision=0)
    with pytest.raises(HTTPException):
        await activity.set_page('order',delivery,buyer)
    await activity.set_page('order',delivery,admin)
    result=await activity.activity('a',Response(),buyer)
    assert {d['kind'] for d in result['downloads']}=={'document','software'}
    assert len(result['downloads'])==2 and 'private' not in str(result)
    assert any(e.get('id')=='order' for e in result['events'])
    assert not (await activity.activity('b',Response(),buyer))['downloads']
    await db.checkout_orders.update_one({'id':'order'},{'$set':{'payment_status':'refunded'}})
    assert len((await activity.activity('a',Response(),buyer))['downloads'])==1
    with pytest.raises(HTTPException):
        await activity.activity('d',Response(),buyer)
    request=activity.Registration(name='Reader',brand='Test',serial_number='DEVICE-A1234',request_id='request-0001')
    created=await activity.register('a',request,buyer)
    assert created==await activity.register('a',request,buyer)
    assert 'DEVICE-A1234' not in str(await db.tickets.find_one({'id':created['id']}))
    with pytest.raises(HTTPException):
        await activity.review_device(created['id'],Response(),buyer)
    assert (await activity.review_device(created['id'],Response(),admin))['serial_number']=='DEVICE-A1234'
    assert not await db.customer_tools.find_one({'serial_number':'DEVICE-A1234'})
    await db.customer_tools.insert_many([dict(brand='Test',serial_number='DEVICE-A1234',customer_id=i,id='tool-'+i) for i in 'ab'])
    assert (await activity.review_device(created['id'],Response(),admin))['possible_duplicate']
    await db.customers.update_many({'id':{'$in':['a','b']}},{'$set':{'email':'private@example.org'}})
    await db.website_chat_messages.insert_one(core.document(role='assistant',mode='guided',chat_id='example',
        accuracy='incorrect',feedback='unhelpful',body='private'))
    await db.users.insert_one(dict(id='staff',name='Reviewer',roles=['super_admin'],status='active'))
    await db.products.insert_one(dict(id='one',publication={'title':{'en':'English'}}))
    with pytest.raises(HTTPException):
        await quality.report(Response(),dict(admin,_session={}))
    with pytest.raises(HTTPException):
        await quality.report(Response(),buyer)
    report=(await quality.report(Response(),admin))['sections']
    assert all('value' in row for row in report.values()),report
    assert 'private' not in str(report) and 'DEVICE-A1234' not in str(report)
    assert report['emails']['value']['groups']==report['devices']['value']['groups']==1
    assert report['catalogue']['value']['el']==1
    assert report['staff']['value'][0]['actions']>0
    assert report['answers']['value']['scores']['assistant']['incorrect']==1
    monkeypatch.setattr(shop_inventory,'inventory_status_counts',AsyncMock(return_value={'low_stock':1,'out_of_stock':0}))
    await alerts.monitor_stock()
    await alerts.monitor_stock()
    assert await db.staff_notifications.count_documents({'kind':'operational_alert'})==1
    monkeypatch.setattr(shop_inventory,'inventory_status_counts',AsyncMock(return_value={'low_stock':0,'out_of_stock':0}))
    await alerts.monitor_stock()
    assert await db.operational_alerts.count_documents({'status':'resolved'})==1


def test_shop_account_selection_and_paid_device_registration(monkeypatch):
    uri=os.environ.get('RTEQ_TEST_MONGO_URI','')
    if not uri:
        pytest.skip('Requires disposable CI MongoDB')
    assert uri.startswith(('mongodb://127.0.0.1:', 'mongodb://localhost:')) and '@' not in uri

    async def run():
        import core
        import payments
        import shop_fulfilment as shop
        import shop_policy
        client=AsyncIOMotorClient(uri)
        db=client['rteq_shop_tools_'+uuid4().hex]
        for module in (core,payments,shop,shop_policy):
            monkeypatch.setattr(module,'db',db)
        monkeypatch.setattr(core,'client',client)
        try:
            await db.launch_approvals.insert_many([dict(gate=g,status='approved',evidence_reference='test')
                                                   for g in shop.FULFILMENT_APPROVALS])
            await db.customers.insert_many([dict(id=i,name=i,status='active') for i in ('a','b','c')])
            await db.customer_contacts.insert_one(dict(customer_id='c',portal_user_id='me',
                portal_enabled=True,portal_permissions=['finance.read']))
            user=dict(id='me',roles=['customer'],customer_ids=['a','b','c'])
            assert [r['id'] for r in await payments.list_checkout_accounts(user)]==['a','b']
            assert (await payments.checkout_customer_context(user,'b'))[0]=='b'
            with pytest.raises(HTTPException):
                await payments.checkout_customer_context(user,'c')
            line=dict(product_type='physical',requires_tool_registration=True,product_id='tool',
                      title='Reader',variant_id='v',variant_sku='SKU-2',quantity=2)
            order=dict(id='paid',customer_id='b',created_by='me',items=[line],livemode=True,
                       verified_source='provider_api',payment_status='paid',verified_at=core.now(),
                       tool_registration_status='pending')
            await db.checkout_orders.insert_one(order.copy())
            admin=dict(id='admin',roles=['super_admin'],grants=['shop.orders.fulfil','shop.orders.view','tools.write','tools.read'])
            first=shop.ToolRegistration(product_id='tool',variant_id='v',unit=1,brand='RteQ',serial_number='ONE')
            with pytest.raises(HTTPException):
                await shop.register_order_tool('paid',first,user)
            receipt=await shop.register_order_tool('paid',first,admin)
            assert receipt['tool_registration_status']=='partial'
            with pytest.raises(HTTPException):
                await shop.register_order_tool('paid',first.model_copy(update={'unit':2}),admin)
            second=first.model_copy(update={'unit':2,'serial_number':'TWO'})
            results=await asyncio.gather(shop.register_order_tool('paid',second,admin),
                shop.register_order_tool('paid',second,admin),return_exceptions=True)
            assert sum(isinstance(r,dict) and r['tool_registration_status']=='complete' for r in results)==1
            assert sum(isinstance(r,HTTPException) and r.status_code==409 for r in results)==1
            assert await db.customer_tools.count_documents({})==2
            assert await db.customer_tools.count_documents({'customer_id':'b','sku':'SKU-2','product_id':'tool'})==2
            assert await db.audit_events.count_documents({'action':'shop.tool_registered'})==2
            assert await db.entitlements.count_documents({})==0
        finally:
            await client.drop_database(db.name)
            client.close()
    asyncio.run(run())


def test_business_review_and_personal_shop(monkeypatch):
    uri = os.environ.get('RTEQ_TEST_MONGO_URI', '')
    if not uri:
        pytest.skip('Requires disposable CI MongoDB')
    assert uri.startswith(('mongodb://127.0.0.1:', 'mongodb://localhost:')) and '@' not in uri

    async def run():
        from unittest.mock import AsyncMock
        import core
        import editorial
        import finance_files
        import portal_business as business
        import portal_shop as shop
        import shop_assistance
        from customer360_policy import customer_view

        client = AsyncIOMotorClient(uri)
        db = client['rteq_portal_shop_' + uuid4().hex]
        for module in (core, business, shop, editorial, shop_assistance, finance_files):
            monkeypatch.setattr(module, 'db', db)
        monkeypatch.setattr(business, 'client', client)
        monkeypatch.setattr(shop_assistance, 'ensure_available', lambda key: None)
        monkeypatch.setenv('VIES_API_URL', 'https://test.invalid')
        provider = AsyncMock(return_value={'state': 'unavailable'})
        monkeypatch.setattr(business.vies, 'check_provider', provider)
        buyer = dict(id='buyer', name='Alex', roles=['customer'], customer_ids=['one'],
                     account_type='individual', status='active', email_verified=False)
        admin = dict(id='admin', roles=['admin'])
        marketing = dict(id='marketing', roles=['marketing'])
        try:
            await db.users.insert_one(buyer.copy())
            await db.customers.insert_one(dict(id='one', customer_type='individual', name='Alex',
                                               status='active', record_version=1))
            assert (await finance_files.portal_wallet_accounts(buyer))[0]['can_fund']
            await db.customer_contacts.insert_one(dict(customer_id='one', portal_user_id='buyer',
                                                        portal_enabled=True, portal_permissions=['customer.read']))
            assert not await finance_files.portal_wallet_accounts(buyer)
            app = business.Application(business_name='Demo Ltd', country_code='CY', vat_number='CY99999999X')
            with pytest.raises(HTTPException):
                await business.apply_business('unlinked', app, buyer)
            await business.apply_business('one', app, buyer)
            with pytest.raises(HTTPException):
                await business.apply_business('one', app, buyer)
            row = await db.customers.find_one({'id':'one'})
            assert row['customer_type'] == 'individual' and 'vat_number' not in row
            assert 'business_application' not in customer_view(row, admin)
            profile = (await business.profile_business(buyer))['accounts'][0]
            assert profile['state'] == 'pending' and not profile['can_apply']
            for actor in (buyer, marketing):
                with pytest.raises(HTTPException):
                    await business.queue(actor)
            first = (await business.queue(admin))[0]
            decision = business.Decision(application_id=first['id'], action='reject', reason='Check details again')
            await business.decide('one', decision, admin)
            assert (await business.profile_business(buyer))['accounts'][0]['can_apply']
            await business.apply_business('one', app, buyer)
            with pytest.raises(HTTPException):
                await business.decide('one', decision, admin)
            decision = business.Decision(application_id=(await business.queue(admin))[0]['id'],
                                         action='approve', reason='Checked company record')
            with pytest.raises(HTTPException) as exc:
                await business.decide('one', decision, admin)
            assert exc.value.detail['code'] == 'VIES_REQUIRED'
            provider.return_value = {'state': 'valid'}
            with pytest.raises(HTTPException) as exc:
                await business.decide('one', decision, admin)
            assert exc.value.detail['code'] == 'APPLICANT_REQUIRED'
            await db.users.update_one({'id':'buyer'}, {'$set':{'email_verified':True}})
            await business.decide('one', decision, admin)
            assert not await business.queue(admin)
            profile = (await business.profile_business(buyer))['accounts'][0]
            assert profile['business_name'] == 'Demo Ltd' and profile['state'] == 'approved'
            fresh = await db.users.find_one({'id':'buyer'})
            assert fresh['name'] == 'Alex' and fresh['account_type'] == 'business'
            with pytest.raises(HTTPException):
                await business.apply_business('one', app, buyer)

            def product(pid, **fields):
                return dict(id=pid, publication=dict(kind='products', slug=pid, title={'en':pid},
                    channels=['website'], purchase_mode='purchase', price_minor=1400, currency='EUR', **fields))
            assert not await finance_files.portal_wallet_accounts(buyer)
            await db.customer_contacts.update_one({'customer_id':'one'}, {'$set':{'portal_permissions':['customer.read','finance.read','tools.read']}})
            assert not (await finance_files.portal_wallet_accounts(buyer))[0]['can_fund']
            await db.products.insert_many([product('pick'), product('match', product_type='accessory',
                eligible_tool_ids=['tool']), product('favourite', category_ids=['electronics']),
                product('related', category_ids=['electronics']), {'id':'hidden','publication':None}])
            await db.customer_tools.insert_one(dict(id='reader', customer_id='one', product_id='tool', status='active'))
            cfg = shop.Display(mode='combined', products=['pick'], revision=0)
            for actor in [buyer, dict(marketing, denials=['marketing.write'])]:
                with pytest.raises(HTTPException):
                    await shop.update(cfg, actor)
            with pytest.raises(HTTPException):
                await shop.update(shop.Display(mode='manual', products=['hidden'], revision=0), marketing)
            await shop.update(cfg, marketing)
            with pytest.raises(HTTPException):
                await shop.update(cfg, admin)
            buyer['favorite_product_ids'] = ['favourite']
            feed = (await shop.overview(buyer))['products']
            reasons = {p['id']:p['reason'] for p in feed}
            assert reasons == {'pick':'team','match':'device','favourite':'saved','related':'similar'}
            assert [r['id'] for r in (await shop.catalogue('pick', 0, buyer))['products']] == ['pick']
            await db.customer_contacts.insert_one(dict(customer_id='one', portal_user_id='buyer',
                                                        portal_enabled=True, portal_permissions=['customer.read']))
            assert 'device' not in [p['reason'] for p in (await shop.overview(buyer))['products']]
            await shop.preference(shop.Preference(personalized=False), buyer)
            fresh = await db.users.find_one({'id':'buyer'})
            assert {r['reason'] for r in (await shop.overview(fresh))['products']} <= {'catalogue','team'}
            await shop.update(shop.Display(mode='manual', products=['pick'], revision=1), admin)
            assert [r['id'] for r in (await shop.overview(buyer))['products']] == ['pick']
            await db.products.update_one({'id':'pick'}, {'$set':{'publication':None}})
            assert not (await shop.overview(buyer))['products']
            await shop.update(shop.Display(mode='off', products=[], revision=2), admin)
            assert not (await shop.overview(buyer))['products']
        finally:
            await client.drop_database(db.name)
            client.close()
    asyncio.run(run())



def test_service_status_capture_and_live_access(monkeypatch):
    uri = os.environ.get('RTEQ_TEST_MONGO_URI', '')
    if not uri:
        pytest.skip('Requires disposable CI MongoDB')
    assert uri.startswith(('mongodb://127.0.0.1:', 'mongodb://localhost:')) and '@' not in uri

    async def run():
        from unittest.mock import AsyncMock
        from datetime import timedelta
        import service_status as status
        import operational_alerts
        client = AsyncIOMotorClient(uri)
        db = client['rteq_status_' + uuid4().hex]
        monkeypatch.setattr(status,'db',db)
        monkeypatch.delenv('VIES_API_URL',raising=False)
        dependencies = AsyncMock(return_value={'scanner':{'status':'available'},'storage':{'status':'ready'},
                                                'email':{'status':'configured'}})
        monkeypatch.setattr(operational_alerts,'dependency_readiness',dependencies)
        when = status.now()
        monkeypatch.setattr(status,'now',lambda:when)
        user = dict(id='u', roles=['customer'],customer_ids=['a'],account_type='business',business_approval_state='approved')
        admin = dict(id='admin',roles=['super_admin'],_session={'mfa_verified':True})
        try:
            await db.customers.insert_one({'id':'a','status':'active','wallet_enabled':False})
            await db.ai_settings.insert_one({'id':'gateway','knowledge_only_enabled':True})
            buckets=db.operational_error_buckets
            await buckets.create_index('bucket_start',unique=True)
            await buckets.insert_one({'bucket_start':when.isoformat(),'count':4})
            assert (await status.current(user))['stale']
            await status.capture({'backup_health':'failed'})
            await status.capture({})
            assert dependencies.await_count==1 and await buckets.count_documents({})==2
            public=await status.current(user)
            assert public['state']=='operational' and not public['operations']
            assert 'support' in public['services'] and 'wallet' not in public['services']
            assert 'backups' not in public['services'] and 'seo' not in public['services']
            assert (await status.current(admin))['state']=='unavailable'
            assert (await status.history(when.date(),user))['incidents']==[]
            assert 'backups' in {x['key'] for x in (await status.history(when.date(),admin))['incidents']}
            await db.customer_contacts.insert_one({'portal_user_id':'u','customer_id':'a','portal_enabled':True,
                                                   'portal_permissions':['tools.read']})
            restricted=(await status.current(user))['services']
            assert 'devices' in restricted and 'support' not in restricted and 'scanner' not in restricted
            await db.website_chat_settings.insert_one({'id':'default','enabled':False})
            assert (await status.probe('assistant'))['state']=='unavailable'
            await db.dealer_contracts.insert_one({'id':'deal','dealer_org_id':'org','status':'active',
                'starts_at':(when-timedelta(days=1)).isoformat(),'ends_at':(when+timedelta(days=1)).isoformat()})
            await db.dealer_grants.insert_one({'customer_id':'a','dealer_org_id':'org','contract_id':'deal',
                'permissions':['support.read'],'active':True,'ends_at':(when+timedelta(minutes=2)).isoformat()})
            dealer=dict(id='d',roles=['dealer'],organization_id='org')
            assert 'support' in await status.visible_services(dealer)
            assert 'devices' not in await status.visible_services(dealer)
            later=when+timedelta(minutes=5)
            monkeypatch.setattr(status,'now',lambda:later)
            assert 'support' not in await status.visible_services(dealer)
            stale=await status.current(user)
            assert stale['stale'] and stale['state']=='warning'
        finally:
            await client.drop_database(db.name)
            client.close()
    asyncio.run(run())
