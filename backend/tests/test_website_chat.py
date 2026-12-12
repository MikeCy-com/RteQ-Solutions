"""Isolated validation regression tests for the public website chat boundary."""
import os,base64,io
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_website_chat_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from PIL import Image
from website_chat import StartChat,ChatSettings,decode_key_photo,intent,recipient_roles,product_tokens,token_hash,PROMPTS
from notification_center import roles_for_event

def test_language_greetings_and_four_quick_prompts():
    for lang in ('en','el'):
        assert len(PROMPTS[lang]['questions'])==4
        assert PROMPTS[lang]['greeting']
        assert PROMPTS[lang]['handoff']

@pytest.mark.parametrize('question,expected',[
 ('What are your opening hours?','hours'),
 ('Ποιο είναι το ωράριό σας;','hours'),
 ('Where is your store?','location'),
 ('Πού βρίσκεται το κατάστημά σας;','location'),
 ('I need a car key replacement','key_quote'),
 ('Θέλω προσφορά για κλειδί αυτοκινήτου','key_quote'),
 ('Can I buy a TOPDON scanner?','product'),
 ('What is ECU programming?','general')])
def test_bilingual_intent_routing(question,expected):
    assert intent(question)==expected

def test_contact_consent_required_and_not_email_only():
    with pytest.raises(ValidationError):
        StartChat(name='Alex Visitor',email='visitor@example.com',privacy_accepted=False)
    with pytest.raises(ValidationError):
        StartChat(name='Alex Visitor',privacy_accepted=True)
    valid=StartChat(name='Alex Visitor',email='visitor@example.com',privacy_accepted=True)
    assert valid.name=='Alex Visitor'
    assert StartChat(name='Alex Visitor',phone='+357 99123456',privacy_accepted=True).email is None
    assert token_hash('sample-token')!=token_hash('different-token')

def test_chat_config_validates_language_and_timezone():
    ChatSettings(business_hours={'en':'Mon–Fri 09:00–17:00'},timezone='Europe/Nicosia')
    with pytest.raises(ValidationError):ChatSettings(timezone='MadeUp/Nicosia')
    with pytest.raises(ValidationError):ChatSettings(greeting={'fr':'Bonjour'})
    with pytest.raises(ValidationError):ChatSettings(suggestions={'en':['1','2','3','4','5']})

def test_role_notifications_separate_key_quotes_and_technical_support():
    assert 'sales_manager' in recipient_roles('key_quote')
    assert 'technician' in recipient_roles('general')
    assert 'technician' in roles_for_event('support.ticket.created')
    assert 'tuning_manager' in roles_for_event('file_order.assigned')
    assert 'customer_support' in roles_for_event('licenses.updated')
    assert 'customer_support' in roles_for_event('remote.started')
    assert 'finance_manager' in roles_for_event('payment.succeeded')
    assert roles_for_event('unknown.domain')==('super_admin',)

def test_key_photo_rejects_arbitrary_payload_and_strips_metadata():
    with pytest.raises(HTTPException):decode_key_photo('data:text/html;base64,PHNjcmlwdD4=')
    with pytest.raises(HTTPException):decode_key_photo('data:image/png;base64,'+base64.b64encode(b'not-an-image').decode())
    picture=Image.new('RGB',(32,32),(244,130,25))
    buffer=io.BytesIO();picture.save(buffer,format='PNG')
    url='data:image/png;base64,'+base64.b64encode(buffer.getvalue()).decode()
    normalized=decode_key_photo(url)
    assert normalized.startswith(b'\xff\xd8')
    assert len(normalized)>100

def test_product_request_terms():
    tokens=product_tokens('Need a TOPDON Phoenix Smart diagnostic tool')
    assert 'topdon' in tokens and 'phoenix' in tokens


def test_customer_portal_knowledge_is_not_a_menu_destination():
    from content_data import initial_config
    config=initial_config()
    assert all(row.get('path')!='/portal/knowledge' for row in config['portal_nav'])

