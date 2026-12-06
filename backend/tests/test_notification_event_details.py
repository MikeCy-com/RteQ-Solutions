import asyncio
import pytest
from fastapi import HTTPException
import notification_center as nc

def test_exact_notification_uses_existing_feed_authorization(monkeypatch):
    async def feed(user):
        if user.get('roles')==['customer']:raise HTTPException(status_code=403)
        return {'items':[{'id':'notice-paid','kind':'shop.order_paid','entity_id':'specific-order',
            'customer_id':'private-id','summary':'Paid order needs packing','unread':True}]
            if user.get('id')=='authorized-admin' else []}
    async def visible(user):return (await feed(user))['items']
    monkeypatch.setattr(nc,'visible_staff_notifications',visible)
    result=asyncio.run(nc.notification_detail('notice-paid',{'id':'authorized-admin','roles':['admin']}))
    assert result['entity_id']=='specific-order' and 'customer_id' not in result
    for user,code in [({'id':'unrelated','roles':['technician']},404),({'id':'customer','roles':['customer']},403)]:
        with pytest.raises(HTTPException) as err:asyncio.run(nc.notification_detail('notice-paid',user))
        assert err.value.status_code==code


def test_event_notification_read_rechecks_cms_permission(monkeypatch):
    from unittest.mock import AsyncMock
    from types import SimpleNamespace
    update=AsyncMock()
    monkeypatch.setattr(nc,'db',SimpleNamespace(staff_event_notifications=SimpleNamespace(update_one=update)))
    async def visible(user):return []
    monkeypatch.setattr(nc,'visible_staff_notifications',visible)
    with pytest.raises(HTTPException) as err:
        asyncio.run(nc.mark_read('event-notice',{'id':'staff','roles':['marketing']}))
    assert err.value.status_code==404
    update.assert_not_awaited()
