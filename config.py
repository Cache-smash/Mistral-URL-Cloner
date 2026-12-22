from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import time
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.json"

REQUIRED_SECRETS = (
    "EBAY_APP_ID",
    "EBAY_CERT_ID",
    "EBAY_REFRESH_TOKEN",
    "GEMINI_API_KEY",
    "CLOUDINARY_CLOUD_NAME",
    "CLOUDINARY_API_KEY",
    "CLOUDINARY_API_SECRET",
)
OPTIONAL_SECRETS = ("DUCKDB_PATH",)

_EBAY_TOKEN_CACHE: dict[str, Any] = {"value": None, "expires_at": 0}
_EBAY_TOKEN_LOCK = asyncio.Lock()


def load_defaults() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        return {}
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def save_defaults(defaults: dict[str, Any]) -> None:
    CONFIG_PATH.write_text(json.dumps(defaults, indent=2) + "\n", encoding="utf-8")


def secret_status() -> dict[str, bool]:
    return {name: bool(os.environ.get(name)) for name in (*REQUIRED_SECRETS, *OPTIONAL_SECRETS)}


def validate_secret_presence() -> dict[str, bool]:
    status = secret_status()
    missing = [name for name, present in status.items() if not present and name in REQUIRED_SECRETS]
    if missing:
        logger.warning("Missing required secret environment variables: %s", ", ".join(missing))
    return status


def require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


async def get_ebay_user_token() -> str:
    now = time.time()
    if _EBAY_TOKEN_CACHE["value"] and now < _EBAY_TOKEN_CACHE["expires_at"] - 60:
        return _EBAY_TOKEN_CACHE["value"]

    async with _EBAY_TOKEN_LOCK:
        now = time.time()
        if _EBAY_TOKEN_CACHE["value"] and now < _EBAY_TOKEN_CACHE["expires_at"] - 60:
            return _EBAY_TOKEN_CACHE["value"]

        app_id = require_env("EBAY_APP_ID")
        cert_id = require_env("EBAY_CERT_ID")
        refresh_token = require_env("EBAY_REFRESH_TOKEN")
        basic = base64.b64encode(f"{app_id}:{cert_id}".encode()).decode()
        scopes = " ".join(
            (
                "https://api.ebay.com/oauth/api_scope",
                "https://api.ebay.com/oauth/api_scope/commerce.media",
                "https://api.ebay.com/oauth/api_scope/sell.inventory",
            )
        )
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                "https://api.ebay.com/identity/v1/oauth2/token",
                headers={
                    "Authorization": f"Basic {basic}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={"grant_type": "refresh_token", "refresh_token": refresh_token, "scope": scopes},
            )
        response.raise_for_status()
        payload = response.json()
        _EBAY_TOKEN_CACHE["value"] = payload["access_token"]
        _EBAY_TOKEN_CACHE["expires_at"] = now + int(payload.get("expires_in", 7200))
        return _EBAY_TOKEN_CACHE["value"]
