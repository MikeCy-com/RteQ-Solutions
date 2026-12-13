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
                licence('cover',2,type='support',tool_id='tool'),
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
            await db.customer_contacts.update_one({'customer_id':'b'},{'$set':{'portal_enabled':False}})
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
