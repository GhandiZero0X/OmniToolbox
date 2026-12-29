# OmniToolbox v1.0.0

**OmniToolbox v1.0.0** is the inaugural release of a localhost-first, private, all-in-one utility workspace built with Python, Flask 3, and a zero-build Vanilla JS Design System. Process images, video, audio, PDFs, archives, social media downloads, dev utilities, and optional local AI workflows directly on `http://127.0.0.1:5000` — with zero cloud uploads and no mandatory Node, Docker, Redis, or Celery setup.

---

## Highlights

- **7 Suites, 43 Integrated Tools** unified under one clean workspace.
- **Visual Tool Chaining ("Send to...")** for seamless multi-step processing via same-origin Blob handoffs.
- **Multi-Language UI (`EN` / `ID` / `JA`)** with zero-compile JSON catalogs (`1,259` keys per locale, 100% parity) and trilingual `Ctrl+K` search.
- **Hardened Local-First Security** with constant-time CSRF, per-request nonce CSP (no `'unsafe-inline'`), magic-byte/OOXML validation, Zip Slip/Zip Bomb guards, and CLI flag-injection prevention.
- **GitHub Actions CI & Automated Testing** with `176` offline-safe `pytest` tests across `10` modules, Python bytecode compilation checks, and JavaScript syntax verification.

---

## What's Included: 7 Suites, 43 Tools

| Suite | Count | Tools |
| :--- | :---: | :--- |
| **Image** | 9 | Convert Image (HEIC/JPG/PNG/WebP), Compress Image, AI Upscale (Real-ESRGAN Vulkan), Remove Background (`rembg`), Remove Text / Watermark (OpenCV inpainting), Resize & Crop Preset (incl. Pas Foto 300 DPI), EXIF & Metadata Stripper, Add Watermark (text/logo + live preview), Favicon & App Icon Pack |
| **Media** | 6 | Convert Video / Audio, Compress Video (CRF), Video Trimmer (copy / re-encode), Video to GIF / Animated WebP, Audio Converter (MP3/WAV/FLAC/M4A/OGG), Mute / Replace Audio Track |
| **PDF & Docs** | 16 | Compress PDF (Ghostscript), Merge PDF, Split PDF, Organize PDF (multi-PDF drag/rotate/zoom), Images to PDF, PDF to Image, Word to PDF, PDF to Word, Excel to PDF, PowerPoint to PDF, PDF to PowerPoint, Lock / Unlock PDF, Watermark PDF, Sign / Stamp PDF (signature pad + PNG/WebP overlay), Page Numbers & Header, Extract Text & Images |
| **Archive** | 2 | Create Archive (`.zip`, `.7z`, `.rar`), Extract Archive (safe `.zip`, `.7z`, `.rar` unpacking) |
| **Social & Scrapers** | 6 | Instagram Downloader, YouTube Downloader (`yt-dlp` MP4/MP3), TikTok Downloader, X / Twitter Downloader, X / Twitter Scraper (CSV + media ZIP), Telegram Downloader (`Telethon` async job) |
| **Dev & Utilities** | 2 | Data Formatter & Base64 (JSON/CSV/YAML/XML + Image ↔ Base64), Bulk File Renamer (live preview, regex, case rules, sequential numbering) |
| **Local AI** *(optional)* | 2 | Transcribe & Subtitles (`faster-whisper` TXT/SRT/VTT + burn-in), OCR Image & Scanned PDF (`pytesseract` text / searchable PDF) |

---

## Workspace UX & Multi-Language (`EN` / `ID` / `JA`)

