"""
Pemeriksaan kesiapan dependensi lokal untuk OmniToolbox (dengan cache TTL in-process).
Tidak pernah membaca atau mengembalikan isi file rahasia (cookies/.env/session).
"""
import ctypes.util
import os
import shutil
import sys
import threading
import time

from . import (
    archive_service,
    ocr_service,
    office_service,
    pdf_service,
    social_service,
    telegram_service,
    upscale_service,
    video_service,
    whisper_service,
)

_cache_lock = threading.Lock()
_cached_at = 0.0
_cached_payload: dict | None = None


def _has_vulkan_runtime() -> bool:
    if os.name == "nt":
        return ctypes.util.find_library("vulkan-1") is not None
    return shutil.which("vulkaninfo") is not None or ctypes.util.find_library("vulkan") is not None


def _build_status(config) -> dict:
    ffmpeg_path = video_service.find_ffmpeg(config.get("FFMPEG_PATH", ""))
    gs_path = pdf_service.find_ghostscript(config.get("GHOSTSCRIPT_PATH", ""))
    office = office_service.check_office_apps()
    winrar_exe = archive_service.find_winrar()
    unrar_tool = archive_service.find_unrar_tool()
    runner = upscale_service.get_runner(config)
    models = [name for name, _label in upscale_service.available_models(runner)]
    gpus = upscale_service.detect_vulkan_gpus(runner.exe) if runner is not None else []
    vulkan_ok = _has_vulkan_runtime()
    ytdlp_path = shutil.which("yt-dlp")
    gdl_path = shutil.which("gallery-dl")
    tg_configured = bool(config.get("TELEGRAM_API_ID") and config.get("TELEGRAM_API_HASH"))
    tg_lib = telegram_service.is_telethon_available()
    tg_session = telegram_service.has_telegram_session(config.get("SESSION_FOLDER"))
    cookies = social_service.list_cookie_status(config.get("BASE_DIR"))

    whisper_lib = whisper_service.is_whisper_available()
    pytess_lib = ocr_service.is_pytesseract_available()
    tess_bin = ocr_service.find_tesseract(config.get("TESSERACT_PATH", ""))
    tess_langs = ocr_service.list_tesseract_languages(tess_bin) if tess_bin else []

    return {
        "status": "ok",
        "checked_at": time.time(),
        "platform": sys.platform,
        "dependencies": {
            "ffmpeg": {
                "available": ffmpeg_path is not None,
                "path": ffmpeg_path,
            },
            "ghostscript": {
                "available": gs_path is not None,
                "path": gs_path,
            },
            "ms_office": office,
            "libreoffice": {
                "available": office.get("libreoffice") is not None,
                "path": office.get("libreoffice"),
            },
            "winrar": {
                "create_rar": winrar_exe is not None,
                "extract_rar": unrar_tool is not None,
                "rar_exe": winrar_exe,
                "extract_tool": unrar_tool,
            },
            "realesrgan": {
                "available": runner is not None and bool(models),
                "binary_found": runner is not None,
                "vulkan_runtime": vulkan_ok,
                "models": models,
                "gpus": gpus,
                "selected_gpu_id": (runner.gpu_id or None) if runner is not None else None,
                "selected_gpu_name": (runner.gpu_name or None) if runner is not None else None,
            },
            "social_tools": {
                "yt_dlp": ytdlp_path is not None,
                "gallery_dl": gdl_path is not None,
            },
            "telegram": {
                "library_installed": tg_lib,
                "configured": tg_configured,
                "session_present": tg_session,
                "ready": tg_lib and tg_configured and tg_session,
            },
            "cookies": cookies,
            "whisper": {
                "available": whisper_lib,
                "ffmpeg": ffmpeg_path is not None,
                "ready": whisper_lib and (ffmpeg_path is not None),
            },
            "ocr": {
                "available": pytess_lib and (tess_bin is not None),
                "pytesseract": pytess_lib,
                "tesseract_bin": tess_bin is not None,
                "languages": tess_langs,
            },
        },
    }


def get_system_status(config, force_refresh: bool = False) -> dict:
    """Kembalikan status kesiapan sistem lokal dengan cache TTL."""
    global _cached_at, _cached_payload
    ttl = max(1, int(config.get("SYSTEM_STATUS_CACHE_SECONDS", 30)))
    now = time.time()

    with _cache_lock:
        if not force_refresh and _cached_payload is not None and (now - _cached_at) < ttl:
            return {**_cached_payload, "cached": True}

        payload = _build_status(config)
        _cached_at = payload["checked_at"]
        _cached_payload = payload
        return {**payload, "cached": False}
