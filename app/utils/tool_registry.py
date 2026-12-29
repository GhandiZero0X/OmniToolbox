"""
Single source of truth untuk katalog alat OmniToolbox:
  - Sidebar navigation (6 suite)
  - Breadcrumbs & page metadata
  - Command Palette (Ctrl+K) search index
  - Overview Dashboard Tool Directory
"""
from flask import url_for

from .i18n import SUPPORTED_LANGUAGES, get_locale, t

SUITES = [
    {"id": "overview", "label": "Overview", "icon": "layout-grid", "endpoint": "main.index"},
    {"id": "image", "label": "Image", "icon": "image"},
    {"id": "media", "label": "Media", "icon": "film"},
    {"id": "pdf", "label": "PDF & Docs", "icon": "file-text"},
    {"id": "archive", "label": "Archive", "icon": "archive"},
    {"id": "social", "label": "Social & Scrapers", "icon": "globe"},
    {"id": "utils", "label": "Dev & Utilities", "icon": "braces"},
    {"id": "ai", "label": "Local AI", "icon": "sparkles"},
]

TOOLS = [
    # ---- Image Suite ----
    {
        "id": "image-convert",
        "endpoint": "image.convert_page",
        "suite": "image",
        "name": "Convert Image",
        "short_desc": "Convert between HEIC, JPG, JPEG, PNG, and WebP with EXIF orientation & ICC preservation.",
        "icon": "arrow-left-right",
        "formats": ["HEIC", "JPG", "PNG", "WebP"],
        "keywords": "heic heif jpg jpeg png webp iphone photo convert format gambar konversi",
        "requires": None,
    },
    {
        "id": "image-compress",
        "endpoint": "image.compress_page",
        "suite": "image",
        "name": "Compress Image",
        "short_desc": "Reduce image file sizes with tunable quality and smart PNG quantization.",
        "icon": "minimize-2",
        "formats": ["JPG", "PNG", "WebP", "HEIC"],
        "keywords": "compress shrink optimize size jpg png webp heic kompres gambar kecilkan",
        "requires": None,
    },
    {
        "id": "image-upscale",
        "endpoint": "image.upscale_page",
        "suite": "image",
        "name": "AI Upscale",
        "short_desc": "Enlarge photos or anime up to 4x using local Real-ESRGAN Vulkan GPU models.",
        "icon": "maximize-2",
        "formats": ["2x", "3x", "4x"],
        "keywords": "upscale enhance enlarge super resolution ai gpu realesrgan vulkan anime photo perbesar",
        "requires": "realesrgan.available",
    },
    {
        "id": "image-remove-bg",
        "endpoint": "image.remove_bg_page",
        "suite": "image",
        "name": "Remove Background",
        "short_desc": "Isolate foreground subjects automatically into transparent PNG or solid color.",
        "icon": "scissors",
        "formats": ["PNG", "JPG"],
        "keywords": "remove background cutout transparent alpha rembg ai hapus latar belakang",
        "requires": None,
    },
    {
        "id": "image-watermark",
        "endpoint": "image.watermark_page",
        "suite": "image",
        "name": "Remove Text / Watermark",
        "short_desc": "Batch-clean text overlays from a selected region using OpenCV inpainting.",
        "icon": "eraser",
        "formats": ["JPG", "PNG", "WebP"],
        "keywords": "watermark text remove inpaint clean roi opencv hapus teks",
        "requires": None,
    },
    {
        "id": "image-resize",
        "endpoint": "image.resize_page",
        "suite": "image",
        "name": "Resize & Crop Preset",
        "short_desc": "Batch-resize by pixels, percent, social ratios, or Indonesian Pas Foto presets.",
        "icon": "scaling",
        "formats": ["JPG", "PNG", "WebP"],
        "keywords": "resize crop preset square 1:1 4:5 16:9 9:16 pas foto 2x3 3x4 4x6 dpi ubah ukuran",
        "requires": None,
    },
    {
        "id": "image-exif",
        "endpoint": "image.exif_page",
        "suite": "image",
        "name": "EXIF & Metadata Stripper",
        "short_desc": "Inspect camera/GPS metadata and strip all EXIF, IPTC, and XMP data in one click.",
        "icon": "shield-off",
        "formats": ["JPG", "PNG", "WebP"],
        "keywords": "exif metadata gps privacy strip clean camera location hapus metadata",
        "requires": None,
    },
    {
        "id": "image-watermark-add",
        "endpoint": "image.watermark_add_page",
        "suite": "image",
        "name": "Add Watermark",
        "short_desc": "Batch-stamp custom text or PNG/WebP logo watermarks with live canvas preview.",
        "icon": "type",
        "formats": ["JPG", "PNG", "WebP"],
        "keywords": "watermark add stamp logo text copyright tile tambah watermark",
        "requires": None,
    },
    {
        "id": "image-favicon",
        "endpoint": "image.favicon_page",
        "suite": "image",
        "name": "Favicon & App Icon Pack",
        "short_desc": "Generate multi-res ICO, PNGs, apple-touch-icon, webmanifest, and HTML snippet ZIP.",
        "icon": "app-window",
        "formats": ["ICO", "PNG", "ZIP"],
        "keywords": "favicon icon pack ico pwa apple-touch-icon webmanifest android chrome",
        "requires": None,
    },

    # ---- Media Suite ----
    {
        "id": "media-convert",
        "endpoint": "media.convert_page",
        "suite": "media",
        "name": "Convert Video / Audio",
        "short_desc": "Transcode MOV, MKV, AVI, WebM to MP4/MOV or extract MP3 audio via FFmpeg.",
        "icon": "film",
        "formats": ["MP4", "MOV", "MP3"],
        "keywords": "video audio convert transcode mov mp4 mkv avi webm 3gp mp3 extract ffmpeg konversi",
        "requires": "ffmpeg.available",
    },
    {
        "id": "media-compress",
        "endpoint": "media.compress_page",
        "suite": "media",
        "name": "Compress Video",
        "short_desc": "Shrink MP4, MOV, or MKV video size with CRF presets powered by FFmpeg.",
        "icon": "gauge",
        "formats": ["MP4", "MOV", "MKV"],
        "keywords": "compress video shrink crf h264 mp4 mov mkv ffmpeg kompres video",
        "requires": "ffmpeg.available",
    },
    {
        "id": "media-trim",
        "endpoint": "media.trim_page",
        "suite": "media",
        "name": "Video Trimmer",
        "short_desc": "Cut video clips using instant stream copy or frame-accurate H.264 re-encoding.",
        "icon": "scissors",
        "formats": ["MP4", "MOV", "MKV"],
        "keywords": "trim cut clip video start end ffmpeg copy reencode potong video",
        "requires": "ffmpeg.available",
    },
    {
        "id": "media-to-gif",
        "endpoint": "media.to_gif_page",
        "suite": "media",
        "name": "Video to GIF / WebP",
        "short_desc": "Convert video clips into high-quality palette GIF or animated WebP loops.",
        "icon": "clapperboard",
        "formats": ["GIF", "WebP"],
        "keywords": "gif webp animated loop fps palette video to gif convert ffmpeg animasi",
        "requires": "ffmpeg.available",
    },
    {
        "id": "media-audio-convert",
        "endpoint": "media.audio_convert_page",
        "suite": "media",
        "name": "Audio Converter",
        "short_desc": "Convert and optionally trim MP3, WAV, FLAC, M4A, and OGG audio files.",
        "icon": "music",
        "formats": ["MP3", "WAV", "FLAC", "M4A", "OGG"],
        "keywords": "audio convert trim mp3 wav flac m4a aac ogg bitrate ffmpeg suara",
        "requires": "ffmpeg.available",
    },
    {
        "id": "media-audio-track",
        "endpoint": "media.audio_track_page",
        "suite": "media",
        "name": "Mute / Replace Audio",
        "short_desc": "Strip audio tracks losslessly or replace a video soundtrack with a new audio file.",
        "icon": "volume-x",
        "formats": ["MP4", "MOV", "AAC"],
        "keywords": "mute silence remove replace swap audio track soundtrack video ffmpeg",
        "requires": "ffmpeg.available",
    },

    # ---- PDF & Docs Suite ----
    {
        "id": "pdf-compress",
        "endpoint": "pdf.compress_page",
        "suite": "pdf",
        "name": "Compress PDF",
        "short_desc": "Optimize PDF size from screen (72 DPI) to prepress (300 DPI) via Ghostscript.",
        "icon": "file-down",
        "formats": ["PDF"],
        "keywords": "compress pdf shrink size ghostscript dpi ebook screen printer kompres",
        "requires": "ghostscript.available",
    },
    {
        "id": "pdf-merge",
        "endpoint": "pdf.merge_page",
        "suite": "pdf",
        "name": "Merge PDF",
        "short_desc": "Combine multiple PDF documents into a single file in custom page order.",
        "icon": "files",
        "formats": ["PDF"],
        "keywords": "merge combine join concat pdf gabung",
        "requires": None,
    },
    {
        "id": "pdf-split",
        "endpoint": "pdf.split_page",
        "suite": "pdf",
        "name": "Split PDF",
        "short_desc": "Burst every page into separate PDFs or extract exact page ranges.",
        "icon": "split",
        "formats": ["PDF"],
        "keywords": "split extract pages range burst pdf pisahkan pecah",
        "requires": None,
    },
    {
        "id": "pdf-organize",
        "endpoint": "pdf.organize_page",
        "suite": "pdf",
        "name": "Organize PDF",
        "short_desc": "Visually reorder, rotate, delete, and merge pages across multiple PDFs.",
        "icon": "grid",
        "formats": ["PDF"],
        "keywords": "organize reorder rotate delete pages sort pdf atur halaman",
        "requires": None,
    },
    {
        "id": "pdf-images-to-pdf",
        "endpoint": "pdf.images_to_pdf_page",
        "suite": "pdf",
        "name": "Images to PDF",
        "short_desc": "Compile ordered images into A4, Letter, or native-size PDF without JPEG recompression.",
        "icon": "file-image",
        "formats": ["JPG", "PNG", "PDF"],
        "keywords": "images to pdf jpg png heic webp scan a4 letter gambar ke pdf",
        "requires": None,
    },
    {
        "id": "pdf-to-image",
        "endpoint": "pdf.pdf_to_image_page",
        "suite": "pdf",
        "name": "PDF to Image",
        "short_desc": "Render PDF pages to JPG or PNG with selectable 72 to 300 DPI resolution.",
        "icon": "images",
        "formats": ["PDF", "JPG", "PNG"],
        "keywords": "pdf to image render export jpg png dpi pdf ke gambar",
        "requires": None,
    },
    {
        "id": "pdf-word-to-pdf",
        "endpoint": "pdf.word_to_pdf_page",
        "suite": "pdf",
        "name": "Word to PDF",
        "short_desc": "Convert .docx documents to layout-faithful PDF via local Microsoft Word.",
        "icon": "file-type",
        "formats": ["DOCX", "PDF"],
        "keywords": "word docx to pdf office microsoft convert dokumen",
        "requires": "ms_office.word",
    },
    {
        "id": "pdf-to-word",
        "endpoint": "pdf.pdf_to_word_page",
        "suite": "pdf",
        "name": "PDF to Word",
        "short_desc": "Extract text-based PDF documents into editable .docx files.",
        "icon": "file-text",
        "formats": ["PDF", "DOCX"],
        "keywords": "pdf to word docx editable extract convert",
        "requires": None,
    },
    {
        "id": "office-excel-to-pdf",
        "endpoint": "office.excel_page",
        "suite": "pdf",
        "name": "Excel to PDF",
        "short_desc": "Export .xls and .xlsx workbooks to PDF using local Microsoft Excel.",
        "icon": "sheet",
        "formats": ["XLSX", "XLS", "PDF"],
        "keywords": "excel xls xlsx spreadsheet to pdf office microsoft",
        "requires": "ms_office.excel",
    },
    {
        "id": "office-ppt-to-pdf",
        "endpoint": "office.ppt_page",
        "suite": "pdf",
        "name": "PowerPoint to PDF",
        "short_desc": "Convert .ppt and .pptx slide decks to PDF via local Microsoft PowerPoint.",
        "icon": "presentation",
        "formats": ["PPTX", "PPT", "PDF"],
        "keywords": "powerpoint ppt pptx slides presentation to pdf office microsoft",
        "requires": "ms_office.powerpoint",
    },
    {
        "id": "office-pdf-to-ppt",
        "endpoint": "office.pdf_to_ppt_page",
        "suite": "pdf",
        "name": "PDF to PowerPoint",
        "short_desc": "Turn PDF pages into 16:9 image-based .pptx presentation slides.",
        "icon": "presentation",
        "formats": ["PDF", "PPTX"],
        "keywords": "pdf to powerpoint ppt pptx slides presentation",
        "requires": None,
    },
    {
        "id": "pdf-lock-unlock",
        "endpoint": "pdf.lock_unlock_page",
        "suite": "pdf",
        "name": "Lock / Unlock PDF",
        "short_desc": "Encrypt PDFs with a password or remove password protection.",
        "icon": "lock",
        "formats": ["PDF"],
        "keywords": "lock unlock encrypt decrypt password protect pdf kunci buka",
        "requires": None,
    },
    {
        "id": "pdf-watermark",
        "endpoint": "pdf.watermark_page",
        "suite": "pdf",
        "name": "Watermark PDF",
        "short_desc": "Stamp diagonal translucent text watermarks across every page of a PDF.",
        "icon": "stamp",
        "formats": ["PDF"],
        "keywords": "watermark stamp text confidential rahasia pdf",
        "requires": None,
    },
    {
        "id": "pdf-sign",
        "endpoint": "pdf.sign_page",
        "suite": "pdf",
        "name": "Sign / Stamp PDF",
        "short_desc": "Visually place a drawn signature or PNG/WebP stamp onto any or all PDF pages.",
        "icon": "pen-tool",
        "formats": ["PDF", "PNG"],
        "keywords": "sign signature stamp materai paraf tanda tangan overlay pdf",
        "requires": None,
    },
    {
        "id": "pdf-page-numbers",
        "endpoint": "pdf.page_numbers_page",
        "suite": "pdf",
        "name": "Page Numbers & Header",
        "short_desc": "Stamp page numbers, headers, and footers with cover-page skip and custom templates.",
        "icon": "hash",
        "formats": ["PDF"],
        "keywords": "page numbers numbering header footer cover skip halaman nomor pdf",
        "requires": None,
    },
    {
        "id": "pdf-extract",
        "endpoint": "pdf.extract_page",
        "suite": "pdf",
        "name": "Extract Text & Images",
        "short_desc": "Extract page-by-page TXT/Markdown text or original embedded images into a ZIP.",
        "icon": "file-search",
        "formats": ["TXT", "MD", "ZIP"],
        "keywords": "extract text markdown images embedded assets xref pdf ekstrak teks gambar",
        "requires": None,
    },

    # ---- Archive Suite ----
    {
        "id": "zip-folder",
        "endpoint": "zip.folder_page",
        "suite": "archive",
        "name": "Create Archive",
        "short_desc": "Package files or entire folder trees into .zip, .7z, or .rar archives.",
        "icon": "folder-archive",
        "formats": ["ZIP", "7Z", "RAR"],
        "keywords": "zip 7z rar archive folder compress package buat arsip",
        "requires": None,
    },
    {
        "id": "zip-extract",
        "endpoint": "zip.extract_page",
        "suite": "archive",
        "name": "Extract Archive",
        "short_desc": "Safely unpack .zip, .7z, and .rar archives with Zip Slip protection.",
        "icon": "package-open",
        "formats": ["ZIP", "7Z", "RAR"],
        "keywords": "extract unzip unrar 7z unpack archive ekstrak arsip",
        "requires": None,
    },

    # ---- Social & Scrapers Suite ----
    {
        "id": "social-instagram",
        "endpoint": "social.instagram_page",
        "suite": "social",
        "name": "Instagram Downloader",
        "short_desc": "Download Reels, posts, carousels, and Stories via gallery-dl.",
        "icon": "camera",
        "formats": ["MP4", "JPG"],
        "keywords": "instagram ig reels story carousel photo video download",
        "requires": "cookies.platforms.instagram.available",
    },
    {
        "id": "social-youtube",
        "endpoint": "social.youtube_page",
        "suite": "social",
        "name": "YouTube Downloader",
        "short_desc": "Download YouTube videos up to 1080p MP4 or extract MP3 audio via yt-dlp.",
        "icon": "play-circle",
        "formats": ["MP4", "MP3"],
        "keywords": "youtube yt video mp4 mp3 audio 1080p 720p download yt-dlp",
        "requires": "social_tools.yt_dlp",
    },
    {
        "id": "social-tiktok",
        "endpoint": "social.tiktok_page",
        "suite": "social",
        "name": "TikTok Downloader",
        "short_desc": "Download watermark-free TikTok videos, photo slideshows, and stories.",
        "icon": "clapperboard",
        "formats": ["MP4", "JPG"],
        "keywords": "tiktok video photo slideshow story no watermark download",
        "requires": "social_tools.gallery_dl",
    },
    {
        "id": "social-twitter",
        "endpoint": "social.twitter_page",
        "suite": "social",
        "name": "X / Twitter Downloader",
        "short_desc": "Save photos and videos directly from an X / Twitter post URL.",
        "icon": "share-2",
        "formats": ["MP4", "JPG"],
        "keywords": "twitter x tweet post photo video download",
        "requires": "social_tools.gallery_dl",
    },
    {
        "id": "social-twitter-scrape",
        "endpoint": "social.twitter_scrape_page",
        "suite": "social",
        "name": "X / Twitter Scraper",
        "short_desc": "Collect media and CSV tweet metadata by keyword, hashtag, or @username.",
        "icon": "search",
        "formats": ["CSV", "ZIP"],
        "keywords": "twitter x scrape search hashtag keyword username csv dataset",
        "requires": "social_tools.gallery_dl",
    },
    {
        "id": "social-telegram",
        "endpoint": "social.telegram_page",
        "suite": "social",
        "name": "Telegram Downloader",
        "short_desc": "Archive photos, videos, and documents from Telegram channels or groups.",
        "icon": "send",
        "formats": ["ZIP"],
        "keywords": "telegram channel group media telethon download t.me",
        "requires": "telegram.ready",
    },

    # ---- Dev & Utilities Suite ----
    {
        "id": "utils-data-formatter",
        "endpoint": "utils.data_formatter_page",
        "suite": "utils",
        "name": "Data Formatter & Base64",
        "short_desc": "Validate, beautify, minify, and convert JSON, CSV, YAML, XML, plus Image ↔ Base64.",
        "icon": "braces",
        "formats": ["JSON", "CSV", "YAML", "XML", "B64"],
        "keywords": "json csv yaml xml format beautify minify convert validate base64 data uri image",
        "requires": None,
    },
    {
        "id": "utils-bulk-rename",
        "endpoint": "utils.bulk_rename_page",
        "suite": "utils",
        "name": "Bulk File Renamer",
        "short_desc": "Batch-rename files with live preview, regex replace, case rules, and zero-padded numbering.",
        "icon": "file-cog",
        "formats": ["ZIP", "REGEX"],
        "keywords": "bulk rename batch filename prefix suffix regex numbering snake kebab ubah nama",
        "requires": None,
    },

    # ---- Local AI Suite ----
    {
        "id": "ai-transcribe",
        "endpoint": "ai.transcribe_page",
        "suite": "ai",
        "name": "Transcribe & Subtitles",
        "short_desc": "Transcribe audio/video locally into TXT, SRT, VTT, or burned subtitles via faster-whisper.",
        "icon": "mic",
        "formats": ["SRT", "VTT", "TXT", "MP4"],
        "keywords": "whisper transcribe speech to text subtitle srt vtt caption audio video ai local",
        "requires": "whisper.ready",
    },
    {
        "id": "ai-ocr",
        "endpoint": "ai.ocr_page",
        "suite": "ai",
        "name": "OCR Image & Scanned PDF",
        "short_desc": "Extract copyable text or create searchable PDFs from scans using local Tesseract OCR.",
        "icon": "scan-text",
        "formats": ["TXT", "MD", "PDF"],
        "keywords": "ocr tesseract scan scanned pdf image to text searchable pdf ind eng ai",
        "requires": "ocr.available",
    },
]

