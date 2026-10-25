"""Import historical event records as unpublished CMS drafts for review."""
from pymongo.errors import DuplicateKeyError

from core import db, document, now


ARCHIVE_EVENTS = [
    {
        'slug': 'motor-show-peyia-2024',
        'title': {'en': 'Motor Show in Peyia · 2024', 'el': 'Motor Show στην Πέγεια · 2024'},
        'description': {'en': 'A car and motorcycle show featuring live automotive diagnostics, coding, programming and tuning demonstrations.', 'el': 'Έκθεση αυτοκινήτων και μοτοσυκλετών με ζωντανές επιδείξεις διάγνωσης, κωδικοποίησης, προγραμματισμού και tuning οχημάτων.'},
        'body': {'en': 'The one-day Motor Show took place on 12 May 2024 at the Municipal Stadium in Peyia. Its event listing invited visitors to see demonstrations of automotive diagnostics, coding, programming and tuning.', 'el': 'Το μονοήμερο Motor Show πραγματοποιήθηκε στις 12 Μαΐου 2024 στο Δημοτικό Στάδιο Πέγειας. Η καταχώριση της εκδήλωσης προσκαλούσε τους επισκέπτες να παρακολουθήσουν επιδείξεις διάγνωσης, κωδικοποίησης, προγραμματισμού και tuning οχημάτων.'},
        'event_starts_at': '2024-05-12T10:00:00+03:00',
        'event_ends_at': '2024-05-12T22:00:00+03:00',
        'venue': {'en': 'Municipal Stadium, Peyia 8560, Cyprus', 'el': 'Δημοτικό Στάδιο Πέγειας, 8560, Κύπρος'},
        'event_organizer': {'en': 'TheGodFather Motors Show', 'el': 'TheGodFather Motors Show'},
    },
    {
        'slug': 'thessaloniki-tuning-show-2024',
        'title': {'en': 'Thessaloniki Tuning Show · 2024', 'el': 'Thessaloniki Tuning Show · 2024'},
        'description': {'en': 'A three-day tuning show with live demonstrations of SRS, immobilizer, tuning and diagnostic equipment.', 'el': 'Τριήμερη έκθεση tuning με ζωντανές επιδείξεις εξοπλισμού SRS, immobilizer, tuning και διάγνωσης.'},
        'body': {'en': 'The show ran from 5 to 7 April 2024 at Grigoriou Lampraki 2 in Thessaloniki. The archived event listing advertised booth 3, stand 3, with product demonstrations covering SRS, immobilizer systems, tuning and diagnostics.', 'el': 'Η έκθεση πραγματοποιήθηκε από τις 5 έως τις 7 Απριλίου 2024 στη διεύθυνση Γρηγορίου Λαμπράκη 2 στη Θεσσαλονίκη. Η αρχειακή καταχώριση ανέφερε το περίπτερο 3, stand 3, με παρουσιάσεις προϊόντων για SRS, συστήματα immobilizer, tuning και διάγνωση.'},
        'event_starts_at': '2024-04-05T15:00:00+03:00',
        'event_ends_at': '2024-04-07T21:00:00+03:00',
        'venue': {'en': 'Grigoriou Lampraki 2, Thessaloniki 546 21, Greece', 'el': 'Γρηγορίου Λαμπράκη 2, Θεσσαλονίκη 546 21, Ελλάδα'},
        'event_organizer': {'en': 'Thessaloniki Tuning Show', 'el': 'Thessaloniki Tuning Show'},
    },
    {
        'slug': 'mieek-automotive-engineering-seminar-2024',
        'title': {'en': 'Automotive Engineering Seminar with MIEEK · 2024', 'el': 'Σεμινάριο Μηχανικής Αυτοκινήτων με το ΜΙΕΕΚ · 2024'},
        'description': {'en': 'A student seminar introducing proper vehicle diagnostics, coding and programming.', 'el': 'Σεμινάριο για φοιτητές σχετικά με τη σωστή διάγνωση, κωδικοποίηση και τον προγραμματισμό οχημάτων.'},
        'body': {'en': 'The seminar took place in Nicosia on 23 April 2024 with the MIEEK Automotive Engineering programme. Its published description focused on introducing students to proper vehicle diagnosis, coding and programming.', 'el': 'Το σεμινάριο πραγματοποιήθηκε στη Λευκωσία στις 23 Απριλίου 2024, σε συνεργασία με το πρόγραμμα Μηχανικής Αυτοκινήτων του ΜΙΕΕΚ. Η δημοσιευμένη περιγραφή επικεντρωνόταν στην εισαγωγή των φοιτητών στη σωστή διάγνωση, κωδικοποίηση και τον προγραμματισμό οχημάτων.'},
        'event_starts_at': '2024-04-23T18:30:00+03:00',
        'event_ends_at': '2024-04-23T20:00:00+03:00',
        'venue': {'en': 'Nicosia, Cyprus', 'el': 'Λευκωσία, Κύπρος'},
        'event_organizer': {'en': 'MIEEK · Automotive Engineering', 'el': 'ΜΙΕΕΚ · Μηχανική Αυτοκινήτων'},
    },
    {
        'slug': 'diagnostics-and-tuning-seminar-thessaloniki-2023',
        'title': {'en': 'Diagnostics, Immobilizer and Tuning Seminar · 2023', 'el': 'Σεμινάριο Διάγνωσης, Immobilizer και Tuning · 2023'},
        'description': {'en': 'A two-day technical seminar on vehicle diagnostics, immobilizer systems, tuning and remapping.', 'el': 'Διήμερο τεχνικό σεμινάριο για τη διάγνωση οχημάτων, τα συστήματα immobilizer, το tuning και το remapping.'},
        'body': {'en': 'This seminar ran from 2 to 3 December 2023 at Nik. Germanou 1 in Thessaloniki. The event listing described sessions on vehicle diagnostics, immobilizer systems, tuning and remapping, with demonstrations and discussion with technicians.', 'el': 'Το σεμινάριο πραγματοποιήθηκε από τις 2 έως τις 3 Δεκεμβρίου 2023 στη διεύθυνση Νικ. Γερμανού 1 στη Θεσσαλονίκη. Η καταχώριση περιέγραφε ενότητες για τη διάγνωση οχημάτων, τα συστήματα immobilizer, το tuning και το remapping, με επιδείξεις και συζήτηση με τεχνικούς.'},
        'event_starts_at': '2023-12-02T10:00:00+02:00',
        'event_ends_at': '2023-12-03T08:00:00+02:00',
        'venue': {'en': 'Nik. Germanou 1, Thessaloniki 546 21, Greece', 'el': 'Νικ. Γερμανού 1, Θεσσαλονίκη 546 21, Ελλάδα'},
        'event_organizer': {'en': '', 'el': ''},
    },
    {
        'slug': 'classic-and-sports-car-show-nicosia-2014',
        'title': {'en': 'Classic and Sports Car Show · Boyz Stuff Show · 2014', 'el': 'Έκθεση Κλασικών και Σπορ Αυτοκινήτων · Boyz Stuff Show · 2014'},
        'description': {'en': 'A classic and sports car show with a display of vehicle key and specialist programming equipment.', 'el': 'Έκθεση κλασικών και σπορ αυτοκινήτων με παρουσίαση εξοπλισμού κλειδιών και ειδικού προγραμματισμού οχημάτων.'},
        'body': {'en': 'The archived listing places this event at the State Fair in Nicosia on 15 and 16 October 2014, at kiosk 229. It describes a display of immobilizer systems and specialist tools for vehicle key programming.', 'el': 'Η αρχειακή καταχώριση τοποθετεί την εκδήλωση στην Κρατική Έκθεση Λευκωσίας στις 15 και 16 Οκτωβρίου 2014, στο περίπτερο 229. Περιγράφει παρουσίαση συστημάτων immobilizer και ειδικών εργαλείων για προγραμματισμό κλειδιών οχημάτων.'},
        'event_starts_at': '2014-10-15T10:00:00+03:00',
        'event_ends_at': '2014-10-16T23:00:00+03:00',
        'venue': {'en': 'Ilia Papakiriakou, Nicosia, Cyprus', 'el': 'Ηλία Παπακυριακού, Λευκωσία, Κύπρος'},
        'event_organizer': {'en': 'Burnout Cyprus', 'el': 'Burnout Cyprus'},
    },
]


def _draft_row(event):
    fields = {key: value for key, value in event.items() if key not in ('description', 'body')}
    return document(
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
        review_note='Historical event imported for staff review. Confirm details and image rights before publication.',
        created_by='system:event-archive-import',
    )


async def import_event_archive():
    """Import/update only untouched historical drafts; preserve all staff edits."""
    for event in ARCHIVE_EVENTS:
        row = _draft_row(event)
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
        # Editors move the revision or workflow when they modify these drafts.
        # Refresh only our own untouched revision-1 records from the archive.
        await db.events.update_one(
            {
                'slug': event['slug'],
                'created_by': 'system:event-archive-import',
                'revision': 1,
                'workflow': 'draft',
                'publication': None,
            },
            {'$set': {
                **event,
                'review_note': 'Historical event imported for staff review. Confirm details and image rights before publication.',
                'updated_at': now(),
            }},
        )
    await db.schema_versions.update_one(
        {'id': 'historical-events-import-v2'},
        {'$setOnInsert': {'id': 'historical-events-import-v2', 'applied_at': now()}},
        upsert=True,
    )
