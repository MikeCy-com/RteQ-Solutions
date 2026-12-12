"""Native HTTP protocols only. No universal-key fallback or provider SDK dependency."""
import asyncio,ipaddress,json,socket
from dataclasses import dataclass
from urllib.parse import urlsplit,quote
import httpx

class ProviderFailure(Exception):
    def __init__(self,code='PROVIDER_UNAVAILABLE',status=None):self.code=code;self.status=status;super().__init__(code)

@dataclass
class Delta:
    text:str=''
    usage:dict|None=None
    done:bool=False

async def validate_destination(base_url):
    try:p=urlsplit(base_url);port=p.port
    except ValueError:raise ProviderFailure('UNSAFE_PROVIDER_URL')
    if p.scheme!='https' or not p.hostname or p.username or p.password or p.query or p.fragment or port not in (None,443):raise ProviderFailure('UNSAFE_PROVIDER_URL')
    host=p.hostname.lower()
    if host in ('localhost','metadata.google.internal') or host.endswith(('.local','.internal','.localhost')):raise ProviderFailure('UNSAFE_PROVIDER_URL')
    try:records=await asyncio.to_thread(socket.getaddrinfo,host,443,type=socket.SOCK_STREAM)
    except OSError:raise ProviderFailure('PROVIDER_DNS_FAILED')
    if not records or any(not ipaddress.ip_address(r[4][0]).is_global for r in records):raise ProviderFailure('UNSAFE_PROVIDER_URL')
    return base_url.rstrip('/')

def headers(protocol,key):
    if protocol not in ('openai','anthropic','gemini','compatible'):raise ProviderFailure('UNSUPPORTED_PROVIDER_PROTOCOL')
    h={'Content-Type':'application/json','Accept':'text/event-stream'}
    if protocol=='anthropic':h.update({'x-api-key':key,'anthropic-version':'2023-06-01'})
    elif protocol=='gemini':h['x-goog-api-key']=key
    else:h['Authorization']='Bearer '+key
    return h

async def validate_credentials(config,key):
    base=await validate_destination(config['base_url']);protocol=config['protocol'];model=config['model']
    path='/models' if protocol=='compatible' else '/models/'+quote(model,safe='')
    h=headers(protocol,key);h['Accept']='application/json'
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15,connect=5),follow_redirects=False,trust_env=False) as client:
            async with client.stream('GET',base+path,headers=h) as r:
                if r.status_code!=200:raise ProviderFailure('PROVIDER_AUTH_OR_MODEL_FAILED',r.status_code)
                raw=bytearray()
                async for chunk in r.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw)>500000:raise ProviderFailure('PROVIDER_RESPONSE_TOO_LARGE')
        data=json.loads(raw)
        if not isinstance(data,dict):raise ProviderFailure('INVALID_PROVIDER_RESPONSE')
        if protocol=='compatible':
            models=data.get('data')
            if not isinstance(models,list):raise ProviderFailure('INVALID_PROVIDER_RESPONSE')
            if not any(isinstance(x,dict) and x.get('id')==model for x in models):raise ProviderFailure('MODEL_NOT_AVAILABLE')
        elif not data.get('id',data.get('name')):raise ProviderFailure('INVALID_PROVIDER_RESPONSE')
        if protocol=='gemini' and (not isinstance(data.get('supportedGenerationMethods'),list) or 'generateContent' not in data['supportedGenerationMethods']):raise ProviderFailure('MODEL_NOT_GENERATIVE')
        return True
    except (httpx.HTTPError,ValueError):raise ProviderFailure('PROVIDER_UNAVAILABLE')

def request_spec(config,key,system,prompt,schema,max_tokens):
    protocol=config['protocol'];base=config['base_url'].rstrip('/');model=config['model'];h=headers(protocol,key)
    strict=config.get('structured_output',True)
    if protocol=='openai':
        body={'model':model,'instructions':system,'input':prompt,'stream':True,'max_output_tokens':max_tokens,'store':False}
        if strict:body['text']={'format':{'type':'json_schema','name':'rteq_answer','schema':schema,'strict':True}}
        return base+'/responses',h,body
    if protocol=='anthropic':
        body={'model':model,'system':system,'messages':[{'role':'user','content':prompt}],'stream':True,'max_tokens':max_tokens}
        if strict:body['output_config']={'format':{'type':'json_schema','schema':schema}}
        return base+'/messages',h,body
    if protocol=='gemini':
        body={'systemInstruction':{'parts':[{'text':system}]},'contents':[{'role':'user','parts':[{'text':prompt}]}],
            'generationConfig':{'maxOutputTokens':max_tokens,'responseMimeType':'application/json'}}
        if strict:body['generationConfig']['responseJsonSchema']=schema
        return base+'/models/'+quote(model,safe='')+':streamGenerateContent?alt=sse',h,body
    body={'model':model,'messages':[{'role':'system','content':system},{'role':'user','content':prompt}],'stream':True,'max_tokens':max_tokens}
    if config.get('usage_stream',True):body['stream_options']={'include_usage':True}
    if strict:body['response_format']={'type':'json_schema','json_schema':{'name':'rteq_answer','schema':schema,'strict':True}}
    return base+'/chat/completions',h,body

