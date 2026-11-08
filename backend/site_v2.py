"""Versioned editorial defaults derived from the user's reference and verified RTEQ copy."""
from core import db, document, now

def tr(en, el): return {'en': en, 'el': el}

def section(id, kind, title, description, **extra):
    return {'id':id, 'kind':kind, 'enabled':True, 'title':title, 'description':description, **extra}

def composition():
    return {
      'services_layout':['capabilities','categories'],
      'theme':{
        'body_font':'manrope','heading_font':'chakra','body_size_px':14,'small_size_px':12,
        'heading_scale_percent':100,'line_height_percent':160,
        'section_spacing_px':44,'card_radius_px':5,'content_width_px':1440,
      },
      'sections':[
        section('hero','hero',tr('PROFESSIONAL TOOLS.\nREAL SUPPORT.','ΕΠΑΓΓΕΛΜΑΤΙΚΑ ΕΡΓΑΛΕΙΑ.\nΠΡΑΓΜΑΤΙΚΗ ΥΠΟΣΤΗΡΙΞΗ.'),
            tr('Diagnostics, file services and expert technical support for modern workshops. From today’s vehicles to the technologies of tomorrow.','Διαγνωστικά, υπηρεσίες αρχείων και τεχνική υποστήριξη για σύγχρονα συνεργεία. Από τα σημερινά οχήματα στις τεχνολογίες του αύριο.'),
            eyebrow=tr('AUTOMOTIVE TECHNOLOGY SOLUTIONS','ΛΥΣΕΙΣ ΤΕΧΝΟΛΟΓΙΑΣ ΑΥΤΟΚΙΝΗΤΟΥ'),highlight=tr('BUILT FOR\nWHAT’S NEXT.','ΓΙΑ Ο,ΤΙ\nΕΡΧΕΤΑΙ.'),image='/brand/workshop-hero.jpg',alt=tr('Illustrative automotive diagnostic workshop','Ενδεικτική εικόνα διαγνωστικού συνεργείου'),button=tr('Explore our solutions','Δείτε τις λύσεις μας'),link='/services',
            tabs=[tr('Professional tools','Επαγγελματικά εργαλεία'),tr('Expert support','Εξειδικευμένη υποστήριξη'),tr('Training & knowledge','Εκπαίδευση & γνώση'),tr('Built for the future','Για το μέλλον')]),
        section('featured','featured',tr('LEADING BRANDS.\nREAL SOLUTIONS.','ΚΟΡΥΦΑΙΕΣ ΜΑΡΚΕΣ.\nΠΡΑΓΜΑΤΙΚΕΣ ΛΥΣΕΙΣ.'),
            tr('Explore professional automotive technology, diagnostic tools and software for your workshop.','Ανακαλύψτε επαγγελματική τεχνολογία αυτοκινήτου, διαγνωστικά εργαλεία και λογισμικό για το συνεργείο σας.'),
            eyebrow=tr('FEATURED TECHNOLOGY','ΕΠΙΛΕΓΜΕΝΗ ΤΕΧΝΟΛΟΓΙΑ'),button=tr('View all products','Όλα τα προϊόντα'),link='/products',image='/brand/topdon-feature.jpg',alt=tr('TOPDON Phoenix Smart diagnostic equipment','Διαγνωστικός εξοπλισμός TOPDON Phoenix Smart'),brand='TOPDON',brand_text=tr('Professional diagnostics for today’s and tomorrow’s vehicles.','Επαγγελματικά διαγνωστικά για τα οχήματα του σήμερα και του αύριο.')),
        section('solutions','solutions',tr('MORE THAN TOOLS.\nA CONNECTED ECOSYSTEM.','ΠΕΡΙΣΣΟΤΕΡΑ ΑΠΟ ΕΡΓΑΛΕΙΑ.\nΕΝΑ ΣΥΝΔΕΔΕΜΕΝΟ ΟΙΚΟΣΥΣΤΗΜΑ.'),
            tr('From tools to technical support and file services — RTEQ connects the expertise and technology your workshop needs.','Από εργαλεία έως τεχνική υποστήριξη και υπηρεσίες αρχείων — η RTEQ συνδέει την εξειδίκευση και την τεχνολογία που χρειάζεστε.'),eyebrow=tr('OUR SOLUTIONS','ΟΙ ΛΥΣΕΙΣ ΜΑΣ'),button=tr('Explore our services','Δείτε τις υπηρεσίες'),link='/services',
            items=[{'icon':i,'title':tr(e,g),'link':p} for i,e,g,p in [('shopping','Tools & software','Εργαλεία & λογισμικό','/products'),('headset','Technical support','Τεχνική υποστήριξη','/support'),('files','Software & file services','Λογισμικό & αρχεία','/services'),('book','Training enquiries','Ερωτήσεις εκπαίδευσης','/training'),('monitor','Remote assistance','Απομακρυσμένη βοήθεια','/support'),('users','Workshop consultation','Συμβουλευτική συνεργείου','/contact')]]),
        section('ecosystem','ecosystem',tr('CONNECTED SOLUTIONS\nFOR YOUR WORKSHOP.','ΣΥΝΔΕΔΕΜΕΝΕΣ ΛΥΣΕΙΣ\nΓΙΑ ΤΟ ΣΥΝΕΡΓΕΙΟ ΣΑΣ.'),
            tr('Your tools, support requests and file services — connected through one workspace.','Τα εργαλεία, τα αιτήματα υποστήριξης και οι υπηρεσίες αρχείων σας — σε έναν ενιαίο χώρο.'),eyebrow=tr('THE RTEQ ECOSYSTEM','ΤΟ ΟΙΚΟΣΥΣΤΗΜΑ RTEQ'),image='/brand/technician.jpg',alt=tr('Illustrative diagnostic technician using a tablet','Ενδεικτική εικόνα τεχνικού με διαγνωστικό tablet'),
            items=[{'title':tr('RTEQ Portal','RTEQ Portal'),'description':tr('Your tools, tickets, files and account in one place.','Τα εργαλεία, τα αιτήματα, τα αρχεία και ο λογαριασμός σας σε ένα σημείο.'),'icon':'monitor','link':'/login','button':tr('Go to portal','Στο portal')},
                   {'title':tr('Knowledge Base','Βάση γνώσεων'),'description':tr('Explore reviewed information about our services.','Εξερευνήστε ελεγμένες πληροφορίες για τις υπηρεσίες μας.'),'icon':'book','link':'/knowledge','button':tr('Explore knowledge','Ανακαλύψτε τη γνώση')},
                   {'title':tr('RTEQ Support','Υποστήριξη RTEQ'),'description':tr('Connect with the right technical expertise.','Συνδεθείτε με την κατάλληλη τεχνική εξειδίκευση.'),'icon':'headset','link':'/support','button':tr('Get support','Λάβετε υποστήριξη') }]),
        section('training','training',tr('REAL KNOWLEDGE.\nREAL PROGRESS.','ΠΡΑΓΜΑΤΙΚΗ ΓΝΩΣΗ.\nΠΡΑΓΜΑΤΙΚΗ ΕΞΕΛΙΞΗ.'),tr('Build your automotive expertise. Explore knowledge resources and register your interest in future training opportunities.','Εξελίξτε την τεχνογνωσία σας. Ανακαλύψτε πηγές γνώσης και εκδηλώστε ενδιαφέρον για μελλοντική εκπαίδευση.'),eyebrow=tr('TRAINING & KNOWLEDGE','ΕΚΠΑΙΔΕΥΣΗ & ΓΝΩΣΗ'),image='/brand/training.jpg',alt=tr('Illustrative automotive training room','Ενδεικτική εικόνα αίθουσας εκπαίδευσης'),button=tr('Explore training','Δείτε την εκπαίδευση'),link='/training'),
        section('insights','insights',tr('AUTOMOTIVE\nTECHNOLOGY INSIGHTS.','ΓΝΩΣΗ ΓΙΑ ΤΗΝ\nΤΕΧΝΟΛΟΓΙΑ ΑΥΤΟΚΙΝΗΤΟΥ.'),tr('Service information, useful resources and reviewed knowledge from RTEQ.','Πληροφορίες υπηρεσιών, χρήσιμες πηγές και ελεγμένη γνώση από την RTEQ.'),eyebrow=tr('KNOWLEDGE & RESOURCES','ΓΝΩΣΗ & ΠΗΓΕΣ'),button=tr('View all articles','Όλα τα άρθρα'),link='/knowledge'),
        section('brands','brands',tr('TECHNOLOGY BRANDS','ΜΑΡΚΕΣ ΤΕΧΝΟΛΟΓΙΑΣ'),tr('Explore the tools mentioned in our professional catalogue.','Εξερευνήστε τα εργαλεία του επαγγελματικού καταλόγου μας.')),
      ],
      'footer':{'description':tr('Automotive technology solutions for today and tomorrow.','Λύσεις τεχνολογίας αυτοκινήτου για το σήμερα και το αύριο.'),
        'newsletter_title':tr('STAY CONNECTED','ΜΕΙΝΕΤΕ ΣΥΝΔΕΔΕΜΕΝΟΙ'),'newsletter_text':tr('Register your interest in product and training updates.','Εκδηλώστε ενδιαφέρον για νέα προϊόντων και εκπαίδευσης.'),
        'socials':[], 'legal_links':[], 'columns':[
          {'title':tr('Products','Προϊόντα'),'links':[{'label':tr('All products','Όλα τα προϊόντα'),'path':'/products'},{'label':tr('Shop','Κατάστημα'),'path':'/shop'},{'label':tr('TOPDON','TOPDON'),'path':'/products?brand=topdon'},{'label':tr('AutoTuner','AutoTuner'),'path':'/products?brand=autotuner'},{'label':tr('FLEX','FLEX'),'path':'/products?brand=flex'}]},
          {'title':tr('Services','Υπηρεσίες'),'links':[{'label':tr('Technical support','Τεχνική υποστήριξη'),'path':'/support'},{'label':tr('File services','Υπηρεσίες αρχείων'),'path':'/services'},{'label':tr('Training','Εκπαίδευση'),'path':'/training'}]},
          {'title':tr('Company','Εταιρεία'),'links':[{'label':tr('About RTEQ','Σχετικά με την RTEQ'),'path':'/company'},{'label':tr('Technology brands','Μάρκες τεχνολογίας'),'path':'/brands'},{'label':tr('Knowledge Base','Βάση γνώσεων'),'path':'/knowledge'},{'label':tr('Contact','Επικοινωνία'),'path':'/contact'}]}]},
      'seo':{'site_title':'RTEQ Solutions','title_suffix':' | RTEQ Solutions','default_description':tr('Professional automotive diagnostic tools, file services and technical support in Cyprus.','Επαγγελματικά διαγνωστικά εργαλεία, υπηρεσίες αρχείων και τεχνική υποστήριξη στην Κύπρο.'),'index_enabled':False,'og_image':'/brand/workshop-hero.jpg'},
      'contact':{'email':'','phone':'','address':tr('Limassol, Cyprus','Λεμεσός, Κύπρος')},
      'module_pages':module_page_defaults(),
    }

