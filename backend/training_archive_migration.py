"""Import the legacy training outline as unpublished, editable CMS drafts."""
from pymongo.errors import DuplicateKeyError

from core import db, document, now


TRAINING_DRAFTS = [
    {
        'slug': 'tool-setup-and-foundations',
        'title': {
            'en': 'Tool Setup and Foundations',
            'el': 'Ρύθμιση εξοπλισμού και βασικές γνώσεις',
        },
        'description': {
            'en': 'Planning draft based on a previous training outline. Confirm eligible tools, availability and terms before publication.',
            'el': 'Προσχέδιο σχεδιασμού βασισμένο σε προηγούμενο πρόγραμμα εκπαίδευσης. Επιβεβαιώστε τα επιλέξιμα εργαλεία, τη διαθεσιμότητα και τους όρους πριν από τη δημοσίευση.',
        },
        'body': {
            'en': 'A proposed introductory session covering safe setup, core functions, day-to-day operation and the manufacturer resources for an eligible diagnostic or programming tool. This draft does not promise a current included benefit or booking.',
            'el': 'Μια προτεινόμενη εισαγωγική συνεδρία για την ασφαλή ρύθμιση, τις βασικές λειτουργίες, την καθημερινή χρήση και τους πόρους του κατασκευαστή για επιλέξιμο διαγνωστικό εργαλείο ή εργαλείο προγραμματισμού. Το προσχέδιο δεν υπόσχεται τρέχουσα παροχή ή δυνατότητα κράτησης.',
        },
        'order': 10,
        'tags': ['tool-training', 'review-required'],
    },
    {
        'slug': 'guided-training-for-existing-tools',
        'title': {
            'en': 'Guided Training for Existing Tools',
            'el': 'Καθοδηγούμενη εκπαίδευση για υφιστάμενα εργαλεία',
        },
        'description': {
            'en': 'Planning draft for workshops seeking help with eligible equipment they already use. Confirm scope, delivery, pricing and terms before publication.',
            'el': 'Προσχέδιο σχεδιασμού για συνεργεία που χρειάζονται βοήθεια με επιλέξιμο εξοπλισμό που ήδη χρησιμοποιούν. Επιβεβαιώστε το αντικείμενο, τον τρόπο παροχής, την τιμή και τους όρους πριν από τη δημοσίευση.',
        },
        'body': {
            'en': 'A proposed guided session shaped around the workshop’s supported diagnostic or programming equipment. Topics may include setup, common workflows, troubleshooting and practical questions. Compatibility and commercial terms must be confirmed before any session is offered.',
            'el': 'Μια προτεινόμενη καθοδηγούμενη συνεδρία προσαρμοσμένη στον υποστηριζόμενο διαγνωστικό εξοπλισμό ή εξοπλισμό προγραμματισμού του συνεργείου. Τα θέματα μπορεί να περιλαμβάνουν ρύθμιση, συνήθεις ροές εργασίας, αντιμετώπιση προβλημάτων και πρακτικές ερωτήσεις. Η συμβατότητα και οι εμπορικοί όροι πρέπει να επιβεβαιωθούν πριν προσφερθεί οποιαδήποτε συνεδρία.',
        },
        'order': 20,
        'tags': ['workshop-training', 'review-required'],
    },
    {
        'slug': 'advanced-automotive-electronics',
        'title': {
            'en': 'Advanced Automotive Electronics',
            'el': 'Προηγμένα ηλεκτρονικά αυτοκινήτων',
        },
        'description': {
            'en': 'Planning draft for advanced diagnostic, programming and repair topics. Confirm curriculum, lawful scope, instructor capability and terms before publication.',
            'el': 'Προσχέδιο σχεδιασμού για προχωρημένα θέματα διάγνωσης, προγραμματισμού και επισκευής. Επιβεβαιώστε το πρόγραμμα, το νόμιμο αντικείμενο, την επάρκεια εκπαιδευτή και τους όρους πριν από τη δημοσίευση.',
        },
        'body': {
            'en': 'A proposed advanced curriculum covering automotive control units and related electronics, including ECU, TCU, SRS, EIS and ESL systems. Any practical work must remain within reviewed, lawful diagnostic, programming and repair activities. No certification, date or current availability is offered by this draft.',
            'el': 'Ένα προτεινόμενο προχωρημένο πρόγραμμα για μονάδες ελέγχου οχημάτων και συναφή ηλεκτρονικά συστήματα, όπως ECU, TCU, SRS, EIS και ESL. Κάθε πρακτική εργασία πρέπει να περιορίζεται σε ελεγμένες και νόμιμες δραστηριότητες διάγνωσης, προγραμματισμού και επισκευής. Το προσχέδιο δεν προσφέρει πιστοποίηση, ημερομηνία ή τρέχουσα διαθεσιμότητα.',
        },
        'order': 30,
        'tags': ['advanced-training', 'review-required'],
    },
]


async def import_training_drafts():
    """Insert missing training outlines without replacing existing CMS work."""
    for training in TRAINING_DRAFTS:
        existing = await db.training.find_one({'slug': training['slug']}, {'_id': 1})
        if existing:
            continue
        row = document(
            **training,
            kind='training',
            sections=[],
            image='',
            alt={'en': '', 'el': ''},
            seo_title={'en': '', 'el': ''},
            seo_description={'en': '', 'el': ''},
            noindex=False,
            category='training',
            category_id=None,
            source_url='',
            price_minor=0,
            sku='',
            brand='',
            purchase_mode='enquiry',
            workflow='draft',
            publication=None,
            revision=1,
            created_by='system:training-archive-import',
        )
        # The collection has a unique ID index, while unpublished editorial
        # drafts intentionally do not have to reserve their public slug.
        row['id'] = 'training-archive-' + training['slug']
        try:
            await db.training.update_one(
                {'id': row['id']},
                {'$setOnInsert': row},
                upsert=True,
            )
        except DuplicateKeyError:
            # Another startup worker may have inserted this stable ID, or an
            # editor may have created the same slug after our initial check.
            if not (await db.training.find_one({'id': row['id']}, {'_id': 1})
                    or await db.training.find_one({'slug': training['slug']}, {'_id': 1})):
                raise
    await db.schema_versions.update_one(
        {'id': 'historical-training-import-v1'},
        {'$setOnInsert': {'id': 'historical-training-import-v1', 'applied_at': now()}},
        upsert=True,
    )
