import html,json,re
from urllib.parse import urlsplit
from fastapi import APIRouter,Depends,Query,Response
from pydantic import Field
from core import db,Input,Result,ORIGIN,now,document,fail,require,audit
from auth import current_user
from editorial import COLLECTIONS,PREFIX,public_list,public_detail,safe_url
from knowledge_store import public_article,public_slugs

router=APIRouter()
STATIC={'/':('Home','Αρχική'),'/products':('Products','Προϊόντα'),'/shop':('Shop','Κατάστημα'),'/services':('Services','Υπηρεσίες'),'/support':('Technical support','Τεχνική υποστήριξη'),'/training':('Training','Εκπαίδευση'),'/knowledge':('Knowledge Base','Βάση γνώσεων'),'/blog':('Blog','Ιστολόγιο'),'/assistant':('RTEQ AI Assistant','Βοηθός AI RTEQ'),'/partners':('Technology brands','Μάρκες τεχνολογίας'),'/company':('About RTEQ','Σχετικά με την RTEQ'),'/contact':('Contact','Επικοινωνία'),'/search':('Search','Αναζήτηση'),'/cart':('Your cart','Το καλάθι σας')}
STATIC.update({
    '/brands': ('Technology brands', 'Μάρκες τεχνολογίας'),
    '/our-evolution': ('From ImmoTools Cyprus to RTEQ Solutions | RTEQ OS', 'Από την ImmoTools Cyprus στη RTEQ Solutions | RTEQ OS'),
    '/products/compare': ('Compare products', 'Σύγκριση προϊόντων'),
    '/events': ('Events', 'Εκδηλώσεις'),
    '/partner-centres': ('Partner centres', 'Κέντρα συνεργατών'),
    '/privacy-policy': ('Privacy Policy', 'Πολιτική απορρήτου'),
    '/terms-and-conditions': ('Terms and Conditions', 'Όροι και προϋποθέσεις'),
    '/refund-returns': ('Refund and Returns Policy', 'Πολιτική επιστροφών'),
    '/rights-reserved': ('RTEQ brand and intellectual property rights', 'Δικαιώματα επωνυμίας και πνευματικής ιδιοκτησίας RTEQ'),
    '/services/cars': ('Car services', 'Υπηρεσίες αυτοκινήτων'),
    '/services/marine': ('Marine services', 'Υπηρεσίες θαλάσσης'),
    '/services/motorcycles': ('Motorcycle services', 'Υπηρεσίες μοτοσικλετών'),
    '/services/trucks': ('Truck services', 'Υπηρεσίες φορτηγών'),
    '/services/agricultural': ('Agricultural vehicle services', 'Υπηρεσίες αγροτικών οχημάτων'),
    '/services/ecu-file-service': ('ECU file services', 'Υπηρεσίες αρχείων ECU'),
    '/services/remote-technician-support': ('Remote technician support', 'Απομακρυσμένη τεχνική υποστήριξη'),
    '/services/tools-software': ('Tools and software', 'Εργαλεία και λογισμικό'),
})

def loc(value,lang):return value.get(lang,value.get('en','')) if isinstance(value,dict) else str(value or '')
def esc(value):return html.escape(str(value),quote=True)
def local_path(path,lang):return '/el'+('' if path=='/' else path) if lang=='el' else path
def absolute(path):return path if path.startswith('https://') else ORIGIN+path

def page_sections_text(sections,lang):
    parts=[]
    for section in sections if isinstance(sections,list) else []:
        if not isinstance(section,dict):continue
        parts.extend((loc(section.get('title'),lang),loc(section.get('body'),lang)))
        for feature in section.get('features',[]) if isinstance(section.get('features'),list) else []:
            if isinstance(feature,dict):parts.extend((loc(feature.get('title'),lang),loc(feature.get('description'),lang)))
        for item in section.get('items',[]) if isinstance(section.get('items'),list) else []:
            if isinstance(item,dict):parts.extend((loc(item.get('question'),lang),loc(item.get('answer'),lang)))
    return '\n\n'.join(value for value in parts if value.strip())

