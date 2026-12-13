"""Public RTEQ website chat with evidence-based answers, opt-in visitor contact
capture, human handoff, private key-quote images, and staff-only live replies.

This is independent of authenticated customer support requests: anonymous visitors
must never be allowed to open entitled portal sessions or see account records.
"""
import asyncio,base64,binascii,hashlib,io,json,re,secrets
from datetime import datetime,timezone,timedelta
from typing import Literal
from zoneinfo import ZoneInfo
from fastapi import APIRouter,Depends,Request,Response
from pydantic import EmailStr,Field,model_validator
from PIL import Image,ImageOps,UnidentifiedImageError
from auth import current_user
from core import db,Input,document,now,fail,rate_limit,require,permissions,staff,ALLOWED_ORIGINS,audit
from ai_knowledge import retrieve_public
from ai_extractive import grounded_extractive_answer
from ai_text import redact
from customer_assistance import guide, GUIDES, asks_for_agent, is_hours_prompt
from assistant_policy import normalized,learn_from_reply,rank_public,needs_specialist,wants_agent,website_faq
from notification_center import notify

router=APIRouter()
MAX_PHOTO=4*1024*1024
MAX_PIXELS=16_000_000
Image.MAX_IMAGE_PIXELS=MAX_PIXELS

PROMPTS={
 'en':{
  'greeting':"Hi! Welcome to RTEQ Solutions. I'm the RTEQ virtual assistant. How can I help you today?",
  'questions':["What are your business hours?","Where is your store?","Can you help me find a product?","I need a car key quote"],
  'handoff':"I don't have a confirmed answer yet. I'm forwarding your message to a live RTEQ agent. We'll respond here as soon as an agent is available.",
  'hours_missing':"Our business hours have not been published here yet. I'll ask a live agent to confirm them.",
  'location_missing':"Our complete store location hasn't been published here yet. I'll ask a live agent to confirm it.",
  'quote_prompt':"I can help prepare a key quotation. Please provide the car make, model, year and a clear photo of the key. Our team will review your request and contact you.",
  'product_missing':"I couldn't identify a matching item in our published shop. Please tell me the product name or model and I'll forward your request to our team.",
  'product_prompt':"Certainly! Which product, brand or model are you interested in? I can look for it in our shop.",
  'hours':"Our published business hours are: {value}",
  'location':"Our listed location is: {value}",
  'product':"I found this in our shop: {value}. You can view the product using the link below.",
 },
 'el':{
  'greeting':"Γεια σας! Καλώς ήρθατε στη RTEQ Solutions. Είμαι ο ψηφιακός βοηθός RTEQ. Πώς μπορώ να σας βοηθήσω;",
  'questions':["Ποιο είναι το ωράριό σας;","Πού βρίσκεται το κατάστημά σας;","Ψάχνω ένα προϊόν","Θέλω προσφορά για κλειδί αυτοκινήτου"],
  'handoff':"Δεν έχω ακόμη επιβεβαιωμένη απάντηση. Προωθώ το μήνυμά σας σε εκπρόσωπο της RTEQ. Θα σας απαντήσουμε εδώ μόλις είναι διαθέσιμος.",
  'hours_missing':"Το ωράριο δεν έχει καταχωρηθεί ακόμα εδώ. Θα ζητήσω επιβεβαίωση από εκπρόσωπό μας.",
  'location_missing':"Η πλήρης διεύθυνση του καταστήματος δεν έχει καταχωρηθεί ακόμα εδώ. Θα ζητήσω επιβεβαίωση από εκπρόσωπό μας.",
  'quote_prompt':"Μπορώ να ετοιμάσω αίτημα προσφοράς για κλειδί. Χρειάζομαι μάρκα, μοντέλο, έτος οχήματος και καθαρή φωτογραφία του κλειδιού. Η ομάδα μας θα εξετάσει το αίτημα και θα επικοινωνήσει μαζί σας.",
  'product_missing':"Δεν εντόπισα με βεβαιότητα το προϊόν στο δημοσιευμένο κατάστημα. Πείτε μου την ονομασία ή το μοντέλο και θα προωθήσω το αίτημά σας.",
  'product_prompt':"Βεβαίως! Ποιο προϊόν, ποια μάρκα ή ποιο μοντέλο σας ενδιαφέρει; Μπορώ να το αναζητήσω στο κατάστημά μας.",
  'hours':"Το δημοσιευμένο ωράριό μας είναι: {value}",
  'location':"Η καταχωρημένη τοποθεσία μας είναι: {value}",
  'product':"Βρήκα αυτό το προϊόν στο κατάστημά μας: {value}. Μπορείτε να το δείτε στον παρακάτω σύνδεσμο.",
 }
}
HOURS_RE=re.compile(r'\b(hours?|opening|closing|open|time|schedule)\b|ωράρι|ωραρι|ώρες|ωρες|ανοιχτ|κλείνετ',re.I)
LOCATION_RE=re.compile(r'\b(where|location|address|store|shop|located|directions)\b|πού|που\s+βρίσκ|διεύθυνσ|τοποθεσί|κατάστημα',re.I)
KEY_RE=re.compile(r'\b(car key|vehicle key|key replacement|key fob|remote key|key quote|transponder)\b|κλειδ[ίι]|κλειδιού|τηλεχειριστήριο',re.I)
PRODUCT_RE=re.compile(r'\b(product|buy|purchase|price|shop|diagnostic|scanner|tool|topdon|autotuner|flex)\b|προϊόν|αγορά|τιμή|εργαλεί|διαγνωστικ',re.I)
TOKEN_RE=re.compile(r'[^\W_]{3,}',re.U)
WEEKDAYS=('monday','tuesday','wednesday','thursday','friday','saturday','sunday')

def intent(text):
    if KEY_RE.search(text):return 'key_quote'
    if HOURS_RE.search(text):return 'hours'
    if LOCATION_RE.search(text):return 'location'
    if PRODUCT_RE.search(text):return 'product'
    return 'general'

def token_hash(token):return hashlib.sha256(token.encode('utf-8')).hexdigest()

