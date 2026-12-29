<div align="center">
  <img src="app/static/img/Logo.png" alt="OmniToolbox Logo" width="120" />
  <h1>OmniToolbox</h1>
  <p><strong>Localhost-first, private, all-in-one utility workspace for images, video, audio, PDFs, archives, social downloads, dev utilities, and optional local AI.</strong></p>

  <p>
    <a href="https://github.com/GhandiZero0X/OmniToolbox/actions/workflows/ci.yml"><img src="https://github.com/GhandiZero0X/OmniToolbox/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
    <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
    <img src="https://img.shields.io/badge/Flask-3.0-000000?style=flat-square&logo=flask&logoColor=white" alt="Flask 3" />
    <img src="https://img.shields.io/badge/UI-Vanilla%20JS%20Design%20System-2563eb?style=flat-square" alt="Vanilla JS Design System" />
    <img src="https://img.shields.io/badge/Tools-43-16a34a?style=flat-square" alt="43 Tools" />
    <img src="https://img.shields.io/badge/Languages-EN%20%7C%20ID%20%7C%20JA-0ea5e9?style=flat-square" alt="Languages: EN | ID | JA" />
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-6b7280?style=flat-square" alt="MIT License" /></a>
  </p>

  <p>
    <a href="#visual-walkthrough">Visual Walkthrough</a> ·
    <a href="#windows-desktop-app-no-terminal-required">Desktop App</a> ·
    <a href="#quick-start">Quick Start</a> ·
    <a href="#full-setup">Full Setup</a> ·
    <a href="#tool-usage-guide">Tool Usage Guide</a> ·
    <a href="#configuration">Configuration</a> ·
    <a href="#running-tests">Testing</a> ·
    <a href="#troubleshooting">Troubleshooting</a>
  </p>
</div>

---

## Visual Walkthrough

Captured directly against a live dark-theme localhost workspace (`1280×800` → optimized animated WebP).

<table>
  <tr>
    <td width="33%" align="center" valign="top">
      <strong>Tool Chaining ("Send to...")</strong><br /><br />
      <img src="docs/media/demo-chaining.webp" alt="Tool Chaining demo: Convert Image to WebP and send directly to Resize and Crop Preset" width="100%" /><br /><br />
      <sub>Convert a PNG banner to WebP, open the <strong>Send to</strong> menu, and forward the output straight into <strong>Resize &amp; Crop Preset</strong> via same-origin Blob handoff.</sub>
    </td>
    <td width="33%" align="center" valign="top">
      <strong>Organize PDF</strong><br /><br />
      <img src="docs/media/demo-organize-pdf.webp" alt="Organize PDF demo: multi-PDF color-coded page grid, rotate 90 degrees, reorder, and zoom preview" width="100%" /><br /><br />
      <sub>Load multiple PDFs with color-coded source borders, rotate pages <code>90°</code>, reorder cards across documents, and inspect pages in the full-size zoom modal.</sub>
    </td>
    <td width="33%" align="center" valign="top">
      <strong>Visual PDF Sign &amp; Stamp</strong><br /><br />
      <img src="docs/media/demo-pdf-sign.webp" alt="Visual PDF Sign demo: draw cursive signature on pad, align overlay on PDF page, and export signed PDF" width="100%" /><br /><br />
      <sub>Draw a transparent signature in blue or black ink, drag the overlay directly over the signature block on any page, and export a signed PDF.</sub>
    </td>
  </tr>
</table>

> **Architecture & Engineering Case Studies:** Dive deeper into OmniToolbox's security hardening, Windows COM subprocess isolation, and zero-build-step multi-language (`EN` / `ID` / `JA`) workspace architecture in **[`docs/ARCHITECTURE_CASE_STUDIES.md`](docs/ARCHITECTURE_CASE_STUDIES.md)**.

---

## Overview

OmniToolbox replaces dozens of ad-heavy, file-size-limited online converters with a single private web workspace running on `http://127.0.0.1:5000`. All processing happens on your own machine—no cloud uploads, no Node/Webpack/Vite build step, and no mandatory Docker, Redis, or Celery setup.

### At a Glance: 7 Suites, 43 Tools

| Suite | Tools | Primary Engine | Optional Local Dependency |
| :--- | :---: | :--- | :--- |
| **Image** | 9 | `Pillow`, `pillow-heif`, `opencv-python-headless`, `rembg` | Real-ESRGAN + Vulkan GPU *(for AI Upscale only)* |
| **Media** | 6 | **FFmpeg** | FFmpeg binary on `PATH` |
| **Document & PDF** | 16 | `pypdf`, `PyMuPDF`, `img2pdf`, `pdf2docx`, `python-pptx`, `win32com` | Ghostscript *(Compress PDF)*, MS Office *(Windows)* or LibreOffice headless *(Linux/Docker)* |
| **Archive** | 2 | `zipfile`, `py7zr`, `rarfile` | WinRAR `rar.exe` *(create `.rar`)*, `unrar`/`bsdtar`/`7z` *(extract `.rar`)* |
| **Social & Scrapers** | 6 | `yt-dlp`, `gallery-dl`, `Telethon` | `cookies*.txt` *(IG/X/TikTok)*, `setup_telegram.py` *(Telegram)* |
| **Dev & Utilities** | 2 | `PyYAML` (`safe_load`), `defusedxml`, stdlib `json`/`csv`/`re` | None |
| **Local AI** | 2 | `faster-whisper`, `pytesseract` | `requirements-ai.txt`, FFmpeg *(Whisper)*, Tesseract OCR *(OCR)* |

### Workspace Highlights

