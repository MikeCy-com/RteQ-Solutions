import logging,secrets,asyncio
from logging_security import install_log_redaction
install_log_redaction()
from contextlib import asynccontextmanager
from fastapi import FastAPI,APIRouter,Request,HTTPException
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.middleware.cors import CORSMiddleware
from request_body_guard import RequestBodyGuard
from pymongo.errors import DuplicateKeyError
from core import db,client,ORIGIN,ALLOWED_ORIGINS,Result
from initialize import initialize
import customer_invites,registration_review
import auth,cms,crm,support,support_attachments,finance_files,accounting,storage,admin,editorial,seo,payments,remote_workflow,file_workflow,vies,profile,ai_data,ai_settings,ai_knowledge,ai_gateway,winols_bridge
import customer360,customer360_records,customer360_finance,customer360_documents
import customer360_notifications
import customer360_review
import customer360_mobile
import dealer_access_admin
import shop_catalog,shop_taxonomy,shop_presentation,shop_pricing,shop_promotions,shop_management,shop_inventory,shop_returns,shop_fulfilment,shop_licenses,operations
import sales,sales_quotes,sales_social,sales_partners,campaign_tracking
import pos
import pos_mobile_auth
import provider_settlements
import provider_payouts
import tuning_catalog
import email_outbox_ops
import shop_suppliers
import shop_media,shop_specifications
import shop_favorites
import shop_catalogue_import,shop_product_deletion
import outbox_worker
import ai_outbox_admin
import file_scan_worker
import file_scan_admin
import file_retention_admin
import loyalty
import partner_locations
import service_status
import operational_alerts,editor_workspace,workshop,shop_assistance,portal_business,portal_shop
import inbound_support
import mobile_push
import website_chat,notification_center,event_registration,event_automations,event_rescheduling,event_schedule_acceptance,delivery_settings,marketing_consent,marketing_readiness

@asynccontextmanager
async def lifespan(app):
    await initialize()
    await file_scan_worker.ensure_indexes()
    await support_attachments.ensure_indexes()
    payment_worker=asyncio.create_task(payments.payment_event_worker())
    report_export_worker=asyncio.create_task(admin.report_export_worker())
    account_email_worker=asyncio.create_task(auth.account_email_worker())
    event_automation_worker=asyncio.create_task(event_automations.run_event_automation_worker())
    event_reconciliation_worker=asyncio.create_task(event_rescheduling.run_event_reconciliation_worker())
    mobile_push_worker=asyncio.create_task(mobile_push.run_worker())
    ai_outbox_worker=asyncio.create_task(outbox_worker.run_ai_event_worker())
    file_scan_worker_task=asyncio.create_task(file_scan_worker.run_file_scan_worker())
    operational_alert_worker=asyncio.create_task(operational_alerts.run_monitor_worker())
    social_publication_worker=asyncio.create_task(sales_social.run_social_publication_worker())
    try:
        yield
    finally:
        for worker in (payment_worker,report_export_worker,account_email_worker,event_automation_worker,event_reconciliation_worker,mobile_push_worker,ai_outbox_worker,file_scan_worker_task,operational_alert_worker,social_publication_worker):worker.cancel()
        for worker in (payment_worker,report_export_worker,account_email_worker,event_automation_worker,event_reconciliation_worker,mobile_push_worker,ai_outbox_worker,file_scan_worker_task,operational_alert_worker,social_publication_worker):
            try:await worker
            except asyncio.CancelledError:pass
        client.close()

