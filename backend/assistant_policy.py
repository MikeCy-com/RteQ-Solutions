"""Customer assistance policy. Only references to public content influence ranking."""
import asyncio
import logging
import re
import unicodedata
from collections import Counter

from core import db


def normalized(value):
    return ''.join(c for c in unicodedata.normalize('NFD',str(value).casefold())
                   if not unicodedata.combining(c))


# Route work requiring diagnosis, permissions, credentials or workshop procedures to a person.
_SPECIALIST=re.compile(
    r'\b(?:diagnos(?:e|is|ing)|troubleshoot\w*|repair\w*|wiring|pinouts?|immobiliz\w*|immobilis\w*|'
    r'coding|program(?:me|ming)?|reflash\w*|flash(?:ing)?|ecu|eeprom|dtc|bypass|unlock|crack|'
    r'firmware|calibrat\w*|tuning|remap\w*|solder\w*|[pbcu]\d{4}|fault codes?|security codes?|'
    r'admin(?:istrator)?|system prompt|internal (?:notes|instructions|procedures)|'
    r'private key|passwords?|otp|api key|root access|remote access|send money|issue a refund)\b'
    r'|διαγνωσ[ηε]|επισκευ|προγραμματισ|καλωδι|εγκεφαλ|παρακαμψ|ξεκλειδ|κωδικ|διαχειρισ|εσωτερικ|βλαβ')
_AGENT=re.compile(r'\b(?:agent|human|operator|representative|speak to someone|talk to someone|real person|live support)\b|εκπροσωπ|ανθρωπ|μιλησω με|ζωνταν[ηο] υποστηριξη')


def needs_specialist(value):
    return bool(_SPECIALIST.search(normalized(value)))


def restricted_guidance(text):
    return needs_specialist(text) or bool(re.search(
        r'@|https?://|\bRT-[A-Z0-9]+|\d{6,}|\b[A-HJ-NPR-Z0-9]{17}\b',text,re.I))


def wants_agent(value):
    return bool(_AGENT.search(normalized(value)))


def safe_source(row):
    return (row.get('kind')=='knowledge' and row.get('content_hash') and row.get('article_id')
            and not needs_specialist(' '.join(str(row.get(k,'') or '') for k in ('title','text','category'))))


def rank_public(sources,settings,language):
    # Never expand retrieval with a staff reply. A vote only reorders an already
    # matching, currently approved source and expires when that source is edited.
    eligible=[s for s in sources if safe_source(s) and s.get('language') in (language,None)
              and (not s.get('resolution_origin') or settings.get('use_approved_resolutions'))]
    if not settings.get('learn_from_staff'):return eligible
    counts=Counter(x.get('hash') for x in settings.get('public_signals',[]))
    return sorted(eligible,key=lambda x: -min(counts[x['content_hash']],5))


def public_reference(reply,sources):
    # Only an explicit article link or a substantial verbatim public passage
    # counts. Do not retain or send staff text, customer questions or identifiers.
    for source in sources:
        if not safe_source(source):continue
        path=source.get('path','')
        if path.startswith('/knowledge/') and re.search(r'(?<![\w./-])(?:https://(?:www\.)?rteqsolutions\.com)?'+re.escape(path)+r'(?![\w/-])',reply):
            return source
        for line in re.split(r'(?<=[.!?])\s+|\n+',source['text']):
            passage=' '.join(line.split())
            if len(passage)>=45 and passage.casefold() in ' '.join(reply.split()).casefold():return source
    return None


async def learn_from_reply(user,reply,channel):
    roles=set(user.get('roles',[]))|set(user.get('_role_scope_profiles',[]))
    if not roles.intersection({'technician','admin','super_admin'}) or not reply:return
    try:
        # Keep the optional lookup bounded and independent of message delivery.
        await asyncio.wait_for(_observe(reply,channel),timeout=1.5)
    except Exception as exc:
        logging.warning('Assistant ranking update skipped (%s)',type(exc).__name__)


async def _observe(reply,channel):
    from ai_knowledge import retrieve_public
    from knowledge_store import approved_view,content_hash
    settings=await db.ai_settings.find_one({'id':'gateway','learn_from_staff':True},{'revision':1})
    if not settings:return
    link=re.search(r'/knowledge/([a-z0-9][a-z0-9-]{0,99})',reply)
    source=None
    if link:
        row=await db.knowledge_articles.find_one({'ai_approval.state':'approved','website_visible':True,
            'approved_snapshot.slug':link[1],'approved_snapshot.visibility':'customer',
            'approved_snapshot.customer_id':None},{'_id':0})
        article=approved_view(row) if row else None
        if article:
            source=public_reference(reply,[{'kind':'knowledge','content_hash':content_hash(article),
                'article_id':article['id'],'path':'/knowledge/'+link[1],'title':article['title'],'text':article['content']}])
    elif len(reply)>=45:
        source=public_reference(reply,await retrieve_public(reply[:1200],limit=6))
    if not source:return
    signal={'hash':source['content_hash'],'channel':channel}
    await db.ai_settings.update_one({'id':'gateway','revision':settings['revision'],'learn_from_staff':True},
        {'$push':{'public_signals':{'$each':[signal],'$slice':-200}}})

def match_faq(question,language,pages):
    """Match the current public projection only. Never combine contradictory answers."""
    from ai_text import redact,terms
    wanted=set(terms(question))
    if len(wanted)<2 or needs_specialist(question) or wants_agent(question):return None
    matches={}
    for page in pages:
        slug=page.get('slug','')
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,149}',slug):continue
        for section in page.get('sections',[]):
            if section.get('kind')!='faq':continue
            for item in section.get('items',[]):
                title=(item.get('question') or {}).get(language,'').strip()
                answer=(item.get('answer') or {}).get(language,'').strip()
                if not answer or len(answer)>1400 or not title:continue
                if needs_specialist(title+' '+answer) or redact(answer)!=answer:continue
                if re.search(r'[<>@]|https?://|(?:\d[\s()+-]*){8}',answer):continue
                if set(terms(title))!=wanted:continue
                # Preserve negations and model numbers ignored by short-word tokenisers.
                if re.findall(r'\d+',title)!=re.findall(r'\d+',question):continue
                qualifiers=r'\b(?:not|no|never|without|cannot|δεν|χωρις|οχι)\b'
                if re.findall(qualifiers,normalized(question))!=re.findall(qualifiers,normalized(title)):continue
                matches[answer]={'answer':answer,'title':title,'path':'/pages/'+slug}
    return next(iter(matches.values())) if len(matches)==1 else None


async def website_faq(question,language):
    # The published snapshot is replaced on republish and disappears on withdrawal.
    rows=await db.cms_pages.find({'publication.kind':'pages','publication.sections.kind':'faq'},
        {'_id':0,'publication.slug':1,'publication.sections':1}).limit(100).to_list(100)
    return match_faq(question,language,[row['publication'] for row in rows])
