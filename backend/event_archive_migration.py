"""Import historical event records as unpublished CMS drafts for review."""
from pymongo.errors import DuplicateKeyError

from core import db, document, now


ARCHIVE_EVENTS = [
    {
        'slug': 'motor-show-peyia-2024',
        'title': {'en': 'Motor Show in Peyia · 2024', 'el': 'Motor Show στην Πέγεια · 2024'},
        'description': {'en': 'Historical vehicle show record · review required before publication.', 'el': 'Ιστορική καταχώριση έκθεσης οχημάτων · απαιτείται έλεγχος πριν από τη δημοσίευση.'},
        'body': {'en': 'The archived listing describes vehicle displays and demonstrations related to diagnostics, coding, programming and tuning. Confirm RTEQ participation, organizer details and image rights before publication.', 'el': 'Η αρχειακή καταχώριση περιγράφει παρουσιάσεις οχημάτων και επιδείξεις διάγνωσης, κωδικοποίησης, προγραμματισμού και βελτίωσης. Επιβεβαιώστε τη συμμετοχή της RTEQ, τα στοιχεία διοργανωτή και τα δικαιώματα εικόνων πριν από τη δημοσίευση.'},
        'event_starts_at': '2024-05-12T10:00:00+03:00',
        'event_ends_at': '2024-05-12T22:00:00+03:00',
        'venue': {'en': 'Municipal Stadium, Peyia 8560, Cyprus', 'el': 'Δημοτικό Στάδιο Πέγειας, 8560, Κύπρος'},
        'event_organizer': {'en': 'TheGodFather Motors Show', 'el': 'TheGodFather Motors Show'},
    },
    {
        'slug': 'thessaloniki-tuning-show-2024',
        'title': {'en': 'Thessaloniki Tuning Show · 2024', 'el': 'Thessaloniki Tuning Show · 2024'},
        'description': {'en': 'Historical tuning show record · review required before publication.', 'el': 'Ιστορική καταχώριση έκθεσης tuning · απαιτείται έλεγχος πριν από τη δημοσίευση.'},
        'body': {'en': 'The archived listing describes a tuning show with product demonstrations. Confirm RTEQ participation, current organizer attribution and image rights before publication.', 'el': 'Η αρχειακή καταχώριση περιγράφει έκθεση tuning με παρουσιάσεις προϊόντων. Επιβεβαιώστε τη συμμετοχή της RTEQ, την απόδοση στον διοργανωτή και τα δικαιώματα εικόνων πριν από τη δημοσίευση.'},
        'event_starts_at': '2024-04-05T15:00:00+03:00',
        'event_ends_at': '2024-04-07T21:00:00+03:00',
        'venue': {'en': 'Grigoriou Lampraki 2, Thessaloniki 546 21, Greece', 'el': 'Γρηγορίου Λαμπράκη 2, Θεσσαλονίκη 546 21, Ελλάδα'},
        'event_organizer': {'en': 'Thessaloniki Tuning Show', 'el': 'Thessaloniki Tuning Show'},
    },
    {
        'slug': 'mieek-automotive-engineering-seminar-2024',
        'title': {'en': 'Automotive Engineering Seminar · 2024', 'el': 'Σεμινάριο Μηχανικής Αυτοκινήτων · 2024'},
        'description': {'en': 'Historical automotive engineering seminar · review required before publication.', 'el': 'Ιστορικό σεμινάριο μηχανικής αυτοκινήτων · απαιτείται έλεγχος πριν από τη δημοσίευση.'},
        'body': {'en': 'The archived listing describes a student seminar about vehicle diagnostics, coding and programming. Confirm RTEQ participation, the institutional partner details and image rights before publication.', 'el': 'Η αρχειακή καταχώριση περιγράφει σεμινάριο για φοιτητές σχετικά με τη διάγνωση, την κωδικοποίηση και τον προγραμματισμό οχημάτων. Επιβεβαιώστε τη συμμετοχή της RTEQ, τα στοιχεία του εκπαιδευτικού συνεργάτη και τα δικαιώματα εικόνων πριν από τη δημοσίευση.'},
        'event_starts_at': '2024-04-23T18:30:00+03:00',
        'event_ends_at': '2024-04-23T20:00:00+03:00',
        'venue': {'en': 'Nicosia, Cyprus', 'el': 'Λευκωσία, Κύπρος'},
        'event_organizer': {'en': 'MIEEK · Automotive Engineering', 'el': 'ΜΙΕΕΚ · Μηχανική Αυτοκινήτων'},
    },
    {
        'slug': 'diagnostics-and-tuning-seminar-thessaloniki-2023',
        'title': {'en': 'Diagnostics and Tuning Seminar · 2023', 'el': 'Σεμινάριο Διάγνωσης και Tuning · 2023'},
        'description': {'en': 'Historical technical seminar · review required before publication.', 'el': 'Ιστορικό τεχνικό σεμινάριο · απαιτείται έλεγχος πριν από τη δημοσίευση.'},
        'body': {'en': 'The archived listing describes a two-day seminar covering automotive diagnostics, immobilizer systems, tuning and remapping. Confirm RTEQ participation and the event details before publication.', 'el': 'Η αρχειακή καταχώριση περιγράφει διήμερο σεμινάριο για τη διάγνωση οχημάτων, τα συστήματα immobilizer, το tuning και το remapping. Επιβεβαιώστε τη συμμετοχή της RTEQ και τα στοιχεία της εκδήλωσης πριν από τη δημοσίευση.'},
        'event_starts_at': '2023-12-02T10:00:00+02:00',
        'event_ends_at': '2023-12-03T08:00:00+02:00',
        'venue': {'en': 'Nik. Germanou 1, Thessaloniki 546 21, Greece', 'el': 'Νικ. Γερμανού 1, Θεσσαλονίκη 546 21, Ελλάδα'},
        'event_organizer': {'en': '', 'el': ''},
    },
    {
        'slug': 'classic-and-sports-car-show-nicosia-2014',
        'title': {'en': 'Classic and Sports Car Show · 2014', 'el': 'Έκθεση Κλασικού και Σπορ Αυτοκινήτου · 2014'},
        'description': {'en': 'Historical classic and sports car show record · review required before publication.', 'el': 'Ιστορική καταχώριση έκθεσης κλασικών και σπορ αυτοκινήτων · απαιτείται έλεγχος πριν από τη δημοσίευση.'},
        'body': {'en': 'The archived listing describes a display of vehicle key and specialist programming equipment at a classic and sports car show. Confirm RTEQ participation, the organizer details and image rights before publication.', 'el': 'Η αρχειακή καταχώριση περιγράφει παρουσίαση εξοπλισμού κλειδιών οχημάτων και ειδικού προγραμματισμού σε έκθεση κλασικών και σπορ αυτοκινήτων. Επιβεβαιώστε τη συμμετοχή της RTEQ, τα στοιχεία διοργανωτή και τα δικαιώματα εικόνων πριν από τη δημοσίευση.'},
        'event_starts_at': '2014-10-15T10:00:00+03:00',
        'event_ends_at': '2014-10-16T23:00:00+03:00',
        'venue': {'en': 'Ilia Papakiriakou, Nicosia, Cyprus', 'el': 'Ηλία Παπακυριακού, Λευκωσία, Κύπρος'},
        'event_organizer': {'en': 'Burnout Cyprus', 'el': 'Burnout Cyprus'},
    },
]


