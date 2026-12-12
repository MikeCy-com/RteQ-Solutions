import re,unicodedata

def redact(text):
    text=str(text or '')[:24000]
    patterns=[r'(?i)[#?&](?:token|access_token|invite_token)=[^&\s#]+',
        r'\b(?:gh[pousr]_|github_pat_)[a-zA-Z0-9_]{12,}\b',
        r'\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]+',r'\bsk-[A-Za-z0-9_-]{12,}',r'\bwhsec_[A-Za-z0-9]+',
        r'\bAIza[A-Za-z0-9_-]{20,}\b',r'\b(?:pi|seti)_[A-Za-z0-9]+_secret_[A-Za-z0-9]+\b',r'\b(?:tok|pm|src)_[A-Za-z0-9]{16,}\b',
        r'(?is)-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----',
        r'(?i)\b(?:password|passwd|otp|one.time.code|api.key|access.token|secret)\s*[:=]\s*[^\s,;]{3,}',
        r'(?i)\b(?:password|passwd|otp|one.time.code|verification.code|authenticator.code|api.key|access.token)\s+is\s+[^\s,;]{3,}',
        r'\b(?:\d[ -]?){13,19}\b',r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b']
    for p in patterns:text=re.sub(p,'[redacted]',text)
    return text

STOP={'the','and','a','an','is','are','to','of','in','for','my','me','i','it','how','what','can','with','this','that','please','μου','το','τα','τη','την','τι','να','και','για','πως','που','με','στο','στη','δεν','ειναι','εχω','ο','η'}
SYNONYMS={'activate':['activation','ενεργοποιηση'],'activation':['activate','ενεργοποιηση'],'ενεργοποιηση':['activate','activation'],
 'license':['licence','αδεια','entitlement'],'licence':['license','αδεια'],'αδεια':['license','licence','entitlement'],
 'expired':['expiry','renewal','ληξη'],'ληξη':['expired','expiry','renewal'],'renew':['renewal','ανανεωση'],'ανανεωση':['renew','renewal'],
 'update':['updates','ενημερωση'],'ενημερωση':['update','updates'],'file':['αρχειο'],'αρχειο':['file'],'wallet':['tokens','πορτοφολι']}

def terms(text,expand=False):
    text=''.join(c for c in unicodedata.normalize('NFKD',str(text).lower()) if not unicodedata.combining(c))
    words=[w for w in re.findall(r'[a-z0-9α-ω]+',text) if len(w)>1 and w not in STOP]
    if expand:
        # Search older chunks regardless of whether a catalogue model was spaced.
        variants=[]
        for left,right in zip(words,words[1:]):
            if left.isalpha() and right.isdigit():
                variants.append(left+right)
        for word in words:
            match=re.fullmatch(r'([a-z]+)([0-9]{2,})',word)
            if match:variants.extend(match.groups())
        words=words+variants+[x for w in words for x in SYNONYMS.get(w,[])]
    return words[:120]