_IMG_EXTS = [".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"]
_IMG_BMP_EXTS = [".jpg", ".jpeg", ".png", ".webp", ".bmp", ".heic", ".heif"]
_IMG_UPSCALE_EXTS = [".jpg", ".jpeg", ".png", ".webp", ".bmp"]
_VID_EXTS = [".mov", ".mp4", ".m4v", ".avi", ".mkv", ".webm", ".3gp"]
_AUD_EXTS = [".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"]
_PDF_EXTS = [".pdf"]
_ARCHIVE_EXTS = [".zip", ".7z", ".rar"]

_ACCEPTS_BY_ENDPOINT = {
    "image.convert_page": _IMG_EXTS,
    "image.compress_page": _IMG_EXTS,
    "image.upscale_page": _IMG_UPSCALE_EXTS,
    "image.remove_bg_page": _IMG_EXTS,
    "image.watermark_page": _IMG_BMP_EXTS,
    "image.resize_page": _IMG_EXTS,
    "image.exif_page": _IMG_EXTS,
    "image.watermark_add_page": _IMG_EXTS,
    "image.favicon_page": _IMG_EXTS,
    "media.convert_page": _VID_EXTS,
    "media.compress_page": _VID_EXTS,
    "media.trim_page": _VID_EXTS,
    "media.to_gif_page": _VID_EXTS,
    "media.audio_convert_page": _AUD_EXTS,
    "media.audio_track_page": _VID_EXTS,
    "pdf.compress_page": _PDF_EXTS,
    "pdf.merge_page": _PDF_EXTS,
    "pdf.split_page": _PDF_EXTS,
    "pdf.organize_page": _PDF_EXTS,
    "pdf.images_to_pdf_page": _IMG_EXTS,
    "pdf.pdf_to_image_page": _PDF_EXTS,
    "pdf.word_to_pdf_page": [".docx"],
    "pdf.pdf_to_word_page": _PDF_EXTS,
    "office.excel_page": [".xls", ".xlsx"],
    "office.ppt_page": [".ppt", ".pptx"],
    "office.pdf_to_ppt_page": _PDF_EXTS,
    "pdf.lock_unlock_page": _PDF_EXTS,
    "pdf.watermark_page": _PDF_EXTS,
    "pdf.sign_page": _PDF_EXTS,
    "pdf.page_numbers_page": _PDF_EXTS,
    "pdf.extract_page": _PDF_EXTS,
    "zip.folder_page": ["*"],
    "zip.extract_page": _ARCHIVE_EXTS,
    "utils.data_formatter_page": [".json", ".csv", ".yaml", ".yml", ".xml"],
    "utils.bulk_rename_page": ["*"],
    "ai.transcribe_page": _VID_EXTS + _AUD_EXTS,
    "ai.ocr_page": _IMG_EXTS + _PDF_EXTS,
}