def test_specialist_boundaries_and_public_ranking():
    from assistant_policy import needs_specialist,wants_agent,rank_public,public_reference
    assert wants_agent('Talk to a human') and wants_agent('Μιλήσω με εκπρόσωπο')
    assert needs_specialist('ECU programming') and needs_specialist('Διάγνωση βλάβης')
    first={'kind':'knowledge','language':'en','article_id':'one','content_hash':'aaa',
        'path':'/knowledge/returns','text':'Orders and returns'}
    second={**first,'article_id':'two','content_hash':'bbb','path':'/knowledge/delivery',
        'text':'Our published delivery schedule is available in the shop.'}
    staff_only={**first,'text':'Internal procedures for ECU programming.'}
    policy={'learn_from_staff':True,'public_signals':[{'hash':'bbb'}]}
    assert rank_public([first,second,staff_only],policy,'en')==[second,first]
    assert rank_public([first,second],policy,'el')==[]
    assert rank_public([first,{**second,'content_hash':'changed'}],policy,'en')[0]==first
    assert public_reference('Private customer message',[first,second]) is None
    assert public_reference('See https://rteqsolutions.com/knowledge/delivery',[first,second])==second
    assert public_reference('See https://example.com/knowledge/delivery',[first,second]) is None
    assert public_reference(second['text'],[second])==second


def test_handoff_bypasses_bot_and_keeps_agent_ownership(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    import website_chat as chat
    store=SimpleNamespace(website_chats=AsyncMock(),website_chat_messages=AsyncMock())
    store.website_chats.update_one.return_value=SimpleNamespace(matched_count=1)
    monkeypatch.setattr(chat,'db',store)
    for name in ('notify','audit','rate_limit','auto_answer'):
        monkeypatch.setattr(chat,name,AsyncMock())
    request=SimpleNamespace(client=None)
    row={'id':'chat','status':'bot','message_count':1,'category':'product'}
    result=asyncio.run(chat.send_website_message('chat','Order issue','en',row,request,True))
    assert result['chat']['status']=='waiting_agent' and result['chat']['category']=='product'
    assert result['messages'][-1]['mode']=='handoff'
    assert chat.notify.await_count==2
    for status in ('waiting_agent','human'):
        row['status']=status
        result=asyncio.run(chat.send_website_message('chat','more details','en',row,request))
        assert result['chat']['status']==status and len(result['messages'])==1
    chat.auto_answer.assert_not_awaited()


def test_learning_keeps_no_message_text_and_excludes_other_roles(monkeypatch):
    import asyncio
    import assistant_policy as policy
    import ai_knowledge
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    store=SimpleNamespace(ai_settings=AsyncMock())
    store.ai_settings.find_one.return_value={'revision':3}
    monkeypatch.setattr(policy,'db',store)
    passage='Visit your account to see a list of the products you have ordered.'
    monkeypatch.setattr(ai_knowledge,'retrieve_public',AsyncMock(return_value=[
        {'kind':'knowledge','article_id':'delivery','content_hash':'approved','text':passage}]))
    reply='Private content. '+passage
    for role in ('customer','marketing','customer_support'):
        asyncio.run(policy.learn_from_reply({'roles':[role]},reply,'chat'))
    store.ai_settings.find_one.assert_not_awaited()
    asyncio.run(policy.learn_from_reply({'roles':['technician']},reply,'support'))
    where,update=store.ai_settings.update_one.await_args.args
    assert where=={'id':'gateway','revision':3,'learn_from_staff':True}
    assert update['$push']['public_signals']['$each']==[{'hash':'approved','channel':'support'}]

def test_only_current_unambiguous_public_faq_matches():
    from assistant_policy import match_faq
    def page(text):
        return {'slug':'shipping','sections':[{'kind':'faq','items':[{
            'question':{'en':'Where do you deliver orders?'},
            'answer':{'en':text}}]}]}
    question='Where do you deliver orders?'
    safe=page('We deliver orders within Cyprus.')
    assert match_faq(question,'en',[safe])['path']=='/pages/shipping'
    assert not match_faq(question,'el',[safe])
    assert not match_faq(question,'en',[])
    assert not match_faq('Where do you not deliver orders?','en',[safe])
    assert not match_faq(question,'en',[safe,page('Another answer')])
    assert not match_faq(question,'en',[page('Internal procedures for ECU programming')])
    assert not match_faq(question,'en',[page('Email a customer at person@example.test')])
