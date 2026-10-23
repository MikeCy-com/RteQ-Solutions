from core import db,document,now
from ai_settings import initialize_settings
from id_index_migration import ensure_unique_sparse_id_index

LABELS={
 'ai_dimension_customer':('Customer data','Στοιχεία πελάτη'),'ai_dimension_tools':('Tool & device data','Στοιχεία εργαλείων & συσκευών'),
 'ai_dimension_licenses':('License data','Στοιχεία αδειών'),'ai_dimension_communications':('Communication data','Στοιχεία επικοινωνίας'),
 'ai_dimension_vehicles':('Vehicle data','Στοιχεία οχημάτων'),'ai_dimension_devices':('Device registration','Καταχώριση συσκευών'),
 'ai_customer_wide_license':('Customer-wide (no specific tool)','Για όλο τον πελάτη (χωρίς συγκεκριμένο εργαλείο)'),
 'change_reason':('Reason for status change','Αιτιολογία αλλαγής κατάστασης'),'status.blocked':('Blocked','Αποκλεισμένο'),
 'yes':('Yes','Ναι'),'no':('No','Όχι'),'allowed':('Allowed','Επιτρέπεται'),'blocked':('Blocked','Αποκλεισμένο'),
 'partner_customer':('Partner customer','Πελάτης συνεργάτη'),'customer_identity':('Customer identity','Ταυτότητα πελάτη'),'registered_tool':('Registered tool','Καταχωρισμένο εργαλείο'),
 'support_license':('Support coverage','Κάλυψη υποστήριξης'),'manufacturer_license':('Manufacturer activation','Ενεργοποίηση κατασκευαστή'),
 'ai_import_published':('Copy published content to draft','Αντιγραφή δημοσιευμένου περιεχομένου σε προσχέδιο'),
 'ai_connector_standard':('Permission-checked contracts. Explicit capabilities. Audited events.','Ελεγχόμενη πρόσβαση. Ρητές δυνατότητες. Καταγεγραμμένα συμβάντα.'),
 'ai_prohibited_actions':('Prohibited AI actions','Απαγορευμένες ενέργειες AI'),'ai_usage':('Reported tokens','Αναφερθέντα tokens'),
 'ai_assistant':('RTEQ AI Assistant','Βοηθός AI RTEQ'), 'ai_assistant_subtitle':('Approved knowledge. Verified context. Human-controlled support.','Εγκεκριμένη γνώση. Επαληθευμένα στοιχεία. Ανθρώπινος έλεγχος υποστήριξης.'),
 'ai_gateway':('AI Gateway','Πύλη AI'), 'ai_provider_settings':('AI providers & settings','Πάροχοι & ρυθμίσεις AI'),
 'ai_readiness':('AI readiness','Ετοιμότητα AI'), 'ai_knowledge':('AI knowledge library','Βιβλιοθήκη γνώσης AI'), 'ai_connectors':('Module connectors','Συνδέσεις ενοτήτων'),
 'ai_disabled':('AI generation is off','Η παραγωγή απαντήσεων AI είναι ανενεργή'),
 'ai_disabled_help':('The owner must configure, validate and enable a provider. No generative AI response is produced while this is off.','Ο ιδιοκτήτης πρέπει να ρυθμίσει, να επαληθεύσει και να ενεργοποιήσει πάροχο. Δεν παράγεται απάντηση γενετικής AI όσο παραμένει ανενεργό.'),
 'ai_grounded_mode_help':('Without an enabled model, answers quote only relevant sentences from approved and permission-checked sources. RTEQ AI asks for human help when the sources do not directly answer.','Χωρίς ενεργό μοντέλο, οι απαντήσεις παραθέτουν μόνο σχετικά αποσπάσματα από εγκεκριμένες πηγές με ελεγχόμενη πρόσβαση. Το RTEQ AI προτείνει ανθρώπινη βοήθεια όταν οι πηγές δεν απαντούν άμεσα.'),
 'ai_public_privacy_grounded':('Your question is used to find approved public articles. No external AI model is used, and this chat is not saved to account history.','Η ερώτησή σας χρησιμοποιείται για εύρεση εγκεκριμένων δημόσιων άρθρων. Δεν χρησιμοποιείται εξωτερικό μοντέλο AI και η συνομιλία δεν αποθηκεύεται στο ιστορικό λογαριασμού.'),
 'ai_customer_context':('Customer context','Πλαίσιο πελάτη'), 'ai_knowledge_only':('Knowledge only','Μόνο γνώση'), 'ai_selected_tool':('Registered tool','Καταχωρισμένο εργαλείο'),
 'ai_no_tool':('No specific tool selected','Δεν έχει επιλεγεί συγκεκριμένο εργαλείο'),
 'ai_verified_snapshot':('Verified account snapshot','Επαληθευμένα στοιχεία λογαριασμού'), 'ai_data_checks':('Data checks','Έλεγχοι στοιχείων'),
 'ai_question_title':('What needs your attention?','Τι χρειάζεται την προσοχή σας;'),
 'ai_public_title':('Ask RTEQ AI a question','Ρωτήστε τον βοηθό AI της RTEQ'), 'ai_public_subtitle':('Get answers grounded in reviewed RTEQ Knowledge Base articles.','Λάβετε απαντήσεις βασισμένες σε ελεγμένα άρθρα της βάσης γνώσεων RTEQ.'), 'ai_public_guest':('Public knowledge only','Μόνο δημόσια γνώση'), 'ai_public_disabled':('AI chat is not active right now','Η συνομιλία AI δεν είναι ενεργή αυτή τη στιγμή'), 'ai_public_disabled_help':('Search the approved Knowledge Base or contact RTEQ while chat is unavailable.','Αναζητήστε στην εγκεκριμένη βάση γνώσεων ή επικοινωνήστε με την RTEQ όσο η συνομιλία δεν είναι διαθέσιμη.'), 'ai_public_empty':('Ask about RTEQ services, products, or published technical information.','Ρωτήστε για υπηρεσίες, προϊόντα ή δημοσιευμένες τεχνικές πληροφορίες της RTEQ.'), 'ai_public_signin':('For help with your account or support request,','Για βοήθεια με τον λογαριασμό ή αίτημα υποστήριξης,'), 'ai_public_placeholder':('Ask a question about RTEQ…','Κάντε μια ερώτηση για την RTEQ…'), 'ai_public_ask_link':('Ask RTEQ AI','Ρωτήστε το RTEQ AI'), 'ai_public_privacy':('Avoid personal, vehicle or account details. Your question and recent chat context are sent to RTEQ’s configured AI provider. RTEQ does not save this public transcript to account history.','Αποφύγετε προσωπικά στοιχεία, στοιχεία οχήματος ή λογαριασμού. Η ερώτηση και το πρόσφατο πλαίσιο συνομιλίας αποστέλλονται στον πάροχο AI που έχει ρυθμίσει η RTEQ. Η RTEQ δεν αποθηκεύει αυτή τη δημόσια συνομιλία στο ιστορικό λογαριασμού.'),
 'ai_question_placeholder':('Describe the issue or ask about your support, tools or file orders…','Περιγράψτε το πρόβλημα ή ρωτήστε για υποστήριξη, εργαλεία ή παραγγελίες αρχείων…'),
 'ai_ask':('Check with RTEQ AI','Έλεγχος με RTEQ AI'), 'ai_checking':('Checking approved evidence…','Έλεγχος εγκεκριμένων στοιχείων…'),
 'ai_prompt_license':('Check my support coverage','Έλεγχος κάλυψης υποστήριξης'), 'ai_prompt_activation':('Help with tool activation','Βοήθεια ενεργοποίησης εργαλείου'), 'ai_prompt_orders':('Check my file order status','Έλεγχος κατάστασης παραγγελίας αρχείου'),
 'ai_correct_answer':('Suggest a correction','Πρόταση διόρθωσης'), 'ai_correction_title':('Knowledge article title','Τίτλος άρθρου γνώσης'), 'ai_correction_content':('Corrected answer','Διορθωμένη απάντηση'), 'ai_correction_reason':('What should be corrected?','Τι πρέπει να διορθωθεί;'), 'ai_correction_note':('This creates a Knowledge Base draft. It will inform future answers only after an authorized reviewer approves it; it does not train the model.','Αυτό δημιουργεί προσχέδιο στη βάση γνώσης. Θα επηρεάσει μελλοντικές απαντήσεις μόνο μετά από έγκριση εξουσιοδοτημένου ελεγκτή· δεν εκπαιδεύει το μοντέλο.'), 'ai_correction_saved':('Correction saved as a Knowledge Base draft','Η διόρθωση αποθηκεύτηκε ως προσχέδιο στη βάση γνώσης'), 'ai_correction_draft':('AI answer correction · draft','Διόρθωση απάντησης AI · προσχέδιο'),
 'ai_sources':('Supporting evidence','Πηγές τεκμηρίωσης'), 'ai_no_sources':('No approved evidence selected yet','Δεν έχουν επιλεγεί ακόμη εγκεκριμένες πηγές'),
 'ai_missing':('Information still needed','Πληροφορίες που λείπουν'), 'ai_new_case':('New enquiry','Νέο ερώτημα'), 'ai_recent':('Recent enquiries','Πρόσφατα ερωτήματα'),
 'ai_stale':('This answer is hidden because its evidence or permissions changed. Ask again for a current answer.','Αυτή η απάντηση αποκρύπτεται επειδή άλλαξαν τα στοιχεία ή τα δικαιώματα. Ρωτήστε ξανά για ενημερωμένη απάντηση.'),
 'ai_escalate':('Review support request','Έλεγχος αιτήματος υποστήριξης'), 'ai_confirm_ticket':('Confirm & create ticket','Επιβεβαίωση & δημιουργία αιτήματος'),
 'ai_ticket_consent':('I have reviewed this request and want RTEQ support to receive it.','Έλεγξα το αίτημα και επιθυμώ να σταλεί στην υποστήριξη RTEQ.'),
 'ai_ticket_created':('Support request created. Awaiting technician assignment.','Το αίτημα δημιουργήθηκε. Αναμένεται ανάθεση τεχνικού.'),
 'ai_escalation_gated':('Technical escalation needs verified customer/tool data and active, verified support coverage.','Η τεχνική κλιμάκωση απαιτεί επαληθευμένα στοιχεία πελάτη/εργαλείου και ενεργή, επαληθευμένη κάλυψη υποστήριξης.'),
 'ai_completeness':('Profile completeness','Πληρότητα προφίλ'), 'ai_verified_data':('Verified data readiness','Ετοιμότητα επαληθευμένων στοιχείων'),
 'ai_readiness_note':('Filled-in is not verified. Scores do not grant permissions, support entitlement or remote access.','Η συμπλήρωση δεν σημαίνει επαλήθευση. Οι βαθμολογίες δεν παρέχουν δικαιώματα, κάλυψη υποστήριξης ή απομακρυσμένη πρόσβαση.'),
 'ai_verify_selected':('Verify selected fields','Επαλήθευση επιλεγμένων πεδίων'), 'ai_revoke_verification':('Revoke verification','Ανάκληση επαλήθευσης'),
 'ai_evidence_reference':('Reviewed evidence / reference','Ελεγμένο τεκμήριο / αναφορά'), 'ai_valid_days':('Verification validity (days)','Διάρκεια επαλήθευσης (ημέρες)'),
 'ai_verify_confirmation':('Confirm that you checked the selected values against the referenced evidence.','Επιβεβαιώστε ότι ελέγξατε τις επιλεγμένες τιμές έναντι του τεκμηρίου.'),
 'ai_data_saved':('Structured data saved; changed fields require re-verification.','Τα δομημένα στοιχεία αποθηκεύτηκαν· τα αλλαγμένα πεδία χρειάζονται νέα επαλήθευση.'),
 'ai_source_review':('Review for AI use','Έλεγχος για χρήση από AI'), 'ai_approve_source':('Approve for AI','Έγκριση για AI'),
 'ai_redaction_ack':('I reviewed accuracy, access scope and redaction. This version is suitable for AI retrieval.','Έλεγξα ακρίβεια, πρόσβαση και απόκρυψη ευαίσθητων στοιχείων. Αυτή η έκδοση είναι κατάλληλη για ανάκτηση από AI.'),
 'ai_visibility':('Access scope','Πεδίο πρόσβασης'), 'ai_scope_customer':('Shared customer knowledge','Κοινή γνώση πελατών'), 'ai_scope_internal':('Authorized staff only','Μόνο εξουσιοδοτημένο προσωπικό'), 'ai_scope_customer_specific':('One customer account only','Μόνο ένας λογαριασμός πελάτη'),
 'ai_no_auto_training':('No automatic publication or model training. Edited content must be approved again.','Δεν γίνεται αυτόματη δημοσίευση ή εκπαίδευση μοντέλου. Το τροποποιημένο περιεχόμενο απαιτεί νέα έγκριση.'),
 'ai_provider':('Provider','Πάροχος'), 'ai_model':('Model identifier','Αναγνωριστικό μοντέλου'), 'ai_base_url':('HTTPS API base URL','Βασικό URL HTTPS API'),
 'ai_api_key':('Provider API key','Κλειδί API παρόχου'), 'ai_key_stored':('Encrypted key stored; never shown again','Αποθηκευμένο κρυπτογραφημένο κλειδί· δεν εμφανίζεται ξανά'), 'ai_key_missing':('No key configured','Δεν έχει ρυθμιστεί κλειδί'),
 'ai_replace_key':('New key (leave blank to keep current)','Νέο κλειδί (κενό για διατήρηση του τρέχοντος)'),
 'ai_clear_key':('Remove the stored key','Αφαίρεση αποθηκευμένου κλειδιού'), 'ai_test_provider':('Validate saved configuration','Επαλήθευση αποθηκευμένης ρύθμισης'),
 'ai_save_provider':('Save provider settings','Αποθήκευση ρυθμίσεων παρόχου'), 'ai_active_provider':('Active provider','Ενεργός πάροχος'),
 'ai_enable':('Enable AI generation','Ενεργοποίηση παραγωγής απαντήσεων AI'), 'ai_enable_note':('Enable only after validating your own key and selected model. There is no automatic provider fallback.','Ενεργοποιήστε μόνο μετά την επαλήθευση δικού σας κλειδιού και μοντέλου. Δεν υπάρχει αυτόματη αλλαγή παρόχου.'),
 'ai_daily_limit':('Requests per user / day','Αιτήματα ανά χρήστη / ημέρα'), 'ai_max_tokens':('Maximum output tokens','Μέγιστο όριο tokens απάντησης'), 'ai_timeout':('Request timeout (seconds)','Χρονικό όριο αιτήματος (δευτερόλεπτα)'),
 'ai_structured_output':('Provider supports JSON schema output','Ο πάροχος υποστηρίζει έξοδο JSON schema'), 'ai_stream_usage':('Provider supplies streaming usage','Ο πάροχος παρέχει στοιχεία χρήσης ροής'),
 'ai_compatibility_note':('Native OpenAI, Claude and Gemini protocols are supported. Compatible endpoints and model IDs are configurable; a different API protocol requires an adapter.','Υποστηρίζονται τα εγγενή πρωτόκολλα OpenAI, Claude και Gemini. Συμβατά endpoints και μοντέλα ρυθμίζονται· διαφορετικό πρωτόκολλο API απαιτεί προσαρμογέα.'),
 'ai_no_universal_fallback':('Only this provider’s saved key is used. Object-storage credentials are separate and never reused for AI.','Χρησιμοποιείται μόνο το αποθηκευμένο κλειδί του παρόχου. Τα κλειδιά αποθήκευσης αρχείων είναι ξεχωριστά και δεν χρησιμοποιούνται για AI.'),
 'ai_read_ops':('Read operations','Λειτουργίες ανάγνωσης'), 'ai_write_ops':('Write operations','Λειτουργίες εγγραφής'), 'ai_events':('Domain events','Συμβάντα ενοτήτων'),
 'ai_reserved':('Reserved — not operational','Δεσμευμένο — μη λειτουργικό'), 'ai_activity':('AI activity','Δραστηριότητα AI'),
 'primary_first_name':('Primary contact first name','Όνομα κύριας επαφής'), 'primary_last_name':('Primary contact last name','Επώνυμο κύριας επαφής'),
 'tax_office':('Tax office','Φορολογική αρχή'), 'website':('Website','Ιστοσελίδα'), 'industry':('Industry','Κλάδος'), 'mobile':('Mobile','Κινητό'),
 'support_enabled':('Support enabled','Ενεργή υποστήριξη'), 'preferred_language':('Preferred language','Προτιμώμενη γλώσσα'), 'communication_channel':('Communication channel','Κανάλι επικοινωνίας'),
 'purchase_date':('Purchase date','Ημερομηνία αγοράς'), 'warranty_date':('Warranty end date','Λήξη εγγύησης'), 'support_status':('Support status','Κατάσταση υποστήριξης'),
 'technician_group':('Technician group','Ομάδα τεχνικών'), 'issuer':('License issuer','Εκδότης άδειας'), 'tier':('Support tier','Επίπεδο υποστήριξης'),
 'host_installed':('TeamViewer Host installed','Εγκατεστημένο TeamViewer Host'), 'android_linked':('Android device linked','Συνδεδεμένη συσκευή Android'), 'teamviewer_id':('TeamViewer ID','Αναγνωριστικό TeamViewer'),
 'fuel_type':('Fuel type','Τύπος καυσίμου'), 'vin':('VIN (optional)','VIN (προαιρετικό)'), 'license_plate':('License plate (optional)','Πινακίδα (προαιρετική)'),
 'licenses':('Licenses & entitlements','Άδειες & δικαιώματα'), 'communications':('Communication data','Στοιχεία επικοινωνίας'), 'secondary_contact':('Secondary contact (optional)','Δευτερεύουσα επαφή (προαιρετική)'),
 'first_name':('First name','Όνομα'), 'last_name':('Last name','Επώνυμο'),
 'status.verified':('Verified','Επαληθευμένο'), 'status.unverified':('Unverified','Μη επαληθευμένο'), 'status.missing':('Missing','Λείπει'), 'status.stale':('Review again','Νέος έλεγχος'),
 'status.needs_verification':('Needs verification','Χρειάζεται επαλήθευση'), 'status.expired':('Expired','Έληξε'), 'status.not_active':('Not active','Μη ενεργό'),
 'status.provider_required':('Provider evidence needed','Απαιτούνται στοιχεία παρόχου'), 'status.reserved':('Reserved','Δεσμευμένο'), 'status.implemented':('Available','Διαθέσιμο'), 'status.partial':('Partial','Μερικό'),
 'error.AI_DISABLED':('AI generation is off. An administrator must configure and enable a provider.','Η παραγωγή AI είναι ανενεργή. Ο διαχειριστής πρέπει να ρυθμίσει και να ενεργοποιήσει πάροχο.'),
 'error.AI_EVIDENCE_MISSING':('No approved knowledge or verified account evidence supports this request yet.','Δεν υπάρχουν ακόμη εγκεκριμένες γνώσεις ή επαληθευμένα στοιχεία για αυτό το αίτημα.'),
 'error.PROVIDER_NOT_VALIDATED':('Validate the selected provider and model before enabling AI.','Επαληθεύστε τον επιλεγμένο πάροχο και μοντέλο πριν ενεργοποιήσετε το AI.'),
 'error.INCOMPLETE_RECORD':('Complete the selected fields before verifying them.','Συμπληρώστε τα επιλεγμένα πεδία πριν τα επαληθεύσετε.'),
 'error.AI_ESCALATION_GATED':('Verified data and active, verified support coverage are required for technical escalation.','Απαιτούνται επαληθευμένα στοιχεία και ενεργή επαληθευμένη υποστήριξη για τεχνική κλιμάκωση.'),
}

