import csv
import json
import logging
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from urllib.parse import quote

from ..config import get_base_dir, is_frozen
from ..utils.validators import (
    INSTAGRAM_HOSTS,
    TIKTOK_HOSTS,
    TWITTER_HOSTS,
    YOUTUBE_HOSTS,
    validate_social_url,
)
from .archive_service import clean_zip_name

logger = logging.getLogger("omnitoolbox.social")

BASE_DIR = Path(__file__).resolve().parent.parent.parent
_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{1,30}$")


def _default_base_dir() -> Path:
    if is_frozen():
        return get_base_dir()
    return BASE_DIR


class SocialError(Exception):
    """Error terstruktur untuk layanan downloader/scraper media sosial."""

    def __init__(self, message: str, status_code: int = 500, code: str = "social_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def _subprocess_kwargs() -> dict:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def get_cookie_file(platform: str, base_dir: Path | None = None) -> "Path | None":
    """
    Mencari file cookies spesifik platform di root project (bukan CWD).
    Fallback ke cookies.txt utama jika file spesifik tidak ada.
    """
    root = Path(base_dir) if base_dir else _default_base_dir()
    specific_path = (root / f"cookies_{platform}.txt").resolve()
    if specific_path.is_file():
        return specific_path

    default_path = (root / "cookies.txt").resolve()
    if default_path.is_file():
        return default_path

    return None


def list_cookie_status(base_dir: Path | None = None) -> dict:
    """Status ketersediaan file cookies (hanya boolean & nama file, tanpa isi)."""
    root = Path(base_dir) if base_dir else _default_base_dir()
    default_exists = (root / "cookies.txt").is_file()
    platforms = {}
    for platform in ("instagram", "tiktok", "twitter", "youtube"):
        specific = root / f"cookies_{platform}.txt"
        platforms[platform] = {
            "available": specific.is_file() or default_exists,
            "specific_file": specific.name if specific.is_file() else None,
            "using_default": (not specific.is_file()) and default_exists,
        }
    return {
        "default_cookies_present": default_exists,
        "platforms": platforms,
    }


def _collect_and_filter_media(output_dir: Path, mode: str, video_filter: str, photo_filter: str) -> list:
    all_files = []
    for root, _, files in os.walk(output_dir):
        for file in files:
            file_path = Path(root) / file
            if file_path.is_file() and not file_path.name.endswith((".json", ".txt")):
                new_path = output_dir / file_path.name
                if file_path.resolve() != new_path.resolve():
                    shutil.move(str(file_path), str(new_path))
                all_files.append(new_path)

    for item in output_dir.iterdir():
        if item.is_dir():
            shutil.rmtree(item, ignore_errors=True)

    all_files.sort(key=lambda x: x.name)

    results = []
    for f in all_files:
        is_video = f.suffix.lower() in (".mp4", ".webm", ".mkv")
        if mode == video_filter and not is_video:
            f.unlink(missing_ok=True)
            continue
        if mode == photo_filter and is_video:
            f.unlink(missing_ok=True)
            continue
        results.append({
            "name": f.name,
            "status": "success",
            "output": f.name,
            "original_size": f.stat().st_size,
            "new_size": f.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": "MP4" if is_video else "JPG",
        })
    return results


def download_instagram(url: str, output_dir: Path, mode: str = "all") -> list:
    valid_url, err = validate_social_url(url, INSTAGRAM_HOSTS)
    if err:
        raise SocialError(err, 400, "invalid_url")

    output_dir.mkdir(parents=True, exist_ok=True)

    cookie_path = get_cookie_file("instagram")
    if not cookie_path:
        raise SocialError(
            "File cookies Instagram (cookies_instagram.txt atau cookies.txt) tidak ditemukan di folder utama project.",
            400,
            "cookies_missing",
        )

    gdl_path = shutil.which("gallery-dl")
    if not gdl_path:
        raise SocialError("gallery-dl tidak ditemukan di server.", 503, "dependency_missing")

    clean_url = valid_url.split("?", 1)[0]
    cmd = [
        gdl_path,
        "-d", str(output_dir),
        "--cookies", str(cookie_path),
        "--",
        clean_url,
    ]

    try:
        process = subprocess.run(cmd, capture_output=True, text=True, timeout=180, **_subprocess_kwargs())
        if process.returncode != 0:
            logger.warning("gallery-dl Instagram gagal (code=%s): %s", process.returncode, (process.stderr or "")[:300])
            raise SocialError("Gagal mengunduh konten Instagram. Periksa URL dan masa berlaku cookies.", 502, "download_failed")
    except subprocess.TimeoutExpired:
        raise SocialError("Proses unduhan melebihi batas waktu (3 menit).", 504, "timeout")
    except SocialError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error menjalankan gallery-dl Instagram: %s", exc)
        raise SocialError("Gagal menjalankan pengunduh Instagram.", 500, "internal_error")

    results = _collect_and_filter_media(output_dir, mode, "story_video", "story_thumbnail")
    if not results:
        raise SocialError("Tidak ada media yang ditemukan sesuai tipe unduhan yang dipilih.", 404, "no_media")
    return results


def download_youtube(url: str, output_dir: Path, mode: str = "mp4_720") -> list:
    valid_url, err = validate_social_url(url, YOUTUBE_HOSTS)
    if err:
        raise SocialError(err, 400, "invalid_url")

    output_dir.mkdir(parents=True, exist_ok=True)

    ydl_path = shutil.which("yt-dlp")
    if not ydl_path:
        raise SocialError("yt-dlp tidak ditemukan. Jalankan 'pip install yt-dlp'.", 503, "dependency_missing")

    if mode == "mp3":
        format_arg = "ba/b"
        ext = "mp3"
        extra_args = ["--extract-audio", "--audio-format", "mp3", "--audio-quality", "0"]
    elif mode == "mp4_1080":
        format_arg = "bestvideo[height<=1080]+bestaudio/best[height<=1080]"
        ext = "mp4"
        extra_args = ["--merge-output-format", "mp4"]
    elif mode == "mp4_480":
        format_arg = "bestvideo[height<=480]+bestaudio/best[height<=480]"
        ext = "mp4"
        extra_args = ["--merge-output-format", "mp4"]
    else:
        format_arg = "bestvideo[height<=720]+bestaudio/best[height<=720]"
        ext = "mp4"
        extra_args = ["--merge-output-format", "mp4"]

    outtmpl = str(output_dir / "%(id)s_%(title).50s.%(ext)s")
    cmd = [
        ydl_path,
        "-f", format_arg,
        "-o", outtmpl,
        "--no-playlist",
        "--no-warnings",
        *extra_args,
    ]
    yt_cookie = _default_base_dir() / "cookies_youtube.txt"
    if yt_cookie.is_file():
        cmd.extend(["--cookies", str(yt_cookie.resolve())])
    cmd.extend(["--", valid_url])

    try:
        process = subprocess.run(cmd, capture_output=True, text=True, timeout=300, **_subprocess_kwargs())
        if process.returncode != 0:
            logger.warning("yt-dlp gagal (code=%s): %s", process.returncode, (process.stderr or "")[:300])
            raise SocialError("Gagal mengunduh video/audio dari YouTube.", 502, "download_failed")
    except subprocess.TimeoutExpired:
        raise SocialError("Proses unduhan melebihi batas waktu (5 menit).", 504, "timeout")
    except SocialError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error menjalankan yt-dlp: %s", exc)
        raise SocialError("Gagal menjalankan pengunduh YouTube.", 500, "internal_error")

    files = [f for f in output_dir.iterdir() if f.is_file() and not f.name.endswith((".json", ".part", ".ytdl"))]
    results = [
        {
            "name": f.name,
            "status": "success",
            "output": f.name,
            "original_size": f.stat().st_size,
            "new_size": f.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": "MP3" if ext == "mp3" else "MP4",
        }
        for f in files
    ]
    if not results:
        raise SocialError("Tidak ada media yang ditemukan.", 404, "no_media")
    return results


def download_tiktok(url: str, output_dir: Path, mode: str = "all") -> list:
    valid_url, err = validate_social_url(url, TIKTOK_HOSTS)
    if err:
        raise SocialError(err, 400, "invalid_url")

    output_dir.mkdir(parents=True, exist_ok=True)

    gdl_path = shutil.which("gallery-dl")
    if not gdl_path:
        raise SocialError("gallery-dl tidak ditemukan di server.", 503, "dependency_missing")

    clean_url = valid_url.split("?", 1)[0]
    cmd = [gdl_path, "-d", str(output_dir)]
    cookie_path = get_cookie_file("tiktok")
    if cookie_path:
        cmd.extend(["--cookies", str(cookie_path)])
    cmd.extend(["--", clean_url])

    try:
        process = subprocess.run(cmd, capture_output=True, text=True, timeout=120, **_subprocess_kwargs())
        if process.returncode != 0 and not any(output_dir.iterdir()):
            logger.warning("gallery-dl TikTok gagal (code=%s): %s", process.returncode, (process.stderr or "")[:300])
            raise SocialError("Gagal mengunduh konten TikTok.", 502, "download_failed")
    except subprocess.TimeoutExpired:
        raise SocialError("Proses unduhan TikTok melebihi batas waktu.", 504, "timeout")
    except SocialError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error menjalankan gallery-dl TikTok: %s", exc)
        raise SocialError("Gagal menjalankan pengunduh TikTok.", 500, "internal_error")

    results = _collect_and_filter_media(output_dir, mode, "video", "photo")
    if not results:
        raise SocialError("Tidak ada media yang ditemukan atau sesuai filter.", 404, "no_media")
    return results


def download_twitter(url: str, output_dir: Path, mode: str = "all") -> list:
    valid_url, err = validate_social_url(url, TWITTER_HOSTS)
    if err:
        raise SocialError(err, 400, "invalid_url")

    output_dir.mkdir(parents=True, exist_ok=True)

    gdl_path = shutil.which("gallery-dl")
    if not gdl_path:
        raise SocialError("gallery-dl tidak ditemukan di server.", 503, "dependency_missing")

    clean_url = valid_url.split("?", 1)[0]
    cmd = [gdl_path, "-d", str(output_dir)]
    cookie_path = get_cookie_file("twitter")
    if cookie_path:
        cmd.extend(["--cookies", str(cookie_path)])
    cmd.extend(["--", clean_url])

    try:
        process = subprocess.run(cmd, capture_output=True, text=True, timeout=120, **_subprocess_kwargs())
        if process.returncode != 0 and not any(output_dir.iterdir()):
            logger.warning("gallery-dl Twitter gagal (code=%s): %s", process.returncode, (process.stderr or "")[:300])
            raise SocialError("Gagal mengunduh media dari X / Twitter.", 502, "download_failed")
    except subprocess.TimeoutExpired:
        raise SocialError("Proses unduhan X / Twitter melebihi batas waktu.", 504, "timeout")
    except SocialError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error menjalankan gallery-dl Twitter: %s", exc)
        raise SocialError("Gagal menjalankan pengunduh X / Twitter.", 500, "internal_error")

    results = _collect_and_filter_media(output_dir, mode, "video", "photo")
    if not results:
        raise SocialError("Tidak ada media yang ditemukan atau sesuai filter.", 404, "no_media")
    return results


def scrape_twitter(query: str, limit: int, output_dir: Path) -> list:
    query = (query or "").strip()
    if not query:
        raise SocialError("Kata kunci atau username tidak boleh kosong.", 400, "invalid_query")

    output_dir.mkdir(parents=True, exist_ok=True)

    gdl_path = shutil.which("gallery-dl")
    if not gdl_path:
        raise SocialError("gallery-dl tidak ditemukan di server.", 503, "dependency_missing")

    if query.startswith("@"):
        username = query[1:].strip()
        if not _USERNAME_PATTERN.fullmatch(username):
            raise SocialError("Format username Twitter/X tidak valid.", 400, "invalid_query")
        target_url = f"https://twitter.com/{username}"
    else:
        encoded_query = quote(query, safe="")
        target_url = f"https://twitter.com/search?q={encoded_query}&f=live"

    cmd = [
        gdl_path,
        "-d", str(output_dir),
        "--range", f"1-{limit}",
        "--write-metadata",
    ]
    cookie_path = get_cookie_file("twitter")
    if cookie_path:
        cmd.extend(["--cookies", str(cookie_path)])
    cmd.extend(["--", target_url])

    try:
        process = subprocess.run(cmd, capture_output=True, text=True, timeout=180, **_subprocess_kwargs())
        stderr_low = (process.stderr or "").lower()
        if "authrequired" in stderr_low or "cookies" in stderr_low:
            raise SocialError(
                "Twitter/X memblokir akses. Pastikan cookies_twitter.txt atau cookies.txt masih valid.",
                400,
                "cookies_missing",
            )
        if process.returncode != 0 and not any(output_dir.iterdir()):
            logger.warning("gallery-dl scrape Twitter gagal (code=%s): %s", process.returncode, (process.stderr or "")[:300])
            raise SocialError("Gagal melakukan scraping Twitter/X.", 502, "scrape_failed")
    except subprocess.TimeoutExpired:
        raise SocialError("Proses scraping melebihi batas waktu (3 menit).", 504, "timeout")
    except SocialError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error menjalankan scraper Twitter: %s", exc)
        raise SocialError("Gagal menjalankan scraper Twitter/X.", 500, "internal_error")

    tweets_data = []
    files_to_zip = []

    for root, _, files in os.walk(output_dir):
        for file in files:
            file_path = Path(root) / file
            if file.endswith(".json"):
                try:
                    with open(file_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    author = data.get("author", {})
                    user_name = author.get("name", "Unknown") if isinstance(author, dict) else str(author)
                    tweets_data.append({
                        "User": user_name,
                        "Date": data.get("date", ""),
                        "Tweet": str(data.get("content", "")).replace("\n", " "),
                        "URL": data.get("url", ""),
                    })
                except Exception:  # noqa: BLE001
                    pass
                file_path.unlink(missing_ok=True)
            elif file.endswith((".mp4", ".jpg", ".png", ".webp")):
                new_path = output_dir / file_path.name
                if file_path.resolve() != new_path.resolve() and not new_path.exists():
                    shutil.move(str(file_path), str(new_path))
                if new_path.exists():
                    files_to_zip.append(new_path)

    for item in output_dir.iterdir():
        if item.is_dir():
            shutil.rmtree(item, ignore_errors=True)

    csv_path = output_dir / "hasil_scraping.csv"
    if tweets_data:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["User", "Date", "Tweet", "URL"])
            writer.writeheader()
            writer.writerows(tweets_data)
        files_to_zip.append(csv_path)

    if not files_to_zip:
        raise SocialError("Tidak ada tweet atau media yang ditemukan.", 404, "no_media")

    safe_slug = clean_zip_name(query.replace("#", "").replace("@", ""))
    zip_name = f"Twitter_Scrape_{safe_slug}.zip"
    zip_path = output_dir / zip_name

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in files_to_zip:
            if f.exists():
                zf.write(f, arcname=f.name)

    for f in files_to_zip:
        f.unlink(missing_ok=True)

    return [{
        "name": zip_name,
        "status": "success",
        "output": zip_name,
        "original_size": zip_path.stat().st_size,
        "new_size": zip_path.stat().st_size,
        "saved_percent": 0,
        "kept_original": False,
        "badge": f"{len(tweets_data)} Tweet",
    }]