def decode_event(protocol,event,data,usage):
    if protocol=='openai':
        kind=data.get('type',event)
        if kind=='response.output_text.delta':return Delta(text=data.get('delta',''))
        if kind=='response.completed':return Delta(usage=data.get('response',{}).get('usage'),done=True)
        if kind in ('response.failed','response.incomplete','error'):raise ProviderFailure('PROVIDER_GENERATION_FAILED')
    elif protocol=='anthropic':
        kind=data.get('type',event)
        if kind=='message_start':usage.update(data.get('message',{}).get('usage',{}))
        if kind=='content_block_delta':return Delta(text=data.get('delta',{}).get('text',''))
        if kind=='message_delta':usage.update(data.get('usage',{}))
        if kind=='message_stop':return Delta(usage=usage.copy(),done=True)
        if kind=='error':raise ProviderFailure('PROVIDER_GENERATION_FAILED')
    elif protocol=='gemini':
        if data.get('error'):raise ProviderFailure('PROVIDER_GENERATION_FAILED')
        u=data.get('usageMetadata')
        if u:usage.update(input_tokens=u.get('promptTokenCount'),output_tokens=u.get('candidatesTokenCount'),total_tokens=u.get('totalTokenCount'))
        candidates=data.get('candidates',[])
        text=''.join(p.get('text','') for c in candidates for p in c.get('content',{}).get('parts',[]) if not p.get('thought'))
        return Delta(text=text,usage=usage.copy() or None,done=any(c.get('finishReason')=='STOP' for c in candidates))
    else:
        u=data.get('usage')
        if u:usage.update(input_tokens=u.get('prompt_tokens'),output_tokens=u.get('completion_tokens'),total_tokens=u.get('total_tokens'))
        text=''.join(c.get('delta',{}).get('content','') or '' for c in data.get('choices',[]))
        if data.get('error'):raise ProviderFailure('PROVIDER_GENERATION_FAILED')
        if any(c.get('finish_reason') in ('length','content_filter') for c in data.get('choices',[])):raise ProviderFailure('PROVIDER_OUTPUT_INCOMPLETE')
        return Delta(text=text,usage=usage.copy() or None)
    return Delta()

async def stream(config,key,system,prompt,schema,max_tokens,timeout):
    await validate_destination(config['base_url'])
    url,h,body=request_spec(config,key,system,prompt,schema,max_tokens);protocol=config['protocol'];usage={};count=0;complete=False
    try:
        async with asyncio.timeout(timeout):
            async with httpx.AsyncClient(timeout=httpx.Timeout(timeout,connect=5),follow_redirects=False,trust_env=False) as client:
                async with client.stream('POST',url,headers=h,json=body) as response:
                    if response.status_code!=200:raise ProviderFailure('PROVIDER_GENERATION_FAILED',response.status_code)
                    data=[];event=''
                    async for line in response.aiter_lines():
                        if len(line)>200000:raise ProviderFailure('PROVIDER_RESPONSE_TOO_LARGE')
                        if line.startswith('event:'):event=line[6:].strip()
                        elif line.startswith('data:'):data.append(line[5:].strip())
                        elif not line and data:
                            raw='\n'.join(data);data=[]
                            if raw=='[DONE]':complete=True;yield Delta(usage=usage or None,done=True);break
                            try:obj=json.loads(raw)
                            except ValueError:raise ProviderFailure('INVALID_PROVIDER_STREAM')
                            delta=decode_event(protocol,event,obj,usage);event='';count+=len(delta.text)
                            if count>12000:raise ProviderFailure('PROVIDER_OUTPUT_TOO_LARGE')
                            yield delta
                            if delta.done:complete=True;break
        if not complete:raise ProviderFailure('PROVIDER_STREAM_INTERRUPTED')
    except (httpx.HTTPError,TimeoutError):raise ProviderFailure('PROVIDER_TIMEOUT')