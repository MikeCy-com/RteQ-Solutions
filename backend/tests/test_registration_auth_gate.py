"""Server auth denies service access to every new unapproved website account."""
import os,pytest
from fastapi import HTTPException
os.environ.setdefault('MONGO_URL','mongodb://127.0.0.1:27017')
os.environ.setdefault('DB_NAME','rteq_registration_auth_gate_tests')
os.environ.setdefault('APP_ORIGIN','http://localhost')
os.environ.setdefault('ENCRYPTION_KEY','AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
import auth

@pytest.mark.parametrize('state',['pending','rejected'])
@pytest.mark.parametrize('path',[
 '/api/v1/operations','/api/v1/shop/checkout','/api/v1/shop/customer/orders',
 '/api/v1/conversations','/api/v1/file-orders','/api/v1/auth/business-account'
])
def test_unapproved_website_account_cannot_use_customer_services(state,path):
 with pytest.raises(HTTPException) as ex:
  auth.enforce_registration_approval({'registration_source':'website',
   'registration_review_state':state},path)
 assert ex.value.status_code==403

@pytest.mark.parametrize('path',[
 '/api/v1/auth/me','/api/v1/auth/mobile/me','/api/v1/auth/session',
 '/api/v1/auth/logout','/api/v1/auth/mobile/logout'
])
def test_pending_signup_can_check_status_and_sign_out(path):
 auth.enforce_registration_approval({'registration_source':'website',
   'registration_review_state':'pending'},path)

def test_approved_and_legacy_customers_remain_unrestricted_by_new_gate():
 for user in ({'registration_source':'website','registration_review_state':'approved'},
              {'registration_source':None,'registration_review_state':None}):
  auth.enforce_registration_approval(user,'/api/v1/shop/checkout')