- **Tool Chaining ("Send to..."):** Forward any output directly into compatible downstream tools (e.g., Convert Image → Resize & Crop Preset, YouTube MP4 → Whisper Transcriber, Merge PDF → Sign PDF) without re-uploading from disk.
- **Recent Jobs History Drawer:** View active outputs, retention countdowns, download single files or batch ZIPs, chain results, or delete finished jobs early (`DELETE` protected by CSRF and active-job guards).
- **Saved Presets (`localStorage`):** Save, apply, and delete per-tool settings (files, passwords, hidden fields, and CSRF tokens are never persisted).
- **`Ctrl+K` / `Cmd+K` Command Palette:** Instant jump across all 43 tools using **trilingual keywords** (English, Bahasa Indonesia, Japanese) and file formats.
- **Light / Dark Design System:** Persistent theme switcher (`omni-theme`) with zero flash-of-wrong-theme, collapsible sidebar, responsive mobile drawer, and offline Lucide inline SVG icons.
- **Zero-Compile i18n (`EN` / `ID` / `JA`):** Switch instantly via the topbar language menu (`English`, `Bahasa Indonesia`, `日本語`) with session + `ot_lang` cookie persistence and CJK font polish.
- **Live Engine Readiness (`GET /api/system-status`):** Real-time topbar pill and dashboard status cards reporting FFmpeg, Ghostscript, MS Office COM, WinRAR, Real-ESRGAN, Social CLIs, Telegram, Cookies, Whisper, and Tesseract OCR.

---

## Security & Localhost Stability

- **Request & Browser Security:** Constant-time CSRF verification (`X-CSRFToken`), per-request nonce `Content-Security-Policy` (no `'unsafe-inline'` in `script-src`, `media-src 'self' blob:`, `object-src 'none'`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, and `Referrer-Policy: strict-origin-when-cross-origin`.
- **Upload & Archive Hardening:** Magic-byte validation for images (`Pillow.verify()`), PDFs, archives, audio/video, and OOXML/OLE2 Office files; safe archive extraction blocking Zip Slip, absolute paths, drive letters, symlinks, and Zip Bombs (`500 MB` / `2,000` files defaults).
- **CLI & SSRF Safety:** Strict hostname/scheme allowlists (blocking IP literals, `localhost`, and `*.local`), leading-dash rejection, `--` end-of-options terminators for `yt-dlp`, `gallery-dl`, and `rar.exe`, plus `defusedxml` (XXE/Billion Laughs), `yaml.safe_load`, and regex safety checks.
- **Windows COM Subprocess Isolation:** Word, Excel, and PowerPoint conversions serialize through a global `COM_LOCK` inside an isolated subprocess worker (`_office_worker.py`) with macros/links disabled (`AutomationSecurity=3`, `UpdateLinks=0`), bounded timeouts, and targeted `OFFICE_PID` cleanup.
- **Retention & Queue Isolation:** Separate `JobManager` pools for GPU (`Real-ESRGAN`), I/O (`Telegram`), and Local AI (`Whisper`/`OCR`); internal `.job_meta.json` files are blocked from download/preview; background cleanup daemon protects active jobs and purges expired outputs after `FILE_RETENTION_MINUTES`.
- **Production Readiness Guards:** Refuses startup with empty or placeholder `SECRET_KEY` when `FLASK_ENV != "development"`, with opt-in `ProxyFix` (`TRUST_PROXY_HOPS`) and configurable `RATELIMIT_STORAGE_URI`.

See [`docs/ARCHITECTURE_CASE_STUDIES.md`](docs/ARCHITECTURE_CASE_STUDIES.md) for deep technical write-ups.

---

## Prerequisites & Quick Start

- **Required:** Python **3.10+** (tested on **3.12**) and `git`.
- **Optional Local Engines** (core Image/PDF/Archive/Utils tools work immediately without these):
  - `FFmpeg` (Media suite, YouTube HD/MP3, Whisper burn-in)
  - `Ghostscript` (Compress PDF)
  - Desktop **Microsoft Office** on Windows (Word/Excel/PowerPoint → PDF)
  - **WinRAR** / `unrar` / `7z` (`.rar` create/extract)
  - **Real-ESRGAN Vulkan GPU** (`python setup_realesrgan.py`)
  - **Local AI** (`pip install -r requirements-ai.txt` + Tesseract OCR)
  - **Social cookies** (`cookies*.txt`) and `python setup_telegram.py`

```bash
git clone https://github.com/GhandiZero0X/OmniToolbox.git
cd OmniToolbox
python -m venv venv
# Windows PowerShell: venv\Scripts\Activate.ps1
# Linux / macOS:      source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # PowerShell: Copy-Item .env.example .env
python run.py
```

Open **http://127.0.0.1:5000** in your browser.

### Verify Installation

```bash
pip install -r requirements-dev.txt
FLASK_ENV=development python -m pytest -v
```

*(Expect `176 passed` with zero external binary dependencies.)*