app=FastAPI(title='RTEQ OS API',version='0.1.0',lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
app.add_middleware(RequestBodyGuard)
app.add_middleware(CORSMiddleware,allow_origins=ALLOWED_ORIGINS,allow_credentials=True,allow_methods=['GET','POST','PUT','PATCH','DELETE','OPTIONS'],allow_headers=['Content-Type','X-CSRF-Token','Idempotency-Key','X-Request-ID'])

@app.middleware('http')
async def secure_request(request:Request,call_next):
    request.state.request_id=secrets.token_hex(12)
    response=await call_next(request)
    for key,value in {'X-Request-ID':request.state.request_id,'X-Content-Type-Options':'nosniff','Referrer-Policy':'strict-origin-when-cross-origin','X-Frame-Options':'DENY','Strict-Transport-Security':'max-age=31536000; includeSubDomains'}.items():response.headers[key]=value
    # Only immutable-by-ID, public media routes may opt into caching. All
    # private downloads, account responses and errors remain non-cacheable.
    public_media=request.method in ('GET','HEAD') and request.url.path.startswith('/api/v1/media/') and response.status_code in (200,304)
    if not public_media:
        response.headers['Cache-Control']='no-store'
    elif 'Cache-Control' not in response.headers:
        response.headers['Cache-Control']='public, max-age=3600'
    return response

def error_response(request,status,code,message):
    return JSONResponse(status_code=status,content={'error':{'code':code,'message':message,'request_id':getattr(request.state,'request_id','')}})

@app.exception_handler(HTTPException)
async def http_error(request,exc):
    if exc.status_code>=500:
        try:await operational_alerts.record_api_error()
        except Exception as metric_error:logging.warning('api_error_metric_write_failed error_type=%s',type(metric_error).__name__)
    detail=exc.detail if isinstance(exc.detail,dict) else {'code':'REQUEST_FAILED','message':str(exc.detail)}
    return error_response(request,exc.status_code,detail.get('code','REQUEST_FAILED'),detail.get('message','Request failed.'))

@app.exception_handler(RequestValidationError)
async def validation_error(request,exc):
    # Never serialize error input/ctx: authentication bodies contain secrets.
    issues=[{'field':'.'.join(str(x) for x in e['loc'] if x!='body'),'message':e['msg']} for e in exc.errors()]
    return JSONResponse(status_code=422,content={'error':{'code':'VALIDATION_ERROR','message':'Please check the highlighted fields.','details':issues,'request_id':getattr(request.state,'request_id','')}})

@app.exception_handler(DuplicateKeyError)
async def duplicate_error(request,exc):
    return error_response(request,409,'DUPLICATE_RECORD','A record with these details already exists.')

@app.exception_handler(Exception)
async def unexpected_error(request,exc):
    try:await operational_alerts.record_api_error()
    except Exception as metric_error:logging.warning('api_error_metric_write_failed error_type=%s',type(metric_error).__name__)
    logging.error('request_failed type=%s request_id=%s',type(exc).__name__,getattr(request.state,'request_id',''))
    return error_response(request,500,'INTERNAL_ERROR','The request could not be completed. Please try again.')

api=APIRouter(prefix='/api/v1')
for module in (auth,cms,crm,support,inbound_support,support_attachments,finance_files,accounting,storage,admin,editorial,seo,payments,remote_workflow,file_workflow,vies,profile,ai_data,ai_settings,ai_knowledge,ai_gateway,tuning_catalog,email_outbox_ops,ai_outbox_admin,file_scan_admin,file_retention_admin,loyalty,operational_alerts):api.include_router(module.router)
from account_activity import router as account_activity_router
api.include_router(account_activity_router)
from quality_report import router as quality_router
api.include_router(quality_router)
api.include_router(editor_workspace.router)
api.include_router(workshop.router)
api.include_router(shop_assistance.router)
api.include_router(portal_business.router)
api.include_router(portal_shop.router)
api.include_router(service_status.router)
api.include_router(event_registration.router)
api.include_router(customer_invites.router)
api.include_router(registration_review.router)
api.include_router(event_schedule_acceptance.router)
api.include_router(event_automations.router)
api.include_router(delivery_settings.router)
api.include_router(marketing_consent.router)
api.include_router(marketing_readiness.router)
api.include_router(dealer_access_admin.router)
for module in (customer360,customer360_records,customer360_finance,customer360_documents):api.include_router(module.router)
api.include_router(customer360_notifications.router)
api.include_router(mobile_push.router)
api.include_router(customer360_review.router)
api.include_router(customer360_mobile.router)
for module in (shop_catalog,shop_taxonomy,shop_presentation,shop_pricing,shop_promotions,shop_management,shop_inventory,shop_returns,shop_fulfilment,shop_licenses,shop_suppliers,shop_favorites,shop_media,shop_specifications,shop_catalogue_import,shop_product_deletion,operations,winols_bridge):api.include_router(module.router)
api.include_router(shop_fulfilment.customer_router)
api.include_router(sales.router)
api.include_router(sales_quotes.router)
api.include_router(sales_social.router)
api.include_router(sales_partners.router)
api.include_router(campaign_tracking.router)
api.include_router(pos.router)
api.include_router(pos_mobile_auth.router)
api.include_router(provider_settlements.router)
api.include_router(provider_payouts.router)
api.include_router(partner_locations.router)
api.include_router(website_chat.router)
api.include_router(notification_center.router)
app.include_router(api)
app.include_router(payments.webhook_router)
app.include_router(inbound_support.webhook_router)

@app.get('/api/health',response_model=Result)
async def health():
    await db.command('ping')
    return {'status':'ok','service':'rteq-os','release_approved':False}