def allowed_origin(request):
    origin=request.headers.get('origin','')
    if origin not in ALLOWED_ORIGINS:
        fail(403,'ORIGIN_REJECTED','This chat is available only from the RTEQ website.')

def session_view(row):
    return {key:row.get(key) for key in ('id','name','email','phone','language','status','category','subject',
        'updated_at','created_at','key_quote_id','product_interest','last_message_at','guide_language')}


def staff_view(row):
    return {**session_view(row),'assigned_user_id':row.get('assigned_user_id'),
            'assignment_revision':row.get('assignment_revision',0),'queued_at':row.get('queued_at')}

def chat_view(row):
    return {**session_view(row),'messages':[]}

async def own_session(id,token):
    if not isinstance(token,str) or len(token)<30 or len(token)>160:fail(401,'CHAT_TOKEN_REQUIRED','Open the chat to continue.')
    row=await db.website_chats.find_one({'id':id,'token_hash':token_hash(token),'status':{'$ne':'closed'}},{'_id':0,'token_hash':0})
    if not row:fail(404,'CHAT_NOT_FOUND','Chat session not found.')
    return row

async def website_chat_staff_access(user,write=False):
    if not staff(user):fail(403,'STAFF_ONLY','Staff only.')
    if set(user.get('roles',[])) & {'sales_manager','sales_rep'} and 'sales.view' in permissions(user):
        return
    await require(user,'message.write' if write else 'message.read')

async def staff_chat(id,user,write=False):
    await website_chat_staff_access(user,write)
    row=await db.website_chats.find_one({'id':id},{'_id':0,'token_hash':0})
    if not row:fail(404,'CHAT_NOT_FOUND','Chat session not found.')
    allowed=set(row.get('recipient_roles') or [])
    if 'super_admin' not in user.get('roles',[]) and 'admin' not in user.get('roles',[]):
        if row.get('assigned_user_id') and row['assigned_user_id']!=user['id']:
            fail(403,'NOT_ASSIGNED','This chat is assigned to a different agent.')
        if not (set(user.get('roles',[]))&allowed) and row.get('assigned_user_id')!=user['id']:
            fail(403,'ROLE_SCOPE','This conversation is assigned to another team.')
    return row

def recipient_roles(category):
    return ['customer_support','sales_manager','sales_rep'] if category in ('key_quote','product','sales') else ['customer_support','technician']

def loc(value,lang):
    if isinstance(value,dict):return str(value.get(lang) or value.get('en') or '')
    return str(value or '')

async def settings_view(lang):
    row=await db.website_chat_settings.find_one({'id':'default'},{'_id':0}) or {}
    site=await db.settings.find_one({'id':'site'},{'_id':0,'composition.contact':1})
    contact=(site or {}).get('composition',{}).get('contact',{})
    # A general company city is not a verified storefront address.
    location=loc(row.get('store_address'),lang)
    return {'enabled':row.get('enabled',True),'language':lang,
        'greeting':loc(row.get('greeting'),lang) or PROMPTS[lang]['greeting'],
        'suggestions':row.get('suggestions',{}).get(lang) or PROMPTS[lang]['questions'],
        'hours':loc(row.get('business_hours'),lang),'location':location,
        'timezone':row.get('timezone','Europe/Nicosia'),
        'display_name':loc(row.get('display_name'),lang) or 'RTEQ Solutions',
        'phone':contact.get('phone') or '',
        'email':contact.get('email') or ''}

def product_tokens(value):
    common={'what','where','when','from','need','want','please','about','this','that','with','have','your','shop','product','price','help','find','tool','can','you','for','the','and','ένα','μια','έχω','θέλω','προϊόν','εργαλείο'}
    return {t for t in TOKEN_RE.findall(value.casefold()) if t not in common}

async def shop_match(question,lang):
    shop=await db.shop_settings.find_one({'id':'shop'},{'storefront_enabled':1})
    if shop and not shop.get('storefront_enabled',False):return None
    qterms=product_tokens(question)
    if not qterms:return None
    escaped=[re.escape(word) for word in sorted(qterms,key=len,reverse=True)[:7]]
    query={'status':'published','channels':'website','publication':{'$ne':None},
        '$or':[{'publication.title.en':{'$regex':'|'.join(escaped),'$options':'i'}},
               {'publication.title.el':{'$regex':'|'.join(escaped),'$options':'i'}},
               {'publication.sku':{'$regex':'|'.join(escaped),'$options':'i'}}]}
    rows=await db.products.find(query,{'_id':0,'id':1,'publication.title':1,'publication.slug':1,'publication.sku':1}).limit(25).to_list(25)
    scores=[]
    for row in rows:
        public=row.get('publication') or {}
        name=loc(public.get('title'),lang)
        title_terms=product_tokens(name)
        matching=qterms & title_terms
        sku=str(public.get('sku') or '')
        matched_sku=bool(sku and sku.casefold() in question.casefold())
        full_name=bool(name and name.casefold() in question.casefold())
        if not matched_sku and not full_name and len(matching)<min(2,len(title_terms)):
            continue
        score=5*int(full_name)+6*int(matched_sku)+len(matching)
        scores.append((score,{'id':row['id'],'title':name,'path':'/products/'+public['slug']}))
    if not scores:return None
    scores.sort(key=lambda x:x[0],reverse=True)
    return scores[0][1]

class StartChat(Input):
    name:str=Field(min_length=2,max_length=120)
    email:EmailStr|None=None
    phone:str=Field(default='',max_length=35)
    language:Literal['en','el']='en'
    privacy_accepted:bool=False
    @model_validator(mode='after')
    def contact_required(self):
        if not self.email and len(re.sub(r'\D','',self.phone))<7:
            raise ValueError('Provide an email address or a valid phone number.')
        if not self.privacy_accepted:raise ValueError('Accept conversation recording to start a chat.')
        return self

class PublicSend(Input):
    guide_language:Literal['','de','it','fr','es','bg','pl','ro']=''
    request_agent:bool=False
    token:str=Field(min_length=30,max_length=160)
    text:str=Field(min_length=2,max_length=2000)
    language:Literal['en','el']='en'

