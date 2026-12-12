"""Small, dependency-free answer extraction from current approved evidence."""

import re
import unicodedata
from html import unescape


_QUESTION_STOPWORDS = {
    'a', 'an', 'the', 'and', 'or', 'but', 'is', 'are', 'was', 'were', 'do', 'does', 'did', 'can', 'could', 'would', 'should',
    'how', 'what', 'when', 'where', 'who', 'why', 'which', 'i', 'we', 'you', 'my', 'our', 'your', 'me', 'to', 'of', 'in', 'on',
    'for', 'with', 'from', 'please', 'help', 'tell', 'about', 'as', 'at', 'be', 'it', 'this', 'that', 'these', 'those',
    'ο', 'η', 'το', 'οι', 'τα', 'των', 'τον', 'την', 'τι', 'πως', 'πώς', 'ποιος', 'ποια', 'ποιο', 'ποιοι', 'που',
    'είναι', 'ειναι', 'μπορώ', 'μπορω', 'μπορεί', 'μπορει', 'να', 'με', 'μου', 'μας', 'σας', 'για', 'σε', 'από', 'απο',
    'και', 'ή', 'του', 'της', 'ένα', 'μια', 'ενός', 'τις', 'στο', 'στη', 'στην', 'στον', 'στα', 'στις',
}


def _fold(value):
    return ''.join(ch for ch in unicodedata.normalize('NFD',str(value).casefold())
                   if not unicodedata.combining(ch))


_STOP={_fold(word) for word in _QUESTION_STOPWORDS}
_EQUIVALENT={'licence':'license','licences':'license','licenses':'license',
             'updates':'update','renewal':'renew','activation':'activate'}


def _models(text):
    # Keep model families with their numbers. Prices, dates and durations
    # should never compete with a product identifier.
    matches=re.findall(
        r'\b(artidiag|artilink|jumpsurge|tornado|bt|tb|js|tnj|t[\s-]?ninja|phoenix\s+lite)'
        r'[\s-]*(\d+)(?:[\s-]*(bt|pro|plus))?\b',_fold(text))
    return {(re.sub(r'[\s-]','',family),number,suffix) for family,number,suffix in matches}


def _terms(value):
    return {
        _EQUIVALENT.get(word,word) for word in re.findall(r'[^\W_]{2,}', _fold(value), flags=re.UNICODE)
        if word not in _STOP
    }


def _answer(answer, source_ids, needs_human, missing_information=None):
    return {
        'answer': answer[:2000],
        'steps': [],
        'source_ids': list(dict.fromkeys(source_ids))[:8],
        'needs_human': needs_human,
        'missing_information': missing_information or [],
    }


def grounded_extractive_answer(question, sources, language='en'):
    """Return a short answer made only from matched sentences in supplied sources."""
    sources = [source for source in (sources or []) if isinstance(source, dict) and source.get('id')]
    requested_language = language.split('-', 1)[0].lower()
    known_languages = [source for source in sources if source.get('language') in ('en', 'el')]
    matching_languages = [source for source in known_languages if source.get('language') == requested_language]
    language_neutral = [source for source in sources if source.get('language') not in ('en', 'el')]
    if matching_languages:
        sources = matching_languages + language_neutral
    elif known_languages:
        if language_neutral:
            sources = language_neutral
        else:
            source_ids = [known_languages[0]['id']]
            if requested_language == 'el':
                return _answer('Οι σχετικές εγκεκριμένες πληροφορίες είναι διαθέσιμες στα Αγγλικά, αλλά δεν υπάρχει επαληθευμένη ελληνική έκδοση. Επικοινωνήστε με την RTEQ για βοήθεια.',
                    source_ids, True, ['Χρειάζεται εγκεκριμένη πηγή στα Ελληνικά.'])
            return _answer('The relevant approved information is available in Greek, but no verified English version was found. Contact RTEQ for help.',
                source_ids, True, ['An approved source in English is needed.'])

    query_terms = _terms(question)
    candidates = []
    requested_models=_models(question)
    minimum_overlap = max(1, (len(query_terms) + 4) // 5)
    for source_index, source in enumerate(sources):
        source_text = unescape(re.sub(r'<[^>]*>', ' ', str(source.get('text') or '')))
        title_terms = _terms(source.get('title') or '')
        sentences = re.split(r'(?<=[.!?;])\s+|[\r\n]+', source_text)
        for sentence_index, sentence in enumerate(sentences):
            sentence = ' '.join(sentence.split()).strip(' •-*')
            if not sentence:
                continue
            if requested_models:
                specific=_models(sentence) or _models(source.get('title',''))
                if specific!=requested_models:
                    continue
            overlap = len(query_terms & _terms(sentence))
            if requested_models and overlap==0 and _models(sentence)==requested_models:
                # Handle 'ArtiDiag 800' vs 'ArtiDiag800' without letting
                # model-only overlap answer unrelated questions.
                if len(query_terms)<=2:overlap=1
            if overlap < minimum_overlap:
                continue
            score = overlap + 0.15 * len(query_terms & title_terms)
            candidates.append((score, -source_index, -sentence_index, source, sentence))

    candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    selected = []
    used_sentences = set()
    per_source = {}
    for _, _, _, source, sentence in candidates:
        source_id = source['id']
        normalized = sentence.casefold()
        if normalized in used_sentences or per_source.get(source_id, 0) >= 2:
            continue
        selected.append((source_id, sentence[:500]))
        used_sentences.add(normalized)
        per_source[source_id] = per_source.get(source_id, 0) + 1
        if len(selected) >= 3:
            break

    if selected:
        prefix = 'Με βάση τις εγκεκριμένες πληροφορίες της RTEQ: ' if requested_language == 'el' else 'Based on approved RTEQ information: '
        answer_text = prefix + ' '.join(sentence for _, sentence in selected)
        return _answer(answer_text, [source_id for source_id, _ in selected], False)

    if requested_language == 'el':
        answer_text = 'Οι εγκεκριμένες πληροφορίες δεν απαντούν άμεσα σε αυτή την ερώτηση. Δώστε περισσότερες λεπτομέρειες ή επικοινωνήστε με την RTEQ.'
        missing = ['Χρειάζονται πιο συγκεκριμένες εγκεκριμένες πληροφορίες.']
    else:
        answer_text = 'The approved information does not directly answer this question. Add more detail or contact RTEQ for help.'
        missing = ['More specific approved information is needed.']
    related_sources = [sources[0]['id']] if sources else []
    return _answer(answer_text, related_sources, True, missing)
