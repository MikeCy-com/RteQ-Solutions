"""Private ClamD client. No external scanner or clean-on-error fallback."""
import os
import re
import socket
import struct
import time
from datetime import datetime, timezone, timedelta

MAX_BYTES=20*1024*1024
MAX_SIGNATURE_AGE=timedelta(hours=48)
MAX_REPLY=2048
VERSION_PATTERN=re.compile(rb'ClamAV [0-9]+\.[0-9]+\.[0-9]+(?:[a-zA-Z0-9.-]*)/(\d+)/([A-Za-z]{3} [A-Za-z]{3} +\d{1,2} \d{2}:\d{2}:\d{2} \d{4})')

class ScannerUnavailable(RuntimeError):
    pass

def endpoint():
    host=os.environ.get('CLAMD_HOST','').strip()
    if not host:return None
    try:
        port=int(os.environ.get('CLAMD_PORT','3310'))
        if not 1<=port<=65535:raise ValueError()
    except ValueError as exc:
        raise ScannerUnavailable('Invalid scanner configuration.') from exc
    return host,port

def signature_timestamp(reply,now=None):
    match=VERSION_PATTERN.fullmatch(reply)
    if not match or int(match.group(1))<=0:
        raise ScannerUnavailable('Scanner signature version unavailable.')
    try:
        stamp=datetime.strptime(match.group(2).decode('ascii'),'%a %b %d %H:%M:%S %Y').replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise ScannerUnavailable('Scanner signature date unavailable.') from exc
    current=now or datetime.now(timezone.utc)
    if current-stamp>MAX_SIGNATURE_AGE or stamp-current>timedelta(minutes=15):
        raise ScannerUnavailable('Scanner signatures are stale or invalid.')
    return stamp

def exchange(address,command,data=None,timeout=5):
    deadline=time.monotonic()+timeout
    def remaining(sock):
        left=deadline-time.monotonic()
        if left<=0:raise ScannerUnavailable('Scanner deadline exceeded.')
        sock.settimeout(left)
    try:
        with socket.create_connection(address,timeout=min(timeout,3)) as sock:
            remaining(sock)
            sock.sendall(b'z'+command+b'\0')
            if data is not None:
                for offset in range(0,len(data),65536):
                    chunk=data[offset:offset+65536]
                    remaining(sock)
                    sock.sendall(struct.pack('!I',len(chunk))+chunk)
                remaining(sock)
                sock.sendall(b'\0\0\0\0')
            reply=bytearray()
            while len(reply)<MAX_REPLY:
                remaining(sock)
                chunk=sock.recv(min(512,MAX_REPLY-len(reply)))
                if not chunk:break
                reply.extend(chunk)
                if b'\0' in reply:
                    if reply.count(0)!=1 or reply[-1]!=0:
                        raise ScannerUnavailable('Invalid scanner reply.')
                    return bytes(reply[:-1])
    except OSError as exc:
        raise ScannerUnavailable('Scanner connection failed.') from exc
    raise ScannerUnavailable('Incomplete or excessive scanner reply.')

def check_health(address):
    if exchange(address,b'PING')!=b'PONG':
        raise ScannerUnavailable('Scanner ping failed.')
    return signature_timestamp(exchange(address,b'VERSION'))

def scan_remote(address,data):
    if not isinstance(data,bytes) or not 0<len(data)<=MAX_BYTES:
        raise ScannerUnavailable('File outside supported scan size.')
    check_health(address)
    reply=exchange(address,b'INSTREAM',data,timeout=60)
    if reply==b'stream: OK':
        # Reload or outage during scanning cannot be treated as clean.
        check_health(address)
        return 'clean'
    if re.fullmatch(rb'stream: [^\x00\r\n]{1,1024} FOUND',reply):
        return 'rejected'
    raise ScannerUnavailable('Scanner did not complete a valid scan.')
