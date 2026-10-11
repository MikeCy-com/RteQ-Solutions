"""Versioned connector contracts. Reserved operations fail closed; they are not mock modules."""
from core import permissions,require,fail

CONNECTORS=[
 {'id':'knowledge','version':'1.0','state':'implemented','read':['search_approved','read_citation'],'write':[],
  'permissions':['ai.use'],'events':['knowledge.approved','knowledge.updated','knowledge.withdrawn']},
 {'id':'crm','version':'1.0','state':'implemented','read':['verified_customer','verified_tools','verified_licenses','verified_vehicles','readiness'],'write':[],
  'permissions':['customer.read'],'events':['customer.created','customer.updated','tools.updated','devices.updated','vehicles.updated','licenses.updated','verification.changed'],
  'reserved_write':['create_note','create_task']},
 {'id':'support','version':'1.0','state':'implemented','read':['ticket_status'],'write':['create_ticket_with_customer_confirmation'],
  'permissions':['support.read','support.write'],'events':['support.ticket.created','support.ticket.updated','support.ticket.assigned'],
  'reserved_write':['assign_technician','close_ticket','update_status']},
 {'id':'accounting','version':'1.0','state':'partial','read':['reconciled_wallet_balance'],'write':[],
  'permissions':['finance.read'],'events':['payment.confirmed','invoice.issued','wallet.credited','wallet.low_balance'],
  'reserved_read':['invoice','payments','admin_financial_insights'],'prohibited_write':['credit_wallet','refund','change_payment','issue_invoice']},
 {'id':'file_services','version':'1.0','state':'partial','read':['order_status'],'write':[],
  'permissions':['file.read'],'events':['file_order.created','file_order.completed'],'reserved_write':['create_order_with_confirmation'],
  'prohibited_write':['modify_tuning_file','capture_tokens','deliver_file']},
 {'id':'website','version':'1.0','state':'partial','read':['approved_catalogue'],'write':[],
  'permissions':['ai.use'],'events':['catalogue.published','catalogue.withdrawn']},
 {'id':'marketing','version':'1.0','state':'partial','read':['effective_marketing_permissions'],'write':[],
  'permissions':['customer.read'],'events':['consent.updated','dealer.contract_expired'],'reserved_read':['campaign_results'],
  'prohibited_write':['launch_campaign','grant_marketing_consent']},
 {'id':'communication','version':'1.0','state':'reserved','read':[],'write':[],'permissions':['message.read'],
  'events':['communication.received'],'reserved_read':['permitted_messages'],'reserved_write':['create_draft','create_notification']},
 {'id':'teamviewer','version':'1.0','state':'reserved','read':[],'write':[],'permissions':['remote.manage'],
  'events':['remote.requested','remote.consent_granted','remote.revoked'],'reserved_read':['device_state','permission_state'],
  'reserved_write':['request_access','notify_technician'],'prohibited_write':['start_unattended_session','grant_os_permission']},
 {'id':'inventory','version':'1.0','state':'reserved','read':[],'write':[],'permissions':[], 'events':[],'reserved_read':['stock_availability']},
 {'id':'hr','version':'1.0','state':'reserved','read':[],'write':[],'permissions':[], 'events':[],'reserved_read':['approved_skill_availability']},
 {'id':'future','version':'1.0','state':'reserved','read':[],'write':[],'permissions':[], 'events':[]},
]

def describe():return CONNECTORS
async def authorize_operation(user,connector,operation,write=False):
    await require(user,'ai.use')
    item=next((c for c in CONNECTORS if c['id']==connector),None)
    if not item:fail(404,'CONNECTOR_NOT_FOUND','Connector not found.')
    if operation not in item['write' if write else 'read']:fail(501,'CONNECTOR_OPERATION_UNAVAILABLE','This connector operation is not implemented or permitted.')
    if write and (connector!='support' or operation!='create_ticket_with_customer_confirmation'):
        fail(403,'AI_ACTION_FORBIDDEN','This AI phase cannot perform that action.')
    return item