def module_page_defaults():
    # Standalone modules keep their editorial content in the matching CMS tab.
    return {
      'events':{
        'title':tr('Meet. Learn. Move forward.','Συναντηθείτε. Μάθετε. Προχωρήστε.'),
        'description':tr('Discover events, training sessions and technology showcases from the RTEQ team.','Ανακαλύψτε εκδηλώσεις, εκπαιδεύσεις και παρουσιάσεις τεχνολογίας από την ομάδα της RTEQ.'),
        'hero_image':'','hero_image_alt':tr('',''),
        'sections':[]},
      'training':{
        'title':tr('Better knowledge. Stronger capabilities.','Καλύτερη γνώση. Πιο δυνατές δυνατότητες.'),
        'description':tr('Build your skills in vehicle technology through practical learning opportunities and technical knowledge shaped around workshop needs.','Εξελίξτε τις δεξιότητές σας στην τεχνολογία οχημάτων με εκπαιδευτικές ευκαιρίες και τεχνική γνώση προσανατολισμένη στις ανάγκες του συνεργείου.'),
        'hero_image':'','hero_image_alt':tr('',''),
        'sections':[]},
      'partner_centres':{
        'title':tr('Find your nearest partner centre','Βρείτε το κοντινότερο κέντρο'),
        'description':tr('Locate partner repair and technical support centres across Cyprus. Select a map pin to see contact details.','Εντοπίστε συνεργαζόμενα κέντρα επισκευής και τεχνικής υποστήριξης στην Κύπρο. Επιλέξτε ένα σημείο στον χάρτη για στοιχεία επικοινωνίας.'),
        'hero_image':'','hero_image_alt':tr('',''),
        'sections':[]},
    }

