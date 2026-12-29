# OmniToolbox

> A localhost-first web utility suite to convert, compress, merge, organize, upscale, archive, download, and scrape images, video, audio, documents, and social media in one workspace.

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?style=flat-square&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-MVC-lightgrey?style=flat-square&logo=flask&logoColor=white)
![Frontend](https://img.shields.io/badge/UI-Vanilla%20JS%20%2B%20Design%20System-2563eb?style=flat-square)
![FFmpeg](https://img.shields.io/badge/FFmpeg-optional-green?style=flat-square&logo=ffmpeg&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green.svg?style=flat-square)

---

## Features

### Image Suite (9 tools)
- **Convert Image:** Batch-convert between **HEIC, HEIF, JPG, JPEG, PNG, and WebP** with EXIF orientation and ICC profile preservation.
- **Compress Image:** Reduce JPG, JPEG, PNG, WebP, and HEIC file sizes with tunable quality and smart PNG quantization.
- **AI Upscale (Real-ESRGAN):** Enlarge images by **2x, 3x, or 4x** using Real-ESRGAN ncnn Vulkan (photo and anime models) with background queueing and live progress polling.
- **Remove Text / Watermark:** Clean text overlays from selected ROI regions via OpenCV inpainting with interactive mask drawing, presets, undo, and reset.
- **Remove Background:** Automatically cut out foreground subjects using `rembg` with transparent PNG or solid-color background preview.
- **Resize & Crop Preset:** Batch-resize or crop by exact pixels, percentage (`10%–200%`), social ratios (`1:1`, `4:5`, `16:9`, `9:16`), or Indonesian Pas Foto 300 DPI presets (`2×3`, `3×4`, `4×6`).
- **EXIF & Metadata Stripper:** Inspect camera/lens/exposure/GPS metadata (with privacy warning badges) and strip all EXIF, GPS, IPTC, XMP, and comment chunks in one click.
- **Add Watermark:** Batch-stamp custom text or PNG/WebP logos using a 9-point grid or diagonal tiling with live `<canvas>` preview.
- **Favicon & App Icon Pack:** Generate multi-resolution `favicon.ico` (`16`/`32`/`48`), PNG icons, `apple-touch-icon.png` (`180`), Android Chrome icons (`192`/`512`), `site.webmanifest`, and HTML `<head>` snippet in one ZIP.

### Media Suite (6 tools — Video & Audio)
- **Convert Video / Audio:** Transcode MOV, MP4, M4V, AVI, MKV, WebM, and 3GP to **MP4** or **MOV**, or extract **MP3** audio tracks via FFmpeg.
- **Compress Video:** Shrink MP4, MOV, MKV, AVI, and WebM videos using configurable H.264 FFmpeg presets.
- **Video Trimmer:** Cut video clips with fast stream copy (`-c copy`) or frame-accurate H.264/AAC re-encoding, paired with a local `<video>` preview and **Set Start / Set End** buttons.
- **Video to GIF / WebP:** Convert videos into high-quality two-stage palette GIFs or compact animated WebP loops with clamped FPS, width, loop mode, and optional clip range.
- **Audio Converter:** Batch-convert and optionally trim **MP3, WAV, FLAC, M4A, and OGG** files with configurable bitrate and single-file `<audio>` preview.
- **Mute / Replace Audio:** Losslessly strip audio tracks (`-c:v copy -an`) or mux a replacement audio track (`shortest` or `loop_audio`).

### Document & PDF Suite (16 tools)
- **Images to PDF:** Combine ordered images into a single PDF (native image size, A4, or Letter) with margin settings.
- **PDF to Image:** Export PDF pages as **JPG** or **PNG** with configurable DPI (`72–300`).
- **Merge PDF:** Combine multiple PDFs into one document in custom order.
- **Split PDF:** Burst every page into separate PDFs or extract specific page ranges.
- **Organize PDF:** Visually arrange pages across multiple PDFs with drag-and-drop reordering (`SortableJS 1.15.6`), per-page `90°` rotation, deletion, color-coded source borders, and zoom preview.
- **Compress PDF:** Reduce PDF file sizes using Ghostscript presets.
- **Word to PDF:** Convert `.docx` documents to PDF via isolated Microsoft Word COM automation (legacy `.doc` is not supported—re-save as `.docx`).
- **PDF to Word:** Convert text-based PDFs into editable `.docx` files.
- **Excel to PDF & PowerPoint to PDF:** Export `.xls`/`.xlsx` and `.ppt`/`.pptx` files to PDF via isolated Microsoft Office COM automation.
- **PDF to PowerPoint:** Turn PDF pages into image-based `16:9` `.pptx` presentations.
- **Lock / Unlock PDF:** Encrypt PDFs with password protection or decrypt password-protected PDFs.
- **Watermark PDF:** Stamp diagonal translucent text watermarks across every page of a PDF.
- **Sign / Stamp PDF:** Visually place a drawn transparent signature or uploaded PNG/WebP stamp directly on PDF page previews (draggable, resizable, single page or all pages).
- **Page Numbers & Header:** Stamp page numbers (`{page}`, `{total}` safe templates), custom headers, and footers with optional cover-page skipping.
- **Extract Text & Images:** Extract page-by-page `.txt` / `.md` text or deduplicated original embedded images into a ZIP.

### Archive Utility (2 tools)
- **Create Archive:** Package files or nested folders into `.zip`, `.7z`, or `.rar` while preserving folder structure. Supports ZIP compression level selection (`deflate` / `store`).
- **Extract Archive:** Safely unpack `.zip`, `.7z`, and `.rar` archives with Zip Slip, symlink, and Zip Bomb protections.

### Social Media Downloader & Scraper (6 tools)
- **Instagram Downloader:** Download Reels, posts, carousels, and Stories via `gallery-dl` (supports video-only and thumbnail-only Story modes).
- **YouTube Downloader:** Download videos up to `1080p` MP4 or extract best-quality MP3 audio via `yt-dlp` + FFmpeg.
- **TikTok Downloader:** Download watermark-free videos, photo slideshows, and stories via `gallery-dl`.
- **X / Twitter Downloader:** Save photos and videos from X / Twitter post URLs via `gallery-dl`.
- **X / Twitter Scraper:** Collect tweet text metadata (`CSV`) and media by keyword, hashtag, or `@username`, bundled into a single `.zip`.
- **Telegram Downloader:** Archive photos, videos, and documents from Telegram channels, groups, or message links as an async background ZIP job via `Telethon`.

### Dev & Utilities Suite (2 tools)
- **Data Formatter & Base64:** Validate, beautify, minify, and safely convert between **JSON, CSV, YAML, and XML** (using `yaml.safe_load` and `defusedxml` against XXE / Billion Laughs), plus **Image ↔ Base64 / Data URI** encode & decode.
- **Bulk File Renamer:** Batch-rename files or folders with live preview, prefix/suffix, regex find & replace (with ReDoS guard), case transforms (`snake`/`kebab`/`title`), zero-padded sequential numbering, deterministic collision dedup, and ZIP export.

### Local AI Suite (2 optional tools)
- **Transcribe & Subtitles (Whisper):** Transcribe local audio or video into `.txt`, `.srt`, `.vtt`, or subtitle-burned `.mp4` using `faster-whisper` + FFmpeg in an isolated async worker queue.
- **OCR Image & Scanned PDF (Tesseract):** Extract copyable `.txt`/`.md` text or generate selectable **Searchable PDFs** from photos and scanned PDFs using `pytesseract` + Tesseract OCR.

### Workspace & Local Readiness
- **Custom Light / Dark Design System** with zero Node/Webpack/Vite build step and zero Bootstrap dependency.
- **Offline-safe monochrome Lucide SVG icons** (no UI emojis).
- **`Ctrl+K` / `Cmd+K` Command Palette** to jump to any tool by name or format.
- **Tool Chaining ("Send to Tool"):** Send any processed file directly into a compatible downstream tool (e.g., YouTube MP4 → Whisper Transcriber, Background Remover PNG → Resize, Merged PDF → Sign PDF) via safe same-origin Blob handoff.
- **Recent Jobs Drawer:** Topbar **History** slide-over drawer listing recent outputs with live retention countdowns, Download/ZIP links, **Send to** actions, and CSRF-protected delete (`GET`/`DELETE /api/recent-jobs`).
- **Saved Presets (`localStorage`):** Save, apply, and delete reusable tool configurations per page (never stores files, passwords, or CSRF tokens).
- **Live Engine Status (`GET /api/system-status`)** displaying cached availability of FFmpeg, Ghostscript, Microsoft Office, WinRAR/UnRAR, Real-ESRGAN, `yt-dlp`/`gallery-dl`, Telegram, platform `cookies*.txt`, Whisper AI, and Tesseract OCR.

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Backend** | Python 3.10+, Flask 3 (MVC architecture, Blueprints) |
| **Frontend** | HTML5, Jinja2 macros, custom Design System CSS (`Light`/`Dark`), offline Lucide SVG icons, Vanilla JS (`OmniUI` core modules), `Ctrl+K` Command Palette |
| **Sortable Grid** | `SortableJS 1.15.6` (loaded only on Organize PDF) |
| **Testing** | `pytest` (offline-safe security, API, and job queue test suite) |
| **Production server** | Gunicorn (behind Nginx, optional) |

### Processing Engines

| Feature | Library / System Tool |
| :--- | :--- |
| **Image convert & compress** | `Pillow`, `pillow-heif` |
| **Remove text / watermark** | `opencv-python-headless`, `numpy` (`cv2.inpaint`) |
| **AI Background Remover** | `rembg`, `onnxruntime` |
| **Image upscale** | **Real-ESRGAN ncnn Vulkan** (Vulkan GPU required) |
| **Video & audio transcode/compress** | **FFmpeg** (system binary) |
| **PDF manipulation** | `pypdf`, `PyMuPDF` (`fitz`), `img2pdf`, `cryptography` |
| **Office ↔ PDF** | `win32com.client` (isolated Windows worker), `pdf2docx`, `python-pptx` |
| **Compress PDF** | **Ghostscript** (system binary) |
| **Archive handling** | `zipfile`, `py7zr`, `rarfile`, **WinRAR / UnRAR / 7-Zip** |
| **Social downloads & scraping** | `yt-dlp`, `gallery-dl` |
| **Telegram downloads** | `Telethon` |
| **Data formatting & XXE-safe XML** | `PyYAML` (`safe_load`), `defusedxml` |
| **Local AI Transcription (optional)** | `faster-whisper`, **FFmpeg** |
| **Local AI OCR (optional)** | `pytesseract`, **Tesseract OCR** |

> **OpenCV note:** Install only `opencv-python-headless`. Do not install alongside `opencv-python` or `opencv-contrib-python`.

---

## Prerequisites

- **Python 3.10+** (tested on Python 3.12 on Windows)
- **FFmpeg** (optional, required for Media Suite & YouTube HD/MP3 muxing)
- **Ghostscript** (optional, required for Compress PDF)
- **Microsoft Office** (Word, Excel, PowerPoint on Windows — required for Office → PDF conversions; `.docx`/`.xlsx`/`.xls`/`.pptx`/`.ppt`)
- **WinRAR / UnRAR / 7-Zip** (optional):
  - Creating `.rar` archives requires **WinRAR** (`rar.exe`).
  - Extracting `.rar` archives requires **`unrar`**, **`bsdtar`**, or **`7z`** available on `PATH` (or installed in standard Windows `Program Files` paths for WinRAR / 7-Zip).
- **Vulkan-compatible GPU** (optional, required for Real-ESRGAN AI Upscale)

### Install Common System Tools (Windows)

```powershell
# FFmpeg
winget install Gyan.FFmpeg -e

# Ghostscript
winget install ArtifexSoftware.GhostScript -e

# Optional: Tesseract OCR (for /ai/ocr)
winget install UB-Mannheim.TesseractOCR -e
```

### Optional: Install Local AI Dependencies (Whisper & OCR)
Base OmniToolbox boots cleanly without ML dependencies. To enable `/ai/transcribe` and `/ai/ocr`:
```powershell
pip install -r requirements-ai.txt
```
- **Whisper models** (`tiny`, `base`, `small`, `medium`) download locally on first transcription run.
- **Indonesian OCR (`ind`):** Download `ind.traineddata` from [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) and place it inside `C:\Program Files\Tesseract-OCR\tessdata\`.

---

## Getting Started (Local Installation)

### 1. Clone and enter the repository
```powershell
git clone https://github.com/username/omni-toolbox.git
cd omni-toolbox
```

### 2. Create and activate a virtual environment
```powershell
python -m venv venv
venv\Scripts\Activate.ps1   # Windows PowerShell
# source venv/bin/activate  # Linux/macOS
```

### 3. Install dependencies
```powershell
pip install -r requirements.txt
# Optional: test runner
pip install -r requirements-dev.txt
```

### 4. Configure environment variables
```powershell
Copy-Item .env.example .env   # Windows PowerShell
# cp .env.example .env        # Linux/macOS
```

### 5. Optional: Set up Real-ESRGAN (AI Upscale)
```powershell
python setup_realesrgan.py
```

### 6. Optional: Set up Telegram Downloader
1. Obtain `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` from <https://my.telegram.org>.
2. Add them to `.env`.
3. Run the one-time interactive login helper to create `session/telegram_session.session`:
   ```powershell
   python setup_telegram.py
   ```
4. Never commit `session/` or `*.session*` files (already listed in `.gitignore`).

### 7. Optional: Social Media Cookies (`cookies*.txt`)
Instagram, TikTok, and X/Twitter often block anonymous requests.
1. Export browser cookies in Netscape format (e.g. via **"Get cookies.txt LOCALLY"**).
2. Save as `cookies.txt` in the project root, or per-platform files (`cookies_instagram.txt`, `cookies_twitter.txt`, `cookies_tiktok.txt`, `cookies_youtube.txt`).
3. Platform-specific cookie files automatically take priority over `cookies.txt`. All `cookies*.txt` files are git-ignored.

### 8. Run the server
```powershell
python run.py
```

> **Windows localhost note:** `run.py` runs with `use_reloader=False` so creating temporary files inside `uploads/` or `outputs/` never restarts Flask mid-request.

Open `http://127.0.0.1:5000` in your browser. Inspect local engine readiness anytime at `http://127.0.0.1:5000/api/system-status` (add `?refresh=1` to bypass cache).

---

## Configuration (`.env`)

Values below match the defaults in `app/config.py` and `.env.example`:

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `FLASK_ENV` | `development` | Set to `production` when deploying (enables strict `SECRET_KEY` startup guard) |
| `SECRET_KEY` | `dev-secret-change-me` | Required strong random secret when `FLASK_ENV != development` |
| `PORT` | `5000` | HTTP port for `python run.py` |
| `TRUST_PROXY_HOPS` | `0` | Number of trusted reverse-proxy hops for `Werkzeug` `ProxyFix` (`0` = disabled locally) |
| `RATELIMIT_STORAGE_URI` | `memory://` | `Flask-Limiter` storage backend (e.g. `redis://localhost:6379` in multi-worker production) |
| `MAX_CONTENT_LENGTH_MB` | `200` | Max total HTTP upload payload size (MB) |
| `MAX_FILES_PER_REQUEST` | `20` | Max files per standard batch request |
| `MAX_FILES_MERGE` | `100` | Max files for Images to PDF / Merge PDF |
| `FILE_RETENTION_MINUTES` | `60` | Background cleanup retention for `uploads/` and `outputs/` |
| `IMAGE_WORKERS` | `4` | Parallel worker threads for image processing |
| `PDF_WORKERS` | `2` | Parallel worker threads for PDF processing |
| `GHOSTSCRIPT_PATH` | `""` | Auto-detect `gswin64c` / `gs` when empty |
| `PDF_TIMEOUT_SECONDS` | `300` | Ghostscript compression timeout |
| `REALESRGAN_PATH` | `""` | Auto-detect `tools/realesrgan-ncnn-vulkan` or `PATH` |
| `UPSCALE_WORKERS` | `2` | Parallel GPU upscale workers |
| `UPSCALE_TILE_SIZE` | `128` | Tile size (`0` = auto; smaller saves VRAM) |
| `UPSCALE_GPU_ID` | `""` | Optional Vulkan GPU device index |
| `UPSCALE_MAX_FILES` | `10` | Max images per upscale batch |
| `UPSCALE_MAX_INPUT_MP` | `30` | Max input megapixels for Real-ESRGAN |
| `UPSCALE_MAX_OUTPUT_MP` | `200` | Max output megapixels for Real-ESRGAN |
| `UPSCALE_MAX_QUEUE` | `30` | Max pending GPU jobs across requests |
| `UPSCALE_TIMEOUT_SECONDS` | `900` | Per-image upscale timeout |
| `BG_MAX_INPUT_MP` | `25` | Max input megapixels for `rembg` |
| `ARCHIVE_MAX_EXTRACT_MB` | `500` | Anti-Zip-Bomb uncompressed byte cap |
| `ARCHIVE_MAX_EXTRACT_FILES` | `2000` | Anti-Zip-Bomb max extracted file count |
| `PDF_RENDER_MAX_PAGES` | `100` | Max rendered pages for PDF → Image / Organize PDF |
| `PDF_TO_PPT_MAX_PAGES` | `50` | Max pages for PDF → PowerPoint |
| `PDF_TO_WORD_MAX_PAGES` | `50` | Max pages for PDF → Word |
| `WORD_TIMEOUT_SECONDS` | `120` | Isolated Word COM conversion timeout |
| `OFFICE_TIMEOUT_SECONDS` | `120` | Isolated Excel / PowerPoint COM conversion timeout |
| `FFMPEG_PATH` | `""` | Auto-detect `ffmpeg` in `PATH` when empty |
| `VIDEO_TIMEOUT_SECONDS` | `600` | FFmpeg transcode/compress timeout |
| `VIDEO_WORKERS` | `2` | Parallel FFmpeg worker threads |
| `TELEGRAM_API_ID` | `""` | Telegram app `api_id` from `my.telegram.org` |
| `TELEGRAM_API_HASH` | `""` | Telegram app `api_hash` from `my.telegram.org` |
| `TELEGRAM_MAX_MESSAGES` | `50` | Max messages fetched per Telegram download job |
| `SYSTEM_STATUS_CACHE_SECONDS` | `30` | Cache TTL for `GET /api/system-status` |
| `WHISPER_MODEL_DEFAULT` | `base` | Default Whisper model (`tiny`, `base`, `small`, `medium`) |
| `WHISPER_DEVICE` | `auto` | Whisper inference device (`auto`, `cpu`, `cuda`) |
| `WHISPER_COMPUTE_TYPE` | `int8` | CTranslate2 compute quantization (`int8`, `float16`, `float32`) |
| `TESSERACT_PATH` | `""` | Auto-detect `tesseract` on `PATH` or `C:\Program Files\Tesseract-OCR\tesseract.exe` |
| `AI_WORKERS` | `1` | Worker threads in the isolated `ai_job_manager` queue |

---

## Running Tests

Install dev dependencies and run the offline-safe `pytest` suite:

```powershell
pip install -r requirements-dev.txt
pytest -v
```

Test coverage (`tests/`):
- `tests/test_security.py` — Social URL allowlists & flag/SSRF injection rejection, Zip Slip / absolute path / symlink / Zip Bomb protection, magic-byte validation, CSRF enforcement, HTTP security headers / CSP nonce (`media-src 'self' blob:`), and production `SECRET_KEY` fail-fast guard.
- `tests/test_api.py` — All `44` `GET` routes (`/` + `43` tools), `/api/system-status` schema & cache behavior, standardized `{ status, code, message }` errors (`400`/`403`/`404`/`405`), and end-to-end smoke tests (ZIP create/extract, Pillow image conversion, Organize PDF JSON validation).
- `tests/test_jobs.py` — `JobManager` task transitions, Telegram-style variable-count completion (`auto_progress=False`), and `cleanup_old_jobs` skipping active job IDs.
- `tests/test_media.py` — Media Suite routes, `is_audio_file` magic-byte checks, timestamp range validation, and safe mocked FFmpeg argument verification.
- `tests/test_image_tools.py` — Resize presets (including Pas Foto 300 DPI), EXIF inspection/stripping, text/logo watermarking, and Favicon ZIP pack contents.
- `tests/test_pdf_tools.py` — Visual PDF Sign upload/apply workflow, safe Page Number templates + cover-page skipping, and Text/Embedded Image extraction.
- `tests/test_workspace_ux.py` — Tool chaining catalog (`/api/tools/chain-map`), Recent Jobs history & `.job_meta.json` download blocking, and CSRF-protected delete with active-job guard.
- `tests/test_utils_suite.py` — JSON/CSV/YAML/XML conversions, XXE/Billion Laughs blocking, Image ↔ Base64, and Bulk File Renamer rules/regex safety/dedup.
- `tests/test_ai_suite.py` — Clean boot without optional AI libs, Whisper/OCR status probes, `503`/`400` validation, and mocked async Whisper + Tesseract OCR workflows.

---

## Project Structure

```text
OmniToolbox/
├── app/
│   ├── __init__.py              # App factory, CSRF, CSP/security headers, cleanup daemon
│   ├── config.py                # Env-driven Config & production guards
│   ├── extensions.py            # Flask-Limiter setup
│   ├── controllers/             # Route blueprints (main, image, media, pdf, office, zip, social)
│   ├── services/                # Processing engines & isolated COM worker
│   ├── utils/                   # validators, file_utils, tool_registry
│   ├── templates/               # Base shell, reusable macros, and 43 tool pages
│   └── static/
│       ├── css/design-system.css
│       ├── img/Logo.png
│       └── js/                  # core/ modules (chain, presets, shell, tool_form, http, toast, icons) + tool scripts
├── tests/                       # Automated pytest security & regression suite
├── session/                     # Telegram session files (git-ignored)
├── tools/                       # Optional local binaries (Real-ESRGAN)
├── uploads/                     # Temporary uploads (auto-cleaned)
├── outputs/                     # Temporary outputs (auto-cleaned)
├── setup_realesrgan.py          # Real-ESRGAN installer helper
├── setup_telegram.py            # One-time Telegram login helper
├── requirements.txt
├── requirements-ai.txt          # Optional Local AI (faster-whisper, pytesseract)
├── requirements-dev.txt
├── .env.example
├── run.py
└── README.md
```

---

## Security & Privacy Notes

- **Temporary files:** Uploads and outputs are stored per job ID, skipped during cleanup while active, and purged automatically after `FILE_RETENTION_MINUTES`.
- **Upload validation:** Extensions and file magic bytes (plus Pillow / OOXML internal structure checks) are validated before processing.
- **Archive safety:** Extraction enforces Zip Slip checks, rejects absolute paths, drive letters, and symlinks, and caps uncompressed byte size and file count.
- **CSRF & DOM safety:** All non-safe requests require a valid `X-CSRFToken` matching the session token, and dynamic UI rendering uses safe DOM APIs without raw `innerHTML` data interpolation.
- **HTTP security headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`, and nonce-based `Content-Security-Policy`.
- **Cookies & sessions:** Local `cookies*.txt` files and `session/telegram_session.session` stay on your machine and are excluded via `.gitignore`.
- **Rate limiting:** Applied via `Flask-Limiter` (memory locally, Redis-capable via `RATELIMIT_STORAGE_URI`).

---

## Roadmap

- [x] Image Suite (9 tools: convert, compress, upscale, remove bg, remove watermark, resize/crop presets, EXIF stripper, add watermark, favicon pack)
- [x] Media Suite (6 tools: convert video/audio, compress video, trim, GIF/WebP, audio converter, mute/replace audio)
- [x] Document & PDF Suite (16 tools: images ↔ PDF, merge, split, organize, compress, lock/unlock, watermark, Office ↔ PDF, sign/stamp, page numbers, extract text/images)
- [x] Archive Utility (2 tools: `.zip`, `.7z`, `.rar` create & safe extract)
- [x] Social & Scrapers Suite (6 tools: Instagram, YouTube, TikTok, X/Twitter downloaders, X/Twitter scraper, Telegram downloader + `setup_telegram.py`)
- [x] Dev & Utilities Suite (2 tools: Data Formatter & Base64, Bulk File Renamer)
- [x] Local AI Suite (2 optional tools: Whisper Transcriber & Subtitles, Tesseract OCR Image & Scanned PDF)
- [x] Workspace UX (Tool Chaining, Recent Jobs History Drawer, Saved Presets, Custom Light/Dark Design System, `Ctrl+K` Command Palette, `/api/system-status`)
- [x] Automated `pytest` security & regression test suite
- [ ] Optional multi-worker external job queue & non-Windows LibreOffice fallback (`P2-06`)

---

## License

This project is licensed under the MIT License.
