"""
Validator keamanan & magic bytes terpusat untuk OmniToolbox.
"""
import ipaddress
import zipfile
from pathlib import Path
from urllib.parse import urlparse

import pillow_heif
from PIL import Image

pillow_heif.register_heif_opener()

# Allowlist hostname resmi per platform (anti SSRF & CLI flag injection)
INSTAGRAM_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com", "instagr.am"}
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "music.youtube.com"}
TIKTOK_HOSTS = {"tiktok.com", "www.tiktok.com", "m.tiktok.com", "vm.tiktok.com", "vt.tiktok.com"}
TWITTER_HOSTS = {"twitter.com", "www.twitter.com", "mobile.twitter.com", "x.com", "www.x.com", "mobile.x.com"}
TELEGRAM_HOSTS = {"t.me", "www.t.me", "telegram.me", "www.telegram.me", "telegram.dog"}

_HEIF_BRANDS = {
    b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis",
    b"mif1", b"msf1", b"avif", b"avis",
}
_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ZIP_MAGICS = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
_RAR4_MAGIC = b"Rar!\x1a\x07\x00"
_RAR5_MAGIC = b"Rar!\x1a\x07\x01\x00"
_SEVENZ_MAGIC = b"7z\xbc\xaf\x27\x1c"


def validate_social_url(url: str, allowed_hosts: set[str]) -> tuple[str | None, str | None]:
    """
    Validasi URL media sosial secara ketat:
      - Menolak string kosong, karakter kontrol, spasi di dalam URL, dan awalan '-' (flag injection).
      - Hanya mengizinkan skema http/https.
      - Menolak IP literal, localhost, dan hostname .local (anti SSRF).
      - Memastikan hostname berada tepat di dalam allowlist.
    """
    cleaned = (url or "").strip()
    if not cleaned:
        return None, "URL tidak boleh kosong."
    if cleaned.startswith("-"):
        return None, "URL tidak valid."
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return None, "URL mengandung karakter tidak valid."

    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None, "Format URL tidak valid."

    if parsed.scheme.lower() not in ("http", "https"):
        return None, "URL harus menggunakan protokol http atau https."

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return None, "URL harus menyertakan nama domain yang valid."

    if host == "localhost" or host.endswith(".local"):
        return None, "URL lokal tidak diizinkan."

    try:
        ipaddress.ip_address(host)
        return None, "Alamat IP langsung tidak diizinkan."
    except ValueError:
        pass

    if host not in allowed_hosts:
        return None, "Domain URL tidak didukung untuk fitur ini."

    return cleaned, None


def _read_header(path, size: int = 16) -> bytes:
    try:
        with open(path, "rb") as fh:
            return fh.read(size)
    except OSError:
        return b""


def is_image_file(path) -> bool:
    """Validasi gambar berdasarkan magic bytes lalu verifikasi struktur dengan Pillow."""
    header = _read_header(path, 16)
    if not header:
        return False

    magic_ok = (
        header.startswith(b"\xff\xd8\xff")  # JPEG
        or header.startswith(b"\x89PNG\r\n\x1a\n")  # PNG
        or (len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP")  # WebP
        or header.startswith(b"BM")  # BMP
        or (len(header) >= 12 and header[4:8] == b"ftyp" and header[8:12].lower() in _HEIF_BRANDS)  # HEIC/HEIF
    )
    if not magic_ok:
        return False

    try:
        with Image.open(path) as img:
            img.verify()
        return True
    except Exception:  # noqa: BLE001
        return False


def is_archive_file(path) -> bool:
    """Validasi file arsip (.zip, .rar, .7z) berdasarkan ekstensi dan magic bytes."""
    p = Path(path)
    ext = p.suffix.lower()
    header = _read_header(p, 16)
    if not header:
        return False

    if ext == ".zip":
        return header.startswith(_ZIP_MAGICS)
    if ext == ".rar":
        return header.startswith(_RAR4_MAGIC) or header.startswith(_RAR5_MAGIC)
    if ext == ".7z":
        return header.startswith(_SEVENZ_MAGIC)
    return False


def is_pdf_file(path) -> bool:
    """Cek signature '%PDF-' di 1024 byte pertama."""
    try:
        with open(path, "rb") as fh:
            return b"%PDF-" in fh.read(1024)
    except OSError:
        return False


def _has_ooxml_entries(path, required_prefix: str, required_file: str | None = None) -> bool:
    header = _read_header(path, 4)
    if not header.startswith(b"PK\x03\x04"):
        return False
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            if "[Content_Types].xml" not in names:
                return False
            if required_file and required_file in names:
                return True
            if required_prefix:
                return any(n.startswith(required_prefix) for n in names)
            return True
    except (OSError, zipfile.BadZipFile):
        return False


def is_word_file(path) -> bool:
    """Validasi .docx sebagai arsip OOXML Word yang sah."""
    return _has_ooxml_entries(path, "word/", "word/document.xml")


def is_excel_file(path) -> bool:
    """Validasi .xlsx (OOXML) atau .xls (OLE2)."""
    ext = Path(path).suffix.lower()
    if ext == ".xls":
        return _read_header(path, 8).startswith(_OLE2_MAGIC)
    if ext == ".xlsx":
        return _has_ooxml_entries(path, "xl/", "xl/workbook.xml")
    return _has_ooxml_entries(path, "xl/", "xl/workbook.xml") or _read_header(path, 8).startswith(_OLE2_MAGIC)


def is_ppt_file(path) -> bool:
    """Validasi .pptx (OOXML) atau .ppt (OLE2)."""
    ext = Path(path).suffix.lower()
    if ext == ".ppt":
        return _read_header(path, 8).startswith(_OLE2_MAGIC)
    if ext == ".pptx":
        return _has_ooxml_entries(path, "ppt/", "ppt/presentation.xml")
    return _has_ooxml_entries(path, "ppt/", "ppt/presentation.xml") or _read_header(path, 8).startswith(_OLE2_MAGIC)


def is_video_file(path) -> bool:
    """Cek signature file video via header magic bytes (cepat, tanpa ffprobe)."""
    header = _read_header(path, 12)
    if not header:
        return False
    # MP4 / MOV / M4V / 3GP: box ftyp pada offset 4
    if len(header) >= 8 and header[4:8] == b"ftyp":
        return True
    # AVI: RIFF....AVI
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"AVI ":
        return True
    # MKV / WebM: EBML header
    if header[:4] == b"\x1a\x45\xdf\xa3":
        return True
    return False