def static_page_defaults():
    # Static public routes are editable through the Website Pages tab. The existing
    # route content remains the starting point; these blocks let staff extend it.
    page_ids=(
        'services','service-cars','service-marine','service-motorcycles','service-trucks',
        'service-agricultural','service-ecu-file-service','service-remote-technician-support',
        'service-tools-software','support','company',
        'contact','privacy-policy','terms-and-conditions','refund-returns','rights-reserved',
    )
    return {page_id:{'title':tr('',''),'description':tr('',''),'hero_image':'','hero_image_alt':tr('',''),'sections':[],
                     'contact_methods':[]} for page_id in page_ids}

async def migrate_static_pages():
    migration_id='website-static-pages-v1'
    if await db.schema_versions.find_one({'id':migration_id}): return
    defaults=static_page_defaults()
    cfg=await db.settings.find_one({'id':'site'},{'_id':0})
    composition_data=(cfg or {}).get('composition') or {}
    pages=composition_data.get('static_pages')
    if not isinstance(pages,dict): pages={}
    for page_id,default in defaults.items(): pages.setdefault(page_id,default)
    await db.settings.update_one({'id':'site'},{'$set':{'composition.static_pages':pages}})
    draft=await db.site_drafts.find_one({'id':'site'},{'_id':0})
    if draft:
        draft_data=draft.get('data',{})
        draft_composition=draft_data.get('composition') or {}
        draft_pages=draft_composition.get('static_pages')
        if not isinstance(draft_pages,dict): draft_pages={}
        for page_id,default in defaults.items(): draft_pages.setdefault(page_id,default)
        await db.site_drafts.update_one({'id':'site','revision':draft['revision']},
            {'$set':{'data.composition.static_pages':draft_pages},'$inc':{'revision':1}})
    await db.schema_versions.insert_one({'id':migration_id,'applied_at':now()})