class GuestToken(Input):
    token:str=Field(min_length=30,max_length=160)

class AccountChatStart(Input):
    language:Literal['en','el']='en'
    privacy_accepted:bool=False
    @model_validator(mode='after')
    def requires_consent(self):
        if not self.privacy_accepted:raise ValueError('Accept conversation recording to start a chat.')
        return self

class AccountSend(Input):
    guide_language:Literal['','de','it','fr','es','bg','pl','ro']=''
    request_agent:bool=False
    text:str=Field(min_length=2,max_length=2000)
    language:Literal['en','el']='en'


class KeyQuote(Input):
    token:str=Field(min_length=30,max_length=160)
    make:str=Field(min_length=2,max_length=80)
    model:str=Field(min_length=1,max_length=100)
    year:int=Field(ge=1950,le=2100)
    key_photo_data_url:str=Field(min_length=100,max_length=6000000)
    notes:str=Field(default='',max_length=1000)

class AccountKeyQuote(Input):
    make:str=Field(min_length=2,max_length=80)
    model:str=Field(min_length=1,max_length=100)
    year:int=Field(ge=1950,le=2100)
    key_photo_data_url:str=Field(min_length=100,max_length=6000000)
    notes:str=Field(default='',max_length=1000)

class AgentReply(Input):
    text:str=Field(min_length=1,max_length=3000)
    request_id:str|None=Field(default=None,min_length=12,max_length=80,pattern=r'^[A-Za-z0-9_-]+$')
    assignment_revision:int|None=Field(default=None,ge=0)


class ChatAssignment(Input):
    action:Literal['claim','release']
    assignment_revision:int=Field(ge=0)

class ChatSettings(Input):
    enabled:bool=True
    display_name:dict[str,str]=Field(default_factory=dict)
    greeting:dict[str,str]=Field(default_factory=dict)
    business_hours:dict[str,str]=Field(default_factory=dict)
    store_address:dict[str,str]=Field(default_factory=dict)
    timezone:str=Field(default='Europe/Nicosia',max_length=80)
    suggestions:dict[str,list[str]]=Field(default_factory=dict)
    @model_validator(mode='after')
    def validate_languages(self):
        for field in ('display_name','greeting','business_hours','store_address','suggestions'):
            data=getattr(self,field)
            if set(data)-{'en','el'}:raise ValueError('Only Greek and English are supported.')
        for field in ('display_name','greeting','business_hours','store_address'):
            if any(len(value)>600 for value in getattr(self,field).values()):raise ValueError('Text too long.')
        for choices in self.suggestions.values():
            if len(choices)>4 or any(not item.strip() or len(item)>120 for item in choices):
                raise ValueError('Set at most four short suggested questions.')
        try:ZoneInfo(self.timezone)
        except (ValueError,KeyError):raise ValueError('Use a valid timezone.')
        return self

@router.get('/public/chat/config')
async def public_config(language:Literal['en','el']='en'):
    cfg=await settings_view(language)
    cfg['guides_enabled']=not bool(await db.ai_settings.find_one({'id':'gateway','multilingual_guides':False},{'_id':1}))
    return cfg

@router.post('/public/chat/start')
async def start_chat(body:StartChat,request:Request):
    allowed_origin(request)
    host=request.client.host if request.client else 'unknown'
    await rate_limit('website-chat-start:'+host,8,3600)
    cfg=await settings_view(body.language)
    if not cfg['enabled']:fail(503,'CHAT_DISABLED','Website chat is temporarily unavailable.')
    token=secrets.token_urlsafe(36)
    row=document(name=body.name,email=str(body.email or '').lower(),phone=body.phone,language=body.language,
        status='bot',category='general',subject='Website chat',assigned_user_id=None,recipient_roles=recipient_roles('general'),
        token_hash=token_hash(token),privacy_accepted_at=now(),message_count=0)
    await db.website_chats.insert_one(row.copy())
    from event_registration import ingest_external_contact
    await ingest_external_contact(source='website_chat',source_id=row['id'],name=body.name,email=body.email,phone=body.phone,summary='Website chat started')
    greeting=document(chat_id=row['id'],role='assistant',body=cfg['greeting'],mode='greeting',language=body.language)
    await db.website_chat_messages.insert_one(greeting.copy())
    await audit(None,'website_chat.started','website_chat',row['id'],after={'language':body.language,'consented':True})
    return {'chat':session_view(row),'token':token,'messages':[safe_message(greeting)]}

def safe_message(row):
    return {k:row.get(k) for k in ('id','role','body','created_at','mode','language','links','agent_name','feedback') if k in row}

async def transcript(id,before=None,*,review=False):
    query={'chat_id':id}
    if before:
        anchor=await db.website_chat_messages.find_one({'chat_id':id,'id':before},{'_id':0,'created_at':1})
        if not anchor:fail(404,'MESSAGE_NOT_FOUND','Message unavailable in this chat.')
        query['$or']=[{'created_at':{'$lt':anchor['created_at']}},
                      {'created_at':anchor['created_at'],'id':{'$lt':before}}]
    rows=await db.website_chat_messages.find(query,{'_id':0,'source_ids':0}).sort(
        [('created_at',-1),('id',-1)]).limit(181).to_list(181)
    messages=[]
    for row in reversed(rows[:180]):
        item=safe_message(row)
        if review and row.get('role')=='assistant':
            for key in ('accuracy','escalation'):
                if row.get(key):item[key]=row[key]
        messages.append(item)
    return {'messages':messages,'has_earlier':len(rows)>180}


@router.post('/public/chat/{id}/history')
async def history(id:str,body:GuestToken,request:Request,before:str|None=None):
    allowed_origin(request)
    row=await own_session(id,body.token)
    return {'chat':session_view(row),**await transcript(id,before)}


