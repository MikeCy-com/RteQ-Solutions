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


def test_license_spelling_and_greek_accents():
    en={'id':'one','text':'Renew the licence from the portal.'}
    el={'id':'two','text':'Η ανανέωση γίνεται στην πύλη.'}
    assert not grounded_extractive_answer('License renewal',[en])['needs_human']
    assert not grounded_extractive_answer('Ανανεωση',[el],'el')['needs_human']


def test_reject_other_model_even_with_shared_words():
    wrong={'id':'wrong','title':'ArtiDiag 900','text':'The ArtiDiag 900 update is available.'}
    right={'id':'right','title':'ArtiDiag800','text':'The software update is annual.'}
    q='ArtiDiag 800 update'
    assert grounded_extractive_answer(q,[wrong])['needs_human']
    assert grounded_extractive_answer(q,[wrong,right])['source_ids']==['right']
    from ai_text import terms
    assert 'artidiag800' in terms(q,True)
    assert '800' in terms('ArtiDiag800',True)


def test_similar_model_or_version_is_not_interchangeable():
    source={'id':'v2','title':'Phoenix Lite 2','text':'The update costs EUR 150 for 365 days.'}
    assert not grounded_extractive_answer('Phoenix Lite 2 update',[source])['needs_human']
    assert grounded_extractive_answer('Phoenix Lite 3 update',[source])['needs_human']
    source={'id':'bt','title':'ArtiDiag800 BT','text':'The update is annual.'}
    assert grounded_extractive_answer('ArtiDiag800 update',[source])['needs_human']

def test_model_name_alone_does_not_establish_a_warranty():
    source={'id':'tool','text':'The ArtiDiag 800 update is annual.'}
    for model in ('ArtiDiag 800','ArtiDiag800'):
        assert grounded_extractive_answer(model+' warranty',[source])['needs_human']
        assert not grounded_extractive_answer(model+' updates',[source])['needs_human']
        assert not grounded_extractive_answer(model,[source])['needs_human']


def test_redact_manual_invitation_and_access_tokens_before_ai_use():
    from ai_text import redact
    marker='example' * 4
    for prefix in ('https://example.test/customer-invitation#token=', '?access_token=', 'ghp_', 'github_pat_'):
        cleaned=redact('Help with '+prefix+marker+' please')
        assert marker not in cleaned and '[redacted]' in cleaned and 'please' in cleaned