for _tool in TOOLS:
    _tool["accepts_ext"] = list(_ACCEPTS_BY_ENDPOINT.get(_tool["endpoint"], []))

_TOOL_BY_ENDPOINT = {tool["endpoint"]: tool for tool in TOOLS}
_SUITE_BY_ID = {suite["id"]: suite for suite in SUITES}

# Pemetaan endpoint *_process / *_status -> endpoint *_page untuk .job_meta.json
_PROCESS_ENDPOINT_MAP = {
    "image.upscale_status": "image.upscale_page",
    "social.telegram_status": "social.telegram_page",
    "pdf.organize_save": "pdf.organize_page",
    "pdf.sign_apply": "pdf.sign_page",
    "ai.transcribe_status": "ai.transcribe_page",
    "ai.ocr_status": "ai.ocr_page",
}


def _localize_suite(suite: dict, lang: str | None = None) -> dict:
    key = f"nav.suites.{suite['id']}"
    translated = t(key, lang=lang)
    return {
        **suite,
        "label": suite["label"] if translated == key else translated,
    }


def _localize_tool(tool: dict, lang: str | None = None) -> dict:
    name_key = f"tools.{tool['id']}.name"
    desc_key = f"tools.{tool['id']}.short_desc"
    kw_key = f"tools.{tool['id']}.keywords"

    name_val = t(name_key, lang=lang)
    desc_val = t(desc_key, lang=lang)

    localized_name = tool["name"] if name_val == name_key else name_val
    localized_desc = tool["short_desc"] if desc_val == desc_key else desc_val

    # Keep multilingual searchability across all supported locales (EN / ID / JA)
    kw_parts: list[str] = [localized_name, tool["name"], tool["keywords"]]
    for loc in SUPPORTED_LANGUAGES:
        loc_name = t(name_key, lang=loc)
        loc_kw = t(kw_key, lang=loc)
        if loc_name != name_key:
            kw_parts.append(loc_name)
        if loc_kw != kw_key:
            kw_parts.append(loc_kw)
    combined_kw = " ".join(dict.fromkeys(part for part in kw_parts if part))

    return {
        **tool,
        "name": localized_name,
        "short_desc": localized_desc,
        "keywords": combined_kw,
    }


