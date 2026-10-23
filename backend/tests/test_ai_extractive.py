from ai_extractive import grounded_extractive_answer


def test_grounded_answer_uses_only_relevant_english_source_sentences():
    sources = [{
        'id': 'kb:password',
        'title': 'Reset your password',
        'text': 'To reset your password, open the sign-in page and choose Reset password. Contact support if you cannot access your email.',
        'language': 'en',
    }]

    result = grounded_extractive_answer('How do I reset my password?', sources, 'en')

    assert result['answer'].startswith('Based on approved RTEQ information:')
    assert 'To reset your password, open the sign-in page and choose Reset password.' in result['answer']
    assert 'Contact support if you cannot access your email.' not in result['answer']
    assert result['source_ids'] == ['kb:password']
    assert result['needs_human'] is False


def test_grounded_answer_prefers_a_matching_greek_source():
    sources = [{
        'id': 'kb:greek-password',
        'title': 'Επαναφορά κωδικού',
        'text': 'Για να επαναφέρετε τον κωδικό πρόσβασης, ανοίξτε τη σελίδα σύνδεσης και επιλέξτε Επαναφορά κωδικού.',
        'language': 'el',
    }]

    result = grounded_extractive_answer('Πώς μπορώ να επαναφέρω τον κωδικό πρόσβασης;', sources, 'el')

    assert result['answer'].startswith('Με βάση τις εγκεκριμένες πληροφορίες της RTEQ:')
    assert 'ανοίξτε τη σελίδα σύνδεσης' in result['answer']
    assert result['source_ids'] == ['kb:greek-password']
    assert result['needs_human'] is False


def test_grounded_answer_keeps_language_neutral_verified_customer_facts():
    sources = [
        {'id': 'kb:warranty', 'title': 'Warranty terms', 'text': 'Warranty terms apply for two years.', 'language': 'en'},
        {'id': 'tool:verified', 'title': 'Verified registered tool', 'text': '{"warranty_date": "2026-11-30", "support_status": "active"}'},
    ]

    result = grounded_extractive_answer('What is my warranty date?', sources, 'el')

    assert '2026-11-30' in result['answer']
    assert result['source_ids'] == ['tool:verified']
    assert result['needs_human'] is False


def test_grounded_answer_routes_missing_or_untranslated_evidence_to_human_help():
    english_source = {'id': 'kb:car-service', 'title': 'Car service', 'text': 'The service centre is open on weekdays.', 'language': 'en'}
    missing = grounded_extractive_answer('Can you confirm my warranty status?', [english_source], 'en')
    untranslated = grounded_extractive_answer('Πού είναι το συνεργείο;', [english_source], 'el')

    assert missing['needs_human'] is True
    assert missing['source_ids'] == ['kb:car-service']
    assert untranslated['needs_human'] is True
    assert 'επαληθευμένη ελληνική έκδοση' in untranslated['answer']

