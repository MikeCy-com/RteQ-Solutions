"""Automated redaction checks for log records and logging call sites."""
import ast
import logging
from pathlib import Path

import logging_security


def test_uvicorn_access_formatter_keeps_its_structured_arguments_and_redacts_query_secrets():
    from uvicorn.logging import AccessFormatter
    record = logging.LogRecord('uvicorn.access', logging.INFO, '', 1,
        '%s - "%s %s HTTP/%s" %d',
        ('127.0.0.1:1234', 'GET', '/api/check?token=secret-access-value&safe=yes', '1.1', 200), None)
    redactor = logging_security.RedactionFilter()
    redactor.filter(record)
    redactor.filter(record)  # Factory and handler filters may both see the record.
    assert len(record.args) == 5
    output = AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False).format(record)
    assert 'secret-access-value' not in output
    assert 'token=[REDACTED]&safe=yes' in output
    assert 'GET /api/check' in output
    assert '200 OK' in output


def test_installed_log_factory_works_with_actual_uvicorn_access_handler():
    from io import StringIO
    from uvicorn.logging import AccessFormatter
    previous = logging.getLogRecordFactory()
    logger = logging.getLogger('uvicorn.access')
    previous_handlers, previous_level, previous_propagate = logger.handlers, logger.level, logger.propagate
    output = StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False))
    try:
        logging.setLogRecordFactory(logging_security._redacting_factory(previous))
        logger.handlers, logger.propagate, logger.level = [handler], False, logging.INFO
        logger.info('%s - "%s %s HTTP/%s" %d', '127.0.0.1:42', 'GET', '/api/health', '1.1', 200)
        assert 'GET /api/health HTTP/1.1' in output.getvalue()
        assert '200 OK' in output.getvalue()
    finally:
        logging.setLogRecordFactory(previous)
        logger.handlers, logger.level, logger.propagate = previous_handlers, previous_level, previous_propagate

BACKEND = Path(__file__).resolve().parents[1]
LOG_METHODS = {'debug', 'info', 'warning', 'error', 'exception', 'critical', 'log'}
SENSITIVE_REFERENCES = {
    'password', 'passwd', 'pwd', 'otp', 'totp', 'mfa_code', 'verification_code',
    'recovery_code', 'token', 'access_token', 'refresh_token', 'id_token', 'auth_token',
    'session_token', 'token_hash', 'api_key', 'client_secret', 'secret', 'secret_key', 'mfa_secret',
    'signing_secret', 'recovery_codes', 'authorization',
    'proxy_authorization', 'cookie', 'set_cookie', 'payment_token', 'provider_token',
    'webhook_secret', 'card_number', 'pan', 'cvv', 'cvc', 'credentials', 'private_key',
    'body', 'payload',
}


def test_log_records_redact_credentials_from_messages_exceptions_and_extra_fields(caplog):
    logging_security.install_log_redaction()
    logger = logging.getLogger('rteq.redaction.test')
    password = 'password-value-for-test'
    otp = 'otp-value-for-test'
    bearer = 'bearer-value-for-test'
    jwt = 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ0ZXN0In0.signature-test-value'
    api_key = 'sk-proj-provider-secret-value-123456'
    refresh = 'refresh-token-value-for-test'

    with caplog.at_level(logging.WARNING, logger='rteq.redaction.test'):
        logger.warning('login rejected password=%s otp=%s', password, otp)
        logger.warning('Authorization: Bearer %s', bearer)
        logger.warning('session %s', jwt)
        logger.warning('payload=%s', '{"refresh-token":"' + refresh + '","safe":true}')
        logger.warning('provider configured', extra={'api_key': api_key})
        try:
            raise RuntimeError(f'client_secret={password}')
        except RuntimeError:
            logger.exception('provider operation failed')

    assert password not in caplog.text
    assert otp not in caplog.text
    assert bearer not in caplog.text
    assert jwt not in caplog.text
    assert api_key not in caplog.text
    assert refresh not in caplog.text
    assert '\"refresh-token\":\"[REDACTED]\"' in caplog.text
    assert '[REDACTED]' in caplog.text
    assert caplog.records[4].api_key == '[REDACTED]'


def _sensitive_references(node):
    found = []
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and child.id.lower() in SENSITIVE_REFERENCES:
            found.append(child.id)
        elif isinstance(child, ast.Attribute) and child.attr.lower() in SENSITIVE_REFERENCES:
            found.append(child.attr)
        elif isinstance(child, ast.Dict):
            for key in child.keys:
                if isinstance(key, ast.Constant) and isinstance(key.value, str) and key.value.lower() in SENSITIVE_REFERENCES:
                    found.append(key.value)
    return found


def test_application_logging_calls_do_not_pass_sensitive_values_directly():
    failures = []
    for path in BACKEND.rglob('*.py'):
        if 'tests' in path.parts or '__pycache__' in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        except (OSError, UnicodeError, SyntaxError) as error:
            failures.append(f'{path}: cannot scan source ({type(error).__name__})')
            continue
        for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call)):
            func = call.func
            if not isinstance(func, ast.Attribute) or func.attr not in LOG_METHODS:
                continue
            if not isinstance(func.value, ast.Name) or func.value.id not in {'logging', 'logger'}:
                continue
            values = list(call.args[1:]) + [keyword.value for keyword in call.keywords]
            if call.args and not (isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str)):
                values.append(call.args[0])
            references = sorted(set(ref for value in values for ref in _sensitive_references(value)))
            if references:
                failures.append(f'{path.relative_to(BACKEND)}:{call.lineno}: {", ".join(references)}')
    assert failures == [], 'Sensitive values referenced in log calls:\\n' + '\\n'.join(failures)