- **`Ctrl+K` / `Cmd+K` Command Palette:** Jump to any of the 43 tools by name, suite, or file format (e.g., `heic`, `mp3`, `pas foto`, `srt`, `sign`).
- **Tool Chaining ("Send to..."):** Forward any output file directly into a compatible downstream tool (e.g., YouTube MP4 → Whisper Transcriber, Remove Background PNG → Resize, Merged PDF → Sign PDF) via safe same-origin Blob handoff.
- **Recent Jobs History Drawer:** Click **History** in the topbar to inspect active outputs, see remaining retention countdowns, download single files or ZIP bundles, chain files, or delete finished jobs early.
- **Processing Time Telemetry:** Monospace execution duration badges (e.g., `0.38s`) appear on every tool result card and inside the Recent Jobs History drawer to highlight native local throughput.
- **Saved Presets (`localStorage`):** Save, apply, and delete custom settings per tool page (passwords, files, hidden inputs, and CSRF tokens are never stored).
- **Light / Dark Theme & Offline SVG Icons:** Persisted theme switcher with zero flash-of-wrong-theme, responsive collapsible sidebar, and monochrome Lucide inline SVG icons.
- **Multi-Language UI (`EN` / `ID` / `JA`):** Zero-compile JSON internationalization across all 43 tools with an accessible topbar language switcher (`English`, `Bahasa Indonesia`, `日本語`), trilingual `Ctrl+K` search keywords, CJK font stack polish, and session + `ot_lang` cookie persistence under strict nonce CSP.
- **Live Engine Status (`GET /api/system-status`):** Real-time topbar pill and dashboard readiness panel showing exactly which local binaries, cookies, and AI engines are ready.

---

## Windows Desktop App (No Terminal Required)

Windows 10/11 (x64) users can run OmniToolbox as a standalone desktop utility with zero Python setup:

1. **Download** from [**GitHub Releases**](https://github.com/GhandiZero0X/OmniToolbox/releases):
   - **`OmniToolbox-Setup-win64.exe`** — guided Windows installer (supports both all-users `Program Files` and per-user `%LOCALAPPDATA%\Programs\OmniToolbox`, Start Menu shortcut, optional Desktop shortcut).
   - **`OmniToolbox-Portable-win64.zip`** — extract anywhere and double-click `OmniToolbox.exe`.
2. **Launch & control from the System Tray:**
   - Double-click **OmniToolbox** to start the local server silently and open the workspace in your default browser.
   - Right-click the OmniToolbox icon in the **Windows System Tray** to access:
     - **Buka OmniToolbox** *(double-click default)* — opens the web workspace.
     - **Cek Engine Status** — opens `/api/system-status` to inspect detected local binaries (`FFmpeg`, `Ghostscript`, `Tesseract`, `WinRAR`, `Microsoft Office`).
     - **Buka Folder Data** — opens `%LOCALAPPDATA%\OmniToolbox` (place `cookies*.txt` or `.env` overrides here, or view `logs\desktop.log`).
     - **Keluar** — shuts down the background server and exits cleanly.

> **Runtime data:** Uploads, outputs, `.secret_key`, `.env`, `cookies*.txt`, `session/`, `tools/`, and `logs\desktop.log` are stored under `%LOCALAPPDATA%\OmniToolbox` so the app works reliably even when installed in `Program Files`. Heavy optional ML packages (`torch`, `faster-whisper`, `ctranslate2`, `onnxruntime`, `rembg`, `playwright`) are excluded from the standalone bundle to keep it compact.

**Build the desktop app locally (developers):**

```powershell
pip install -r requirements-desktop.txt
python build_desktop.py
```

This generates `build\omnitoolbox.ico`, builds `dist\OmniToolbox\OmniToolbox.exe` via `OmniToolbox.spec` (`--onedir`, windowed), creates `dist\OmniToolbox-Portable-win64.zip`, runs an automated startup smoke test on port `5099`, and compiles `dist\OmniToolbox-Setup-win64.exe` automatically when **Inno Setup 6** (`ISCC.exe`) is installed.

---

<a id="quick-start"></a>
<a id="full-setup"></a>

## Setup Guide: From `git clone` to Full Parity

### Stage A — Core Setup (~3 minutes)

Runs the Image suite (except Real-ESRGAN), most PDF tools, Archive (`.zip`/`.7z`), and Dev & Utilities immediately.

1. **Check prerequisites**
   ```powershell
   python --version   # Requires Python 3.10+
   git --version
   ```

2. **Clone the repository**
   ```powershell
   git clone https://github.com/GhandiZero0X/OmniToolbox.git
   cd OmniToolbox
   ```

3. **Create and activate a virtual environment**
   ```powershell
   python -m venv venv
   venv\Scripts\Activate.ps1     # Windows PowerShell
   # source venv/bin/activate    # Linux / macOS
   ```
   > **PowerShell blocked script activation?** Run this once, then activate again:
   > ```powershell
   > Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
   > ```

4. **Install core Python dependencies**
   ```powershell
   pip install -r requirements.txt
   ```

5. **Create `.env` from the template**
   ```powershell
   Copy-Item .env.example .env   # Windows PowerShell
   # cp .env.example .env        # Linux / macOS
   ```

6. **Start OmniToolbox**
   ```powershell
   python run.py
   ```
   Open **http://127.0.0.1:5000** in your browser.
   *(On Windows, `run.py` uses `use_reloader=False` so temporary files written under `uploads/` or `outputs/` never restart Flask mid-job.)*

### Run with Docker (GitHub Packages)

Run OmniToolbox immediately without installing Python or system binaries locally:

```bash
docker pull ghcr.io/ghandizero0x/omnitoolbox:latest
docker run -d -p 5000:5000 ghcr.io/ghandizero0x/omnitoolbox:latest
```

Open **http://127.0.0.1:5000**.

- A strong random `SECRET_KEY` is auto-generated on startup when omitted; pass `-e SECRET_KEY=<random-hex>` to keep sessions persistent across restarts.
- The container includes FFmpeg, Ghostscript, LibreOffice headless (for Word/Excel/PowerPoint → PDF), Tesseract OCR (`eng` + `ind`), and 7-Zip.
- To include optional local AI packages (`faster-whisper`, `pytesseract`) when building from source: `docker build --build-arg INSTALL_AI=1 -t omnitoolbox:ai .`.

---

### Stage B — Full Feature Parity Setup (Optional Engines)

> **Windows Tip:** After installing tools via `winget`, **close and reopen your terminal** so updated `PATH` entries take effect.

#### 1. FFmpeg & Ghostscript (Media Suite, YouTube HD/MP3, Compress PDF)
```powershell
# Windows (winget)
winget install Gyan.FFmpeg -e
winget install ArtifexSoftware.GhostScript -e

# Linux (Debian/Ubuntu) / macOS (Homebrew)
# sudo apt install ffmpeg ghostscript
# brew install ffmpeg ghostscript
```
Verify in a fresh terminal:
```powershell
ffmpeg -version
gswin64c --version   # Linux/macOS: gs --version
```

#### 2. Microsoft Office (Word / Excel / PowerPoint → PDF on Windows)
- Install desktop **Microsoft Office** (Word, Excel, PowerPoint) and sign in/activate it once.
- `pywin32` and `docx2pdf` are installed automatically via `requirements.txt` on Windows.
- Office conversions run inside an isolated subprocess worker with timeouts to prevent lingering zombie processes.

#### 3. WinRAR / 7-Zip (`.rar` Creation & Extraction)
- **Creating `.rar` archives:** Install **WinRAR** (`rar.exe` in `C:\Program Files\WinRAR\`).
- **Extracting `.rar` archives:** Ensure `unrar`, `bsdtar`, or `7z` is available on `PATH` (or installed in standard `C:\Program Files\WinRAR\` or `C:\Program Files\7-Zip\` paths on Windows).

#### 4. AI Image Upscaler (Real-ESRGAN ncnn Vulkan)
Requires a Vulkan-capable GPU (NVIDIA, AMD, or Intel Arc).
```powershell
python setup_realesrgan.py
```
This downloads and extracts the binary and model files into `tools/realesrgan-ncnn-vulkan/`.

#### 5. Local AI Suite (Whisper Transcriber & Tesseract OCR)
Base OmniToolbox boots cleanly without ML packages. Install the optional AI stack only when needed:
```powershell
pip install -r requirements-ai.txt
```
- **Whisper (`/ai/transcribe`):** Requires FFmpeg (Step 1 above). Models (`tiny`, `base`, `small`, `medium`) download locally on first use and stay cached.
- **Tesseract OCR (`/ai/ocr`):** Install the binary on Windows:
  ```powershell
  winget install UB-Mannheim.TesseractOCR -e
  ```
  To enable **Indonesian (`ind`) OCR**, download `ind.traineddata` from [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) and place it in:
  ```text
  C:\Program Files\Tesseract-OCR\tessdata\ind.traineddata
  ```
  *(Linux: `sudo apt install tesseract-ocr tesseract-ocr-ind` · macOS: `brew install tesseract tesseract-lang`)*

#### 6. Social Media Cookies (`cookies*.txt`)
Instagram, X/Twitter, and sometimes TikTok block anonymous requests.
1. Install the **"Get cookies.txt LOCALLY"** browser extension (Chrome/Edge).
2. Log in to the target platform in your browser.
3. Export cookies in Netscape format and place them in the project root (next to `run.py`):
   - Per-platform *(checked first)*: `cookies_instagram.txt`, `cookies_twitter.txt`, `cookies_tiktok.txt`, `cookies_youtube.txt`
   - Shared fallback: `cookies.txt`
4. Keep cookies private—`cookies*.txt` is already excluded in `.gitignore`.

#### 7. Telegram Downloader (`setup_telegram.py`)
1. Go to <https://my.telegram.org> → **API Development Tools** to obtain `TELEGRAM_API_ID` and `TELEGRAM_API_HASH`.
2. Add both values to `.env`.
3. Run the one-time interactive login helper:
   ```powershell
   python setup_telegram.py
   ```
   This creates `session/telegram_session.session` (git-ignored) so background web downloads never prompt for terminal input.

---

### Stage C — Verify Everything Works

1. Start the server (`python run.py`) and visit **http://127.0.0.1:5000/api/system-status?refresh=1** (or click **Refresh** in the **Local Environment Status** panel on Overview). Confirm every engine you installed reports `available: true` / `ready: true`.
2. *(Optional)* Run the automated offline test suite:
   ```powershell
   pip install -r requirements-dev.txt
   pytest -v
   ```

---

<a id="tool-usage-guide"></a>

## Tool Usage Guide

### General Workflow
1. **Pick a tool** from the left sidebar, the Overview directory, or by pressing **`Ctrl+K` / `Cmd+K`**.
2. **Add input & configure options** — drag-and-drop files (or paste a URL/text), adjust controls, or load a saved **Preset**.
3. **Process & download** — download individual outputs, grab a multi-file **ZIP**, or revisit outputs later from the **History** drawer.
4. **Chain tools together** — click **Send to** on any compatible result row (or inside **History**) to preload that file directly into another tool.

---

<details>
<summary><strong>Image Suite (9 tools)</strong></summary>

1. **Convert Image** — `/image/convert`
   - Drop HEIC, HEIF, JPG, JPEG, PNG, or WebP files.
   - Choose target format (`jpg`, `jpeg`, `png`, `webp`, `heic`) and adjust the **Quality** slider (hidden automatically for lossless PNG).
   - Click **Convert images** and download outputs or a batch ZIP.

2. **Compress Image** — `/image/compress`
   - Drop JPG, JPEG, PNG, WebP, or HEIC images.
   - Set **Quality** (`< 90` enables smart PNG color quantization) and optionally keep or change the output format.
   - Review before/after sizes and `% saved` badges, then download.

3. **AI Upscale** — `/image/upscale`
   - Drop images (JPG, PNG, WebP, BMP, HEIC; capped at `UPSCALE_MAX_INPUT_MP`).
   - Select a **Model preset** (photo or anime/illustration), **Scale factor** (`2x`, `3x`, `4x`), output format, and quality.
   - Click **Upscale images**; processing runs asynchronously in the GPU queue with live progress polling.
   - *Requires:* Real-ESRGAN binary & models (`python setup_realesrgan.py`) + Vulkan GPU.

4. **Remove Background** — `/image/remove-bg`
   - Drop images to isolate foreground subjects via `rembg`.
   - Toggle **Transparent** (exports RGBA PNG with checkerboard preview) or **Solid color** (choose fill hex color + JPG quality).
   - Click **Remove background** and preview/download cutouts. *(First run downloads `u2net` model weights locally.)*

5. **Remove Text / Watermark** — `/image/watermark`
   - Drop one or more images (JPG, PNG, WebP, BMP, HEIC).
   - Drag across the first image preview to mark the **Target Region (ROI)**, click a corner preset, or enter exact percentage coordinates. Use **Undo** / **Reset ROI** to adjust.
   - Pick **Text detection mode** (`Light/white`, `Dark/black`, or `Entire box`), optionally open **Advanced inpainting** (brightness threshold, dilation, inpaint radius), and run.

6. **Resize & Crop Preset** — `/image/resize`
   - Drop images and select **Resize mode**:
     - `Exact pixels`: width and/or height (`16–8000 px`) with **Preserve aspect ratio** toggle.
     - `Scale by percentage`: `10%–200%`.
     - `Aspect ratio & Pas Foto preset`: `1:1`, `4:5`, `16:9`, `9:16`, or Indonesian **Pas Foto** at 300 DPI (`2×3` = 236×354, `3×4` = 354×472, `4×6` = 472×709).
   - Choose **Fit strategy** (`Cover` center-crop, `Contain` pad with background color, or `Stretch`), output format, and quality.

7. **EXIF & Metadata Stripper** — `/image/exif`
   - Drop images; the tool automatically inspects and displays dimensions, camera/lens, capture info, and a **GPS DATA FOUND** warning badge (or **CLEAN**).
   - Adjust JPG/WebP re-save quality if desired (PNG stays lossless).
   - Click **Strip All Metadata** to auto-orient visually and rebuild clean pixel files with zero EXIF, GPS, IPTC, XMP, or comment chunks.

8. **Add Watermark** — `/image/watermark-add`
   - Drop target images and pick **Text** (custom text, font scale, color, opacity) or **Logo image** (upload PNG/WebP/JPG logo + width `%` scale).
   - Choose a 9-point grid position or diagonal **Tile** repeat and pixel margin; verify placement on the live **Canvas Preview**, then click **Apply watermark**.

9. **Favicon & App Icon Pack** — `/image/favicon`
   - Drop a single square logo/image (512×512+ recommended).
   - Choose **Square fit mode** (`Cover` or `Contain`), **Background** (`Transparent` or `Solid color`), **App name**, and **Theme color**.
   - Inspect live `16px`/`32px`/`64px` and browser tab previews, copy the HTML `<head>` snippet, and download the 9-file ZIP (`favicon.ico`, PNGs, `apple-touch-icon.png`, `android-chrome` icons, `site.webmanifest`, `favicon-snippet.html`).

</details>

<details>
<summary><strong>Media Suite (6 tools)</strong></summary>

1. **Convert Video / Audio** — `/media/convert`
   - Drop video files (MOV, MP4, M4V, AVI, MKV, WebM, 3GP).
   - Select **Target format** (`MP4`, `MOV`, or `MP3` audio extraction) and tune the video quality preset or MP3 bitrate (`128–320 kbps`).
   - Click **Convert media** and download outputs or a batch ZIP.
   - *Requires:* `FFmpeg`.

2. **Compress Video** — `/media/compress`
   - Drop MP4, MOV, M4V, AVI, MKV, or WebM videos.
   - Select a CRF compression preset (`Light`, `Balanced`, or `Heavy`).
   - Click **Compress video** (keeps the original automatically if re-encoding does not reduce size).
   - *Requires:* `FFmpeg`.

3. **Video Trimmer** — `/media/trim`
   - Drop a single video file; the local `<video>` preview player appears automatically.
   - Scrub to desired points and click **Set Start** / **Set End** (or type `HH:MM:SS(.ms)`, `MM:SS`, or seconds).
   - Pick **Fast stream copy** (`-c copy`, instant keyframe cut) or **Frame-accurate re-encode** (H.264/AAC), then click **Trim video**.
   - *Requires:* `FFmpeg`.

4. **Video to GIF / WebP** — `/media/to-gif`
   - Drop video files and select `GIF` (two-stage `palettegen`/`paletteuse`) or `Animated WebP` (`libwebp` + quality slider).
   - Set **FPS** (`5–30`), **Width** (`160–1280 px`, aspect ratio preserved), **Loop behavior**, and optional start/end clip range.
   - Click **Generate animation** and download.
   - *Requires:* `FFmpeg`.

5. **Audio Converter** — `/media/audio-convert`
   - Drop audio files (MP3, WAV, FLAC, OGG, M4A, AAC).
   - Choose target format (`mp3`, `wav`, `flac`, `m4a`, `ogg`), bitrate (hidden for lossless `wav`/`flac`), and optional start/end trim timestamps (single-file uploads unlock a local `<audio>` preview).
   - Click **Convert audio** and download.
   - *Requires:* `FFmpeg`.

6. **Mute / Replace Audio** — `/media/audio-track`
   - Drop video files and select **Mute (-an)** (instant lossless audio removal) or **Replace audio**.
   - In **Replace audio** mode, pick a replacement audio file (MP3, WAV, FLAC, OGG, M4A, AAC) and duration mode (`Cut at shorter stream` or `Loop audio until video ends`).
   - Click **Apply to videos** and download.
   - *Requires:* `FFmpeg`.

</details>

<details>
<summary><strong>Document & PDF Suite (16 tools)</strong></summary>

1. **Compress PDF** — `/pdf/compress`
   - Drop PDF files, pick a Ghostscript compression preset (`screen` 72 DPI up to `prepress` 300 DPI), and click **Compress PDF**.
   - *Requires:* `Ghostscript`.

2. **Merge PDF** — `/pdf/merge`
   - Drop multiple PDFs, reorder them with arrow buttons or **Sort by name**, optionally set an output filename, and click **Merge PDFs**.

3. **Split PDF** — `/pdf/split`
   - Drop PDFs and choose **Every page** (one PDF per page) or **Extract page range** (e.g., `1-3, 5, 8-10`), then click **Split PDF**.

4. **Organize PDF** — `/pdf/organize`
   - Drop or select up to 10 PDFs at once (color-coded top borders identify each source PDF).
   - Drag page cards to reorder (`SortableJS`), rotate any page `90°`, zoom-preview pages, or delete unwanted pages.
   - Click **Export organized PDF** to merge and download.

5. **Images to PDF** — `/pdf/images-to-pdf`
   - Drop images, reorder them as needed, choose **Page size** (`Image size`, `A4`, or `Letter`) and margins (auto-disabled for `Image size`), and compile into a single PDF.

6. **PDF to Image** — `/pdf/pdf-to-image`
   - Drop PDFs, choose output format (`JPG` or `PNG`), DPI (`72–300`), and quality (hidden for PNG), then export pages.

7. **Word to PDF** — `/pdf/word-to-pdf`
   - Drop `.docx` files and click **Convert to PDF**. *(Legacy `.doc` files are unsupported—re-save as `.docx` first.)*
   - *Requires:* Desktop **Microsoft Word** on Windows (`pywin32`).

8. **PDF to Word** — `/pdf/pdf-to-word`
   - Drop text-based PDFs (capped at `PDF_TO_WORD_MAX_PAGES`) and convert into editable `.docx` files. *(For scanned PDFs, use `/ai/ocr` first.)*

9. **Excel to PDF** — `/office/excel-to-pdf`
   - Drop `.xls` or `.xlsx` workbooks and export layout-faithful PDFs.
   - *Requires:* Desktop **Microsoft Excel** on Windows (`pywin32`).

10. **PowerPoint to PDF** — `/office/ppt-to-pdf`
    - Drop `.ppt` or `.pptx` presentations and export PDF slides.
    - *Requires:* Desktop **Microsoft PowerPoint** on Windows (`pywin32`).

11. **PDF to PowerPoint** — `/office/pdf-to-ppt`
    - Drop PDFs (capped at `PDF_TO_PPT_MAX_PAGES`) to render pages into `16:9` image-based `.pptx` slides.

12. **Lock / Unlock PDF** — `/pdf/lock-unlock`
    - Drop PDFs, choose **Lock** (encrypt) or **Unlock** (decrypt), enter a password (use the eye icon to toggle visibility), and process.

13. **Watermark PDF** — `/pdf/watermark`
    - Drop PDFs, enter stamp text (rendered at `45°` rotation, `30%` opacity centered on every page), and click **Apply watermark**.

14. **Sign / Stamp PDF** — `/pdf/sign`
    - Drop a single PDF to render page previews. Use **Prev / Next** to navigate pages.
    - Draw a signature on the inline transparent **Signature pad** (Black/Blue ink) OR upload a transparent **PNG/WebP** stamp.
    - Drag and corner-resize the overlay directly on the PDF page, adjust **Opacity**, choose **Current page** or **All pages**, and click **Apply & Sign PDF**.

15. **Page Numbers & Header** — `/pdf/page-numbers`
    - Drop PDFs, pick **Number position** (6 top/bottom corners & centers), choose a preset or safe custom template (`{page}` and `{total}` only), and check the live preview badge.
    - Optionally set **Start number**, **Skip first page** (cover pages), font size, margin, text color, header text, and footer text.

16. **Extract Text & Images** — `/pdf/extract`
    - Drop PDFs and select **Text (`.txt` / `.md`)** (with `--- Page N ---` markers) or **Embedded images** (deduplicated by `xref` into a ZIP, with optional `< 32×32 px` icon filter).

</details>

<details>
<summary><strong>Archive Suite (2 tools)</strong></summary>

1. **Create Archive** — `/zip/folder`
   - Drop files or click **Select folder** to preserve nested directory structure.
   - Enter an archive filename, pick format (`ZIP`, `7Z`, or `RAR`), and for ZIP choose compression (`Deflate` or `Store`).
   - *Requires:* WinRAR (`rar.exe`) only when creating `.rar` archives.

2. **Extract Archive** — `/zip/extract`
   - Drop `.zip`, `.7z`, or `.rar` files (password-protected archives are rejected).
   - Files are unpacked safely with Zip Slip, symlink, and Zip Bomb protections and returned as a clean ZIP download.
   - *Requires:* `unrar`, `bsdtar`, or `7z` on `PATH` only for `.rar` extraction.

</details>

<details>
<summary><strong>Social & Scrapers Suite (6 tools)</strong></summary>

1. **Instagram Downloader** — `/social/instagram`
   - Paste an Instagram post, carousel, Reel, or Story URL.
   - Select **All media** or a Story mode (`video + thumbnail`, `video MP4 only`, or `thumbnail image only`), then click **Download media**.
   - *Requires:* `gallery-dl` and `cookies_instagram.txt` (or `cookies.txt`).

2. **YouTube Downloader** — `/social/youtube`
   - Paste a YouTube watch, Shorts, or `youtu.be` URL.
   - Choose `MP4 1080p`, `MP4 720p`, `MP4 480p`, or `MP3` best-quality audio extraction.
   - *Requires:* `yt-dlp` and `FFmpeg` (for HD muxing / MP3).

3. **TikTok Downloader** — `/social/tiktok`
   - Paste a TikTok video, photo slideshow, or Story URL, choose `All`, `Video MP4 only`, or `Photo / slideshow only`, and download.
   - *Requires:* `gallery-dl` *(add `cookies_tiktok.txt` if posts fail)*.

4. **X / Twitter Downloader** — `/social/twitter`
   - Paste an `x.com` or `twitter.com` status URL, filter by `All`, `Video MP4 only`, or `Photos only`, and download.
   - *Requires:* `gallery-dl` and `cookies_twitter.txt` (or `cookies.txt`).

5. **X / Twitter Scraper** — `/social/twitter-scrape`
   - Enter a keyword, hashtag, or `@username` and set **Tweet limit** (`5–100`).
   - Downloads tweet metadata (`CSV`) and media bundled into a single `.zip`.
   - *Requires:* `gallery-dl` and `cookies_twitter.txt` (or `cookies.txt`).

6. **Telegram Downloader** — `/social/telegram`
   - Paste a public channel/group or specific message URL (`https://t.me/...`) and select **Message limit** (`10`, `50`, `100`, or `500`).
   - Runs asynchronously as a background ZIP job with live progress polling.
   - *Requires:* `Telethon`, `TELEGRAM_API_ID`/`TELEGRAM_API_HASH` in `.env`, and `python setup_telegram.py`.

</details>

<details>
<summary><strong>Dev & Utilities Suite (2 tools)</strong></summary>

1. **Data Formatter & Base64** — `/utils/data-formatter`
   - **Structured Data mode:** Paste text (max 5 MB) or load a `.json`/`.csv`/`.yaml`/`.xml` file, choose input format (`Auto-detect` or explicit), pick an action (`Beautify`, `Minify`, `Convert`, or `Validate`) and indent (`2`, `4`, or `Tab`). View live char/line/byte stats, copy output, or download.
   - **Image ↔ Base64 mode:** Upload an image to copy raw Base64, Data URI, HTML `<img>`, or CSS `background-image`; or paste Base64/Data URI to decode and download a verified image.

2. **Bulk File Renamer** — `/utils/bulk-rename`
   - Drop files or click **Select folder** (`Preserve safe subfolder paths` toggle).
   - Configure **Prefix / Suffix**, **Find & Replace** (with **Regex** + **Case sensitive** toggles), **Name case** (`snake_case`, `kebab-case`, `Title Case`, etc.), **Extension case**, and **Sequential numbering** (`prefix`/`suffix`, start #, digits, separator).
   - Inspect the real-time **Live Rename Preview Table** (highlights changed names and `AUTO-DEDUP` collisions), then click **Rename & Download ZIP**.

</details>

<details>
<summary><strong>Local AI Suite (2 optional tools)</strong></summary>

1. **Transcribe & Subtitles** — `/ai/transcribe`
   - Drop an audio or video file (or chain directly from YouTube/TikTok/Telegram/Media tools via **Send to**).
   - Select **Model size** (`tiny`, `base`, `small`, `medium`), **Spoken language** (`auto`, `id`, `en`, `ja`, `zh`, `ko`, `es`, `fr`, `de`), output formats (`.txt`, `.srt`, `.vtt`), and optional **Burn subtitles into video (.mp4)** (video inputs only).
   - Runs asynchronously in the isolated Local AI queue; copy text from **Transcript Preview** or download all outputs.
   - *Requires:* `pip install -r requirements-ai.txt` and `FFmpeg`.

2. **OCR Image & Scanned PDF** — `/ai/ocr`
   - Drop images or scanned PDFs (capped at `PDF_RENDER_MAX_PAGES`).
   - Select **Recognition language** (`eng`, `ind`, `eng+ind`, plus any installed Tesseract language packs auto-detected from `/api/system-status`), **Output mode** (`Copyable Text` `.txt`/`.md` or `Searchable PDF`), and **PDF rasterization DPI** (`150`, `200`, `300`).
   - Runs asynchronously page-by-page; copy from **Extracted Text Preview** or download outputs.
   - *Requires:* `pip install -r requirements-ai.txt` and **Tesseract OCR** (`ind.traineddata` for Indonesian).

</details>

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Backend** | Python 3.10+, Flask 3 (MVC Blueprints), `Flask-Limiter` |
| **Frontend** | HTML5, Jinja2 macros, custom Light/Dark Design System CSS, offline Lucide SVG icons, Vanilla JS (`OmniUI` core modules) |
| **Drag-and-Drop Grid** | `SortableJS 1.15.6` *(loaded only on Organize PDF)* |
| **Testing & CI** | `pytest` *(offline-safe unit, security, i18n, and desktop suites)*, `Playwright` *(headless Chromium E2E browser suite with CSP violation auditing)*, `GitHub Actions` *(automated CI & GHCR Docker publishing)* |
| **Desktop Packaging** | `pystray` *(Windows System Tray launcher)*, `PyInstaller` *(`--onedir` windowed bundle)*, `Inno Setup 6` *(Windows installer wizard)* |
| **Production Server** | Gunicorn behind Nginx *(optional, Linux/Docker)* |

---

<a id="configuration"></a>

## Configuration (`.env`)

Most local users only need to copy `.env.example` to `.env`. Common settings:

```env
FLASK_ENV=development
SECRET_KEY=change-this-to-a-random-string
PORT=5000
FILE_RETENTION_MINUTES=60
TELEGRAM_API_ID=
TELEGRAM_API_HASH=
```

<details>
<summary><strong>View all <code>.env</code> configuration variables</strong></summary>

Defaults match `app/config.py` and `.env.example`:

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `FLASK_ENV` | `development` | Set to `production` when deploying (enables strict `SECRET_KEY` startup guard) |
| `SECRET_KEY` | `dev-secret-change-me` | Required strong random secret when `FLASK_ENV != development` |
| `PORT` | `5000` | HTTP port for `python run.py` |
| `TRUST_PROXY_HOPS` | `0` | Trusted reverse-proxy hops for `Werkzeug` `ProxyFix` (`0` = disabled locally) |
| `RATELIMIT_STORAGE_URI` | `memory://` | `Flask-Limiter` backend (e.g. `redis://localhost:6379` in multi-worker prod) |
| `MAX_CONTENT_LENGTH_MB` | `200` | Max total HTTP upload payload size (MB) |
| `MAX_FILES_PER_REQUEST` | `20` | Max files per standard batch request |
| `MAX_FILES_MERGE` | `100` | Max files for Images to PDF, Merge PDF, Create Archive, and Bulk Renamer |
| `FILE_RETENTION_MINUTES` | `60` | Background cleanup retention for `uploads/` and `outputs/` |
| `IMAGE_WORKERS` | `4` | Parallel worker threads for image processing |
| `PDF_WORKERS` | `2` | Parallel worker threads for PDF processing |
| `GHOSTSCRIPT_PATH` | `""` | Auto-detect `gswin64c` / `gs` when empty |
| `PDF_TIMEOUT_SECONDS` | `300` | Ghostscript compression timeout |
| `REALESRGAN_PATH` | `""` | Auto-detect `tools/realesrgan-ncnn-vulkan` or `PATH` |
| `UPSCALE_WORKERS` | `2` | Parallel GPU upscale workers |
| `UPSCALE_TILE_SIZE` | `128` | Real-ESRGAN tile size (`0` = auto; smaller saves VRAM) |
| `UPSCALE_GPU_ID` | `""` | Optional Vulkan GPU device index |
| `UPSCALE_MAX_FILES` | `10` | Max images per upscale batch |
| `UPSCALE_MAX_INPUT_MP` | `30` | Max input megapixels for Real-ESRGAN |
| `UPSCALE_MAX_OUTPUT_MP` | `200` | Max output megapixels for Real-ESRGAN |
| `UPSCALE_MAX_QUEUE` | `30` | Max pending GPU jobs across requests |
| `UPSCALE_TIMEOUT_SECONDS` | `900` | Per-image upscale timeout |
| `BG_MAX_INPUT_MP` | `25` | Max input megapixels for `rembg` |
| `ARCHIVE_MAX_EXTRACT_MB` | `500` | Anti-Zip-Bomb uncompressed byte cap |
| `ARCHIVE_MAX_EXTRACT_FILES` | `2000` | Anti-Zip-Bomb max extracted file count |
| `PDF_RENDER_MAX_PAGES` | `100` | Max rendered pages for PDF → Image, Organize, Sign, and OCR |
| `PDF_TO_PPT_MAX_PAGES` | `50` | Max pages for PDF → PowerPoint |
| `PDF_TO_WORD_MAX_PAGES` | `50` | Max pages for PDF → Word |
| `WORD_TIMEOUT_SECONDS` | `120` | Isolated Word COM conversion timeout |
| `OFFICE_TIMEOUT_SECONDS` | `120` | Isolated Excel / PowerPoint COM conversion timeout |
| `FFMPEG_PATH` | `""` | Auto-detect `ffmpeg` in `PATH` when empty |
| `VIDEO_TIMEOUT_SECONDS` | `600` | FFmpeg transcode/compress/trim/burn timeout |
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

</details>

---

## Project Structure

```text
OmniToolbox/
├── .github/
│   └── workflows/
│       ├── ci.yml               # Automated Python/JS syntax, pytest & Playwright E2E CI
│       └── docker-publish.yml   # GHCR container build & publish workflow
├── app/
│   ├── __init__.py              # App factory, CSRF, CSP/security headers, cleanup daemon, job queues
│   ├── config.py                # Env-driven Config & frozen/runtime path resolution
│   ├── extensions.py            # Flask-Limiter setup
│   ├── controllers/             # Blueprints: main, image, media, pdf, office, zip, social, utils, ai
│   ├── services/                # Processing engines (archive, bg, data, image, image_tools, job, ocr,
│   │                            # office, _office_worker, pdf, pdf_tools, rename, social,
│   │                            # system_status, telegram, upscale, video, watermark, whisper)
│   ├── translations/            # i18n catalogs: en.json, id.json, ja.json
│   ├── utils/                   # validators, file_utils, i18n, tool_registry
│   ├── templates/               # base.html, index.html, components/, and 43 tool pages
│   └── static/
│       ├── css/design-system.css
│       ├── img/Logo.png
│       └── js/                  # core/ (chain, http, i18n, icons, presets, shell, toast, tool_form) + tool scripts
├── docs/
│   ├── ARCHITECTURE_CASE_STUDIES.md
│   └── media/                   # Demo WebPs (demo-chaining, demo-organize-pdf, demo-pdf-sign)
├── installer/
│   └── OmniToolbox.iss          # Inno Setup 6 Windows installer script
├── tests/                       # 12 offline test modules + conftest.py + e2e/
│   └── e2e/
│       ├── conftest.py
│       └── test_browser_workflows.py
├── session/                     # Telegram session files (git-ignored)
├── tools/                       # Optional local binaries (Real-ESRGAN)
├── uploads/                     # Temporary uploads (auto-cleaned)
├── outputs/                     # Temporary outputs (auto-cleaned)
├── desktop_launcher.py          # Windows System Tray launcher & `--office-worker` dispatch
├── build_desktop.py             # Icon, PyInstaller, portable ZIP, smoke test & Inno Setup pipeline
├── OmniToolbox.spec             # PyInstaller `--onedir` windowed bundle spec
├── Dockerfile                   # Production container with FFmpeg, Ghostscript, LibreOffice, Tesseract
├── .dockerignore
├── pytest.ini                   # Pytest config & `e2e` marker definition
├── setup_realesrgan.py          # Real-ESRGAN installer helper
├── setup_telegram.py            # One-time Telegram login helper
├── requirements.txt             # Core Python dependencies
├── requirements-ai.txt          # Optional Local AI dependencies (faster-whisper, pytesseract)
├── requirements-desktop.txt     # Desktop packaging dependencies (pystray, pyinstaller)
├── requirements-dev.txt         # Dev & testing dependencies (pytest)
├── requirements-e2e.txt         # Headless browser E2E dependencies (Playwright)
├── .env.example
├── LICENSE
├── run.py
└── README.md
```

---

<a id="running-tests"></a>

## Running Tests

OmniToolbox maintains **209 automated tests** (`201` offline tests via `pytest -v -m "not e2e"` + `8` Playwright browser tests via `pytest -v -m e2e`). GitHub Actions CI (`.github/workflows/ci.yml`) runs both suites automatically on pushes and pull requests alongside Python bytecode and JavaScript syntax checks.

Install dev dependencies and run the fast offline-safe `pytest` suite (mocks external AI/FFmpeg calls so tests finish in seconds without downloading models or launching a browser):

```powershell
pip install -r requirements-dev.txt
pytest -v -m "not e2e"
```

To run the headless Chromium End-to-End (E2E) browser suite (`tests/e2e/`)—which verifies real DOM interactions, `Ctrl+K` navigation, light/dark theme persistence, `EN`/`ID`/`JA` switching, Tool Chaining, Recent Jobs history, `SortableJS` drag-and-drop, canvas signature drawing, and zero CSP violations:

```powershell
pip install -r requirements-e2e.txt
python -m playwright install chromium
pytest -v -m e2e
```

| Test Module | Coverage |
| :--- | :--- |
| `tests/test_security.py` | Social URL allowlists & SSRF/flag injection, Zip Slip / symlink / Zip Bomb protection, magic bytes, CSRF, CSP nonce (`media-src 'self' blob:`), production `SECRET_KEY` guard, `ProxyFix` |
| `tests/test_api.py` | All `44` `GET` routes (`/` + `43` tools), `/api/system-status` cache & schema, standardized JSON errors (`400`/`403`/`404`/`405`), ZIP/image smoke tests |
| `tests/test_jobs.py` | `JobManager` task transitions, variable-count Telegram completion, `cleanup_old_jobs` active-ID protection |
| `tests/test_media.py` | New Media Suite routes, `is_audio_file` magic bytes, timestamp validation, mocked safe FFmpeg command checks |
| `tests/test_image_tools.py` | Resize/Pas Foto 300 DPI presets, EXIF inspect & full strip, text/logo watermark, Favicon ZIP contents |
| `tests/test_pdf_tools.py` | Visual PDF Sign upload/apply, safe `{page}/{total}` templates + cover skip, text & embedded image extraction |
| `tests/test_workspace_ux.py` | `/api/tools/chain-map`, `/api/recent-jobs`, `.job_meta.json` download blocking, CSRF-protected `DELETE` + active-job guard, elapsed duration propagation |
| `tests/test_utils_suite.py` | JSON/CSV/YAML/XML conversions, XXE/Billion Laughs blocking, Image ↔ Base64, Bulk File Renamer rules/regex safety/dedup |
| `tests/test_ai_suite.py` | Clean boot without optional AI libs, Whisper/OCR status probes, `503`/`400` validation, mocked async Whisper & OCR |
| `tests/test_i18n.py` | 3-way `EN`/`ID`/`JA` key & placeholder parity, all 43 tools raw-key leakage check, `/api/set-language` CSRF & cookie persistence, open-redirect protection |
| `tests/test_office_fallback.py` | Linux/non-Windows headless LibreOffice `soffice` fallback command construction & availability probes |
| `tests/test_desktop_launcher.py` | `sys.frozen` `%LOCALAPPDATA%\OmniToolbox` path isolation, persistent `.secret_key`, `--office-worker` dispatch, free-port selection |
| `tests/e2e/test_browser_workflows.py` | 8 real headless Chromium browser tests covering theme persistence, `EN`/`ID`/`JA` switching, `Ctrl+K` Command Palette, Processing Time badge + Tool Chaining, Recent Jobs drawer, `SortableJS` Organize PDF drag/rotate, visual PDF Sign canvas drawing, and zero CSP violations |

---

<a id="troubleshooting"></a>

## Troubleshooting (Fresh Laptop FAQ)

| Issue | Fix |
| :--- | :--- |
| PowerShell refuses `Activate.ps1` (*running scripts is disabled*) | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then run `venv\Scripts\Activate.ps1` again. |
| FFmpeg / Ghostscript / Tesseract installed via `winget` still shows **Missing** | **Close and reopen your terminal** so `PATH` refreshes, or set `FFMPEG_PATH` / `GHOSTSCRIPT_PATH` / `TESSERACT_PATH` explicitly in `.env`. Visit `/api/system-status?refresh=1`. |
| Instagram / X / TikTok download fails or returns empty | Export fresh Netscape cookies from your logged-in browser to `cookies_instagram.txt`, `cookies_twitter.txt`, or `cookies.txt` in the project root. |
| Word / Excel / PowerPoint → PDF fails | Requires desktop Microsoft Office activated on Windows. Legacy `.doc` files must be re-saved as `.docx` first. |
| AI Upscale / Whisper / OCR unavailable | Run `python setup_realesrgan.py` (for Upscale), `pip install -r requirements-ai.txt` (for Whisper/OCR), install Tesseract OCR, and place `ind.traineddata` in `tessdata\` for Indonesian OCR. |
| `Port 5000 is already in use` | Set a different port (e.g., `PORT=5050`) in `.env` and restart `python run.py`. |
| Where to put `cookies*.txt` / `.env` or view `desktop.log` in the Windows Desktop App | Right-click the tray icon and choose **Buka Folder Data** to open `%LOCALAPPDATA%\OmniToolbox` (logs are stored at `%LOCALAPPDATA%\OmniToolbox\logs\desktop.log`). |
| Windows SmartScreen shows *"Windows protected your PC"* | Unsigned self-built `.exe` binaries trigger this notice on first launch—click **More info → Run anyway** (or build locally with `python build_desktop.py`). |

---

## Security & Privacy Notes

- **Temporary file retention:** Uploads and outputs are stored per job ID, protected from cleanup while active, and purged automatically after `FILE_RETENTION_MINUTES`. Internal `.job_meta.json` files are blocked from `/download` and `/preview`.
- **Upload & archive safety:** Extensions and magic bytes (plus Pillow / OOXML internal structure) are verified before processing. Archive extraction blocks Zip Slip, absolute paths, drive letters, symlinks, and enforces size/file-count caps.
- **Safe parsing & regex:** XML uses `defusedxml` (blocks XXE & Billion Laughs), YAML uses `yaml.safe_load`, and Bulk Renamer rejects oversized or nested-quantifier regex patterns.
- **CSRF, CSP & safe DOM:** Non-safe requests enforce `X-CSRFToken` matching the session token; responses include `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`, and a per-request nonce-based `Content-Security-Policy` (`media-src 'self' blob:`, no `'unsafe-inline'` in `script-src`). Dynamic UI uses `document.createElement` + `textContent` instead of raw `innerHTML`.
- **Local secrets:** `cookies*.txt`, `.env`, and `session/*.session*` stay strictly on your machine and are excluded via `.gitignore`.
- **Production guard:** Setting `FLASK_ENV=production` refuses startup if `SECRET_KEY` is still empty or a placeholder; `TRUST_PROXY_HOPS` and `RATELIMIT_STORAGE_URI` configure Nginx `ProxyFix` and Redis-backed rate limiting.

---

## Roadmap

- [x] Image Suite (9 tools)
- [x] Media Suite (6 tools)
- [x] Document & PDF Suite (16 tools)
- [x] Archive Suite (2 tools)
- [x] Social & Scrapers Suite (6 tools + `setup_telegram.py`)
- [x] Dev & Utilities Suite (2 tools)
- [x] Local AI Suite (2 optional tools: Whisper & Tesseract OCR)
- [x] Workspace UX (Tool Chaining, Recent Jobs Drawer, Saved Presets, `Ctrl+K` Palette, Light/Dark Design System, `/api/system-status`)
- [x] Automated `pytest` security & regression test suite
- [x] Linux LibreOffice headless fallback (`P2-06`) & GHCR Docker image
- [x] Multi-language UI (`EN` / `ID` / `JA`)
- [x] Processing time telemetry
- [x] Playwright headless browser E2E suite & CSP audit
- [x] Windows Desktop App (`pystray` + `PyInstaller` + `Inno Setup`)
- [ ] Optional multi-worker external job queue

---

## License

This project is licensed under the [MIT License](LICENSE).
