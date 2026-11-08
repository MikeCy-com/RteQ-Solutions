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
