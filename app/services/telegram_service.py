import asyncio
import logging
import os
import shutil
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from ..config import get_base_dir, is_frozen

logger = logging.getLogger("omnitoolbox.telegram")

try:
    from telethon import TelegramClient
    from telethon.errors import FloodWaitError
    from telethon.tl.types import (
        DocumentAttributeAnimated,
        DocumentAttributeAudio,
        DocumentAttributeSticker,
        DocumentAttributeVideo,
    )
    _TELETHON_AVAILABLE = True
except ImportError:
    TelegramClient = None
    FloodWaitError = Exception
    DocumentAttributeAnimated = None
    DocumentAttributeAudio = None
    DocumentAttributeSticker = None
    DocumentAttributeVideo = None
    _TELETHON_AVAILABLE = False

# Lokasi file sesi Telethon
BASE_DIR = Path(__file__).resolve().parent.parent.parent
SESSION_FILE = BASE_DIR / "session" / "telegram_session"


def get_session_file(session_folder: Path | None = None) -> Path:
    if session_folder is not None:
        return Path(session_folder) / "telegram_session"
    if is_frozen():
        return get_base_dir() / "session" / "telegram_session"
    return SESSION_FILE


def is_telethon_available() -> bool:
    return _TELETHON_AVAILABLE


def has_telegram_session(session_folder: Path | None = None) -> bool:
    return get_session_file(session_folder).with_suffix(".session").is_file()


def get_media_category(message):
    if message.photo:
        return "photos"
    document = message.document
    if not document:
        return None
    mime = (message.file.mime_type or "").lower()
    attrs = document.attributes
    if any(isinstance(a, DocumentAttributeSticker) for a in attrs):
        return "stickers"
    if any(isinstance(a, DocumentAttributeAudio) for a in attrs):
        return "audio"
    if any(isinstance(a, DocumentAttributeVideo) for a in attrs):
        return "videos"
    if any(isinstance(a, DocumentAttributeAnimated) for a in attrs):
        return "videos"
    if mime.startswith("video/") or mime == "image/gif":
        return "videos"
    if mime.startswith("audio/"):
        return "audio"
    if mime.startswith("image/"):
        return "photos"
    return "documents"


async def download_telegram_async(
    url: str,
    output_dir: Path,
    api_id: str,
    api_hash: str,
    limit: int,
    progress_cb=None,
) -> int:
    if not _TELETHON_AVAILABLE:
        raise RuntimeError("Library telethon belum terpasang.")

    session_file = get_session_file()
    session_file.parent.mkdir(parents=True, exist_ok=True)
    client = TelegramClient(str(session_file), int(api_id), api_hash)

    await client.connect()
    try:
        # Jangan pernah panggil client.start() di worker thread karena akan hang menunggu input stdin!
        if not await client.is_user_authorized():
            raise RuntimeError("Sesi Telegram belum aktif. Login sekali lewat script setup untuk membuat file sesi.")

        parsed = urlparse(url)
        path_parts = [p for p in parsed.path.split("/") if p]
        if not path_parts:
            raise ValueError("URL Telegram tidak valid.")

        target = path_parts[0]
        entity = await client.get_entity(target)

        message_id = None
        if len(path_parts) >= 2 and path_parts[1].isdigit():
            message_id = int(path_parts[1])

        temp_dir = output_dir / "telegram_media"
        temp_dir.mkdir(parents=True, exist_ok=True)

        files_downloaded = 0
        processed_count = 0

        if message_id:
            if progress_cb:
                progress_cb(0, 1)
            message = await client.get_messages(entity, ids=message_id)
            if message and message.media:
                cat = get_media_category(message)
                if cat:
                    ext = message.file.ext or ".bin"
                    out_path = temp_dir / f"{message.id}_{cat}{ext}"
                    await client.download_media(message, file=str(out_path))
                    files_downloaded += 1
            processed_count = 1
            if progress_cb:
                progress_cb(processed_count, 1)
        else:
            if progress_cb:
                progress_cb(0, limit)
            async for message in client.iter_messages(entity, limit=limit):
                processed_count += 1
                if message.media:
                    cat = get_media_category(message)
                    if cat:
                        ext = message.file.ext or ".bin"
                        out_path = temp_dir / f"{message.id}_{cat}{ext}"
                        if not out_path.exists():
                            try:
                                await client.download_media(message, file=str(out_path))
                                files_downloaded += 1
                            except FloodWaitError as e:
                                await asyncio.sleep(min(e.seconds + 1, 60))
                if progress_cb:
                    progress_cb(processed_count, max(limit, processed_count))
                await asyncio.sleep(0.2)
    finally:
        await client.disconnect()

    temp_dir = output_dir / "telegram_media"
    zip_path = output_dir / "telegram_download.zip"
    if files_downloaded > 0 and temp_dir.exists():
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for root, _, files in os.walk(temp_dir):
                for file in files:
                    file_path = Path(root) / file
                    arcname = file_path.relative_to(temp_dir)
                    zf.write(file_path, arcname=str(arcname))

    shutil.rmtree(temp_dir, ignore_errors=True)
    return files_downloaded


def process_telegram_download(
    url: str,
    output_dir: Path,
    api_id: str,
    api_hash: str,
    limit: int,
    progress_cb=None,
) -> dict:
    """Fungsi sinkron yang dipanggil oleh ThreadPoolExecutor (io_job_manager)."""
    try:
        downloaded = asyncio.run(
            download_telegram_async(url, output_dir, api_id, api_hash, limit, progress_cb=progress_cb)
        )
        if downloaded == 0:
            return {
                "name": "Telegram",
                "status": "failed",
                "error": "Tidak ada media yang ditemukan atau channel bersifat private.",
            }

        zip_path = output_dir / "telegram_download.zip"
        return {
            "name": "telegram_download.zip",
            "status": "success",
            "output": zip_path.name,
            "original_size": zip_path.stat().st_size,
            "new_size": zip_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": f"{downloaded} file",
        }
    except (ValueError, RuntimeError) as exc:
        logger.warning("Telegram download gagal: %s", exc)
        return {"name": "Telegram", "status": "failed", "error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error tidak terduga pada Telegram download: %s", exc)
        return {"name": "Telegram", "status": "failed", "error": "Gagal mengunduh media dari Telegram."}
