"""VPS-only supervised CRM import; reads private JSON from stdin, never credentials."""
import argparse
import asyncio
import json
import os
import sys
from fastapi import HTTPException

from core import client, db
from customer_import import CustomerImportFile, authorize_import, commit_import, load_plan, prepare_rows, summary


async def run():
    parser = argparse.ArgumentParser()
    parser.add_argument('--commit', metavar='PREVIEW_SHA256')
    args = parser.parse_args()
    source = CustomerImportFile.model_validate_json(sys.stdin.read(2_000_001))
    actor = await db.users.find_one({'email': os.environ['OWNER_EMAIL'], 'status': 'active'},
        {'_id': 0, 'id': 1, 'name': 1, 'status': 1, 'roles': 1, 'grants': 1, 'denials': 1})
    authorize_import(actor)
    prepared = prepare_rows(source)
    if args.commit:
        result = await commit_import(db, client, prepared, actor, args.commit)
    else:
        result = summary(await load_plan(db, prepared))
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    try:
        asyncio.run(run())
    except Exception as error:
        code = error.detail.get('code', type(error).__name__) if isinstance(error, HTTPException) and isinstance(error.detail, dict) else type(error).__name__
        print('Customer import did not complete: ' + code + '. Source values were not logged.', file=sys.stderr)
        sys.exit(1)
    finally:
        client.close()
