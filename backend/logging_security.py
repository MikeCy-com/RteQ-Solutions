import logging
import re

_SENSITIVE_NAMES = {
    'password', 'passwd', 'pwd', 'otp', 'totp', 'mfa_code', 'verification_code',
    'recovery_code', 'token', 'access_token', 'refresh_token', 'id_token', 'auth_token',
    'session_token', 'token_hash', 'api_key', 'client_secret', 'secret', 'secret_key', 'mfa_secret',
    'signing_secret', 'recovery_codes', 'authorization',
    'proxy_authorization', 'cookie', 'set_cookie', 'payment_token', 'provider_token',
    'webhook_secret', 'card_number', 'pan', 'cvv', 'cvc', 'credentials', 'private_key',
}
_NORMALIZED_SENSITIVE_NAMES = {re.sub(r'[^a-z0-9]', '', name) for name in _SENSITIVE_NAMES}

def _flexible_key(name):
    return r'[_-]?'.join(re.escape(part) for part in name.split('_'))

_KEY_PATTERN = '|'.join(sorted((_flexible_key(name) for name in _SENSITIVE_NAMES), key=len, reverse=True))
_AUTH_HEADER = re.compile(r'(?i)\b(?:authorization|proxy-authorization)\s*[:=]\s*(?:(?:bearer|basic)\s+)?[^\s,;&]+')
_AUTH_SCHEME = re.compile(r'(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/-]+=*')
_KEY_VALUE = re.compile(
    rf"(?ix)(?P<quote>['\"]?)(?P<key>{_KEY_PATTERN})(?P=quote)(?P<separator>\s*[:=]\s*)(?P<value>\"[^\"]*\"|'[^']*'|[^\s,;&]+)"
)
_JWT = re.compile(r'\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\b')
_PROVIDER_TOKEN = re.compile(r'(?i)\b(?:sk-(?:proj-|ant-)?[A-Za-z0-9_-]{12,}|sk_(?:live|test)_[A-Za-z0-9]{8,}|whsec_[A-Za-z0-9]{8,}|gh[pousr]_[A-Za-z0-9]{12,}|AKIA[0-9A-Z]{16})\b')


def is_sensitive_name(name):
    return re.sub(r'[^a-z0-9]', '', str(name).lower()) in _NORMALIZED_SENSITIVE_NAMES


def _authorization_replacement(value):
    match = re.match(r'(?is)(.*?\b(?:authorization|proxy-authorization)\s*[:=]\s*)', value)
    return (match.group(1) if match else '') + '[REDACTED]'


def _replace_key_value(match):
    original = match.group('value')
    replacement = f'{original[0]}[REDACTED]{original[0]}' if original.startswith(('\"', "'")) else '[REDACTED]'
    return f"{match.group('quote')}{match.group('key')}{match.group('quote')}{match.group('separator')}{replacement}"


def redact_text(value):
    if not isinstance(value, str):
        return value
    text = _AUTH_HEADER.sub(lambda match: _authorization_replacement(match.group(0)), value)
    text = _KEY_VALUE.sub(_replace_key_value, text)
    text = _AUTH_SCHEME.sub('[REDACTED]', text)
    text = _JWT.sub('[REDACTED]', text)
    return _PROVIDER_TOKEN.sub('[REDACTED]', text)


def _redact_value(value, field_name=''):
    if is_sensitive_name(field_name):
        return '[REDACTED]'
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {key: _redact_value(item, key) for key, item in value.items()}
    if isinstance(value, tuple):
        return tuple(_redact_value(item) for item in value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    return value


def _redact_record(record):
    # Uvicorn's AccessFormatter unpacks this tuple before rendering its message.
    # Flattening it, as for ordinary application logs, breaks every access log.
    access_record = (record.name == 'uvicorn.access' and isinstance(record.args, tuple)
        and len(record.args) == 5 and record.msg == '%s - "%s %s HTTP/%s" %d')
    if access_record:
        record.args = _redact_value(record.args)
    else:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = '[LOG_MESSAGE_REDACTED]'
        record.msg = redact_text(rendered)
        record.args = ()
    if record.exc_info:
        try:
            record.exc_text = redact_text(logging.Formatter().formatException(record.exc_info))
        except Exception:
            record.exc_text = '[REDACTED_EXCEPTION]'
        record.exc_info = None
    if record.stack_info:
        record.stack_info = redact_text(record.stack_info)
    for name, value in tuple(record.__dict__.items()):
        if name not in {'msg', 'args', 'exc_info', 'exc_text', 'stack_info'}:
            record.__dict__[name] = _redact_value(value, name)
    return record


class RedactionFilter(logging.Filter):
    def filter(self, record):
        _redact_record(record)
        return True


def _redacting_factory(original_factory):
    def factory(*args, **kwargs):
        return _redact_record(original_factory(*args, **kwargs))
    factory._rteq_log_redaction = True
    return factory


def install_log_redaction():
    # Install message redaction and filters on configured application handlers.
    current = logging.getLogRecordFactory()
    if not getattr(current, '_rteq_log_redaction', False):
        logging.setLogRecordFactory(_redacting_factory(current))
    root = logging.getLogger()
    redactor = next((item for item in root.filters if isinstance(item, RedactionFilter)), None)
    if redactor is None:
        redactor = RedactionFilter()
        root.addFilter(redactor)
    for handler in root.handlers:
        if not any(isinstance(item, RedactionFilter) for item in handler.filters):
            handler.addFilter(redactor)
    if logging.lastResort and not any(isinstance(item, RedactionFilter) for item in logging.lastResort.filters):
        logging.lastResort.addFilter(redactor)