async def validated_public_ai_answer(question,language,sources):
    """Reuse the existing vetted provider, never an unrestricted chat model."""
    try:
        from ai_gateway import active_answer_mode,Answer,ANSWER_SCHEMA,SYSTEM,public_sources_current
        from ai_settings import active_provider
        from ai_providers import stream as provider_stream
        mode,g,p,key=await active_answer_mode()
        if mode!='provider':return None
        evidence=[{k:row[k] for k in ('id','title','text')} for row in sources]
        sanitized=redact(question)
        sanitized=re.sub(r'\b[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}\b','[email]',sanitized)
        sanitized=re.sub(r'\+?\d[\d\s()-]{6,}\d','[phone]',sanitized)
        prompt=json.dumps({'audience':'anonymous website visitor','language':language,
            'question':sanitized[:2000],'evidence':evidence},ensure_ascii=False)
        system=SYSTEM+'\nUse approved PUBLIC evidence only. Do not use account data or promise an offer.'
        output=''
        async for part in provider_stream(p,key,system,prompt,ANSWER_SCHEMA,
                                          min(g['max_output_tokens'],1800),g['timeout_seconds']):
            output+=part.text
            if len(output)>15000:raise ValueError('AI response limit exceeded.')
        live_settings,live_provider,_=await active_provider()
        if live_settings['revision']!=g['revision'] or live_provider['revision']!=p['revision'] or not await public_sources_current(sources):
            return None
        cleaned=output.strip()
        fence=chr(96)*3
        if cleaned.startswith(fence):
            cleaned=cleaned.removeprefix(fence+'json').removeprefix(fence).removesuffix(fence).strip()
        answer=Answer.model_validate_json(cleaned)
        allowed={source['id'] for source in sources}
        if not answer.source_ids or not set(answer.source_ids).issubset(allowed) or re.search(r'https?://',answer.answer):
            return None
        if answer.needs_human or needs_specialist(answer.answer):return None
        return {'answer':redact(answer.answer),'source_ids':answer.source_ids}
    except Exception:
        return None

def workshop_guide(question,lang,user):
    """Offer navigation only for an authenticated workshop account."""
    if not user or not user.get('roles') or set(user['roles'])-{'customer','dealer'}:
        return None
    if user.get('account_type')=='individual' or (
            user.get('account_type')=='business' and user.get('business_approval_state')!='approved'):
        return None
    query=' '.join(normalized(question).strip(' .?!;').split())
    if not re.fullmatch(
        r'(?:(?:how (?:do i|can i|to)|(?:can you|are you able to) (?:help me|show me how to)) '
        r'(?:use|navigate|get started with) (?:this |the |my )?(?:rteq )?(?:customer )?(?:workshop|portal)(?: portal)?'
        r'|how does (?:this |the |my )?(?:portal|workshop) work'
        r'|πωσ (?:να |μπορω να )?(?:χρησιμοποιω|χρησιμοποιησω) (?:την πυλη|το portal|το συνεργειο)(?: μου)?'
        r'|πωσ λειτουργει (?:η πυλη|το portal|το συνεργειο)(?: μου)?)',query):
        return None
    el=lang=='el'
    answer=('Στις συσκευές και άδειες θα βρείτε τα εργαλεία και την κάλυψή σας. Στην υποστήριξη επιλέξτε το εργαλείο για να ελέγξετε την άδειά του. Στις υπηρεσίες αρχείων μπορείτε να παρακολουθείτε τις παραγγελίες σας. Πατήστε το όνομά σας για το προφίλ σας.'
            if el else 'Start in Devices & licences to find your tools and coverage. In Support, choose Request support and select a tool to check its licence. Open File service to track orders and approved downloads. Select your name at the top of the menu to edit your profile.')
    links=[{'title':'Συσκευές και άδειες' if el else 'Devices & licences','path':'/portal/tools'},
           {'title':'Υποστήριξη' if el else 'Support','path':'/portal/support'},
           {'title':'Υπηρεσίες αρχείων' if el else 'File service','path':'/portal/files'}]
    return answer,False,links,[]


async def auto_answer(question,lang,category=None,*,account=None):
    templates=PROMPTS[lang];cat=category or intent(question);config=await settings_view(lang)
    if wants_agent(question) or (needs_specialist(question) and not is_hours_prompt(question)):
        return templates['handoff'],True,[],[]
    policy=await db.ai_settings.find_one({'id':'gateway'},{'_id':0}) or {}
    if not policy or not (policy.get('enabled') or policy.get('knowledge_only_enabled',True)):
        return templates['handoff'],True,[],[]
    if policy.get('multilingual_guides',True):
        navigation=workshop_guide(question,lang,account)
        if navigation:return navigation
    guided=guide(question,config)
    if guided:
        return guided if policy.get('multilingual_guides',True) else (templates['handoff'],True,[],[])
    if policy.get('website_faq_enabled'):
        faq=await website_faq(question,lang)
        if faq:return faq['answer'],False,[{'title':faq['title'],'path':faq['path']}],[]
    if cat=='hours':
        value=config['hours'];return (templates['hours'].format(value=value),False,[],[]) if value else (templates['hours_missing'],True,[],[])
    if cat=='location':
        value=config['location'];return (templates['location'].format(value=value),False,[],[]) if value else (templates['location_missing'],True,[],[])
    if cat=='key_quote':
        return templates['quote_prompt'],False,[],[]
    if cat=='product' and not re.search(r'\b(?:renew\w*|licen[cs]e|support|warranty|return\w*)\b|ανανεω|αδεια|υποστηριξ|εγγυησ',question,re.I):
        match=await shop_match(question,lang)
        if match:return templates['product'].format(value=match['title']),False,[match],[]
        if re.search(r'looking for a product|find a product|looking for a tool|ψάχνω ένα προϊόν|ψάχνω προϊόν|Ψάχνω ένα προϊόν',question,re.I) or len(product_tokens(question) - {'looking','searching','interested','some','product','price','shop','buy','purchase','tool','diagnostic','scanner','find','want','need','help','ψάχνω','προϊόν','προϊόντα','εργαλείο','εργαλεία'})==0:
            return templates['product_prompt'],False,[],[]
        return templates['product_missing'],True,[],[]
    candidates=await retrieve_public(redact(question),limit=6)
    if policy.get('fresh_chat_sources_only'):
        cutoff=(datetime.now(timezone.utc)-timedelta(days=180)).isoformat()
        candidates=[source for source in candidates if (source.get('approved_at') or '')>=cutoff]
    sources=rank_public(candidates,policy,lang)[:4]
    if not sources:return templates['handoff'],True,[],[]
    from ai_gateway import public_sources_current
    response=None
    if policy.get('enabled'):
        await rate_limit('website-chat-provider-day',policy['daily_limit'],86400)
        response=await validated_public_ai_answer(question,lang,sources)
    if not response and policy.get('knowledge_only_enabled',True):
        response=grounded_extractive_answer(redact(question),sources,lang)
    current=await db.ai_settings.find_one({'id':'gateway'},{'revision':1})
    if (not response or not current or current['revision']!=policy['revision']
            or needs_specialist(response['answer']) or not await public_sources_current(sources)):
        return templates['handoff'],True,[],[]
    if response.get('needs_human',False) or not response['source_ids']:
        return templates['handoff'],True,[],[]
    permitted={source['id']:source for source in sources}
    linked=[{'title':permitted[id]['title'],'path':permitted[id]['path']} for id in response['source_ids']
            if id in permitted and permitted[id].get('path')]
    return response['answer'],False,linked,[s for s in response['source_ids'] if s in permitted]

