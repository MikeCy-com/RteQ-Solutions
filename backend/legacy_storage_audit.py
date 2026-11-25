"""Read-only legacy storage inventory and optional integrity audit.
No records or objects are changed. Output is aggregate only.
"""
import argparse
import asyncio
import hashlib
import re

SOURCES = {
    'media_assets': 'media-local-v1/',
    'customer_documents': 'private-local-v1/',
    'ticket_attachments': 'private-local-v1/',
    'file_assets': 'private-local-v1/',
}

def classify(row, prefix):
    key = row.get('storage_path')
    if not isinstance(key, str) or not key:
        return 'invalid'
    if key.startswith(prefix):
        return 'local'
    if key.startswith(('media-local-v1/', 'private-local-v1/')):
        return 'invalid'
    return 'legacy'

def verify_bytes(row, data):
    digest = row.get('sha256')
    size = row.get('size')
    return (isinstance(data, bytes) and bool(data)
            and isinstance(digest, str) and bool(re.fullmatch(r'[0-9a-f]{64}', digest))
            and type(size) is int and size == len(data)
            and hashlib.sha256(data).hexdigest() == digest)

async def audit_legacy(*, db, limit=100, verify=False, reader=None):
    if not 1 <= limit <= 10000:
        raise ValueError('Limit must be between 1 and 10000 per collection.')
    if verify and reader is None:
        raise ValueError('Verification requires a legacy reader.')
    report = {}
    for collection, prefix in SOURCES.items():
        counts = dict(local=0, legacy=0, invalid=0, verified=0, unverified=0, failed=0)
        cursor = db[collection].find({}, {'_id':0,'storage_path':1,'sha256':1,'size':1}).limit(limit)
        async for row in cursor:
            kind = classify(row, prefix)
            counts[kind] += 1
            if kind != 'legacy' or not verify:
                continue
            if not isinstance(row.get('sha256'), str) or type(row.get('size')) is not int:
                counts['unverified'] += 1
                continue
            try:
                data = await asyncio.to_thread(reader, row['storage_path'])
                counts['verified' if verify_bytes(row, data) else 'failed'] += 1
            except Exception:
                counts['failed'] += 1
        report[collection] = counts
    return report

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, default=100)
    parser.add_argument('--verify', action='store_true', help='Read legacy objects to verify recorded hashes and sizes.')
    args = parser.parse_args()
    if not 1 <= args.limit <= 10000:
        parser.error('limit must be between 1 and 10000')
    from core import db
    from storage import get_object
    report = asyncio.run(audit_legacy(db=db, limit=args.limit, verify=args.verify, reader=get_object))
    for collection, counts in report.items():
        print(collection, ' '.join(f'{key}={value}' for key,value in counts.items()))
    if any(c['failed'] or c['invalid'] for c in report.values()):
        raise SystemExit(1)

if __name__ == '__main__':
    main()
