"""One-time interactive Telegram login helper for OmniToolbox.

Creates the Telethon session file expected by app/services/telegram_service.py:
  session/telegram_session.session

Usage:
  python setup_telegram.py
"""
import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
SESSION_BASE = BASE_DIR / "session" / "telegram_session"
SESSION_PATH = SESSION_BASE.with_suffix(".session")


def _load_credentials() -> tuple[int, str] | tuple[None, None]:
    load_dotenv(BASE_DIR / ".env")
    raw_id = (os.getenv("TELEGRAM_API_ID") or "").strip()
    api_hash = (os.getenv("TELEGRAM_API_HASH") or "").strip()

    if not raw_id or not api_hash:
        print("[ERROR] TELEGRAM_API_ID and TELEGRAM_API_HASH are missing in .env.")
        print("        1. Copy .env.example to .env if you have not already.")
        print("        2. Obtain API credentials at https://my.telegram.org")
        print("        3. Fill in TELEGRAM_API_ID and TELEGRAM_API_HASH, then re-run this script.")
        return None, None

    try:
        api_id = int(raw_id)
    except ValueError:
        print(f"[ERROR] TELEGRAM_API_ID must be an integer, got: {raw_id!r}")
        return None, None

    if len(api_hash) < 16:
        print("[ERROR] TELEGRAM_API_HASH looks too short. Double-check the value from https://my.telegram.org")
        return None, None

    return api_id, api_hash


async def _login(api_id: int, api_hash: str) -> int:
    try:
        from telethon import TelegramClient
        from telethon.errors import ApiIdInvalidError, PhoneNumberInvalidError, SessionPasswordNeededError
    except ImportError:
        print("[ERROR] The 'telethon' package is not installed.")
        print("        Install project dependencies first: pip install -r requirements.txt")
        return 1

    SESSION_BASE.parent.mkdir(parents=True, exist_ok=True)
    client = TelegramClient(str(SESSION_BASE), api_id, api_hash)

    try:
        print(f"Initializing Telegram session at: {SESSION_PATH}")
        await client.start()
        me = await client.get_me()
        display = getattr(me, "username", None) or getattr(me, "first_name", "user")
        print(f"\n[OK] Logged in as @{display}" if getattr(me, "username", None) else f"\n[OK] Logged in as {display}")
        print(f"[OK] Session saved to: {SESSION_PATH}")
        print("     Restart or refresh /social/telegram and /api/system-status?refresh=1 to verify.")
        return 0
    except ApiIdInvalidError:
        print("\n[ERROR] Invalid TELEGRAM_API_ID or TELEGRAM_API_HASH.")
        print("        Verify your credentials at https://my.telegram.org and update .env.")
        return 1
    except PhoneNumberInvalidError:
        print("\n[ERROR] Invalid phone number format. Include country code, e.g. +628123456789.")
        return 1
    except SessionPasswordNeededError:
        print("\n[ERROR] Two-step verification password required or incorrect. Please re-run and try again.")
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"\n[ERROR] Telegram login failed: {exc}")
        return 1
    finally:
        await client.disconnect()


def main() -> int:
    api_id, api_hash = _load_credentials()
    if api_id is None or api_hash is None:
        return 1

    try:
        return asyncio.run(_login(api_id, api_hash))
    except KeyboardInterrupt:
        print("\n[CANCELLED] Telegram login aborted by user.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