async def metadata(path):
    path=urlsplit(path).path or '/'
    if not path.startswith('/') or path.startswith('//'):fail(422,'INVALID_PATH','Invalid path.')
    if path!='/' and path.endswith('/'):return {'status':301,'location':path.rstrip('/')}
    if path=='/en' or path.startswith('/en/'):return {'status':301,'location':path[3:] or '/'}
    if path in ('/rebrand', '/el/rebrand'):
        return {'status': 301, 'location': '/el/our-evolution' if path.startswith('/el/') else '/our-evolution'}
    if path in ('/partners', '/el/partners'):
        return {'status': 301, 'location': '/el/partner-centres' if path.startswith('/el/') else '/partner-centres'}
    redirect=await db.redirects.find_one({'old_path':path,'active':{'$ne':False}},{'_id':0})
    if redirect:
        target=re.fullmatch(r'/(?:el/)?knowledge/([^/]+)',urlsplit(redirect['destination']).path)
        if not target or await public_article(target.group(1)):
            await db.redirects.update_one({'old_path':path},{'$inc':{'hit_count':1}})
            return {'status':redirect.get('status',301),'location':redirect['destination']}
    lang='el' if path=='/el' or path.startswith('/el/') else 'en';bare=path[3:] or '/' if lang=='el' else path
    cfg=await db.settings.find_one({'id':'site'},{'_id':0});seo=cfg['composition']['seo']
    title='';body='';description=loc(seo['default_description'],lang);image=seo['og_image'];status=200;noindex=not seo['index_enabled'];schema={};links=[]
    if bare in STATIC:
        title=STATIC[bare][lang=='el'];title=cfg['brand']['name'] if bare=='/' else title
        if bare=='/':
            hero=next((s for s in cfg['composition']['sections'] if s['kind']=='hero' and s['enabled']),{})
            title=loc(hero.get('title',''),lang)+' '+loc(hero.get('highlight',''),lang)
            body='\n\n'.join(loc(s.get('title',''),lang)+'\n'+loc(s.get('description',''),lang) for s in cfg['composition']['sections'] if s['enabled'])
        else:body=description
        module_key = {'/events': 'events', '/training': 'training', '/partner-centres': 'partner_centres'}.get(bare)
        page_key = 'service-' + bare[len('/services/'):] if bare.startswith('/services/') else bare.lstrip('/')
        page = cfg['composition'].get('module_pages', {}).get(module_key, {}) if module_key else cfg['composition'].get('static_pages', {}).get(page_key, {})
        if page:
            title = loc(page.get('title'), lang) or title
            description = loc(page.get('description'), lang) or description
            image = page.get('hero_image') or image
            body = '\n\n'.join(value for value in (description, page_sections_text(page.get('sections', []), lang)) if value.strip())
        kind={'/products':'products','/shop':'products','/knowledge':'articles','/blog':'blog_posts','/training':'training','/brands':'brands','/events':'events'}.get(bare)
        if kind:
            items=await public_list(kind,limit=100)
            links=[{'title':loc(i['title'],lang),'description':loc(i['description'],lang),'path':local_path(i['path'],lang)} for i in items]
        if bare in ('/search','/cart','/assistant','/products/compare'):noindex=True
    elif re.fullmatch(r'/shop/category/[a-z0-9][a-z0-9-]{0,99}',bare):
        from shop_category_tree import active_categories,category_by_slug
        category_info=category_by_slug(await active_categories(),bare.rsplit('/',1)[-1])
        if category_info:
            category=category_info['category']
            title=loc(category.get('seo_title'),lang) or loc(category['title'],lang)
            description=loc(category.get('seo_description'),lang) or loc(category.get('description'),lang) or description
            image=category.get('image') or image
            body=description
            schema={'@type':'CollectionPage','name':title,'description':description}
            entries=await public_list('products',category_id=category['id'],limit=100)
            links=[{'title':loc(i['title'],lang),'description':loc(i.get('description'),lang),'path':local_path(i['path'],lang)} for i in entries]
        else:
            status=404;title='Η κατηγορία δεν βρέθηκε' if lang=='el' else 'Category not found';body='';noindex=True
    else:
        found=None
        for kind,prefix in PREFIX.items():
            if bare.startswith(prefix) and '/' not in bare[len(prefix):]:
                if kind=='articles':
                    projected=await public_article(bare[len(prefix):]);row={'publication':projected} if projected else None
                else:row=await db[COLLECTIONS[kind]].find_one({'publication.slug':bare[len(prefix):]},{'_id':0,'publication':1,'id':1})
                if row:
                    entry=row['publication'];found=entry;title=loc(entry.get('seo_title'),lang) or loc(entry['title'],lang);description=loc(entry.get('seo_description'),lang) or loc(entry.get('description'),lang);body=loc(entry.get('body'),lang);image=entry.get('image') or image;noindex=noindex or entry.get('noindex',False)
                    body='\n\n'.join(value for value in (body,page_sections_text(entry.get('sections',[]),lang)) if value.strip())
                    if kind in ('articles','blog_posts'):schema={'@type':'Article','headline':loc(entry['title'],lang),'datePublished':entry.get('published_at'),'publisher':{'@type':'Organization','name':cfg['brand']['name']}}
                    if kind=='blog_categories':
                        schema={'@type':'CollectionPage','name':title}
                        posts=await public_list('blog_posts',category_id=row['id'],limit=100)
                        links=[{'title':loc(i['title'],lang),'description':loc(i['description'],lang),'path':local_path(i['path'],lang)} for i in posts]
                    if kind=='products':schema={'@type':'Product','name':loc(entry['title'],lang),'description':description,'sku':entry.get('sku'),'brand':{'@type':'Brand','name':entry.get('brand')},'image':absolute(image)}
                    break
        if not found:
            status=404;title='Η σελίδα δεν βρέθηκε' if lang=='el' else 'Page not found';body='';noindex=True
    if bare=='/our-evolution':
        description = ('Η ImmoTools Cyprus εξελίσσεται σε RTEQ Solutions. Μάθετε γιατί επενδύουμε στο RTEQ OS και πώς συνδέει τις υπηρεσίες και τους πελάτες μας.' if lang=='el' else 'Discover why ImmoTools Cyprus became RTEQ Solutions and how our investment in RTEQ OS brings automotive services into one connected platform.')
        body = description
        image='/brand/rteq-logo.svg'
    elif bare=='/company':
        description = ('Γνωρίστε τη RTEQ Automotive Solutions Ltd, την εξέλιξή μας από την ImmoTools Cyprus και τον ιδρυτή Αντώνη Αρέστη.' if lang=='el' else 'Meet RTEQ Automotive Solutions Ltd, discover our roots in ImmoTools Cyprus and learn about founder Antonis Aresti.')
        body = description
    canonical_path='/shop' if bare=='/products' else bare
    canonical=ORIGIN+local_path(canonical_path,lang)
    if bare in STATIC:
        override=seo.get('page_metadata',{}).get(bare,{})
        title=loc(override.get('title'),lang) or title
        description=loc(override.get('description'),lang) or description
        noindex=noindex or bool(override.get('noindex',False))
    if not schema:schema={'@type':'WebPage','name':title}
    schema.update({'@context':'https://schema.org','url':canonical,'inLanguage':'el' if lang=='el' else 'en'})
    alternate=[{'lang':l,'url':ORIGIN+local_path(canonical_path,l)} for l in ('en','el')]
    head=f'<title>{esc(title.replace(chr(10)," ")+seo.get("title_suffix",""))}</title><meta name="description" content="{esc(description)}"><link rel="canonical" href="{esc(canonical)}"><meta name="robots" content="{"noindex, nofollow" if noindex else "index, follow"}">'
    head+=''.join(f'<link rel="alternate" hreflang="{l["lang"]}" href="{esc(l["url"])}">' for l in alternate)
    head+=f'<link rel="alternate" hreflang="x-default" href="{esc(ORIGIN+canonical_path)}"><meta property="og:type" content="{"article" if schema.get("@type")=="Article" else "website"}"><meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(description)}"><meta property="og:url" content="{esc(canonical)}"><meta property="og:image" content="{esc(absolute(image))}"><meta name="twitter:card" content="summary_large_image">'
    jsonld=json.dumps(schema,ensure_ascii=False).replace('<','\\u003c').replace('>','\\u003e')
    head+='<script type="application/ld+json">'+jsonld+'</script>'
    nav=''.join(f'<a href="{esc(local_path(n["path"],lang))}">{esc(loc(n.get("label"),lang) or cfg["labels"][lang].get(n["label_key"],n["label_key"]))}</a> ' for n in cfg['public_nav'] if n['visible'])
    fallback=f'<main class="server-content"><img src="{esc(cfg["brand"]["logo"])}" alt="{esc(cfg["brand"]["name"])}" width="140"><nav>{nav}</nav><h1>{esc(title)}</h1><p>{esc(description)}</p><div style="white-space:pre-wrap">{esc(body)}</div>'
    fallback+=''.join(f'<article><h2><a href="{esc(x["path"])}">{esc(x["title"])}</a></h2><p>{esc(x["description"])}</p></article>' for x in links)+'</main>'
    return {'status':status,'lang':lang,'title':title,'description':description,'canonical':canonical,'image':absolute(image),'noindex':noindex,'alternates':alternate,'head':head,'body':fallback,'schema':schema}

