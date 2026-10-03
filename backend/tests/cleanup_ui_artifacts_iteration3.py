"""Cleanup helper for UI-created QA records during iteration 3 testing."""

from dotenv import dotenv_values
from pymongo import MongoClient


def main() -> None:
    env = dotenv_values("/app/backend/.env")
    mongo_url = env.get("MONGO_URL")
    db_name = env.get("DB_NAME")
    owner_email = (env.get("OWNER_EMAIL") or "").lower()
    if not mongo_url or not db_name:
        print("Missing MONGO_URL or DB_NAME; cleanup skipped")
        return

    db = MongoClient(mongo_url)[db_name]

    owner = db.users.find_one({"name": "QA Owner Validation", "email": owner_email})
    if owner:
        owner_id = owner.get("id")
        db.sessions.delete_many({"user_id": owner_id})
        db.auth_challenges.delete_many({"user_id": owner_id})
        db.mfa_replays.delete_many({"key": {"$regex": owner_id}})
        db.users.delete_many({"id": owner_id, "name": "QA Owner Validation"})
        print("Deleted temporary QA owner")

    ui_users = list(db.users.find({"email": {"$regex": r"^qa\.ui\.customer\..*@example\.com$"}, "name": "QA UI Customer"}))
    for u in ui_users:
        uid = u.get("id")
        customer_ids = u.get("customer_ids", [])
        db.sessions.delete_many({"user_id": uid})
        db.auth_challenges.delete_many({"user_id": uid})
        db.users.delete_many({"id": uid})
        for cid in customer_ids:
            db.entitlements.delete_many({"customer_id": cid})
            db.vehicles.delete_many({"customer_id": cid})
            db.devices.delete_many({"customer_id": cid})
            db.customer_contacts.delete_many({"customer_id": cid})
            db.conversations.delete_many({"customer_id": cid})
            db.communications.delete_many({"customer_id": cid})
            db.wallet_entries.delete_many({"customer_id": cid})
            db.funding_requests.delete_many({"customer_id": cid})
            db.file_assets.delete_many({"customer_id": cid})
            db.file_orders.delete_many({"customer_id": cid})
            db.ticket_messages.delete_many({"customer_id": cid})
            db.tickets.delete_many({"customer_id": cid})
            db.wallets.delete_many({"customer_id": cid})
            db.customer_consents.delete_many({"customer_id": cid})
            db.customers.delete_many({"id": cid})
        print(f"Deleted QA UI customer user {uid}")


if __name__ == "__main__":
    main()
