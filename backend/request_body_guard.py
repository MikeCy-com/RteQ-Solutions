"""Bound request bodies before FastAPI/Starlette parses JSON or multipart."""
import asyncio
import re
import secrets

from starlette.responses import JSONResponse

MIB=1024*1024
DEFAULT_LIMIT=8*MIB
AUTH_LIMIT=64*1024
PAYMENT_WEBHOOK_LIMIT=1_000_000
INBOUND_LIMIT=256*1024
UPLOAD_ROUTES=(
    (re.compile(r'/api/v1/file-orders/[^/]+/upload'),22*MIB),
    (re.compile(r'/api/v1/support/tickets/[^/]+/attachments'),22*MIB),
    (re.compile(r'/api/v1/customers/[^/]+/360/documents'),22*MIB),
    (re.compile(r'/api/v1/(?:cms|shop)/media'),12*MIB),
    (re.compile(r'/api/v1/auth/profile/avatar'),6*MIB),
    (re.compile(r'/api/v1/shop/import/(?:products|catalogue)/preview'),3*MIB),
)


def request_limit(path,content_type):
    if path in ('/api/stripe/webhook','/api/revolut/webhook'):
        return PAYMENT_WEBHOOK_LIMIT
    if path=='/webhooks/inbound-support':
        return INBOUND_LIMIT
    if content_type=='multipart/form-data':
        for pattern,limit in UPLOAD_ROUTES:
            if pattern.fullmatch(path):return limit
        return 0
    if path.startswith('/api/v1/auth/'):
        return AUTH_LIMIT
    return DEFAULT_LIMIT


class RequestBodyGuard:
    """Bound in-flight body memory, reject oversized/slow bodies, preserve raw bytes.

    Per-process limits complement, not replace, reverse proxy ingress limits.
    Never trust caller-supplied forwarded IP headers here.
    """
    def __init__(self,app,upload_slots=4,regular_slots=16,read_timeout=90):
        self.app=app
        self.upload_slots=upload_slots
        self.regular_slots=regular_slots
        self.read_timeout=read_timeout
        self.uploads=0
        self.regular=0

    async def __call__(self,scope,receive,send):
        if scope['type']!='http':
            return await self.app(scope,receive,send)
        headers=scope.get('headers',[])
        path=scope.get('path','').rstrip('/') or '/'
        lengths=[v for k,v in headers if k.lower()==b'content-length']
        transfer=[v for k,v in headers if k.lower()==b'transfer-encoding']
        encodings=[v.strip().lower() for k,v in headers if k.lower()==b'content-encoding']
        content_type=next((v.decode('latin-1').split(';',1)[0].strip().lower()
                           for k,v in headers if k.lower()==b'content-type'),'')
        multipart=content_type=='multipart/form-data'
        limit=request_limit(path,content_type)
        async def reject(status,code,message,retry=False):
            rid=scope.get('state',{}).get('request_id') or secrets.token_hex(12)
            response=JSONResponse({'error':{'code':code,'message':message,'request_id':rid}},
                status_code=status,headers={'Cache-Control':'no-store','X-Request-ID':rid,
                **({'Retry-After':'5'} if retry else {})})
            await response(scope,receive,send)
        if len(lengths)>1 or (lengths and transfer):
            return await reject(400,'INVALID_REQUEST','Invalid request framing.')
        declared=None
        if lengths:
            raw=lengths[0]
            if len(raw)>18 or not raw.isdigit():
                return await reject(400,'INVALID_REQUEST','Invalid request length.')
            declared=int(raw)
        if any(v!=b'identity' for v in encodings):
            return await reject(415,'CONTENT_ENCODING_UNSUPPORTED','Compressed request bodies are not accepted.')
        if multipart and not limit:
            return await reject(415,'UPLOAD_ROUTE_UNSUPPORTED','This endpoint does not accept file uploads.')
        if declared is not None and declared>limit:
            return await reject(413,'REQUEST_TOO_LARGE','Request exceeds the permitted size.')
        # Normal bodyless reads do not occupy upload or write slots.
        if scope.get('method') in ('GET','HEAD','OPTIONS') and not declared and not transfer:
            return await self.app(scope,receive,send)
        attr='uploads' if multipart else 'regular'
        slots=self.upload_slots if multipart else self.regular_slots
        if getattr(self,attr)>=slots:
            return await reject(503,'REQUEST_CAPACITY','Server is busy. Please retry shortly.',True)
        setattr(self,attr,getattr(self,attr)+1)
        try:
            body=bytearray()
            async def collect():
                while True:
                    message=await receive()
                    if message['type']=='http.disconnect':return 'disconnected'
                    if message['type']!='http.request':return 'invalid'
                    chunk=message.get('body',b'')
                    if len(chunk)>limit-len(body):return 'oversize'
                    body.extend(chunk)
                    if not message.get('more_body',False):return 'complete'
            try:
                state=await asyncio.wait_for(collect(),timeout=self.read_timeout)
            except asyncio.TimeoutError:
                return await reject(408,'REQUEST_TIMEOUT','Request upload timed out.')
            if state=='disconnected':return
            if state=='oversize':
                return await reject(413,'REQUEST_TOO_LARGE','Request exceeds the permitted size.')
            if state!='complete' or (declared is not None and declared!=len(body)):
                return await reject(400,'INVALID_REQUEST','Invalid request framing.')
            payload=bytes(body)
            del body
            replayed=False
            async def replay():
                nonlocal replayed,payload
                if not replayed:
                    replayed=True
                    result={'type':'http.request','body':payload,'more_body':False}
                    payload=b''
                    return result
                return await receive()
            await self.app(scope,replay,send)
        finally:
            setattr(self,attr,getattr(self,attr)-1)
