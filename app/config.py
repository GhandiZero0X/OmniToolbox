import os
import secrets
import sys
from pathlib import Path

from dotenv import load_dotenv

_PLACEHOLDER_SECRETS = {"dev-secret-change-me", "change-this-to-a-random-string"}


def is_frozen() -> bool:
    """Return True when running inside a PyInstaller frozen executable."""
    return bool(getattr(sys, "frozen", False))


def get_bundle_app_dir() -> Path:
    """Return the read-only `app/` directory containing templates, static, and translations."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass) / "app"
        return Path(sys.executable).resolve().parent / "app"
    return Path(__file__).resolve().parent


def get_user_data_dir() -> Path:
    """Return the per-user writable data directory (`%LOCALAPPDATA%\\OmniToolbox`)."""
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata and local_appdata.strip():
        return Path(local_appdata) / "OmniToolbox"
    return Path.home() / "AppData" / "Local" / "OmniToolbox"


def get_base_dir() -> Path:
    """Return the writable runtime base directory (user data dir when frozen, repo root otherwise)."""
    if is_frozen():
        return get_user_data_dir()
    return Path(__file__).resolve().parent.parent


def resolve_runtime_paths() -> dict[str, Path]:
    """Compute bundle (read-only) and runtime (writable) paths dynamically."""
    bundle_app_dir = get_bundle_app_dir()
    base_dir = get_base_dir()
    return {
        "BASE_DIR": base_dir,
        "BUNDLE_APP_DIR": bundle_app_dir,
        "TEMPLATE_FOLDER": bundle_app_dir / "templates",
        "STATIC_FOLDER": bundle_app_dir / "static",
        "TRANSLATIONS_FOLDER": bundle_app_dir / "translations",
        "UPLOAD_FOLDER": base_dir / "uploads",
        "OUTPUT_FOLDER": base_dir / "outputs",
        "SESSION_FOLDER": base_dir / "session",
        "TOOLS_FOLDER": base_dir / "tools",
        "LOGS_FOLDER": base_dir / "logs",
        "ENV_FILE": base_dir / ".env",
        "SECRET_KEY_FILE": base_dir / ".secret_key",
    }


def ensure_user_data_dirs(paths: dict[str, Path] | None = None) -> dict[str, Path]:
    """Create writable runtime directories if they do not exist yet."""
    resolved = paths or resolve_runtime_paths()
    for key in ("BASE_DIR", "UPLOAD_FOLDER", "OUTPUT_FOLDER", "SESSION_FOLDER", "TOOLS_FOLDER"):
        Path(resolved[key]).mkdir(parents=True, exist_ok=True)
    return resolved


def load_runtime_env(base_dir: Path | None = None, *, override: bool = False) -> Path:
    """Load `.env` from the resolved base directory if the file exists."""
    root = Path(base_dir) if base_dir is not None else get_base_dir()
    env_path = root / ".env"
    if env_path.is_file():
        load_dotenv(env_path, override=override)
    return env_path


def load_or_create_secret_key(data_dir: Path | None = None) -> str:
    """
    Return configured SECRET_KEY if valid, otherwise load or generate and persist
    a strong random key at `<data_dir>/.secret_key`.
    """
    env_secret = (os.getenv("SECRET_KEY") or "").strip()
    if env_secret and env_secret not in _PLACEHOLDER_SECRETS:
        return env_secret

    root = Path(data_dir) if data_dir is not None else get_user_data_dir()
    root.mkdir(parents=True, exist_ok=True)
    key_file = root / ".secret_key"
    if key_file.is_file():
        try:
            stored = key_file.read_text(encoding="utf-8").strip()
            if stored and stored not in _PLACEHOLDER_SECRETS:
                return stored
        except OSError:
            pass

    generated = secrets.token_hex(32)
    key_file.write_text(generated, encoding="utf-8")
    return generated


BASE_DIR = get_base_dir()
BUNDLE_APP_DIR = get_bundle_app_dir()
load_runtime_env(BASE_DIR)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


class Config:
    FLASK_ENV = os.getenv("FLASK_ENV", "production" if is_frozen() else "development").strip().lower()
    SECRET_KEY = load_or_create_secret_key(BASE_DIR) if is_frozen() else os.getenv("SECRET_KEY", "dev-secret-change-me")
    BASE_DIR = BASE_DIR
    BUNDLE_APP_DIR = BUNDLE_APP_DIR

    # Folder kerja (dibuat otomatis saat app start)
    UPLOAD_FOLDER = BASE_DIR / "uploads"
    OUTPUT_FOLDER = BASE_DIR / "outputs"
    SESSION_FOLDER = BASE_DIR / "session"
    TOOLS_FOLDER = BASE_DIR / "tools"
    TRANSLATIONS_FOLDER = BUNDLE_APP_DIR / "translations"

    # Batas upload
    MAX_UPLOAD_MB = _env_int("MAX_CONTENT_LENGTH_MB", 200)
    MAX_CONTENT_LENGTH = MAX_UPLOAD_MB * 1024 * 1024
    MAX_FILES_PER_REQUEST = _env_int("MAX_FILES_PER_REQUEST", 20)
    # Gambar ke PDF biasanya berisi banyak halaman scan, jadi batasnya lebih longgar
    MAX_FILES_MERGE = _env_int("MAX_FILES_MERGE", 100)

    # File hasil dihapus otomatis setelah sekian menit
    FILE_RETENTION_MINUTES = _env_int("FILE_RETENTION_MINUTES", 60)

    # Jumlah proses paralel
    IMAGE_WORKERS = _env_int("IMAGE_WORKERS", 4)
    PDF_WORKERS = _env_int("PDF_WORKERS", 2)

    # Ghostscript: kosongkan agar dicari otomatis
    GHOSTSCRIPT_PATH = os.getenv("GHOSTSCRIPT_PATH", "")
    PDF_TIMEOUT_SECONDS = _env_int("PDF_TIMEOUT_SECONDS", 300)

    # ----- Upscale (Real-ESRGAN ncnn Vulkan) -----
    # Kosongkan agar dicari otomatis di tools/realesrgan-ncnn-vulkan atau PATH
    REALESRGAN_PATH = os.getenv("REALESRGAN_PATH", "")
    # RTX 3050 4GB: maksimal 2 proses bersamaan agar tidak kehabisan VRAM
    UPSCALE_WORKERS = _env_int("UPSCALE_WORKERS", 2)
    # Ukuran tile: kecil = hemat VRAM tapi lebih lambat. 0 = otomatis
    UPSCALE_TILE_SIZE = _env_int("UPSCALE_TILE_SIZE", 128)
    UPSCALE_GPU_ID = os.getenv("UPSCALE_GPU_ID", "")
    UPSCALE_MAX_FILES = _env_int("UPSCALE_MAX_FILES", 10)
    # Batas ukuran gambar (megapiksel) agar proses tidak berjam-jam / kehabisan memori
    UPSCALE_MAX_INPUT_MP = _env_float("UPSCALE_MAX_INPUT_MP", 30.0)
    UPSCALE_MAX_OUTPUT_MP = _env_float("UPSCALE_MAX_OUTPUT_MP", 200.0)
    # Jumlah gambar maksimal yang boleh menunggu di antrean (semua pengguna)
    UPSCALE_MAX_QUEUE = _env_int("UPSCALE_MAX_QUEUE", 30)
    UPSCALE_TIMEOUT_SECONDS = _env_int("UPSCALE_TIMEOUT_SECONDS", 900)

    # ----- Background Remover (rembg) -----
    BG_MAX_INPUT_MP = _env_float("BG_MAX_INPUT_MP", 25.0)

    # ----- Arsip (ekstraksi aman) -----
    ARCHIVE_MAX_EXTRACT_MB = _env_int("ARCHIVE_MAX_EXTRACT_MB", 500)
    ARCHIVE_MAX_EXTRACT_FILES = _env_int("ARCHIVE_MAX_EXTRACT_FILES", 2000)

    # PDF -> Gambar: batas jumlah halaman per PDF (mencegah abuse & memory blow-up)
    PDF_RENDER_MAX_PAGES = _env_int("PDF_RENDER_MAX_PAGES", 100)
    
    # ----- Office COM (Word / Excel / PowerPoint -> PDF) -----
    WORD_TIMEOUT_SECONDS = _env_int("WORD_TIMEOUT_SECONDS", 120)
    OFFICE_TIMEOUT_SECONDS = _env_int("OFFICE_TIMEOUT_SECONDS", 120)
    # Batas halaman PDF -> Word (pdf2docx sangat lambat untuk PDF besar)
    PDF_TO_WORD_MAX_PAGES = _env_int("PDF_TO_WORD_MAX_PAGES", 50)

    # ----- Konversi Video/Audio (FFmpeg) -----
    # Kosongkan agar dicari otomatis di PATH
    FFMPEG_PATH = os.getenv("FFMPEG_PATH", "")
    VIDEO_TIMEOUT_SECONDS = _env_int("VIDEO_TIMEOUT_SECONDS", 600)
    VIDEO_WORKERS = _env_int("VIDEO_WORKERS", 2)
    
    # ----- Excel & PowerPoint <-> PDF -----
    PDF_TO_PPT_MAX_PAGES = _env_int("PDF_TO_PPT_MAX_PAGES", 50)

    # ----- Telegram Downloader -----
    TELEGRAM_API_ID = os.getenv("TELEGRAM_API_ID", "")
    TELEGRAM_API_HASH = os.getenv("TELEGRAM_API_HASH", "")
    TELEGRAM_MAX_MESSAGES = _env_int("TELEGRAM_MAX_MESSAGES", 50) # Batasi untuk web

    # ----- Optional Local AI (Whisper & Tesseract OCR) -----
    WHISPER_MODEL_DEFAULT = os.getenv("WHISPER_MODEL_DEFAULT", "base").strip().lower()
    WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "auto").strip().lower()
    WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8").strip().lower()
    TESSERACT_PATH = os.getenv("TESSERACT_PATH", "").strip()
    AI_WORKERS = _env_int("AI_WORKERS", 1)

    # ----- Keamanan, proxy, rate limit & status sistem -----
    CSRF_ENABLED = True
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    TRUST_PROXY_HOPS = _env_int("TRUST_PROXY_HOPS", 0)
    SYSTEM_STATUS_CACHE_SECONDS = _env_int("SYSTEM_STATUS_CACHE_SECONDS", 30)