async def migrate_ai():
    await initialize_settings()
    for coll in ('ai_settings','ai_provider_configs','ai_runs','ai_messages','ai_conversations','ai_knowledge_chunks','ai_context_versions'):
        await ensure_unique_sparse_id_index(db[coll])
    await db.ai_runs.create_index([('conversation_id',1),('request_id',1),('user_id',1)],unique=True)
    await db.ai_conversations.create_index([('user_id',1),('customer_id',1),('updated_at',-1)])
    await db.ai_messages.create_index([('conversation_id',1),('user_id',1),('created_at',1)])
    await db.ai_knowledge_chunks.create_index([('visibility',1),('customer_id',1),('terms',1)])
    await db.knowledge_articles.create_index('correction_origin.message_id',unique=True,sparse=True,name='unique_ai_correction_message')
    await db.ai_context_versions.create_index('customer_id',unique=True)
    await db.outbox_events.create_index([('consumers.ai.status',1),('consumers.ai.retry_at',1),('created_at',1)],name='ai_event_retry_queue')
    await db.outbox_events.create_index([('consumers.ai.status',1),('consumers.ai.lease_until',1)],name='ai_event_lease_queue')
    await db.outbox_events.create_index([('consumers.ai.status',1),('consumers.ai.failed_at',-1)],name='ai_event_dead_letter_queue')
    await db.tickets.create_index('ai_request_key',unique=True,partialFilterExpression={'ai_request_key':{'$type':'string'}})
    await db.command({'collMod':'ai_provider_configs','validator':{'$jsonSchema':{'bsonType':'object','required':['id','protocol','model','validated','revision'],
        'properties':{'protocol':{'enum':['openai','anthropic','gemini','compatible']},'validated':{'bsonType':'bool'},'revision':{'bsonType':['int','long']},
            'encrypted_key':{'anyOf':[{'bsonType':'null'},{'bsonType':'string','pattern':'^gAAAA','minLength':80}]}}}},'validationLevel':'strict','validationAction':'error'})
    await db.command({'collMod':'ai_settings','validator':{'$jsonSchema':{'bsonType':'object','required':['id','active_provider','enabled','revision'],
        'properties':{'enabled':{'bsonType':'bool'},'revision':{'bsonType':['int','long']},'daily_limit':{'bsonType':['int','long'],'minimum':1},'max_output_tokens':{'bsonType':['int','long'],'minimum':300}}}},'validationLevel':'strict','validationAction':'error'})
    # Existing populated records and published articles are NEVER implicitly AI verified.
    async for row in db.knowledge_articles.find({'content':{'$exists':False}},{'_id':0}):
        await db.knowledge_articles.update_one({'id':row['id']},{'$set':{'content':row.get('body',''),'category':row.get('category','general'),
            'tags':row.get('tags',[]),'revision':row.get('revision',1),'ai_approval':None}})
    cfg=await db.settings.find_one({'id':'site'},{'_id':0});labels=cfg['labels'];changed=False
    for key,pair in LABELS.items():
        for i,lang in enumerate(('en','el')):
            if key not in labels[lang]:labels[lang][key]=pair[i];changed=True
    navs={}
    for key,path in [('admin_nav','/workspace/ai'),('portal_nav','/portal/assistant')]:
        nav=list(cfg[key])
        if key=='admin_nav':
            nav=[x for x in nav if x['id']!='ai_assistant']
            if nav!=cfg[key]:changed=True
        elif not any(x['id']=='ai_assistant' for x in nav):
            nav.insert(1,{'id':'ai_assistant','label_key':'ai_assistant','path':path,'icon':'brain','visible':True,'permission':'ai.use'});changed=True
        navs[key]=nav
    if changed:await db.settings.update_one({'id':'site','version':cfg['version']},{'$set':{'labels':labels,**navs},'$inc':{'version':1}})