@router.post('/public/chat/{id}/messages')
async def send_guest(id:str,body:PublicSend,request:Request):
    allowed_origin(request)
    row=await own_session(id,body.token)
    return await send_website_message(id,body.text,body.language,row,request,body.request_agent,body.guide_language)

async def send_website_message(id:str,text:str,language:str,row:dict,request:Request,request_agent=False,guide_language='',*,account=None):
    await rate_limit('website-chat-message:'+id,10,60)
    host=request.client.host if request.client else 'unknown'
    await rate_limit('website-chat-ip:'+host,15,60)
    await rate_limit('website-chat-global',180,60)
    if row['message_count']>=150:fail(429,'CHAT_LIMIT','This conversation has reached its message limit.')
    question=text.strip()
    category=intent(question)
    guided_question=('['+guide_language+'] ' if guide_language else '')+question
    requested=request_agent or wants_agent(question) or asks_for_agent(question,guide_language)
    if requested or row['status'] in ('waiting_agent','human'):
        category=row.get('category','general')
    message=document(chat_id=id,role='user',body=question,mode='visitor',language=language)
    await db.website_chat_messages.insert_one(message.copy())
    if row['status'] in ('waiting_agent','human'):
        # An agent owns the thread now; don't send a repeated bot handoff.
        answer,needs_agent,links,sources='',False,[],[]
    elif requested:
        answer=('Σας συνδέουμε με την ομάδα RTEQ. Θα απαντήσουμε εδώ.' if language=='el'
                else 'Your request is in the RTEQ team’s queue. An agent will reply here.')
        needs_agent,links,sources=True,[],[]
    else:
        try:answer,needs_agent,links,sources=await auto_answer(guided_question,language,category,account=account)
        except Exception:
            answer,needs_agent,links,sources=PROMPTS[language]['handoff'],True,[],[]
    if needs_agent and guide_language in GUIDES:
        answer=GUIDES[guide_language][-1]
    if needs_agent and not answer:answer=PROMPTS[language]['handoff']
    agent_message=document(chat_id=id,role='assistant',body=answer,
        mode='handoff' if needs_agent else 'knowledge' if sources else 'guided',
        topic=category, escalation=('requested' if requested else
            'specialist' if needs_specialist(question) and not is_hours_prompt(guided_question) else 'unanswered') if needs_agent else None,
        language=language,guide_language=guide_language,links=links,source_ids=sources) if answer else None
    new_status='waiting_agent' if needs_agent and row['status']!='human' else row['status']
    category=category if category!='general' else row.get('category','general')
    roles=recipient_roles(category)
    changes={'updated_at':now(),'last_message_at':now(),'status':new_status,'category':category,'recipient_roles':roles,'subject':question[:120]}
    if row['status']=='bot' or guide_language:
        changes['guide_language']=guide_language
    if new_status=='waiting_agent' and row['status']!='waiting_agent':
        changes['queued_at']=changes['updated_at']
    if category=='product' and links and links[0].get('id'):changes['product_interest']=links[0]
    # A slow bot response must never move a claimed or queued chat back to the bot.
    saved=await db.website_chats.update_one({'id':id,'status':row['status']},
        {'$set':changes,'$inc':{'message_count':1}})
    if not saved.matched_count:
        agent_message=None
        needs_agent=False
        latest=await db.website_chats.find_one({'id':id},{'_id':0,'token_hash':0})
        if not latest or latest['status']=='closed':fail(409,'CHAT_CLOSED','Start a new conversation.')
        row=latest
        new_status=row['status']
        category=row.get('category','general')
        roles=recipient_roles(category)
        await db.website_chats.update_one({'id':id},{'$set':{'last_message_at':now(),'updated_at':now()},'$inc':{'message_count':1}})
    elif agent_message:
        await db.website_chat_messages.insert_one(agent_message.copy())
    await notify('website_chat.message',entity_id=id,assigned_user_id=row.get('assigned_user_id'),
        summary='New website chat message',recipient_roles=roles)
    if needs_agent and row['status']=='bot':
        await notify('website_chat.escalated',entity_id=id,summary='Website chat needs a live agent',recipient_roles=roles)
    await audit(None,'website_chat.message_received','website_chat',id,after={'intent':category,'handoff':needs_agent})
    return {'chat':session_view({**row,**(changes if saved.matched_count else {}),'status':new_status,'category':category}),
        'messages':[safe_message(m) for m in [message,agent_message] if m],
        'handoff':new_status=='waiting_agent','key_quote_requested':category=='key_quote' and new_status=='bot'}