async def import_event_archive():
    """Upsert missing archive events as drafts, without overwriting CMS edits."""
    for event in ARCHIVE_EVENTS:
        fields = {key: value for key, value in event.items() if key not in ('description', 'body')}
        row = document(
            **fields,
            kind='events',
            description=event['description'],
            body=event['body'],
            sections=[],
            image='',
            alt={'en': '', 'el': ''},
            seo_title={'en': '', 'el': ''},
            seo_description={'en': '', 'el': ''},
            noindex=False,
            category='historical',
            category_id=None,
            source_url='',
            price_minor=0,
            sku='',
            brand='',
            purchase_mode='enquiry',
            order=0,
            tags=['historical', 'review-required'],
            registration_url='',
            event_status='completed',
            workflow='draft',
            publication=None,
            revision=1,
            review_note='Historical event record. Verify RTEQ involvement, event details and content rights before publication.',
            created_by='system:event-archive-import',
        )
        try:
            await db.events.update_one(
                {'slug': event['slug']},
                {'$setOnInsert': row},
                upsert=True,
            )
        except DuplicateKeyError:
            # Another startup worker may have inserted this slug concurrently.
            # Only suppress the error if that exact event now exists.
            if not await db.events.find_one({'slug': event['slug']}, {'_id': 1}):
                raise
    await db.schema_versions.update_one(
        {'id': 'historical-events-import-v1'},
        {'$setOnInsert': {'id': 'historical-events-import-v1', 'applied_at': now()}},
        upsert=True,
    )
