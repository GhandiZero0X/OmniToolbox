import asyncio
import os
import re
import shutil
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from telethon import TelegramClient
from telethon.errors import FloodWaitError
from telethon.tl.types import (
    DocumentAttributeAudio,
    DocumentAttributeVideo,
    DocumentAttributeSticker,
    DocumentAttributeAnimated,
)

# Mencari lokasi file session
BASE_DIR = Path(__file__).resolve().parent.parent.parent
SESSION_FILE = BASE_DIR / "session" / "telegram_session"

def get_media_category(message):
    if message.photo: return "photos"
    document = message.document
    if not document: return None
    mime = (message.file.mime_type or "").lower()
    attrs = document.attributes
    if any(isinstance(a, DocumentAttributeSticker) for a in attrs): return "stickers"
    if any(isinstance(a, DocumentAttributeAudio) for a in attrs): return "audio"
    if any(isinstance(a, DocumentAttributeVideo) for a in attrs): return "videos"
    if any(isinstance(a, DocumentAttributeAnimated) for a in attrs): return "videos"
    if mime.startswith("video/") or mime == "image/gif": return "videos"
    if mime.startswith("audio/"): return "audio"
    if mime.startswith("image/"): return "photos"
    return "documents"

async def download_telegram_async(url: str, output_dir: Path, api_id: str, api_hash: str, limit: int, job=None):
    client = TelegramClient(str(SESSION_FILE), int(api_id), api_hash)
    await client.start()
    
    # Ekstrak nama channel/grup dari URL
    parsed = urlparse(url)
    path_parts = [p for p in parsed.path.split("/") if p]
    if not path_parts:
        raise ValueError("URL Telegram tidak valid.")
    
    target = path_parts[0]
    
    try:
        entity = await client.get_entity(target)
        
        # Cek jika URL mengarah ke pesan spesifik (misal t.me/channel/123)
        message_id = None
        if len(path_parts) >= 2 and path_parts[1].isdigit():
            message_id = int(path_parts[1])

        temp_dir = output_dir / "telegram_media"
        temp_dir.mkdir(parents=True, exist_ok=True)
        
        files_downloaded = 0
        
        if message_id:
            # Download 1 pesan spesifik
            message = await client.get_messages(entity, ids=message_id)
            if message and message.media:
                cat = get_media_category(message)
                if cat:
                    ext = message.file.ext or ".bin"
                    out_path = temp_dir / f"{message.id}_{cat}{ext}"
                    await client.download_media(message, file=str(out_path))
                    files_downloaded += 1
                    if job: job.done += 1
        else:
            # Download riwayat grup (dibatasi)
            async for message in client.iter_messages(entity, limit=limit):
                if not message.media: continue
                cat = get_media_category(message)
                if not cat: continue
                
                ext = message.file.ext or ".bin"
                out_path = temp_dir / f"{message.id}_{cat}{ext}"
                
                if not out_path.exists():
                    try:
                        await client.download_media(message, file=str(out_path))
                        files_downloaded += 1
                    except FloodWaitError as e:
                        await asyncio.sleep(e.seconds + 1)
                
                if job: job.done += 1
                await asyncio.sleep(0.2) # Jeda agar tidak diblokir
                
    finally:
        await client.disconnect()

    # Bungkus ke ZIP
    zip_path = output_dir / "telegram_download.zip"
    if files_downloaded > 0:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _, files in os.walk(temp_dir):
                for file in files:
                    file_path = Path(root) / file
                    arcname = file_path.relative_to(temp_dir)
                    zf.write(file_path, arcname=arcname)
                    
    shutil.rmtree(temp_dir, ignore_errors=True)
    return files_downloaded

def process_telegram_download(url: str, output_dir: Path, api_id: str, api_hash: str, limit: int, job=None) -> dict:
    """Fungsi sinkron yang akan dipanggil oleh ThreadPoolExecutor."""
    try:
        # Jalankan loop async di dalam thread
        downloaded = asyncio.run(download_telegram_async(url, output_dir, api_id, api_hash, limit, job))
        
        if downloaded == 0:
            return {"name": "Telegram", "status": "failed", "error": "Tidak ada media yang ditemukan atau akun private."}
            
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
    except Exception as exc:
        return {"name": "Telegram", "status": "failed", "error": f"Error: {str(exc)}"}