def decode_key_photo(value):
    header,sep,data=value.partition(',')
    if not sep or header not in ('data:image/jpeg;base64','data:image/png;base64','data:image/webp;base64'):
        fail(422,'INVALID_IMAGE','Upload a JPG, PNG or WebP key photo.')
    try:raw=base64.b64decode(data,validate=True)
    except (ValueError,binascii.Error):fail(422,'INVALID_IMAGE','The key photo could not be decoded.')
    if not raw or len(raw)>MAX_PHOTO:fail(413,'IMAGE_TOO_LARGE','The key photo must be 4 MB or smaller.')
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in ('JPEG','PNG','WEBP') or image.width*image.height>MAX_PIXELS:
                fail(422,'INVALID_IMAGE','The image format or dimensions are not supported.')
            clean=ImageOps.exif_transpose(image).convert('RGB')
            buffer=io.BytesIO();clean.save(buffer,format='JPEG',quality=84,optimize=True)
            return buffer.getvalue()
    except (UnidentifiedImageError,OSError,ValueError,Image.DecompressionBombError):fail(422,'INVALID_IMAGE','The image could not be verified.')

@router.post('/public/chat/{id}/key-quote')
async def create_key_quote(id:str,body:KeyQuote,request:Request):
    allowed_origin(request)
    chat=await own_session(id,body.token)
    return await save_website_key_quote(id,body,chat)

async def save_website_key_quote(id:str,body,chat:dict):
    await rate_limit('website-key-quote:'+id,3,3600)
    existing=await db.website_key_quotes.find_one({'chat_id':id},{'_id':0,'storage_path':0})
    if existing:return {'quote_id':existing['id'],'status':existing['status']}
    data=decode_key_photo(body.key_photo_data_url)
    from storage import put_object
    from private_file_storage import save_private_file
    import os
    try:
        if (os.environ.get('PRIVATE_FILE_STORAGE_ROOT') or '').strip() or os.environ.get('STORAGE_REQUIRE_MOUNT')=='1':
            storage_path=await asyncio.to_thread(save_private_file,data,'.jpg')
        else:
            storage_prefix=(os.environ.get('STORAGE_APP_NAME') or '').strip()
            if not storage_prefix:raise RuntimeError('Private storage not configured')
            path=f'{storage_prefix}/private/website-key-quotes/{id}/{secrets.token_hex(20)}.jpg'
            stored=await asyncio.to_thread(put_object,path,data,'image/jpeg')
            storage_path=stored['path']
    except Exception:fail(503,'STORAGE_UNAVAILABLE','The image could not be saved privately. Please try again.')
    quote=document(chat_id=id,name=chat['name'],email=chat['email'],phone=chat['phone'],
        make=body.make,model=body.model,year=body.year,notes=body.notes,status='awaiting_quote',
        storage_path=storage_path,image_sha256=hashlib.sha256(data).hexdigest(),image_size=len(data))
    await db.website_key_quotes.insert_one(quote.copy())
    stamp=now()
    quote_changes={'key_quote_id':quote['id'],'category':'key_quote','recipient_roles':recipient_roles('key_quote'),
                   'updated_at':stamp,'last_message_at':stamp}
    # A photo submitted after handoff must not displace the current agent.
    await db.website_chats.update_one({'id':id,'status':{'$ne':'closed'}},{'$set':quote_changes})
    await db.website_chats.update_one({'id':id,'status':'bot','assigned_user_id':None},
        {'$set':{'status':'waiting_agent','queued_at':stamp}})
    description=f'Key quotation: {body.make} {body.model} {body.year}. {body.notes}'.strip()
    msg=document(chat_id=id,role='user',body=description,mode='key_quote_submitted',language=chat['language'])
    await db.website_chat_messages.insert_one(msg.copy())
    await notify('key_quote.submitted',entity_id=id,summary='New automotive key quotation request',recipient_roles=recipient_roles('key_quote'))
    await audit(None,'website_chat.key_quote_received','website_chat',id,after={'year':body.year,'has_photo':True})
    return {'quote_id':quote['id'],'status':'awaiting_quote','message':safe_message(msg)}

async def account_owned_chat(id:str,user:dict):
    # Never match old anonymous chats by email, name, phone or guest token.
    # Only sessions explicitly created by this authenticated user are readable.
    row=await db.website_chats.find_one({'id':id,'user_id':user['id']},{'_id':0,'token_hash':0})
    if not row:fail(404,'CHAT_NOT_FOUND','Conversation not found.')
    return row

@router.get('/account/website-chats')
async def account_chats(user=Depends(current_user)):
    rows=await db.website_chats.find({'user_id':user['id']},
        {'_id':0,'token_hash':0}).sort('updated_at',-1).limit(50).to_list(50)
    return {'conversations':[session_view(row) for row in rows]}

@router.get('/account/website-chats/{id}')
async def account_chat_detail(id:str,user=Depends(current_user),before:str|None=None):
    row=await account_owned_chat(id,user)
    return {'chat':session_view(row),**await transcript(id,before)}

@router.post('/account/website-chats')
async def start_account_chat(body:AccountChatStart,request:Request,user=Depends(current_user)):
    await rate_limit('website-chat-account-start:'+user['id'],12,3600)
    config=await settings_view(body.language)
    if not config['enabled']:fail(503,'CHAT_DISABLED','Website chat is temporarily unavailable.')
    contact_name=str(user.get('name') or user.get('email') or 'RTEQ Customer').strip()[:120]
    email=str(user.get('email') or '').strip().lower()
    phone=str(user.get('phone') or '').strip()[:35]
    if not email and len(re.sub(r'\D','',phone))<7:
        fail(422,'CHAT_CONTACT_REQUIRED','Add an email or phone number to your profile before starting a chat.')
    linked_customers=list(dict.fromkeys(user.get('customer_ids') or []))
    # Match only a known single authenticated customer; never infer identity from email.
    customer_id=linked_customers[0] if len(linked_customers)==1 else None
    # The shared collection has a unique token_hash index. Use a unique value
    # outside the guest SHA-256 namespace, with no corresponding guest token.
    row=document(token_hash='account:'+secrets.token_hex(32),user_id=user['id'],customer_id=customer_id,name=contact_name,email=email,phone=phone,language=body.language,
        status='bot',category='general',subject='Website chat',assigned_user_id=None,
        recipient_roles=recipient_roles('general'),privacy_accepted_at=now(),message_count=0)
    await db.website_chats.insert_one(row.copy())
    greeting=document(chat_id=row['id'],role='assistant',body=config['greeting'],mode='greeting',language=body.language)
    await db.website_chat_messages.insert_one(greeting.copy())
    await audit(user,'website_chat.started','website_chat',row['id'],after={'language':body.language,'account':True,'consented':True})
    return {'chat':session_view(row),'messages':[safe_message(greeting)]}

