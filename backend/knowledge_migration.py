"""Non-destructive consolidation of the old website and operational knowledge collections."""
from core import db,now,document
from ai_data import value_hash
from ai_text import redact
from knowledge_store import normalized_article,snapshot,content_hash

def legacy_hash(row):return value_hash({k:row.get(k) for k in ('title','content','category','tags','language','visibility','customer_id')})

def from_website(source,id,language='en'):
    translations={lang:{'title':source.get('title',{}).get(lang,''),'content':source.get('body',{}).get(lang,'') or source.get('description',{}).get(lang,''),
        'description':source.get('description',{}).get(lang,''),'alt':source.get('alt',{}).get(lang,''),'seo_title':source.get('seo_title',{}).get(lang,''),
        'seo_description':source.get('seo_description',{}).get(lang,'')} for lang in ('en','el')}
    primary=translations[language]
    data={**primary,'language':language,'category':source.get('category') or 'general','tags':source.get('tags',[]),'visibility':'customer','customer_id':None,
        'translations':translations,'slug':source.get('slug',''),'image':source.get('image',''),'source_url':source.get('source_url',''),'noindex':bool(source.get('noindex')),'order':source.get('order',0)}
    return normalized_article(data,id)

async def unify_knowledge():
    marker='unified-knowledge-v1'
    if not await db.schema_versions.find_one({'id':marker}):
        async for old in db.knowledge_articles.find({'knowledge_schema_version':{'$ne':2}},{'_id':0}):
            proof=old.get('ai_approval');valid=bool(old.get('status')=='published' and isinstance(proof,dict) and proof.get('content_hash')==legacy_hash(old))
            data=normalized_article({k:old.get(k,v) for k,v in {
                'title':'Untitled knowledge','content':old.get('body',''),'category':'general','tags':[],'language':'en','visibility':'customer','customer_id':None,
                'translations':{},'slug':'','description':'','image':'','alt':'','seo_title':'','seo_description':'','noindex':False,'source_url':'','order':0}.items()},old['id'])
            update={**data,'knowledge_schema_version':2,'website_visible':False,'approved_snapshot':snapshot(data) if valid else None,'revision':old.get('revision',1)}
            if valid:update['ai_approval']={**proof,'content_hash':content_hash(data)}
            else:update['ai_approval']=None;update['status']='draft'
            await db.knowledge_articles.update_one({'id':old['id']},{'$set':update})
        # Preserve current public URLs, translations and images. Existing website
        # publication is recorded as its provenance, not a fabricated new reviewer.
        async for old in db.articles.find({},{'_id':0}):
            if old.get('unified_knowledge_id'):continue
            existing=await db.knowledge_articles.find_one({'legacy_public_article_id':old['id']},{'_id':0,'id':1})
            if existing:
                await db.articles.update_one({'id':old['id']},{'$set':{'unified_knowledge_id':existing['id'],'read_only_archive':True}});continue
            id=old['id']
            if await db.knowledge_articles.find_one({'id':id},{'_id':0,'id':1}):id='web-'+id
            draft=from_website(old,id)
            pub=old.get('publication');live=from_website(pub,id) if isinstance(pub,dict) else None
            safe=bool(live and all(redact(x.get('content',''))==x.get('content','') for x in live['translations'].values()))
            proof={'state':'approved','content_hash':content_hash(live),'approved_by':old.get('reviewed_by') or old.get('created_by') or 'legacy-publication',
                'approved_at':pub.get('published_at') or old.get('updated_at') or now(),'reason':'Preserved existing website publication during library consolidation','origin':'existing_website_publication'} if safe else None
            row={**document(id=id),**draft,'body':draft['content'],'status':'published' if safe and old.get('workflow')=='published' else 'draft',
                'revision':old.get('revision',1),'created_by':old.get('created_by','source_import'),'created_at':old.get('created_at',now()),
                'approved_snapshot':snapshot(live) if safe else None,'ai_approval':proof,'website_visible':safe,'knowledge_schema_version':2,'legacy_public_article_id':old['id']}
            await db.knowledge_articles.insert_one(row.copy())
            await db.articles.update_one({'id':old['id']},{'$set':{'unified_knowledge_id':id,'read_only_archive':True}})
        await db.knowledge_articles.create_index('approved_snapshot.slug',unique=True,
            partialFilterExpression={'website_visible':True,'approved_snapshot.visibility':'customer','approved_snapshot.slug':{'$type':'string'}})
        from ai_knowledge import index_article
        async for row in db.knowledge_articles.find({'ai_approval.state':'approved'},{'_id':0}):await index_article(row)
        await db.schema_versions.insert_one({'id':marker,'applied_at':now()})
    # Reconcile only the requested navigation entries, preserving other CMS choices.
    cfg=await db.settings.find_one({'id':'site'},{'_id':0})
    nav=[dict(n) for n in cfg['admin_nav'] if n['id']!='ai_assistant']
    for n in nav:
        if n['id']=='knowledge':n.update(label_key='knowledge',path='/workspace/knowledge',permission='ai.use',icon='book')
    labels=cfg['labels']
    additions={
      'knowledge_unified_subtitle':('One approved library for RTEQ AI, the portal and selected website articles.','Μία εγκεκριμένη βιβλιοθήκη για RTEQ AI, portal και επιλεγμένα άρθρα ιστοσελίδας.'),
      'knowledge_website_visible':('Visible on website','Ορατό στην ιστοσελίδα'),
      'knowledge_website_hidden':('Not shown on website','Δεν εμφανίζεται στην ιστοσελίδα'),
      'knowledge_ai_eligible':('Available to AI within permitted access','Διαθέσιμο στο AI με τα επιτρεπόμενα δικαιώματα'),
      'knowledge_website_rule':('Only approved, shared articles with both language versions can appear publicly. Internal and customer-specific content stays private.','Μόνο εγκεκριμένα κοινά άρθρα με τις δύο γλώσσες μπορούν να εμφανιστούν δημόσια. Εσωτερικό και ειδικό περιεχόμενο πελατών παραμένει ιδιωτικό.'),
      'knowledge_approve':('Approve knowledge','Έγκριση γνώσης'),
      'knowledge_review_note':('All approved knowledge is available to the authorized AI context. Website visibility is a separate publishing choice.','Όλη η εγκεκριμένη γνώση είναι διαθέσιμη στο εξουσιοδοτημένο πλαίσιο AI. Η προβολή ιστοσελίδας είναι ξεχωριστή επιλογή.'),
      'knowledge_draft_changes':('Unpublished changes','Μη δημοσιευμένες αλλαγές'),
      'knowledge_website_settings':('Website & translations','Ιστοσελίδα & μεταφράσεις'),
      'knowledge_open_library':('Open Knowledge Base','Άνοιγμα βάσης γνώσεων'),
      'ai_open_assistant':('Open RTEQ AI Assistant','Άνοιγμα βοηθού AI RTEQ'),
      'ai_integration_location':('Administration · Integrations','Διαχείριση · Συνδέσεις'),
      'error.TRANSLATIONS_REQUIRED':('Complete and approve the English and Greek versions before website publication.','Συμπληρώστε και εγκρίνετε τις αγγλικές και ελληνικές εκδόσεις πριν τη δημοσίευση.'),
      'error.KNOWLEDGE_PUBLIC_SCOPE_REQUIRED':('Internal and customer-specific knowledge must stay off the public website.','Η εσωτερική γνώση και το περιεχόμενο συγκεκριμένου πελάτη δεν επιτρέπονται στη δημόσια ιστοσελίδα.'),
      'error.KNOWLEDGE_APPROVAL_REQUIRED':('Approve the article before making it visible on the website.','Εγκρίνετε το άρθρο πριν το εμφανίσετε στην ιστοσελίδα.'),
    }
    changed=nav!=cfg['admin_nav']
    for k,pair in additions.items():
        for i,lang in enumerate(('en','el')):
            if k not in labels[lang]:labels[lang][k]=pair[i];changed=True
    if changed:await db.settings.update_one({'id':'site','version':cfg['version']},{'$set':{'admin_nav':nav,'labels':labels},'$inc':{'version':1}})
    draft=await db.site_drafts.find_one({'id':'site'},{'_id':0})
    if draft:
        data=draft['data'];updates={}
        for name,current in [('admin_nav',nav),('portal_nav',cfg['portal_nav'])]:
            ids={n['id']:n for n in current};old=data.get(name,[])
            reconciled=[{**n,'path':ids[n['id']]['path'],'permission':ids[n['id']].get('permission'),
                'label_key':ids[n['id']]['label_key']} for n in old if n['id'] in ids]
            seen={n['id'] for n in reconciled};reconciled.extend(dict(n) for n in current if n['id'] not in seen)
            if reconciled!=old:updates['data.'+name]=reconciled
        merged={lang:{**labels[lang],**data.get('labels',{}).get(lang,{})} for lang in ('en','el')}
        if merged!=data.get('labels'):updates['data.labels']=merged
        if updates:await db.site_drafts.update_one({'id':'site','revision':draft['revision']},{'$set':updates,'$inc':{'revision':1}})