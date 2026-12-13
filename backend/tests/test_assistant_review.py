import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
import website_chat as chat
import ai_knowledge
from customer_assistance import guide, GUIDES
from knowledge_review import approval_issue


@pytest.mark.parametrize('code,hours,licence,human',[
    ('de','Öffnungszeiten','Lizenz verlängern','Mit einem Mitarbeiter sprechen'),
    ('it','Orari','Rinnovo licenza','Parla con un operatore'),
    ('es','Horario','Renovar licencia','Hablar con un agente'),
    ('fr','Horaires','Renouveler une licence','Parler à un conseiller'),
    ('bg','Работно време','Подновяване на лиценз','Разговор със служител'),
    ('pl','Godziny otwarcia','Odnowienie licencji','Porozmawiaj z konsultantem'),
    ('ro','Program de lucru','Reînnoire licență','Discută cu un operator'),
])
def test_local_guide_and_requested_agent(monkeypatch,code,hours,licence,human):
    prefix='['+code+'] '
    assert guide(prefix+hours,{'hours':'09–17'})[0].endswith('09–17')
    assert guide(prefix+hours,{})[1]
    assert guide(prefix+licence,{})[1] is False
    assert guide(prefix+licence+' ECU',{})[1]
    assert guide(prefix+'???',{})[1]
    for name in ('notify','audit','rate_limit','auto_answer'):
        monkeypatch.setattr(chat,name,AsyncMock())
    db=SimpleNamespace(website_chats=AsyncMock(),website_chat_messages=AsyncMock())
    db.website_chats.update_one.return_value=SimpleNamespace(matched_count=1)
    monkeypatch.setattr(chat,'db',db)
    result=asyncio.run(chat.send_website_message('id',human,'en',
        {'status':'bot','message_count':0,'category':'general'},SimpleNamespace(client=None),False,code))
    assert result['handoff'] and result['chat']['guide_language']==code
    assert result['messages'][-1]['body']==GUIDES[code][-1]
    assert db.website_chat_messages.insert_one.await_args.args[0]['escalation']=='requested'
    chat.auto_answer.assert_not_awaited()


def test_sensitive_metadata_and_independent_resolution_review(monkeypatch):
    draft={'id':'item','title':'Example','content':'Public content only','tags':[],
           'visibility':'customer','translations':{'el':{'seo_description':'password: example-value'}}}
    assert approval_issue(draft,'reviewer')=='SENSITIVE_CONTENT_DETECTED'
    store=AsyncMock()
    store.find_one.return_value=draft
    monkeypatch.setattr(ai_knowledge,'db',SimpleNamespace(knowledge_articles=store))
    monkeypatch.setattr(ai_knowledge,'require',AsyncMock())
    body=ai_knowledge.Approval(revision=1,reason='Review example',reviewed_and_redacted=True)
    with pytest.raises(HTTPException) as error:
        asyncio.run(ai_knowledge.approve_article('item',body,{'id':'other'}))
    assert error.value.detail['code']=='SENSITIVE_CONTENT_DETECTED'
    store.update_one.assert_not_awaited()
    draft.update(translations={},resolution_origin={'review':True},created_by='one',resolution_editor='two')
    for actor in ('one','two'):
        assert approval_issue(draft,actor)=='SECOND_REVIEWER'
    assert approval_issue(draft,'three') is None
    draft['tags']=['internal procedures']
    assert approval_issue(draft,'three')=='SPECIALIST_REQUIRED'


def test_romanian_hours_button_uses_verified_hours_and_never_relaxes_specialist_routing(monkeypatch):
    config={'hours':'09–17','location':'Office'}
    monkeypatch.setattr(chat,'settings_view',AsyncMock(return_value=config))
    settings=AsyncMock()
    settings.find_one.return_value={'knowledge_only_enabled':True,'multilingual_guides':True}
    monkeypatch.setattr(chat,'db',SimpleNamespace(ai_settings=settings))
    assert asyncio.run(chat.auto_answer('[ro] Program de lucru','en'))[:2]==('Program de lucru · 09–17',False)
    for question in ('[ro] Program de lucru ECU','[ro] Program de lucru programming','[ro] program ECU'):
        assert asyncio.run(chat.auto_answer(question,'en'))[1]
    settings.find_one.return_value={'knowledge_only_enabled':True,'multilingual_guides':False}
    assert asyncio.run(chat.auto_answer('[ro] Program de lucru','en'))[1]