def resolve_tool_for_endpoint(endpoint: str | None, lang: str | None = None) -> dict | None:
    """Cari metadata alat dari endpoint page, process, atau status."""
    if not endpoint:
        return None
    tool = None
    if endpoint in _TOOL_BY_ENDPOINT:
        tool = _TOOL_BY_ENDPOINT[endpoint]
    elif endpoint in _PROCESS_ENDPOINT_MAP:
        tool = _TOOL_BY_ENDPOINT.get(_PROCESS_ENDPOINT_MAP[endpoint])
    elif endpoint.endswith("_process"):
        candidate = endpoint[:-len("_process")] + "_page"
        if candidate in _TOOL_BY_ENDPOINT:
            tool = _TOOL_BY_ENDPOINT[candidate]
    if not tool:
        return None
    active_lang = lang or get_locale()
    return _localize_tool(tool, lang=active_lang)


def build_chain_catalog(lang: str | None = None) -> list[dict]:
    """Katalog ringkas alat yang menerima input file (untuk dropdown 'Send to...')."""
    active_lang = lang or get_locale()
    suite_labels = {s["id"]: _localize_suite(s, lang=active_lang)["label"] for s in SUITES}
    catalog = []
    for raw_tool in TOOLS:
        accepts = raw_tool.get("accepts_ext") or []
        if not accepts:
            continue
        tool = _localize_tool(raw_tool, lang=active_lang)
        catalog.append({
            "id": tool["id"],
            "endpoint": tool["endpoint"],
            "name": tool["name"],
            "suite": suite_labels[tool["suite"]],
            "icon": tool["icon"],
            "url": url_for(tool["endpoint"]),
            "accepts_ext": accepts,
        })
    return catalog


