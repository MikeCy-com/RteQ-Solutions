"""Small, dependency-free ClamAV daemon client for quarantined RTEQ uploads.

The clamd TCP port must be reachable only over an internal Docker network:
ClamAV does not authenticate or encrypt this protocol. Use INSTREAM so the
daemon never needs filesystem access to private customer or tuning files.
"""
import socket
import struct

MAX_REPLY_BYTES=4096
MAX_UPLOAD_BYTES=20*1024*1024


def _reply(connection):
    received=bytearray()
    while len(received)<=MAX_REPLY_BYTES:
        part=connection.recv(1024)
        if not part:
            raise RuntimeError('ClamAV closed the connection without a result.')
        received.extend(part)
        if b'\0' in received or b'\n' in received:
            result=bytes(received).split(b'\0',1)[0].split(b'\n',1)[0].decode('utf-8','replace').strip()
            if not result:
                raise RuntimeError('ClamAV sent an empty result.')
            return result
    raise RuntimeError('ClamAV response exceeded the maximum size.')


def daemon_ready(host:str,port:int)->bool:
    try:
        with socket.create_connection((host,port),timeout=2) as connection:
            connection.settimeout(2)
            connection.sendall(b'zPING\0')
            return _reply(connection)=='PONG'
    except (OSError,RuntimeError,ValueError):
        return False


def scan_stream(data:bytes,host:str,port:int)->str:
    """Return clean/rejected, or raise to keep the asset quarantined."""
    if not isinstance(data,bytes) or not data or len(data)>MAX_UPLOAD_BYTES:
        raise ValueError('File exceeds the scanner streaming limit.')
    try:
        with socket.create_connection((host,port),timeout=3) as connection:
            connection.settimeout(70)
            connection.sendall(b'zINSTREAM\0')
            for offset in range(0,len(data),64*1024):
                chunk=data[offset:offset+64*1024]
                connection.sendall(struct.pack('!I',len(chunk)))
                connection.sendall(chunk)
            connection.sendall(b'\0\0\0\0')
            result=_reply(connection)
    except OSError as exc:
        raise RuntimeError('Malware scanning service is unavailable.') from exc
    if result=='stream: OK':
        return 'clean'
    if result.startswith('stream: ') and result.endswith(' FOUND'):
        return 'rejected'
    # Stream errors, oversized decompression, timeout, or unknown replies
    # must never be treated as clean.
    raise RuntimeError('Malware scanner returned an error.')
