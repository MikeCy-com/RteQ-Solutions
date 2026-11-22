"""ClamAV daemon client for quarantined tuning files and attachments.

The ClamAV INSTREAM protocol streams bytes over an internal TCP socket, so the
non-root API process does not need an antivirus executable or signature files.
All network errors fail closed. Configuration alone never clears quarantine.
See https://docs.clamav.net/manual/Usage/ClamdProtocol.html
"""
import os
import socket
import struct

CHUNK_SIZE=64*1024
MAX_FILE_BYTES=20*1024*1024
PING_TIMEOUT=1.25
SCAN_TIMEOUT=65


def clamd_endpoint():
    host=(os.environ.get('CLAMD_HOST') or '').strip()
    if not host:return None
    if any(c in host for c in ' /\\\n\r\t') or len(host)>253:
        raise RuntimeError('Invalid ClamAV host configuration.')
    try:port=int(os.environ.get('CLAMD_PORT') or '3310')
    except ValueError as exc:raise RuntimeError('Invalid ClamAV port.') from exc
    if not 1<=port<=65535:raise RuntimeError('Invalid ClamAV port.')
    return host,port


def _read_reply(sock):
    data=bytearray()
    while len(data)<4096:
        chunk=sock.recv(4096-len(data))
        if not chunk:break
        data.extend(chunk)
        if b'\0' in chunk or b'\n' in chunk:break
    if not data or len(data)>=4096:
        raise RuntimeError('ClamAV returned an incomplete or oversized response.')
    return bytes(data).split(b'\0',1)[0].split(b'\n',1)[0].strip()


def clamd_available():
    endpoint=clamd_endpoint()
    if not endpoint:return False
    try:
        with socket.create_connection(endpoint,timeout=PING_TIMEOUT) as connection:
            connection.settimeout(PING_TIMEOUT)
            connection.sendall(b'zPING\0')
            return _read_reply(connection)==b'PONG'
    except (OSError,RuntimeError):return False


def scan_with_clamd(data):
    endpoint=clamd_endpoint()
    if not endpoint:raise RuntimeError('ClamAV daemon is not configured.')
    if not isinstance(data,bytes) or not 0<len(data)<=MAX_FILE_BYTES:
        raise RuntimeError('Invalid malware scan payload.')
    try:
        with socket.create_connection(endpoint,timeout=PING_TIMEOUT) as connection:
            connection.settimeout(SCAN_TIMEOUT)
            connection.sendall(b'zINSTREAM\0')
            for start in range(0,len(data),CHUNK_SIZE):
                chunk=data[start:start+CHUNK_SIZE]
                connection.sendall(struct.pack('!I',len(chunk)))
                connection.sendall(chunk)
            connection.sendall(struct.pack('!I',0))
            response=_read_reply(connection)
    except (OSError,TimeoutError) as exc:
        raise RuntimeError('ClamAV scanning daemon unavailable.') from exc
    if response==b'stream: OK':return 'clean'
    if response.startswith(b'stream: ') and response.endswith(b' FOUND'):
        return 'rejected'
    # Never treat a scanner error, missing signatures, malformed response or
    # stream quota failure as a clean verdict.
    raise RuntimeError('ClamAV did not return a valid scan verdict.')