async def migrate_module_pages():
    migration_id='website-module-pages-v1'
    if await db.schema_versions.find_one({'id':migration_id}): return
    defaults=module_page_defaults()
    cfg=await db.settings.find_one({'id':'site'},{'_id':0})
    composition_data=(cfg or {}).get('composition') or {}
    pages=composition_data.get('module_pages')
    if not isinstance(pages,dict): pages={}
    for page_id,default in defaults.items(): pages.setdefault(page_id,default)
    await db.settings.update_one({'id':'site'},{'$set':{'composition.module_pages':pages}})
    draft=await db.site_drafts.find_one({'id':'site'},{'_id':0})
    if draft:
        draft_data=draft.get('data',{})
        draft_composition=draft_data.get('composition') or {}
        draft_pages=draft_composition.get('module_pages')
        if not isinstance(draft_pages,dict): draft_pages={}
        for page_id,default in defaults.items(): draft_pages.setdefault(page_id,default)
        await db.site_drafts.update_one({'id':'site','revision':draft['revision']},
            {'$set':{'data.composition.module_pages':draft_pages},'$inc':{'revision':1}})
    await db.schema_versions.insert_one({'id':migration_id,'applied_at':now()})

async def migrate_site():
    if await db.schema_versions.find_one({'id':'public-expansion-v2'}): return
    cfg=await db.settings.find_one({'id':'site'},{'_id':0})
    navs=[('home','/','home'),('products','/products','shopping'),('services','/services','gauge'),('support','/support','headset'),('training','/training','book'),('knowledge','/knowledge','book'),('partners','/partners','users'),('company','/company','building'),('contact','/contact','message')]
    labels={'shop':tr('Shop','Κατάστημα'),'products':tr('Products','Προϊόντα'),'knowledge':tr('Knowledge Base','Βάση γνώσεων'),'training':tr('Training','Εκπαίδευση'),'partners':tr('Partners','Συνεργάτες'),'company':tr('About','Σχετικά'),'cart':tr('Your cart','Το καλάθι σας'),'add_to_cart':tr('Add to cart','Στο καλάθι'),'checkout':tr('Secure checkout','Ασφαλής πληρωμή'),'price_on_request':tr('Price on request','Τιμή κατόπιν αιτήματος'),'read_more':tr('Read more','Διαβάστε περισσότερα'),'all_products':tr('All products','Όλα τα προϊόντα'),'search_website':tr('Search…','Αναζήτηση…'),'submit_review':tr('Submit for review','Υποβολή για έλεγχο'),'approve_publish':tr('Approve & publish','Έγκριση & δημοσίευση'),'save_draft':tr('Save draft','Αποθήκευση προσχεδίου'),'review_queue':tr('Review queue','Ουρά ελέγχου'),'layout':tr('Homepage layout','Διάταξη αρχικής'),'media':tr('Media library','Βιβλιοθήκη πολυμέσων'),'seo':tr('SEO & redirects','SEO & ανακατευθύνσεις'),'articles':tr('Articles & knowledge','Άρθρα & γνώση'),'brands':tr('Brands','Μάρκες'),'categories':tr('Categories','Κατηγορίες'),'history':tr('Revision history','Ιστορικό εκδόσεων'),'status.in_review':tr('In review','Υπό έλεγχο'),'status.changes_requested':tr('Changes requested','Απαιτούνται αλλαγές'),'withdraw':tr('Withdraw publication','Απόσυρση δημοσίευσης'),'restore':tr('Restore draft','Επαναφορά προσχεδίου'),'payment_providers':tr('Payment providers','Πάροχοι πληρωμών'),'remote_sessions':tr('Remote sessions','Απομακρυσμένες συνεδρίες'),'refund_requests':tr('Refund requests','Αιτήματα επιστροφής'),'newsletter_consent':tr('I agree to receive RTEQ marketing emails. I can withdraw at any time.','Συμφωνώ να λαμβάνω email μάρκετινγκ RTEQ. Μπορώ να ανακαλέσω οποτεδήποτε.'),'newsletter_success':tr('Your preference has been recorded.','Η προτίμησή σας καταγράφηκε.'),'no_results':tr('No results found','Δεν βρέθηκαν αποτελέσματα'),'register_interest':tr('Register your interest','Εκδήλωση ενδιαφέροντος'),'source':tr('Source','Πηγή')}
    for key,value in labels.items():
        for lang in ('en','el'):cfg['labels'][lang][key]=value[lang]
    cfg['public_nav']=[{'id':key,'label_key':key,'path':path,'icon':icon,'visible':True,'permission':None} for key,path,icon in navs]
    cfg['composition']=composition()
    cfg['brand']['hero_image']='/brand/workshop-hero.jpg'
    cfg['version']+=1
    await db.settings.update_one({'id':'site'},{'$set':cfg})
    for i,(slug,name,desc) in enumerate([('flex','FLEX',tr('ECU programming tools.','Εργαλεία προγραμματισμού ECU.')),('autotuner','AutoTuner',tr('Professional tuning technology.','Επαγγελματική τεχνολογία tuning.')),('topdon','TOPDON',tr('Diagnostics for your workshop.','Διαγνωστικά για το συνεργείο σας.'))]):
        payload={'title':tr(name,name),'slug':slug,'description':desc,'body':desc,'image':'/brand/phoenix-smart.png' if slug=='topdon' else '/brand/technician.jpg','alt':tr(name,name),'seo_title':tr(name+' tools',name+' εργαλεία'),'seo_description':desc,'noindex':False,'category':'','source_url':'https://rteqsolutions.com/','price_minor':0,'sku':'','brand':'','purchase_mode':'enquiry','kind':'brands','order':i,'tags':[]}
        await db.brands.update_one({'slug':slug},{'$setOnInsert':document(**payload,workflow='published',publication={**payload,'published_at':now()},revision=1)},upsert=True)
    # Existing service summaries are the only initial public knowledge; no invented tutorials.
    for idx,s in enumerate(cfg['public_services']):
        payload={'title':s['title'],'slug':s['id'],'description':s['description'],'body':s['description'],'image':['/brand/technician.jpg','/brand/workshop-hero.jpg','/brand/topdon-feature.jpg'][idx],'alt':s['title'],'seo_title':s['title'],'seo_description':s['description'],'noindex':False,'category':'service-overviews','source_url':'https://rteqsolutions.com/','price_minor':0,'sku':'','brand':'','purchase_mode':'enquiry','kind':'articles','order':idx,'tags':['service-overview']}
        await db.articles.update_one({'slug':s['id']},{'$setOnInsert':document(**payload,workflow='published',publication={**payload,'published_at':now()},revision=1)},upsert=True)
    for kind,coll in [('pages','cms_pages'),('products','products')]:
        async for old in db[coll].find({'workflow':{'$exists':False}},{'_id':0}):
            payload={'title':old.get('title',old.get('name',tr('',''))),'slug':old.get('slug',old.get('sku',old['id']).lower()),'description':old.get('description',tr('','')),'body':old.get('body',old.get('description',tr('',''))),'image':old.get('image',''),'alt':old.get('title',old.get('name',tr('',''))),'seo_title':old.get('seo_title',tr('','')),'seo_description':old.get('seo_description',tr('','')),'noindex':False,'category':'','source_url':'','price_minor':old.get('price_minor',0),'sku':old.get('sku',''),'brand':old.get('brand',''),'purchase_mode':'enquiry','kind':kind,'order':0,'tags':[]}
            await db[coll].update_one({'id':old['id']},{'$set':{**payload,'workflow':'published' if old.get('status')=='published' else 'draft','publication':{**payload,'published_at':now()} if old.get('status')=='published' else None,'revision':1}})
    await db.payment_settings.update_one({'id':'gateways'},{'$setOnInsert':{'id':'gateways','active_provider':'stripe','enabled':False,'tax_mode':'calc_only','version':1}},upsert=True)
    await db.schema_versions.insert_one({'id':'public-expansion-v2','applied_at':now()})
