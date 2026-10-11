"""One canonical library, with independent approved-content and website visibility controls."""
import re,unicodedata
from core import db,now,fail
from ai_data import value_hash

CONTENT_FIELDS=('title','content','category','tags','language','visibility','customer_id','translations','slug','description','image','alt','seo_title','seo_description','noindex','source_url','order')

def content_hash(row):
    data={k:row.get(k) for k in ('title','content','category','tags','language','visibility','customer_id')}
    # Primary-language website metadata does not affect AI trust. Additional content
    # translations do: each translated version must be reviewed with the article.
    translations={l:{'title':x.get('title',''),'content':x.get('content','')} for l,x in (row.get('translations') or {}).items()
                  if l!=row.get('language','en') and (x.get('title') or x.get('content'))}
    if translations:data['translations']=translations
    return value_hash(data)

def snapshot(row):return {k:row.get(k) for k in CONTENT_FIELDS}

def approved_view(row):
    if not row:return None
    approval=row.get('ai_approval')
    if not isinstance(approval,dict) or approval.get('state')!='approved':return None
    data=row.get('approved_snapshot')
    if not isinstance(data,dict):
        if row.get('status')!='published':return None
        data=row
    if approval.get('content_hash')!=content_hash(data):return None
    return {**snapshot(data),'id':row['id'],'approved_at':approval.get('approved_at'),'approval':approval,
        'created_at':row.get('created_at'),'updated_at':row.get('updated_at'),'website_visible':bool(row.get('website_visible'))}

def normalized_article(values,id):
    data=dict(values);lang=data.get('language','en')
    translations={k:dict(v) for k,v in (data.get('translations') or {}).items()}
    translations[lang]={**translations.get(lang,{}),'title':data['title'],'content':data['content'],'description':data.get('description',''),
        'alt':data.get('alt',''),'seo_title':data.get('seo_title',''),'seo_description':data.get('seo_description','')}
    data['translations']=translations
    if not data.get('slug'):
        base=unicodedata.normalize('NFKD',data['title']).encode('ascii','ignore').decode().lower()
        data['slug']=re.sub(r'[^a-z0-9]+','-',base).strip('-')[:90] or 'knowledge-'+id[:8]
    if data.get('visibility')!='customer_specific':data['customer_id']=None
    return data

def validate_website(snapshot):
    if snapshot.get('visibility')!='customer' or snapshot.get('customer_id'):
        fail(422,'KNOWLEDGE_PUBLIC_SCOPE_REQUIRED','Internal and customer-specific knowledge cannot appear on the public website.')
    for lang in ('en','el'):
        text=(snapshot.get('translations') or {}).get(lang,{})
        if len(text.get('title','').strip())<3 or len(text.get('content','').strip())<10:
            fail(422,'TRANSLATIONS_REQUIRED','Complete and approve both English and Greek versions before making this article visible on the website.')
        if snapshot.get('image') and not text.get('alt','').strip():fail(422,'ALT_REQUIRED','Both language versions need image alt text before website publication.')

def public_projection(row):
    a=approved_view(row)
    if not a or not row.get('website_visible') or a['visibility']!='customer' or a.get('customer_id'):return None
    translations=a.get('translations') or {}
    def localized(key,fallback=''):
        return {lang:translations.get(lang,{}).get(key) or (a.get(key,fallback) if lang==a.get('language','en') else '') for lang in ('en','el')}
    return {'id':a['id'],'kind':'articles','slug':a['slug'],'title':localized('title'),'description':localized('description'),'body':localized('content'),
        'image':a.get('image',''),'alt':localized('alt'),'seo_title':localized('seo_title'),'seo_description':localized('seo_description'),
        'category':a.get('category','general'),'tags':a.get('tags',[]),'noindex':bool(a.get('noindex')),'source_url':a.get('source_url',''),
        'order':a.get('order',0),'published_at':a.get('approved_at'),'path':'/knowledge/'+a['slug']}

PUBLIC_FILTER={'website_visible':True,'ai_approval.state':'approved','approved_snapshot.visibility':'customer','approved_snapshot.customer_id':None}

async def public_articles(q='',category='',limit=100):
    query=dict(PUBLIC_FILTER)
    if category:query['approved_snapshot.category']=category
    if q:
        match={'$regex':re.escape(q[:100]),'$options':'i'}
        query['$or']=[{f'approved_snapshot.translations.{lang}.{field}':match} for lang in ('en','el') for field in ('title','content','description')]
    rows=await db.knowledge_articles.find(query,{'_id':0}).sort('approved_snapshot.order',1).limit(limit).to_list(limit)
    return [p for row in rows if (p:=public_projection(row))]

async def public_article(slug):
    row=await db.knowledge_articles.find_one({**PUBLIC_FILTER,'approved_snapshot.slug':slug},{'_id':0})
    return public_projection(row) if row else None

async def public_slugs():
    rows=await db.knowledge_articles.find({**PUBLIC_FILTER,'approved_snapshot.noindex':{'$ne':True}},{'_id':0}).to_list(2000)
    return [p['slug'] for row in rows if (p:=public_projection(row))]