@router.post('/account/website-chats/{id}/messages')
async def send_account_chat(id:str,body:AccountSend,request:Request,user=Depends(current_user)):
    row=await account_owned_chat(id,user)
    if row.get('status')=='closed':fail(409,'CHAT_CLOSED','Start a new conversation.')
    return await send_website_message(id,body.text,body.language,row,request,body.request_agent,body.guide_language,account=user)

@router.post('/account/website-chats/{id}/key-quote')
async def account_key_quote(id:str,body:AccountKeyQuote,user=Depends(current_user)):
    row=await account_owned_chat(id,user)
    if row.get('status')=='closed':fail(409,'CHAT_CLOSED','Start a new conversation.')
    return await save_website_key_quote(id,body,row)


@router.get('/staff/website-chats')
async def staff_chats(user=Depends(current_user),
        queue:Literal['all','waiting_agent','mine','key_quote','product']='all',skip:int=0):
    await website_chat_staff_access(user)
    if skip<0:fail(422,'INVALID_PAGE','Choose a valid page.')
    query={}
    if not set(user.get('roles',[]))&{'super_admin','admin'}:
        query={'$or':[{'recipient_roles':{'$in':user.get('roles',[])}},{'assigned_user_id':user['id']}]}
        query={'$and':[query,{'$or':[{'assigned_user_id':None},{'assigned_user_id':user['id']}]}]}
    order=[('updated_at',-1),('id',-1)]
    if queue=='waiting_agent':
        query.update(status='waiting_agent',assigned_user_id=None)
        order=[('queued_at',1),('created_at',1),('id',1)]
    elif queue=='mine':
        query.update(assigned_user_id=user['id'],status={'$ne':'closed'})
    elif queue!='all':
        query['category']=queue
    items=await db.website_chats.find(query,{'_id':0,'token_hash':0}).sort(order).skip(skip).limit(120).to_list(120)
    reads=await db.website_chat_reads.find({'user_id':user['id'],'chat_id':{'$in':[item['id'] for item in items]}},{'_id':0,'chat_id':1,'read_at':1}).to_list(120) if items else []
    markers={item['chat_id']:item['read_at'] for item in reads}
    return [{**staff_view(row),'unread':bool(row.get('last_message_at') and row['last_message_at']>markers.get(row['id'],''))} for row in items]

@router.get('/staff/website-chats/settings')
async def settings_for_staff(user=Depends(current_user)):
    await website_chat_staff_access(user)
    row=await db.website_chat_settings.find_one({'id':'default'},{'_id':0})
    return row or {'enabled':True,'display_name':{'en':'RTEQ Solutions','el':'RTEQ Solutions'},
        'greeting':{},'business_hours':{'en':'','el':''},'store_address':{'en':'','el':''},
        'timezone':'Europe/Nicosia','suggestions':{'en':PROMPTS['en']['questions'],'el':PROMPTS['el']['questions']}}

@router.put('/staff/website-chats/settings')
async def update_chat_settings(body:ChatSettings,user=Depends(current_user)):
    if 'super_admin' not in user.get('roles',[]) and 'admin' not in user.get('roles',[]):
        fail(403,'ADMIN_ONLY','Only administrators can change website chat settings.')
    await require(user,'message.write')
    payload=body.model_dump()
    await db.website_chat_settings.update_one({'id':'default'},{
        '$set':{**payload,'updated_at':now()},'$setOnInsert':{'id':'default','created_at':now()}},upsert=True)
    await audit(user,'website_chat.settings_updated','website_chat_settings','default',
        after={'enabled':body.enabled,'has_hours':bool(body.business_hours.get('en') or body.business_hours.get('el'))})
    return {'saved':True}

@router.get('/staff/website-chats/{id}')
async def staff_chat_detail(id:str,user=Depends(current_user),before:str|None=None):
    chat=await staff_chat(id,user)
    page=await transcript(id,before,review='ai.verify' in permissions(user))
    if before:return page
    quote=await db.website_key_quotes.find_one({'chat_id':id},{'_id':0,'storage_path':0,'image_sha256':0})
    return {'chat':staff_view(chat),**page,'key_quote':quote}


@router.post('/staff/website-chats/{id}/read')
async def staff_chat_read(id:str,user=Depends(current_user),through:str|None=None):
    chat=await staff_chat(id,user)
    stamp=chat.get('last_message_at') or now()
    if through and through!=stamp:
        return {'ok':False}
    await db.website_chat_reads.update_one({'chat_id':id,'user_id':user['id']},
        {'$max':{'read_at':stamp},'$setOnInsert':{'id':document()['id']}},upsert=True)
    return {'ok':True}

async def chat_transaction(callback):
    # Chat ownership, the reply and the audit record must commit together.
    async with await db.client.start_session() as session:
        return await session.with_transaction(callback)


def ownership_filter(chat,revision):
    if revision is not None and revision!=chat.get('assignment_revision',0):
        fail(409,'CHAT_CHANGED','Chat assignment changed. Refresh the conversation.')
    current=chat.get('assignment_revision',0)
    return {'id':chat['id'],'status':chat['status'],'assigned_user_id':chat.get('assigned_user_id'),
            'assignment_revision':current if current else {'$in':[None,0]},
            'recipient_roles':chat.get('recipient_roles')}