@router.get('/seo/resolve',response_model=Result)
async def resolve(path:str=Query('/',max_length=500)):return await metadata(path)

@router.get('/seo/sitemap.xml')
async def sitemap():
    cfg=await db.settings.find_one({'id':'site'},{'_id':0})
    overrides=cfg['composition']['seo'].get('page_metadata',{})
    paths=[p for p in STATIC if p not in ('/search','/cart','/assistant','/products/compare','/partners','/products') and not overrides.get(p,{}).get('noindex',False)]
    from shop_category_tree import active_categories
    def add(prefix,slug):
        if isinstance(slug,str) and re.fullmatch(r'[\w-]+',slug):
            paths.append(prefix+slug)
    for row in await active_categories():
        add('/shop/category/',row.get('slug'))
    for kind,coll in COLLECTIONS.items():
        if kind=='articles':
            for slug in await public_slugs():
                add('/knowledge/',slug)
            continue
        async for r in db[coll].find({'publication':{'$type':'object'},'publication.noindex':{'$ne':True}},{'_id':0,'publication.slug':1}):
            add(PREFIX[kind],r['publication'].get('slug'))
    entries=[]
    for path in dict.fromkeys(paths):
        for lang in ('en','el'):
            links=''.join(f'<xhtml:link rel="alternate" hreflang="{l}" href="{esc(ORIGIN+local_path(path,l))}"/>' for l in ('en','el'))
            entries.append(f'<url><loc>{esc(ORIGIN+local_path(path,lang))}</loc>{links}</url>')
    return Response('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">'+''.join(entries)+'</urlset>',media_type='application/xml')

