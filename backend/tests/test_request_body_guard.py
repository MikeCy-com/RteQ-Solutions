"""ASGI request boundary checks without MongoDB or external services."""
import asyncio
import json
import pytest
from request_body_guard import RequestBodyGuard, request_limit, MIB

async def exercise(headers=(), chunks=(b'hello',), path='/api/v1/auth/login', method='POST',
                   guard=None, timeout=1, disconnect=False):
    sent=[]
    received=[]
    calls=[]
    async def downstream(scope,receive,send):
        calls.append(True)
        if method=='POST':
            received.append((await receive())['body'])
        await send({'type':'http.response.start','status':200,'headers':[]})
        await send({'type':'http.response.body','body':b'ok'})
    if guard is None:guard=RequestBodyGuard(downstream,read_timeout=timeout)
    queue=[{'type':'http.request','body':chunk,'more_body':i<len(chunks)-1 or disconnect}
           for i,chunk in enumerate(chunks)]
    if disconnect:queue.append({'type':'http.disconnect'})
    async def receive():return queue.pop(0)
    async def send(message):sent.append(message)
    await guard({'type':'http','method':method,'path':path,'headers':list(headers)},receive,send)
    return sent,received,calls

def status(sent):return sent[0]['status']

def test_exact_raw_body_is_preserved_for_webhook_signatures():
    data=b'{"id":"evt_test", "value": 7}'
    sent,received,calls=asyncio.run(exercise(
        [(b'content-length',str(len(data)).encode())],(data[:7],data[7:]),'/api/stripe/webhook'))
    assert status(sent)==200 and received==[data] and calls==[True]

@pytest.mark.parametrize('headers',[
    [(b'content-length',b'65537')],
    [(b'content-length',b'65536'),(b'content-length',b'65536')],
    [(b'content-length',b'1'),(b'transfer-encoding',b'chunked')],
    [(b'content-length',b'-1')],
])
def test_bad_or_excessive_length_never_reaches_application(headers):
    sent,received,calls=asyncio.run(exercise(headers))
    assert status(sent) in (400,413) and not calls and not received

def test_chunked_body_cannot_bypass_limit():
    sent,_,calls=asyncio.run(exercise(chunks=(b'a'*32768,b'b'*32769)))
    assert status(sent)==413 and not calls
    assert json.loads(sent[1]['body'])['error']['code']=='REQUEST_TOO_LARGE'

def test_declared_length_mismatch_is_rejected():
    sent,_,calls=asyncio.run(exercise([(b'content-length',b'4')]))
    assert status(sent)==400 and not calls

def test_unknown_multipart_route_and_compression_rejected():
    for headers,expected in [([(b'content-type',b'multipart/form-data; boundary=x')],415),
                             ([(b'content-encoding',b'gzip')],415)]:
        sent,_,calls=asyncio.run(exercise(headers))
        assert status(sent)==expected and not calls

def test_route_limits_allow_existing_upload_sizes():
    assert request_limit('/api/v1/file-orders/abc/upload','multipart/form-data')==22*MIB
    assert request_limit('/api/v1/shop/media','multipart/form-data')==12*MIB
    assert request_limit('/api/v1/shop/import/products/preview','multipart/form-data')==3*MIB
    assert request_limit('/api/v1/auth/profile/avatar','multipart/form-data')==6*MIB
    assert request_limit('/webhooks/inbound-support','application/json')==256*1024

def test_disconnected_body_does_not_reach_application():
    sent,_,calls=asyncio.run(exercise(disconnect=True))
    assert not sent and not calls

def test_timeout_and_capacity_release():
    async def scenario():
        async def downstream(*args):raise AssertionError('must not execute')
        guard=RequestBodyGuard(downstream,regular_slots=1,read_timeout=0.01)
        scope={'type':'http','method':'POST','path':'/api/v1/auth/login','headers':[]}
        sent=[]
        async def send(message):sent.append(message)
        async def slow():
            await asyncio.sleep(1)
        task=asyncio.create_task(guard(scope,slow,send))
        await asyncio.sleep(0)
        other=[]
        async def send_other(message):other.append(message)
        await guard(scope,slow,send_other)
        assert status(other)==503
        await task
        assert status(sent)==408 and guard.regular==0
    asyncio.run(scenario())
