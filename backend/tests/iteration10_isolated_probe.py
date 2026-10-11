"""Isolated DB probe for AI gateway defaults/validation (no live DB mutation)."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from pathlib import Path

from dotenv import dotenv_values
from pymongo import MongoClient
from pymongo.errors import WriteError


async def run() -> dict:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    env = dotenv_values("/app/backend/.env")
    test_db = f"rteq_ai_test_{uuid.uuid4().hex[:10]}"
    os.environ["DB_NAME"] = test_db

    from initialize import initialize
    from core import client, db
    from ai_settings import active_provider
    from fastapi import HTTPException

    result = {
        "db_name": test_db,
        "ai_disabled_code": None,
        "defaults": {},
        "plaintext_key_rejected": False,
    }

    try:
        await initialize()
        settings = await db.ai_settings.find_one({"id": "gateway"}, {"_id": 0})
        openai = await db.ai_provider_configs.find_one({"id": "openai"}, {"_id": 0})
        result["defaults"] = {
            "active_provider": settings.get("active_provider"),
            "enabled": settings.get("enabled"),
            "openai_model": openai.get("model"),
            "openai_key_configured": bool(openai.get("encrypted_key")),
            "openai_validated": openai.get("validated"),
        }

        try:
            await active_provider()
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, dict) else {}
            result["ai_disabled_code"] = detail.get("code")

        try:
            await db.ai_provider_configs.update_one(
                {"id": "openai"}, {"$set": {"encrypted_key": "plain-text-should-fail"}}
            )
        except WriteError:
            result["plaintext_key_rejected"] = True

    finally:
        mongo = MongoClient(env["MONGO_URL"])
        mongo.drop_database(test_db)
        mongo.close()
        client.close()

    return result


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run())))