def build_nav_context(active_endpoint: str | None, lang: str | None = None) -> dict:
    """Bangun konteks navigasi, breadcrumb, dan index pencarian Ctrl+K."""
    active_lang = lang or get_locale()
    localized_suites = [_localize_suite(s, lang=active_lang) for s in SUITES]
    suite_by_id = {s["id"]: s for s in localized_suites}
    localized_tools = [_localize_tool(tool, lang=active_lang) for tool in TOOLS]
    tool_by_endpoint = {tool["endpoint"]: tool for tool in localized_tools}

    suites_with_tools = []
    for suite in localized_suites:
        suite_tools = [tool for tool in localized_tools if tool["suite"] == suite["id"]]
        suites_with_tools.append({
            **suite,
            "tools": suite_tools,
        })

    current_tool = tool_by_endpoint.get(active_endpoint or "")
    current_suite = suite_by_id.get(current_tool["suite"]) if current_tool else suite_by_id["overview"]

    overview_name = t("dashboard.overview_name", lang=active_lang)
    overview_suite = suite_by_id["overview"]["label"]
    overview_desc = t("dashboard.overview_desc", lang=active_lang)
    overview_kw_parts = [overview_name, overview_suite]
    for loc in SUPPORTED_LANGUAGES:
        overview_kw_parts.append(t("dashboard.overview_name", lang=loc))
        overview_kw_parts.append(t("nav.suites.overview", lang=loc))
        overview_kw_parts.append(t("dashboard.overview_keywords", lang=loc))
    overview_kw = " ".join(dict.fromkeys(part for part in overview_kw_parts if part))

    search_index = [
        {
            "id": "overview",
            "name": overview_name,
            "suite": overview_suite,
            "suite_id": "overview",
            "desc": overview_desc,
            "icon": "layout-grid",
            "formats": [],
            "keywords": overview_kw.lower(),
            "url": url_for("main.index"),
        }
    ]
    for tool in localized_tools:
        suite_label = suite_by_id[tool["suite"]]["label"]
        all_suite_labels = " ".join(
            dict.fromkeys(t(f"nav.suites.{tool['suite']}", lang=loc) for loc in SUPPORTED_LANGUAGES)
        )
        search_index.append({
            "id": tool["id"],
            "name": tool["name"],
            "suite": suite_label,
            "suite_id": tool["suite"],
            "desc": tool["short_desc"],
            "icon": tool["icon"],
            "formats": tool["formats"],
            "keywords": f"{tool['name']} {all_suite_labels} {' '.join(tool['formats'])} {tool['keywords']}".lower(),
            "url": url_for(tool["endpoint"]),
        })

    return {
        "tool_suites": suites_with_tools,
        "tool_catalog": localized_tools,
        "current_tool": current_tool,
        "current_suite": current_suite,
        "tool_search_index": search_index,
        "tool_chain_map": build_chain_catalog(lang=active_lang),
    }