@router.get('/seo/robots.txt')
async def robots():
    cfg=await db.settings.find_one({'id':'site'},{'_id':0})
    rules='Disallow: /\n' if not cfg['composition']['seo']['index_enabled'] else 'Allow: /\nDisallow: /api/\nDisallow: /workspace\nDisallow: /portal\nDisallow: /setup\nDisallow: /login\nDisallow: /cart\nDisallow: /search\n'
    return Response('User-agent: *\n'+rules+'Sitemap: '+ORIGIN+'/sitemap.xml\n',media_type='text/plain')

class Redirect(Input):
    old_path:str=Field(min_length=2,max_length=250)
    destination:str=Field(min_length=1,max_length=250)
    status:int=Field(default=301)
    active:bool=True

@router.get('/cms/redirects',response_model=list[Result])
async def redirects(user=Depends(current_user)):
    await require(user,'cms.write');return await db.redirects.find({},{'_id':0}).to_list(300)

@router.post('/cms/redirects',response_model=Result)
async def redirect_save(body:Redirect,user=Depends(current_user)):
    await require(user,'cms.publish');safe_url(body.old_path,True);safe_url(body.destination,True)
    if body.status not in (301,302) or body.old_path==body.destination or '?' in body.old_path or body.old_path.split('/')[1] in ('api','portal','workspace','setup','login','register','static','brand'):
        fail(422,'INVALID_REDIRECT','Choose distinct public site paths and a 301 or 302 status.')
    # Reject loops and canonical static route hijacking; use slugs for content URLs.
    if body.old_path in STATIC or body.old_path=='/el' or body.old_path.startswith('/el/') and body.old_path[3:] in STATIC:fail(422,'RESERVED_PATH','Core public routes cannot be redirected.')
    target=body.destination
    for _ in range(15):
        if target==body.old_path:fail(422,'REDIRECT_LOOP','Redirect loop detected.')
        nxt=await db.redirects.find_one({'old_path':target,'active':True},{'_id':0})
        if not nxt:break
        target=nxt['destination']
    else:fail(422,'REDIRECT_CHAIN','Redirect chain is too long.')
    await db.redirects.update_one({'old_path':body.old_path},{'$set':{**body.model_dump(),'updated_at':now(),'created_source':'manual'},'$setOnInsert':{'id':document()['id'],'hit_count':0}},upsert=True)
    await audit(user,'cms.redirect_saved','redirect',body.old_path);return {'ok':True}
