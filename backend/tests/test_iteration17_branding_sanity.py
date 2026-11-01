# Iteration 17: branding/normalisation task backend sanity (public config, payment link 404, module compile)
import os, uuid, py_compile, pytest, requests, pyotp

def _base():
    url = os.environ.get('REACT_APP_BACKEND_URL')
    if not url:
        for line in open('/app/frontend/.env'):
            if line.startswith('REACT_APP_BACKEND_URL='):
                url = line.split('=', 1)[1].strip()
    return url.rstrip('/')

BASE = _base()
API = BASE + '/api/v1'
EMAIL, PASSWORD, SECRET = 'qa.ui.admin@example.com', 'QaUiAdmin!2026Strong', 'JBSWY3DPEHPK3PXPQAUIADMINSTRONGK'


@pytest.fixture(scope='module')
def staff():
    s = requests.Session()
    s.headers.update({'Origin': BASE})
    r = s.post(API + '/auth/login', json={'email': EMAIL, 'password': PASSWORD})
    if r.status_code != 200:
        pytest.skip(f'login failed {r.status_code} {r.text[:200]}')
    data = r.json()
    if data.get('mfa_required'):
        r = s.post(API + '/auth/mfa', json={'challenge': data['challenge'], 'code': pyotp.TOTP(SECRET).now()})
        assert r.status_code == 200, r.text
        data = r.json()
    s.headers.update({'X-CSRF-Token': data['csrf']})
    return s


# Public config
def test_public_config():
    r = requests.get(API + '/public/config')
    assert r.status_code == 200
    assert isinstance(r.json(), dict)


# Module compile sanity
@pytest.mark.parametrize('mod', ['payments.py', 'customer360_records.py'])
def test_modules_compile(mod):
    py_compile.compile('/app/backend/' + mod, doraise=True)


# Session works
def test_session_me(staff):
    r = staff.get(API + '/auth/me')
    assert r.status_code == 200
    assert r.json()['user']['email'] == EMAIL


# Payment link on nonexistent invoice -> JSON 404, not 500
def test_payment_link_missing_invoice(staff):
    r = staff.post(API + f'/finance/accounting/invoices/{uuid.uuid4()}/payment-links', json={},
                   headers={'Idempotency-Key': 'qa-' + uuid.uuid4().hex[:16]})
    assert r.status_code == 404, r.text
    assert 'INVOICE_NOT_FOUND' in r.text


def test_payment_links_list_missing_invoice(staff):
    r = staff.get(API + f'/finance/accounting/invoices/{uuid.uuid4()}/payment-links')
    assert r.status_code < 500, r.text


# Staff visiting portal notifications: frontend must not call; backend returns 403 for staff (documented)
def test_portal_notifications_staff(staff):
    r = staff.get(API + '/portal/notifications')
    print('portal notifications as staff:', r.status_code)
    assert r.status_code < 500
