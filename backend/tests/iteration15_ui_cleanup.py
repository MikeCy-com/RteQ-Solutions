"""Iteration15 UI cleanup for temporary browser fixtures."""

import json

from dotenv import dotenv_values
from pymongo import MongoClient


def main() -> None:
    with open('/tmp/iteration15_ui_seed.json', 'r', encoding='utf-8') as handle:
        seed = json.load(handle)

    runtime = {}
    try:
        with open('/tmp/iteration15_ui_runtime.json', 'r', encoding='utf-8') as handle:
            runtime = json.load(handle)
    except FileNotFoundError:
        runtime = {}

    env = dotenv_values('/app/backend/.env')
    mongo = MongoClient(env['MONGO_URL'])
    db = mongo[env['DB_NAME']]

    created_order_id = runtime.get('created_order_id')
    if created_order_id:
        db.file_assets.delete_many({'order_id': created_order_id})
        db.file_orders.delete_one({'id': created_order_id})

    db.file_services.delete_one({'id': seed['service_id']})
    db.customer_migration_review.delete_one({'id': f"device:{seed['device_id']}"})
    db.devices.delete_one({'id': seed['device_id']})
    db.customer_tools.delete_one({'id': seed['tool_id']})
    db.notifications.delete_one({'id': seed['notice_id']})

    for uid in (seed['user1']['id'], seed['user2']['id']):
        db.sessions.delete_many({'user_id': uid})
        db.auth_challenges.delete_many({'user_id': uid})
        db.customer_contacts.delete_many({'portal_user_id': uid})
        db.users.delete_one({'id': uid})

    print(json.dumps({'cleanup_ok': True, 'removed_order_id': created_order_id}))
    mongo.close()


if __name__ == '__main__':
    main()