@router.post('/staff/website-chats/{id}/assignment')
async def assign_chat(id:str,body:ChatAssignment,user=Depends(current_user)):
    chat=await staff_chat(id,user,True)
    condition=ownership_filter(chat,body.assignment_revision)
    owner=chat.get('assigned_user_id')
    if chat['status']=='closed':fail(409,'CHAT_CLOSED','The chat is closed.')
    stamp=now()
    if body.action=='claim':
        if owner or chat['status']!='waiting_agent':
            fail(409,'CHAT_CHANGED','Only a waiting chat can be claimed.')
        changes={'assigned_user_id':user['id'],'status':'human','updated_at':stamp}
    else:
        if not owner or (owner!=user['id'] and not set(user.get('roles',[]))&{'admin','super_admin'}):
            fail(409,'CHAT_CHANGED','This chat cannot be released.')
        changes={'assigned_user_id':None,'status':'waiting_agent','updated_at':stamp,'queued_at':stamp}

    async def commit(session):
        result=await db.website_chats.update_one(condition,
            {'$set':changes,'$inc':{'assignment_revision':1}},session=session)
        if not result.matched_count:fail(409,'CHAT_CHANGED','Chat assignment changed. Refresh the conversation.')
        await audit(user,'website_chat.'+body.action,'website_chat',id,
            before={'owner':owner},after={'owner':changes['assigned_user_id']},session=session)
    await chat_transaction(commit)
    return {'status':changes['status'],'assignment_revision':body.assignment_revision+1}


@router.post('/staff/website-chats/{id}/reply')
async def staff_reply(id:str,body:AgentReply,user=Depends(current_user)):
    chat=await staff_chat(id,user,True)
    if chat['status']=='closed':fail(409,'CHAT_CLOSED','The chat is closed.')
    if chat.get('assigned_user_id') not in (None,user['id']):
        fail(409,'CHAT_ASSIGNED','Another agent is handling this conversation.')
    key='agent:'+token_hash(json.dumps([id,user['id'],body.request_id])) if body.request_id else None

    async def commit(session):
        if key:
            previous=await db.website_chat_messages.find_one({'_id':key,'chat_id':id,'agent_id':user['id']},session=session)
            if previous:
                if previous.get('body')!=body.text:fail(409,'REPLY_CHANGED','This request already delivered a different reply.')
                return previous,False
        condition=ownership_filter(chat,body.assignment_revision)
        stamp=now()
        mutation={'$set':{'status':'human','assigned_user_id':user['id'],'last_message_at':stamp,'updated_at':stamp}}
        if not chat.get('assigned_user_id'):
            mutation['$inc']={'assignment_revision':1}
        saved=await db.website_chats.update_one(condition,mutation,session=session)
        if not saved.matched_count:fail(409,'CHAT_CHANGED','Chat assignment changed. Refresh the conversation.')
        msg=document(chat_id=id,role='agent',body=body.text,mode='human',agent_name=user.get('name','RTEQ team'),
                     agent_id=user['id'],language=chat['language'],created_at=stamp)
        if key:msg['_id']=key
        await db.website_chat_messages.insert_one(msg.copy(),session=session)
        await audit(user,'website_chat.agent_replied','website_chat',id,session=session)
        return msg,True

    msg,created=await chat_transaction(commit)
    if not created:return safe_message(msg)
    try:
        await db.website_chat_reads.update_one({'chat_id':id,'user_id':user['id']},
            {'$max':{'read_at':msg['created_at']},'$setOnInsert':{'id':document()['id']}},upsert=True)
    except Exception:
        pass
    await learn_from_reply(user,body.text,'chat')
    return safe_message(msg)

@router.get('/staff/website-chats/{id}/key-image')
async def staff_key_image(id:str,user=Depends(current_user)):
    await staff_chat(id,user)
    quote=await db.website_key_quotes.find_one({'chat_id':id},{'_id':0,'storage_path':1,'image_sha256':1,'image_size':1})
    if not quote:fail(404,'NOT_FOUND','Key photo not found.')
    from storage import get_tuning_file_object
    try:data=await asyncio.to_thread(get_tuning_file_object,quote['storage_path'])
    except Exception:fail(503,'STORAGE_UNAVAILABLE','The private image is not available.')
    if (quote.get('image_sha256') and hashlib.sha256(data).hexdigest()!=quote['image_sha256']) or (quote.get('image_size') is not None and len(data)!=quote['image_size']):
        fail(503,'INTEGRITY_FAILED','Key photo integrity check failed.')
    return Response(content=data,media_type='image/jpeg',headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})


class AnswerFeedback(Input):
    value:Literal['helpful','unhelpful']


class AnswerReview(Input):
    value:Literal['correct','incorrect']


@router.put('/account/website-chats/{id}/messages/{message_id}/feedback')
async def rate_answer(id:str,message_id:str,body:AnswerFeedback,user=Depends(current_user)):
    await account_owned_chat(id,user)
    await rate_limit('chat-feedback:'+user['id'],60,60)
    query={'id':message_id,'chat_id':id,'$or':[
        {'role':'assistant','mode':{'$in':['knowledge','guided']}},
        {'role':'agent','mode':'human'}]}
    result=await db.website_chat_messages.update_one(query,{'$set':{'feedback':body.value,'feedback_at':now()}})
    if not result.matched_count:
        fail(404,'MESSAGE_NOT_FOUND','Answer not found.')
    return {'value':body.value}


@router.put('/staff/website-chats/{id}/messages/{message_id}/accuracy')
async def review_answer(id:str,message_id:str,body:AnswerReview,user=Depends(current_user)):
    await require(user,'ai.verify')
    await staff_chat(id,user,True)
    result=await db.website_chat_messages.update_one({'id':message_id,'chat_id':id,'role':'assistant',
        'mode':{'$in':['knowledge','guided']}},{'$set':{'accuracy':body.value,'reviewed_at':now(),
        'reviewer_id':user['id']}})
    if not result.matched_count:
        fail(404,'MESSAGE_NOT_FOUND','Answer not found.')
    await audit(user,'website_chat.accuracy_review','website_chat_message',message_id,after={'accuracy':body.value})
    return {'value':body.value}
