# OmniToolbox — Technical Architecture & Security Audit Report

**Auditor Role:** Principal Python/Flask Engineer & Frontend Architect  
**Scope:** Full repository audit (`run.py`, `requirements.txt`, `.env.example`, `README.md`, `.gitignore`, `setup_realesrgan.py`, `app/config.py`, `app/extensions.py`, `app/__init__.py`, `app/controllers/*`, `app/services/*`, `app/utils/*`, `app/templates/*`, `app/static/*`)  
**Target Runtime:** Localhost via `python run.py` (Windows primary) today; online/multi-user deployment later.

---

## Executive Verdict

OmniToolbox has a clean initial Flask Blueprint + service-layer skeleton (`image_service.py`, `upscale_service.py`, `video_service.py`, and `main.js` show real engineering care), **but later feature additions (Archive extract/RAR, Office COM, PDF Organize/Lock/Watermark, Social downloaders/scrapers, and Telegram Downloader) were bolted on rapidly with severe regressions.**

Right now, the repository contains:
- **Remote Code Execution (argument injection)** via `gallery-dl` and `yt-dlp` (`--exec`), **Zip Slip + Symlink Arbitrary File Read** in archive extraction, **path traversal** in Twitter scraping output filenames, **DOM XSS** across all 6 social templates, and **zero CSRF protection** on every `POST` route.
- **Hard runtime crashes & broken features**: creating `.rar` archives crashes immediately (`from asyncio import subprocess` has no `.run()`), clean installs from `requirements.txt` crash on boot (`telethon` is missing), and the **Telegram downloader is structurally broken** (either polls forever or discards its own output and reports failure).
- **Windows localhost stability hazards**: `win32com.client` Office conversions have no global COM lock, swallow/leak zombie `EXCEL.EXE` / `POWERPNT.EXE` / `WINWORD.EXE` processes on error, ignore `WORD_TIMEOUT_SECONDS`, and leak unclosed PyMuPDF file handles.
- **Severe frontend duplication & dark-mode/layout breakage**: 20+ templates copy-paste identical upload/progress/results markup, 6 social templates duplicate inline `fetch()` logic with broken error tables and unreadable dark-mode styles, and `organize.js` advertises drag-and-drop without binding drag/drop listeners.

---

## 1. Security & Input Safety (Localhost now, Deploy-ready later)

### 1.1 `subprocess` Calls & Command / Argument Injection

No `subprocess.run` call uses `shell=True`, which avoids classic shell metacharacter injection. **However, multiple subprocess wrappers are vulnerable to argument injection (RCE), SSRF, or immediate crashes:**

| Tool | Location | Findings | Severity |
| :--- | :--- | :--- | :--- |
| **`gallery-dl`** | `app/services/social_service.py:41-48` (`download_instagram`), `L181-192` (`download_tiktok`), `L261-272` (`download_twitter`), `L353-366` (`scrape_twitter`) | **Argument Injection -> RCE & SSRF.** URLs are passed without `--` (end-of-options terminator). Validation in `app/controllers/social_controller.py` (`L24`, `L78`, `L103`) uses naive substring checks (`"instagram.com" not in url`). Passing `--exec=calc.exe#instagram.com` or `--config=http://...#tiktok.com` passes validation and causes `gallery-dl` to parse attacker-controlled CLI flags (including `--exec` arbitrary command execution). Also allows `file://` or internal loopback URLs (`http://127.0.0.1:5000/?instagram.com`). In `scrape_twitter` (`L345-351`), `query` uses naive `.replace("#", "%23").replace(" ", "%20")` instead of `urllib.parse.quote`, enabling query parameter/path injection (`@../...` or `&...`). | **Critical (P0)** |
| **`yt-dlp`** | `app/services/social_service.py:133-144` (`download_youtube`) | **Argument Injection -> RCE & SSRF.** Controller (`social_controller.py:53`) only checks `"youtube.com" not in url and "youtu.be" not in url`. `url` is appended to `cmd` without `--` and without `urlparse` scheme/host validation. `yt-dlp` supports `--exec` and `--config-locations`, making flag-prefixed payloads directly exploitable. | **Critical (P0)** |
| **`WinRAR (rar.exe)`** | `app/services/archive_service.py:1`, `L266-267` (`compress_to_rar`) | **Hard Crash + Missing Hardening.** Line 1 imports `from asyncio import subprocess` instead of `import subprocess`! `asyncio.subprocess` has no `.run()` method — every `.rar` creation throws `AttributeError`. Also lacks `timeout`, `CREATE_NO_WINDOW` (Windows), and `--` separator. | **Critical (P0)** |
| **`Ghostscript`** | `app/services/pdf_service.py:62-76` (`compress_pdf`) | Safe list args, `-dSAFER`, `timeout=timeout`. Minor Windows DX issue: missing `creationflags=subprocess.CREATE_NO_WINDOW`. | Low (P1) |
| **`FFmpeg`** | `app/services/video_service.py:92-118` (`convert_one`), `L210-225` (`compress_video`) | Safe list args, `timeout`, `CREATE_NO_WINDOW`. Input path is server-generated inside `upload_dir`. For online deployment, consider restricting demuxer protocols (`-protocol_whitelist file,pipe`) against crafted playlist/concat containers. | Low (P2) |
| **`Real-ESRGAN`** | `app/services/upscale_service.py:155-183` (`run_realesrgan`) | Safe list args, allowlisted `model`/`scale`, `timeout`, `CREATE_NO_WINDOW`, explicit `cwd`. | Safe |

### 1.2 Archive Extraction (Zip Slip, Symlink Arbitrary File Read & Zip Bomb)

- **Zip Slip / Path Traversal in ALL 3 formats** (`app/services/archive_service.py:141-164`, `extract_archive`):
  - `L151`: `zf.extractall(extract_dir)` (`.zip`)
  - `L154`: `py7zr.SevenZipFile.extractall(extract_dir)` (`.7z`)
  - `L157`: `rarfile.RarFile.extractall(extract_dir)` (`.rar`)
  - Irony: `setup_realesrgan.py:45-52` (`safe_extract`) implements proper Zip Slip validation, yet `archive_service.py` calls raw `.extractall()` with zero path containment checks!
- **Arbitrary Local File Read via Symlinks inside Archives** (`app/services/archive_service.py:181-186`, `extract_archives_to_zip`):
  - After extracting, `os.walk(temp_extract)` zips every file in `temp_extract` back into `output_zip` without checking `file_path.is_symlink()`. A crafted `.zip`/`.7z`/`.rar` containing a symlink to `.env`, `cookies.txt`, or `session/telegram_session.session` will have that secret file read, zipped, and served to the attacker for download.
- **No Zip Bomb / Decompression Limit** (`app/services/archive_service.py:141-195`):
  - Neither total uncompressed byte size nor extracted file count is bounded. A small uploaded archive (under 200 MB) can expand to tens of gigabytes and exhaust local disk space.

### 1.3 File Upload Validation (Magic Bytes vs Extensions)

`README.md:229` claims *"Uploaded files are validated by magic bytes before processing."* **This is false across half the application:**

- **Extension-only (no `validator` passed to `save_uploaded_files`)**:
  - `app/controllers/image_controller.py`: `compress_process` (`L49`), `convert_process` (`L88`), `watermark_process` (`L149`), `upscale_process` (`L214`), `remove_bg_process` (`L294`).
  - `app/controllers/pdf_controller.py`: `images_to_pdf_process` (`L111`).
  - `app/controllers/zip_controller.py`: `extract_process` (`L80`) accepts `.zip`, `.rar`, `.7z` with zero header verification (`PK\x03\x04`, `Rar!`, `7z\xbc\xaf\x27\x1c`).
- **Weak header checks where validators exist**:
  - `app/services/office_service.py:26-37` (`is_excel_file`, `is_ppt_file`) and `app/services/pdf_service.py:424-430` (`is_word_file`) only check `PK\x03\x04` (any ZIP archive passes as `.docx`/`.xlsx`/`.pptx`) or OLE2 `\xd0\xcf\x11\xe0`, without verifying OOXML structure (`[Content_Types].xml`, `word/`, `xl/`, `ppt/`).
  - `app/controllers/pdf_controller.py:422-425` (`organize_upload`) bypasses `save_uploaded_files` completely, writing raw `file.save(pdf_path)` before checking `is_pdf_file`, and never validates file extensions.
  - `app/services/bg_service.py:19-48` (`remove_background`) enforces **no megapixel cap** before converting uploaded images to PNG in memory and running `rembg` with `alpha_matting=True` (easy OOM crash on a high-res image).

### 1.4 Path Handling in `uploads/` and `outputs/` & Frontend XSS

- **Arbitrary Path Traversal Write in `scrape_twitter`** (`app/services/social_service.py:432-433`):
  ```python
  zip_name = f"Twitter_Scrape_{query.replace('#', '').replace('@', '')}.zip"
  zip_path = output_dir / zip_name
  ```
  `query` is never sanitized with `secure_filename` or `clean_zip_name`. Supplying `../../evil` or characters like `/`, `\`, `:`, `*`, `?` writes outside `output_dir` or crashes on Windows.
- **Download / Preview Endpoints** (`app/controllers/main_controller.py:12-39`):
  - Correctly validate `job_id` against `^[a-f0-9]{32}$` and use `send_from_directory`, blocking path traversal on downloads.
  - However, both routes are `@limiter.exempt` and unauthenticated (acceptable for UUIDv4 on localhost; worth documenting for online deployment).
- **DOM XSS Across All 6 Social Templates**:
  - Unlike `app/static/js/main.js:50` (which explicitly uses `textContent` for XSS safety), all 6 social templates interpolate server data (`item.name`, `item.error`, `item.badge`, `item.url`) directly into **`innerHTML`**:
    - `app/templates/social/instagram.html:138, 142`
    - `app/templates/social/tiktok.html:120, 122`
    - `app/templates/social/twitter.html:119, 121`
    - `app/templates/social/youtube.html:121, 123`
    - `app/templates/social/twitter_scrape.html:100-107`
    - `app/templates/social/telegram.html:124`
  - A malicious filename, tweet query (`<img src=x onerror=alert(1)>`), or stderr error message executes arbitrary JavaScript in the user's browser.

### 1.5 CSRF Protection

- **Completely absent.** Neither `Flask-WTF` (`CSRFProtect`) nor Origin/Referer/custom-header checks exist on any of the **22 `POST` endpoints**.
- **Even on `127.0.0.1:5000` (localhost)**, any malicious webpage open in another browser tab can silently issue cross-site `POST` requests to `/social/instagram/process`, `/social/telegram/process`, `/office/excel-to-pdf/process`, or `/image/upscale/process`, abusing the user's local `cookies.txt`, Telegram session, Microsoft Office COM, or GPU.

### 1.6 Secrets, `cookies*.txt`, Telegram Session, and `.env` Safety

- **`.gitignore` leaks platform cookies and Telegram session**:
  - `.gitignore:41` only ignores `cookies.txt`. It does **not** ignore `cookies_*.txt` (explicitly recommended by `README.md:140`) or `session/` / `*.session*` (where `app/services/telegram_service.py:20` stores the authenticated Telethon SQLite session `session/telegram_session.session`).
  - Note: verified via `git ls-files` that `.env` and `cookies.txt` are not currently tracked in git, which is good — but adding `cookies_instagram.txt` or creating `session/telegram_session.session` will immediately show up as untracked/committable.
- **`get_cookie_file()` is dead code & CWD-dependent** (`app/services/social_service.py:10-25`):
  - `get_cookie_file(platform)` is defined to prioritize `cookies_{platform}.txt` over `cookies.txt`, **but is NEVER called anywhere**. `download_instagram` (`L31`), `download_tiktok` (`L188`), `download_twitter` (`L268`), and `scrape_twitter` (`L361`) all hardcode `Path("cookies.txt").resolve()`, which also breaks if the server is launched from a working directory other than the repo root.
- **Weak default `SECRET_KEY` & Debug Mode**:
  - `app/config.py:25` falls back to `"dev-secret-change-me"` without a production startup guard.
  - `run.py:7` enables Flask's Werkzeug interactive debugger whenever `FLASK_ENV=development` (the default in `.env.example:1`).
- **Missing security headers**: No `X-Content-Type-Options: nosniff`, `X-Frame-Options`, `Referrer-Policy`, or `Content-Security-Policy` headers in `app/__init__.py`.

---

## 2. Stability, Concurrency & Windows Localhost Issues

### 2.1 `win32com.client` Office Conversions (COM Threading & Zombie Processes)

1. **No Global COM Thread Lock**:
   - `app/services/office_service.py:195-199` (`process_batch`) and `app/services/pdf_service.py:482-490` (`word_to_pdfs`) run files serially *within a single HTTP request*, citing that Office COM is not thread-safe.
   - **Fatal flaw:** Flask's built-in WSGI server (`app.run()` in `run.py:11`) runs with `threaded=True` by default. Two concurrent requests (e.g., two browser tabs, double-submit, or simultaneous Word + Excel jobs) execute COM calls on separate threads simultaneously with **zero `threading.Lock`**, causing `RPC_E_CALL_REJECTED`, modal dialogs, or deadlocked Office instances.
2. **Guaranteed Zombie Processes (`EXCEL.EXE`, `POWERPNT.EXE`, `WINWORD.EXE`) on Error**:
   - `app/services/office_service.py:75-78` (`excel_to_pdf`):
     ```python
     finally:
         if wb: wb.Close(False)
         if excel: excel.Quit()
         pythoncom.CoUninitialize()
     ```
     `wb.Close(False)` and `excel.Quit()` are **not individually wrapped in `try/except`**. If `wb.Close(False)` raises a COM exception, `excel.Quit()` and `pythoncom.CoUninitialize()` never execute, leaving a hidden `EXCEL.EXE` running indefinitely and leaking the COM apartment. Furthermore, COM wrappers (`wb`, `excel`) are not released (`wb = None; excel = None; gc.collect()`) prior to `CoUninitialize()`, a classic Windows `pywin32` cause of lingering `EXCEL.EXE`/`POWERPNT.EXE` processes.
   - Identical defect in `ppt_to_pdf` (`app/services/office_service.py:118-121`).
   - Neither `excel.Workbooks.Open` (`L55`) nor `ppt.Presentations.Open` (`L97`) disables macros/external link prompts (`UpdateLinks=0`, `AutomationSecurity=3`, `Password=""`, `IgnoreReadOnlyRecommended=True`, `ReadOnly=True`), nor enforces any timeout — a password-protected or macro-enabled file hangs the worker thread forever.
3. **`WORD_TIMEOUT_SECONDS` Is Completely Unused**:
   - `app/services/pdf_service.py:433` (`word_to_pdf(path, output_dir, original_name, timeout=120)`) accepts `timeout` from `cfg["WORD_TIMEOUT_SECONDS"]` (`pdf_controller.py:290`), **and never uses it anywhere in the function body**. `docx2pdf.convert()` blocks indefinitely if Word displays a licensing/repair/password prompt, leaving a stuck `WINWORD.EXE`.
4. **False-Positive Availability Checks**:
   - `office_service.is_office_available()` (`L17-24`) and `pdf_service.is_word_via_com_available()` (`L414-422`) only test `import win32com.client` / `docx2pdf`; they never verify whether Microsoft Office is actually installed on the machine.
5. **Unclosed PyMuPDF (`fitz`) File Handles on Windows**:
   - `app/services/office_service.py:139` (`pdf_to_ppt`): `doc = fitz.open(str(path))` is **never closed**. On Windows, open file handles cause `shutil.rmtree(upload_dir, ignore_errors=True)` in `office_controller.py:79` to silently fail, leaking uploaded PDFs in `uploads/`.
   - `app/services/pdf_service.py:730-745` (`extract_pdf_thumbnails`) and `L847-865` (`watermark_pdf`): `doc.close()` is outside `try/finally` (should use `with fitz.open(...) as doc:`).

### 2.2 Critical Bugs in Telegram Async + `JobManager` Integration

`app/controllers/social_controller.py:150-208` + `app/services/telegram_service.py:37-130` contain **5 stacked structural bugs**:

1. **Infinite Polling / Stuck `"running"` State**: `social_controller.py:178` creates `Job(job_id, entries, output_dir, total=limit)` (e.g., `total=50`), then submits **only 1 task** to `JobManager`. Inside `download_telegram_async` (`telegram_service.py:71, 88`), `job.done += 1` is incremented **without holding `JobManager._lock`**. When `_run_task` (`job_service.py:76-84`) finishes, it checks `is_last = job.done >= job.total`. If the Telegram channel has fewer than `limit` messages — or if downloading 1 single message (`message_id` branch where `job.done` reaches `1 + 1 = 2 < 50`) — `job.done >= job.total` is **never satisfied**, `_finish()` never fires, `job.state` remains `"running"` forever, and the browser polls eternally.
2. **Guaranteed Result Loss (`merge_results` discards output)**: `social_controller.py:171` sets `entries = [{"original_name": "Telegram", "path": None, "error": None}]`. When `job.final_results()` calls `merge_results(self.entries, self.processed)` (`app/utils/file_utils.py:101`), `entry["path"] is None` causes `merge_results` to **ignore `job.processed[0]`** and emit `{"name": "Telegram", "status": "failed", "error": None}` even when the download succeeded!
3. **Headless Worker Thread Hangs on `stdin`**: `telegram_service.py:39` calls `await client.start()`. If `session/telegram_session.session` does not exist or has expired, Telethon blocks inside the worker thread waiting for interactive `input("Please enter your phone:")` on stdout/stdin. Moreover, `SESSION_FILE.parent` (`session/`) is never created (`mkdir`), causing SQLite `OperationalError` on fresh installs.
4. **GPU Queue Starvation**: `social_controller.py:165` reuses `app.extensions["job_manager"]` — which is sized to `UPSCALE_WORKERS=2` specifically for RTX VRAM limits (`app/__init__.py:23-27`). Two slow Telegram downloads completely block Real-ESRGAN GPU upscale jobs.
5. **Unguarded `limit` Parameter**: `social_controller.py:155` runs `int(request.form.get("limit", ...))` with no `try/except ValueError` and no upper bound clamping (an attacker or typo can pass `limit=abc` -> 500 crash, or `limit=1000000` -> unbounded scraping).

### 2.3 Long-Running Synchronous Routes Blocking Flask Workers

Only `/image/upscale/process` (and broken `/social/telegram/process`) run asynchronously via `JobManager`. Every other heavy endpoint blocks the HTTP connection and WSGI thread for minutes:

- **AI Background Removal** (`POST /image/remove-bg/process`, `image_controller.py:274`): Runs `rembg` U2Net sequentially (`max_workers=1`) for up to 20 files synchronously; first run downloads a ~176 MB model synchronously. Furthermore, `bg_service.get_session()` (`app/services/bg_service.py:11-17`) initializes global `_session` **without a thread lock** (two concurrent first requests race to download/load U2Net twice).
- **Video Convert & Compress** (`POST /media/convert/process`, `POST /media/compress/process`, `media_controller.py:35, 96`): Runs FFmpeg up to 5 videos × `VIDEO_TIMEOUT_SECONDS=600s` synchronously.
- **PDF Compress & PDF-to-Word** (`POST /pdf/compress/process`, `POST /pdf/pdf-to-word/process`, `pdf_controller.py:24, 312`): Runs Ghostscript (up to 20 files × 300s) and `pdf2docx` (up to 5 × 50 pages) synchronously.
- **Office COM & PDF-to-PPT** (`POST /pdf/word-to-pdf/process`, `/office/excel-to-pdf/process`, `/office/ppt-to-pdf/process`, `/office/pdf-to-ppt/process`): Synchronous serial COM/rendering loops.
- **Social Downloaders & Twitter Scraper** (`POST /social/instagram|youtube|tiktok|twitter|twitter-scrape/process`, `social_controller.py:15-142`): Synchronous `gallery-dl` / `yt-dlp` subprocesses with 120s–300s timeouts.
- **PDF Organize Upload** (`POST /pdf/organize/upload`, `pdf_controller.py:409`): Renders 400px PNG thumbnails for **every page of up to 10 PDFs with NO page limit** (`PDF_RENDER_MAX_PAGES` is not enforced!), allowing a single large PDF to freeze the server and fill disk.

### 2.4 Temporary File Cleanup (`FILE_RETENTION_MINUTES`) & `use_reloader=False`

Audited `run.py:11-16`, `app/__init__.py:11, 46-58`, and `app/utils/file_utils.py:112-126`:

- **Request-triggered only (never runs while idle)**: `periodic_cleanup()` is wired to `@app.before_request` and gated by a module-level global `_last_cleanup = 0.0`. Because `run.py` runs a single long-lived process with `use_reloader=False`, if a user processes large videos/upscales and stops browsing while leaving `python run.py` open (or exits via `Ctrl+C`), **files in `outputs/` and crashed `uploads/` are never deleted until another request hits the server after 60 minutes**.
- **Risk of deleting active long-running jobs**: `cleanup_old_jobs()` checks `job_dir.stat().st_mtime < cutoff` without checking `JobManager` for running/queued jobs. With `UPSCALE_TIMEOUT_SECONDS=1000` × 10 files (or if `FILE_RETENTION_MINUTES` is lowered), a queued job's `upload_dir` or `output_dir` can be deleted mid-flight. On Windows, nested writes inside `uploads/<id>/_work` or `outputs/<id>/thumbs` do not reliably bump the parent `job_dir` `mtime`.
- **Thread-safety & latency**: `_last_cleanup` is an unlocked module-level global (shared across `create_app()` instances and racy under concurrent requests), and `shutil.rmtree` executes synchronously inside the user's request path (even on `/download` and `/upscale/status` polls).
- **No startup/shutdown lifecycle**: Leftover `uploads/*` from a previous crash are not purged on startup, and `JobManager._executor` has no `atexit` shutdown hook.

---

## 3. Dependency & Documentation Drift

### 3.1 `requirements.txt` vs Actual Imports in `app/`

| Status | Package | Evidence & Impact |
| :--- | :--- | :--- |
| **MISSING (Boot Crash)** | `telethon` | Imported unconditionally at module load via `app/__init__.py:35` -> `social_controller.py:4` -> `telegram_service.py:9-16`. Clean `pip install -r requirements.txt` **crashes the entire app on startup** (`ModuleNotFoundError`). |
| **MISSING (Direct Dep)** | `pywin32` | `win32com.client` and `pythoncom` are directly imported in `office_service.py:21,46-47,89-90` and `pdf_service.py:418,444,475`. Not listed in `requirements.txt` (relies accidentally on transitive install). Should be `pywin32>=306; sys_platform == "win32"`. |
| **MISSING (Runtime Dep)** | `onnxruntime` | Required by `rembg>=2.0.50` (`bg_service.py:6`) and explicitly listed in `README.md:71`, but omitted from `requirements.txt` (`rembg[cpu]` or `onnxruntime` needed). |
| **MISSING (AES PDFs)** | `cryptography` | Needed by `pypdf` (`pdf_service.py:795,816`) for AES-128/256 PDF encryption/decryption; without it, unlocking modern encrypted PDFs fails. |
| **UNUSED** | `instaloader>=4.10.0` | Listed in `requirements.txt:25`, never imported anywhere (Instagram uses `gallery-dl`). |
| **UNUSED / OBSOLETE** | `zipfile36>=0.1.3` | Listed in `requirements.txt:30`; Python 3.6 backport completely unused on Python 3.10+. |
| **UNUSED** | `tqdm==4.66.6` | Listed in `requirements.txt:33`, never imported anywhere in `app/`. |
| **UNPINNED / RISKY PINS** | `numpy`, `>=` bounds | `numpy` (`requirements.txt:10`) has **zero version constraint** (NumPy 2.x can break older `rembg`/`opencv` wheels). 13+ packages use open `>=` without upper bounds; meanwhile `pillow==12.3.0` and `pillow-heif==1.7.0` are rigidly pinned (`==`) and should be verified against PyPI / target Python version. |
| **UNDOCUMENTED BINARY** | `unrar` / `bsdtar` / `7z` | `rarfile` (`archive_service.py:156`) requires an external extractor binary on `PATH` to extract `.rar` archives; `README.md:88` falsely states WinRAR is only needed for *creating* `.rar` files. |

### 3.2 Dead Files & Unused Code

- `app/services/media_service.py`: 0-byte empty file.
- `app/services/social_service.py:10-25`: `get_cookie_file()` is completely unused.
- `app/services/office_service.py:2,3,5,7`: Unused imports (`shutil`, `uuid`, `ThreadPoolExecutor`, `as_completed`, `image_service`).
- `app/services/pdf_service.py:1,2`: Unused imports (`sys`, `uuid`).
- `app/services/telegram_service.py:3`: Unused import (`re`).
- `app/controllers/zip_controller.py:2,88`: Unused import (`Path`) and dead variable `success = next(...)`.

### 3.3 `.env.example` vs `app/config.py` vs `README.md` Drift

| Variable / Feature | `app/config.py` | `.env.example` | `README.md` | Drift Issue |
| :--- | :--- | :--- | :--- | :--- |
| `PDF_TIMEOUT_SECONDS` | `300` (`L45`) | **Missing** | **Missing** | Undocumented env var actively used in `pdf_controller.py:52`. |
| `UPSCALE_MAX_INPUT_MP` | `4.0` (`L57`) | `30` (`L29`) | `30` (`L196`) | 7.5× discrepancy between code default and example config. |
| `UPSCALE_MAX_OUTPUT_MP` | `64.0` (`L58`) | `200` (`L30`) | `200` (`L197`) | 3× discrepancy between code default and example config. |
| `UPSCALE_TIMEOUT_SECONDS` | `900` (`L61`) | `1000` (`L32`) | `900` (`L199`) | Mismatch between `.env.example` and code/README. |
| `REALESRGAN_PATH` | `""` (`L50`) | `tools` (`L24`) | `""` (`L192`) | `.env.example` hardcodes `tools` despite comment saying leave blank. |
| `GHOSTSCRIPT_PATH` | `""` (`L44`) | `gswin64c` (`L19`) | `gswin64c` (`L188`) | Hardcodes Windows binary name despite comment saying leave blank for auto-detect. |
| `TELEGRAM_*` vars | Present (`L86-88`) | Present (`L52-54`) | **Missing** | Entire Telegram Downloader feature missing from `README.md` Features, Tech Stack, Env table, and Roadmap. |
| Telegram login script | N/A | N/A | **Missing** | `app/templates/social/telegram.html:13` tells users *"jalankan script terminal sekali untuk membuat sesi login"*, yet **no such script exists in the repository**. |
| Compress Video, Lock/Unlock PDF, Watermark PDF | Implemented | N/A | **Missing** | All 3 implemented tools are absent from `README.md` Features and Roadmap. |
| Word -> PDF engine | Microsoft Word COM (`docx2pdf`, `.docx` only) | Correct (`L41`) | Correct (`L36`) | `app/templates/pdf/word_to_pdf.html:9,16` still says **"via LibreOffice"**, **"LibreOffice belum terpasang"**, and **`.doc`/`.docx`**; `index.html:139` still says `(.doc/.docx)`. |
| Platform-specific cookies | Hardcoded `cookies.txt` | N/A | Claims `cookies_<platform>.txt` works (`L140`) | Documentation describes behavior that is dead code in `social_service.py`. |

---

## 4. Frontend & UI Architecture Audit

### 4.1 Why Custom CSS Is Minimal & Why Duplication Exploded

- `app/static/css/style.css` is only **160 lines** because the app leans heavily on CDN Bootstrap 5.3.3 utilities and Bootstrap's `data-bs-theme` tokens.
- There are **zero Jinja2 macros or reusable partials** (`_dropzone.html`, `_progress.html`, `_results_table.html`). Consequently, **19 tool pages** copy-paste the exact same ~45–60 lines of dropzone + `#file-list` + `#alert-box` + `#progress-wrap` + `#results` table HTML. Each newly added tool drifted slightly in widths, ARIA attributes, headings, and button styles.
- All external frontend libraries (Bootstrap 5.3.3 CSS/JS, Bootstrap Icons 1.11.3, and **unpinned** `sortablejs@latest` in `pdf/organize.html:64`) are loaded from `cdn.jsdelivr.net` with **no Subresource Integrity (`integrity`) hashes** and **no local fallback** — if a localhost user has no internet connection, the entire UI collapses into unstyled HTML.

### 4.2 Inline Styles & Duplicated Scripts Inventory

- **Inline `<style>`**:
  - `app/templates/index.html:342-348`: `@keyframes fadeIn` embedded inside `{% block scripts %}` instead of `style.css`.
- **Inline `style="..."` attributes**:
  - Container max-widths hardcoded inline on every tool page and inconsistent across **3 different widths**:
    - `920px`: 19 pages (`image/*`, `media/*`, `office/*`, `zip/*`, most `pdf/*`).
    - `800px`: 8 pages (`pdf/lock_unlock.html:4`, `pdf/watermark.html:5`, all 6 `social/*.html:5`).
    - `1000px`: 1 page (`pdf/organize.html:5`).
  - `base.html:33` (`height: 36px; margin-right: 10px;`), `index.html:8` (`max-width: 640px;`), `image/watermark.html:103` (`cursor: pointer;`), `pdf/organize.html:30` (`top: 70px; z-index: 100;`) + inline `onclick="location.reload()"` (`L11`), `social/instagram.html:30` (`display: none;` instead of `d-none`), `social/telegram.html:47` (`height: 10px;`), and `style="width: 0%"` repeated on 19 progress bars.
- **Duplicated inline `<script>` blocks (13 templates)**:
  - **6 social templates** (`instagram.html:72-167`, `youtube.html:68-142`, `tiktok.html:67-141`, `twitter.html:66-140`, `twitter_scrape.html:58-121`, `telegram.html:65-142`) copy-paste ~460 lines of near-identical `fetch()` / spinner / alert / table-rendering / polling logic instead of sharing a JS module with `main.js`.
  - **3 templates** (`image/convert.html:103-112`, `image/upscale.html:135-144`, `pdf/pdf_to_image.html:115-124`) copy-paste the exact same 10-line PNG quality-slider toggle script.
  - **4 more templates** (`index.html:310-340`, `image/remove_bg.html:100-116`, `media/convertmedia.html:130-146`, `pdf/images_to_pdf.html:117-126`, `pdf/split.html:102-117`) embed small inline UI toggle scripts.
- **Broken custom JS (`app/static/js/organize.js`)**:
  - `organize.html:18` tells users *"Pilih atau seret BANYAK file PDF di sini"*, yet `organize.js:29` **only attaches a `click` listener** — drag-and-drop (`dragenter`/`dragover`/`drop`) is completely missing!
  - Uses blocking browser `alert(...)` popups (`L130`, `L199`) instead of the page's `#alert-box`.
  - Places `<script src="...sortablejs@latest...">` inside `{% block content %}` (`organize.html:64`) instead of `{% block scripts %}`.

### 4.3 Comprehensive UI Inconsistencies & Broken States

1. **Dark Mode Broken on TikTok & X Pages/Cards**:
   - Hardcoded `text-dark`, `btn-dark`, `bg-dark-subtle`, and `spinner-border text-dark` appear in `base.html:92-93`, `index.html:264,273`, `social/tiktok.html:7,30,39,105,120`, and `social/twitter.html:7,29,38,104,119`. In Bootstrap 5 dark mode (`data-bs-theme="dark"`), `text-dark` renders dark charcoal on dark background (nearly invisible).
   - `style.css:159` hardcodes `background: #333;` on `#zoomModal .modal-body`.
2. **Broken Navbar Completeness & Active States (`app/templates/base.html`)**:
   - **Telegram Downloader is missing from the navbar** (`L87-96`) despite appearing on `index.html:290`.
   - Active parent dropdown highlighting omits **9 endpoints**:
     - `Gambar` (`L45`): misses `image.remove_bg_page`.
     - `PDF` (`L55`): misses `pdf.split_page`, `pdf.organize_page`, `office.excel_page`, `office.ppt_page`, `office.pdf_to_ppt_page`, `pdf.lock_unlock_page`, `pdf.watermark_page`.
     - `Social` (`L88`): misses `social.twitter_scrape_page` and `social.telegram_page`.
3. **Broken Table Columns & Missing ZIP Download on Social Pages**:
   - `instagram.html:142-146`, `tiktok.html:121-125`, `twitter.html:120-124`, `youtube.html:122-126` set `tdName.colSpan = 2` on failed items **while still appending both `tdSize` and `tdAction`**, producing a **5-column row inside a 4-column table** (misaligned layout).
   - None of `instagram.html`, `tiktok.html`, `twitter.html`, or `youtube.html` render `#zip-btn`, even though the backend generates `data.zip_url` for multi-file downloads (carousels, photo slideshows, multi-photo threads).
4. **Broken Retry/Reset State on `social/telegram.html`**:
   - `pollStatus()` (`L106-137`) has no failure limit, never checks `res.status === 404` or `res.ok`, **never re-enables `#submit-btn`** after completion, and never removes `d-none` from `#download-btn` if a second download succeeds after a prior failure.
5. **Form, Copy, Icon & Accessibility Drift**:
   - `pdf/lock_unlock.html:29`: Password field is `type="text"` instead of `type="password"` (exposes passwords in plaintext and browser history).
   - `pdf/lock_unlock.html:7` and `pdf/watermark.html:8` omit `novalidate` on `#tool-form` and omit `<label for="...">` bindings.
   - `zip/folder.html`: Title, H1 (`Zip Folder`), description (`.zip`), submit button (`Buat ZIP`), and results title (`Hasil ZIP`) contradict the page's actual support for ZIP/7Z/RAR and navbar/index label (`Buat Arsip`). Meanwhile `zip_controller.py:20-21` passes `compression_levels`/`default_compression` to the template, but the template has no `<select name="compression">` input!
   - `office/*.html`, `pdf/lock_unlock.html`, `pdf/watermark.html`, `zip/extract.html` omit `aria-label` on `#dropzone`/`.progress`; `office/*.html`, `pdf/lock_unlock.html`, `pdf/watermark.html` omit subtitle `<p>` descriptions under `<h1>`.
   - Icon/color mismatches between `base.html`, `index.html`, and page `<h1>`: `pdf_to_image` (`bi-file-earmark-break` vs `bi-file-earmark-image`), `pdf_to_word` (`bi-file-earmark-text` vs `bi-file-earmark-word`), `media/convert` (`bi-arrow-left-right` vs `bi-camera-video`), `pdf/split` (`text-warning-emphasis` vs `text-primary`), `zip/extract` (`text-secondary-emphasis` vs `text-warning`).
   - Mixed Indonesian/English UI labels (`Social` in navbar vs `Sosial Media` on homepage; `X` in navbar vs `Twitter / X Downloader` vs `Twitter Scraper`).
6. **Mobile & Tablet Overflow Risks**:
   - **13-item PDF dropdown** (`base.html:57-72`) has no `max-height` / `overflow-y: auto`. Because `<nav>` is `sticky-top`, on tablets or short screens the bottom items are clipped off-screen and unreachable.
   - `style.css:73`: `#results-body td:first-child { max-width: 320px; }` forces horizontal scrolling on 360px–390px mobile viewports when combined with 4 additional columns.
   - `pdf/organize.html:30`: Sticky editor bar hardcodes `style="top: 70px"` which misaligns when the responsive navbar wraps or expands on mobile; overlay action buttons on `col-6` mobile cards obscure the thumbnail.

---

## 5. Error Handling & API Consistency

### 5.1 Divergent JSON Schemas Across Controllers

| Endpoint Group | Success Payload | Error Payload | Issues |
| :--- | :--- | :--- | :--- |
| Standard batch tools (`image`, `media`, `office`, most `pdf`, `zip`) | `{"job_id", "results": [...], "zip_url", "summary": {...}}` (`200`) | `{"error": "..."}` (`400`/`500`/`503`) | Mostly consistent via `build_job_response`. |
| `POST /social/instagram`, `youtube`, `tiktok`, `twitter` | Same as above (`200`) | **Dead code!** `social_controller.py:34,62,87,112` checks `isinstance(results, dict) and "error" in results`, but `social_service.download_*` **always returns a `list`**. | Missing `cookies.txt`, missing `yt-dlp`/`gallery-dl`, and timeouts return **HTTP 200** with `summary.success=0` instead of `4xx`/`503`/`504`. |
| `POST /social/twitter-scrape/process` | Same as above (`200`) | `{"error": "..."}` (`500`) | Returns **HTTP 500** even for normal empty results (`"Tidak ada tweet..."`) or missing cookies (`400`/`503`). |
| `POST /image/upscale/process` vs `POST /social/telegram/process` | Upscale: `{"job_id", "total", "status_url"}` (`202`); Telegram: `{"job_id", "status_url"}` (`202`) | `{"error": "..."}` (`400`/`503`) | Missing `total` field on Telegram; `telegram_status` (`social_controller.py:206`) wastes work calling `build_job_response(...).json` instead of `build_job_payload(...)`. |
| `POST /pdf/organize/upload` & `/organize/save/<job_id>` | Upload: `{"job_id", "total", "thumbnails"}`; Save: `{"success": true, "download_url", "final_size"}` | `{"error": "..."}` (`400`/`404`/`500`) | Bespoke schemas; `organize_upload` returns **HTTP 500** for invalid non-PDF uploads (`L438`); `organize_save` calls `request.get_json()` without `silent=True` (returns HTML 400 if Content-Type header missing) and doesn't validate `operations` item schema (`KeyError`/`TypeError` -> `500`). |

### 5.2 Inconsistent HTTP Status Codes & Missing Global Handlers

- **Missing external tool status codes**:
  - Ghostscript missing (`pdf_controller.py:30-34`): returns **`500`**.
  - FFmpeg, Real-ESRGAN, Word, Office, WinRAR, Telegram config missing: return **`503`**.
  - `gallery-dl` / `yt-dlp` missing (`social_service.py`): return **`200`** (downloaders) or **`500`** (scraper).
- **Missing global JSON error handlers** (`app/__init__.py:60-67`):
  - Only `413` and `429` have JSON handlers (and they return raw JSON even on normal HTML `GET` requests!).
  - Unhandled `500`, `404`, `405`, and Werkzeug `400` return **HTML error pages**. All social templates except `twitter_scrape.html:85` call `await res.json()` unconditionally, crashing with raw `SyntaxError: Unexpected token '<'` in the UI.
- **Controller crash paths**:
  - `zip_controller.py:38-59` (`folder_process`): Uncaught exceptions from `compress_to_7z`/`compress_to_rar` crash with HTML 500; line 56 calls `sum(f.stream.seek(0, 2) or f.stream.tell() for f in files)` *after* `zip_files`/`compress_to_7z`/`compress_to_rar` already read the streams (ignoring `outcome["original_size"]`).
  - `zip_controller.py:88-98` (`extract_process`): Matches failures only by `original_name` and calls `(output_dir / out_file).stat().st_size` without checking existence.
  - `pdf_controller.py:182` (`merge_process`): Returns `500` when all uploaded PDFs are encrypted/corrupt, throwing away per-file `outcome["failed"]` diagnostics instead of returning `400` or `build_job_response`.
- **Internal Error Leakage**:
  - Nearly every service embeds raw `str(exc)` directly into user-facing `error` strings (`bg_service.py:92`, `office_service.py:73,116,181`, `pdf_service.py:114,468,528`, `social_service.py:55,152,200,283,373`, `telegram_service.py:130`, `archive_service.py:163`), exposing local Windows paths, COM HRESULTs, and subprocess stderr. There is zero structured server-side `logging` configured across `app/`.

---

## 6. Actionable Fix Checklist (Machine-Readable for Next Session)

> All **P0** and **P1** backend items are 100% compatible with running locally via `python run.py` (no Docker, Redis, or Celery required).

### P0 — Critical Bugs & Security

- [x] [P0-01] [Security] Prevent CLI argument injection and SSRF in `gallery-dl` and `yt-dlp` — File: `app/controllers/social_controller.py`, `app/services/social_service.py` — Fix: Parse URLs with `urllib.parse.urlparse`, enforce `http`/`https` scheme and exact allowlisted hostnames (rejecting private/loopback IPs and flag-prefixed strings), insert `--` before every URL argument in `subprocess.run`, and encode Twitter scraper queries/usernames with `urllib.parse.quote`.
- [x] [P0-02] [Security] Fix Zip Slip, symlink arbitrary-file-read, and Zip Bomb in archive extraction — File: `app/services/archive_service.py` — Fix: Validate every member path in `.zip`, `.7z`, and `.rar` against resolved `extract_dir` before extracting, reject symlinks/absolute paths/drive-letter entries, skip symlinks during `os.walk` re-packaging, and enforce total uncompressed byte size and file-count caps.
- [x] [P0-03] [Security] Fix path traversal in Twitter scraper output ZIP filename — File: `app/services/social_service.py` — Fix: Sanitize `query` via `archive_service.clean_zip_name` (or `secure_filename`) before constructing `Twitter_Scrape_<name>.zip` so path separators and Windows-illegal characters cannot escape `output_dir`.
- [x] [P0-04] [Backend] Fix `asyncio.subprocess` import crashing `.rar` creation — File: `app/services/archive_service.py` — Fix: Replace `from asyncio import subprocess` with `import subprocess`, add `timeout` and Windows `CREATE_NO_WINDOW` to `compress_to_rar`, and pass `--` before archive/file paths.
- [x] [P0-05] [Backend] Fix missing `telethon` dependency crashing app startup — File: `requirements.txt`, `app/services/telegram_service.py` — Fix: Add `telethon` to `requirements.txt` and guard/lazy-import `telethon` in `telegram_service.py` so the Flask app boots cleanly (showing Telegram as unavailable) if `telethon` is not installed.
- [x] [P0-06] [Backend] Fix Telegram `JobManager` infinite-poll and result-discard bugs — File: `app/controllers/social_controller.py`, `app/services/telegram_service.py`, `app/services/job_service.py` — Fix: Decouple Telegram message progress from `Job.total` task completion (so jobs finish cleanly when fewer than `limit` messages exist or on single-message URLs), stop passing dummy `entries[0]["path"]=None` (which causes `merge_results` to discard `job.processed[0]`), validate/clamp `limit` with `try/except ValueError`, create `session/` dir if missing, and check `await client.is_user_authorized()` instead of hanging on interactive `client.start()` stdin prompt.
- [x] [P0-07] [Security] Eliminate DOM XSS in all 6 social templates — File: `app/templates/social/instagram.html`, `app/templates/social/youtube.html`, `app/templates/social/tiktok.html`, `app/templates/social/twitter.html`, `app/templates/social/twitter_scrape.html`, `app/templates/social/telegram.html` — Fix: Replace all `innerHTML` interpolations of `item.name`, `item.error`, `item.badge`, and `item.url` with safe DOM node construction (`document.createElement` + `textContent`).
- [x] [P0-08] [Security] Add CSRF protection across all POST endpoints — File: `app/__init__.py`, `app/templates/base.html`, `app/static/js/main.js`, `app/static/js/organize.js`, `requirements.txt` — Fix: Add `Flask-WTF` (`CSRFProtect`), expose the CSRF token in `<meta name="csrf-token">`, and attach `X-CSRFToken` to all XHR and `fetch()` POST requests. *(Implemented via zero-dependency native Flask CSRF token + `X-CSRFToken` header so `python run.py` works without installing `Flask-WTF`.)*
- [x] [P0-09] [Security] Ignore platform cookies/Telegram sessions in Git and fix dead `get_cookie_file()` — File: `.gitignore`, `app/services/social_service.py` — Fix: Add `cookies*.txt`, `session/`, and `*.session*` to `.gitignore`; wire `download_instagram`, `download_tiktok`, `download_twitter`, and `scrape_twitter` to call `get_cookie_file(platform)` anchored to `Config.BASE_DIR` rather than CWD `Path("cookies.txt")`.
- [x] [P0-10] [Security] Enforce magic-byte validation on image, archive, and Office uploads — File: `app/controllers/image_controller.py`, `app/controllers/pdf_controller.py`, `app/controllers/zip_controller.py`, `app/services/image_service.py`, `app/services/archive_service.py`, `app/services/office_service.py`, `app/services/pdf_service.py` — Fix: Pass magic-byte validators (`is_image_file`, `is_archive_file`) to all `save_uploaded_files` calls currently using extension-only checks, verify OOXML internal entries for `.docx`/`.xlsx`/`.pptx`, and add a megapixel cap in `bg_service.remove_background`.

### P1 — Stability, Backend Hygiene & Localhost DX

- [x] [P1-01] [Backend] Harden Office COM conversions with thread lock, safe cleanup, and timeout enforcement — File: `app/services/office_service.py`, `app/services/pdf_service.py` — Fix: Guard all Word/Excel/PowerPoint COM operations with a shared `threading.Lock`, wrap `Close()`/`Quit()`/`CoUninitialize()` in independent `try/except` blocks with explicit COM ref release + `gc.collect()`, disable macros/link dialogs (`UpdateLinks=0`, `AutomationSecurity=3`, `ReadOnly=True`), and enforce `WORD_TIMEOUT_SECONDS` (plus Excel/PPT timeouts) via a bounded subprocess worker so hung Office processes are killed cleanly.
- [x] [P1-02] [Backend] Close all PyMuPDF (`fitz`) document handles safely on Windows — File: `app/services/office_service.py`, `app/services/pdf_service.py` — Fix: Convert `fitz.open(...)` in `pdf_to_ppt`, `extract_pdf_thumbnails`, and `watermark_pdf` to `with fitz.open(...) as doc:` context managers so Windows file locks never block `shutil.rmtree(upload_dir)`.
- [x] [P1-03] [Backend] Fix temporary file retention cleanup for idle `use_reloader=False` runs and active jobs — File: `app/__init__.py`, `app/utils/file_utils.py`, `app/services/job_service.py` — Fix: Run `cleanup_old_jobs` and `job_manager.purge` on a lightweight daemon background timer thread (instead of blocking `@app.before_request` with a module global), skip any `job_id` currently running/queued in `JobManager`, clean stale `uploads/` directories on app startup, and register an `atexit` executor shutdown hook.
- [x] [P1-04] [Backend] Separate GPU upscale queue from I/O/CPU background jobs and fix `rembg` race condition — File: `app/__init__.py`, `app/services/job_service.py`, `app/services/bg_service.py`, `app/controllers/social_controller.py`, `app/controllers/media_controller.py`, `app/controllers/image_controller.py` — Fix: Use separate in-process `JobManager` instances for GPU (`upscale`) vs I/O/CPU tasks (`telegram`, and optionally `remove-bg`/`media` conversions) without requiring Redis/Celery, and protect lazy `bg_service._session` creation with a `threading.Lock`.
- [x] [P1-05] [Backend] Enforce page limit on `pdf/organize/upload` and validate `organize_save` JSON — File: `app/controllers/pdf_controller.py`, `app/services/pdf_service.py` — Fix: Use `save_uploaded_files` + `PDF_RENDER_MAX_PAGES` cap in `organize_upload`, use `request.get_json(silent=True)` in `organize_save`, validate `operations` structure (`file_id`, `page_index`, `rotation in {0, 90, 180, 270}`), and return HTTP `400` on invalid PDFs or payloads instead of `500`.
- [x] [P1-06] [Backend] Standardize API error responses, HTTP status codes, and server-side logging — File: `app/__init__.py`, `app/controllers/pdf_controller.py`, `app/controllers/social_controller.py`, `app/controllers/zip_controller.py` — Fix: Add content-negotiated error handlers for `400`/`404`/`405`/`500` (returning JSON for XHR/`Accept: application/json`), change missing Ghostscript from `500` to `503`, remove dead `isinstance(results, dict)` checks in `social_controller.py` so missing tools/cookies return proper `400`/`503` codes, and replace leaked raw `str(exc)` messages with sanitized user messages while logging full tracebacks via Python `logging`.
- [x] [P1-07] [Backend] Fix `zip_controller.py` stream-size bug, uncaught 7z/RAR exceptions, and archive naming — File: `app/controllers/zip_controller.py`, `app/services/archive_service.py` — Fix: Wrap `compress_to_7z`/`compress_to_rar` error handling cleanly, return `original_size` from all three archive functions instead of seeking consumed `FileStorage` streams, strip `.zip`/`.7z`/`.rar` in `clean_zip_name`, remove dead `success` variable in `extract_process`, and verify output archive existence before calling `.stat()`.
- [x] [P1-08] [Config] Reconcile `requirements.txt`, `.env.example`, `app/config.py`, and remove dead files/imports — File: `requirements.txt`, `.env.example`, `app/config.py`, `app/services/media_service.py`, `app/services/office_service.py`, `app/services/pdf_service.py`, `app/services/telegram_service.py`, `app/controllers/zip_controller.py` — Fix: Add `pywin32>=306; sys_platform == "win32"`, `onnxruntime`, and `cryptography`; remove unused `instaloader`, `zipfile36`, and `tqdm`; constrain `numpy` and review `pillow`/`pillow-heif` pins; add `PDF_TIMEOUT_SECONDS` to `.env.example` and align `UPSCALE_*` and `GHOSTSCRIPT_PATH` defaults with `config.py`; delete empty `app/services/media_service.py` and unused imports.
- [x] [P1-09] [Docs] Sync `README.md`, fix stale LibreOffice UI copy, and add Telegram session setup script — File: `README.md`, `app/templates/pdf/word_to_pdf.html`, `app/templates/index.html`, `setup_telegram.py` — Fix: Documented Telegram Downloader (`setup_telegram.py`), Compress Video, Lock/Unlock PDF, Watermark PDF, `unrar`/`bsdtar`/`7z` extraction requirement, new Design System frontend stack, accurate `.env` defaults, and `pytest` instructions in `README.md`; created `setup_telegram.py` writing to `session/telegram_session.session`; verified zero user-facing LibreOffice/`.doc` drift.
- [x] [P1-10] [Frontend] Fix broken drag-and-drop in `organize.js`, Telegram polling state, and social error tables — File: `app/static/js/organize.js`, `app/static/js/social.js`, `app/templates/social/{telegram,instagram,tiktok,twitter,twitter_scrape,youtube}.html` — Fix: Drag-and-drop listeners and `OmniUI.toast` alerts implemented in `organize.js`; unified `social.js` adds retry cap, `404` handling, guaranteed `#submit-btn` re-enable in `finally`, unified 5-column error `colSpan=4` alignment, and `#zip-btn` multi-file download support across all 6 social pages.

### P2 — UI Redesign & Online-Readiness

- [x] [P2-01] [Frontend] Extract reusable Jinja2 UI macros for tool pages — File: `app/templates/components/{icons,tool_header,dropzone,action_bar,result_panel}.html`, all 28 tool templates — Fix: Reusable macros and `.ot-workspace` blueprint deployed across all 28 tool pages.
- [x] [P2-02] [Frontend] Consolidate duplicated inline scripts into shared static JS modules — File: `app/static/js/core/{icons,toast,http,shell,tool_form}.js`, `app/static/js/social.js` — Fix: Shared core JS modules and unified `social.js` replaced all inline upload, toggle, polling, and result-rendering scripts across all 29 rendered pages.
- [x] [P2-03] [Frontend] Fix Dark Mode contrast, navbar completeness, password masking, and icon/copy consistency — File: `app/templates/base.html`, `app/templates/index.html`, all 28 tool templates, `app/static/css/design-system.css` — Fix: Full Light/Dark design system, complete sidebar (all 28 tools + active states), masked password input with eye toggle, unified Create Archive (`ZIP`/`7Z`/`RAR` + compression selector), and monochrome SVG icons completed; orphaned `style.css` and `main.js` deleted.
- [x] [P2-04] [Frontend] Fix mobile/tablet overflow and harden/vendor third-party frontend assets — File: `app/static/css/design-system.css`, `app/templates/base.html`, `app/templates/pdf/organize.html` — Fix: Responsive off-canvas drawer (<1024px), zero horizontal overflow, local offline-safe SVG icons, responsive `.ot-result-table`, pinned `sortablejs@1.15.6` on Organize PDF, and Bootstrap 5 / Bootstrap Icons CDN completely removed.
- [x] [P2-05] [Security] Add HTTP security headers, production `SECRET_KEY` guard, and reverse-proxy/rate-limit config — File: `app/__init__.py`, `app/config.py`, `app/extensions.py`, `app/templates/base.html`, `.env.example` — Fix: Added `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`, and nonce-based `Content-Security-Policy` in `@app.after_request`; added production `SECRET_KEY` `RuntimeError` guard when `FLASK_ENV != "development"` and not `TESTING`; wired env-configurable `RATELIMIT_STORAGE_URI` (`memory://` default) and gated `ProxyFix` via `TRUST_PROXY_HOPS` (`0` default).
- [ ] [P2-06] [Backend] Add pluggable multi-worker job backend and Linux/Docker Office fallback — File: `app/services/job_service.py`, `app/services/office_service.py`, `app/services/pdf_service.py` — Fix: Keep the default in-memory `JobManager` for localhost `python run.py`, add an optional external queue adapter (Redis/RQ or Celery) for multi-worker Gunicorn deployments, and add an optional LibreOffice (`soffice --headless`) fallback for non-Windows servers.
- [x] [P2-07] [Backend] Add automated `pytest` security and regression test suite — File: `requirements-dev.txt`, `tests/conftest.py`, `tests/test_security.py`, `tests/test_api.py`, `tests/test_jobs.py` — Fix: Added 42 offline-safe `pytest` tests covering social URL/flag-injection rejection, Zip Slip/absolute/drive/symlink/Zip Bomb rejection, magic-byte validation, CSRF enforcement, CSP nonce & security headers, production `SECRET_KEY` guard, `ProxyFix` gating, all 29 GET routes, `/api/system-status`, standardized JSON error schemas, ZIP/image round-trips, Organize PDF JSON validation, and `JobManager` completion/cleanup behavior.


---

## Execution Log (Backend Hardening)

### Completed Items
- **P0 (10/10):** `P0-01` through `P0-10` implemented.
- **P1 (8/10):** `P1-01` through `P1-08` implemented.
- **New Endpoint:** `GET /api/system-status` (TTL-cached, supports `?refresh=1`) reporting availability of FFmpeg, Ghostscript, MS Office (`Word`/`Excel`/`PowerPoint` via Windows registry + `pywin32`), WinRAR (`create_rar`/`extract_rar`), Real-ESRGAN + Vulkan runtime + models, `yt-dlp`/`gallery-dl`, Telethon/Telegram config & session presence, and per-platform `cookies*.txt` booleans (never file contents).

### Files Created
- `app/utils/validators.py` — Centralized `validate_social_url`, platform hostname allowlists, and magic-byte validators (`is_image_file`, `is_archive_file`, `is_pdf_file`, `is_word_file`, `is_excel_file`, `is_ppt_file`, `is_video_file`).
- `app/services/_office_worker.py` — Isolated Windows Office COM subprocess worker with PID reporting, macro disabling, independent `try/except` `Close()`/`Quit()`/`CoUninitialize()`, and `gc.collect()`.
- `app/services/system_status_service.py` — Thread-safe TTL-cached local dependency readiness checker.

### Files Modified
- **Config / Root:** `app/config.py`, `.env.example`, `requirements.txt`, `.gitignore`
- **Core:** `app/__init__.py` (logging, `io_job_manager`, background cleanup daemon + `atexit`, native CSRF protection, content-negotiated standardized JSON error handlers)
- **Utils:** `app/utils/file_utils.py` (`cleanup_old_jobs` skips `active_job_ids`, Windows-safe recursive `latest_mtime`)
- **Controllers:** `app/controllers/helpers.py`, `app/controllers/main_controller.py`, `app/controllers/image_controller.py`, `app/controllers/pdf_controller.py`, `app/controllers/office_controller.py`, `app/controllers/media_controller.py`, `app/controllers/zip_controller.py`, `app/controllers/social_controller.py`
- **Services:** `app/services/archive_service.py`, `app/services/job_service.py`, `app/services/social_service.py`, `app/services/telegram_service.py`, `app/services/office_service.py`, `app/services/pdf_service.py`, `app/services/image_service.py`, `app/services/bg_service.py`
- **Minimal Frontend Security Plumbing (no redesign):** `app/templates/base.html` (`<meta name="csrf-token">`), `app/static/js/main.js` (`X-CSRFToken` on XHR + `fetch()` wrapper, reads `message || error`), `app/templates/social/{instagram,youtube,tiktok,twitter,twitter_scrape,telegram}.html` (replaced `innerHTML` data interpolation with safe DOM nodes).

### Files Deleted
- `app/services/media_service.py` (0-byte dead file).

### Deferred Items (Intentional — Outside Backend Scope)
- `P1-09` `[Docs]` — Full `README.md` sync, stale LibreOffice copy in `word_to_pdf.html`/`index.html`, and creating `setup_telegram.py`.
- `P1-10` `[Frontend]` — Drag-and-drop listeners in `organize.js`, Telegram retry/re-enable UX, social table `colSpan` alignment and `#zip-btn`.
- `P2-01` through `P2-07` — Full UI redesign, online deployment hardening, and `pytest` suite (scheduled for subsequent sessions).

### Localhost Verification Checklist (`http://127.0.0.1:5000`)
1. Run `python run.py` and confirm clean startup with zero import errors.
2. Open `http://127.0.0.1:5000/api/system-status` in your browser and confirm JSON shows accurate status for FFmpeg, Ghostscript, MS Office, WinRAR, Real-ESRGAN, `yt-dlp`/`gallery-dl`, Telegram, and cookies.
3. Reload `/api/system-status` within 30s (`"cached": true`) and visit `/api/system-status?refresh=1` (`"cached": false`).
4. Test Image Compress / Convert with a valid image and with a renamed `.txt` -> `.png` file (verify magic-byte rejection).
5. Test Archive Create (`.zip`, `.7z`, `.rar` if WinRAR installed) and Extract (`.zip`/`.7z`/`.rar`).
6. Test PDF Organize upload/reorder/rotate/save and Word/Excel/PPT -> PDF on Windows (confirm no lingering `WINWORD.EXE` / `EXCEL.EXE` / `POWERPNT.EXE` in Task Manager).
7. Test Social Downloader with a valid link and confirm invalid/flag-prefixed URLs return a clean error message (`400`, standardized JSON).


---

## UI Architecture & Blueprint Notes (For Prompt 4)

### Reference Template (Authoritative Pattern)
- **Blueprint file:** `app/templates/image/convert.html`
- **Rules for migrating the remaining 27 tool pages:**
  1. Zero inline `style="..."` and zero inline `<script>` (unless a tool genuinely needs custom canvas/editor JS like `watermark.js` or `organize.js`).
  2. Zero UI emojis; always use monochrome SVG icons via `components/icons.html`.
  3. Always set `data-ui="ot"` on `<form id="tool-form" ...>` so `core/tool_form.js` renders modern `.ot-*` queue/result/progress elements and toggles `.ot-hidden` instead of Bootstrap `d-none`.
  4. Keep the tool metadata in `app/utils/tool_registry.py` synced if adding or renaming endpoints (sidebar, breadcrumbs, `Ctrl+K` Command Palette, and Overview Dashboard all read from `tool_registry.py`).

### Reusable Jinja2 Macros (`app/templates/components/`)
- **`app/templates/components/icons.html`**
  - `icon(name, size=16, cls='')` — Offline-safe monochrome Lucide 24×24 SVG icon.
- **`app/templates/components/tool_header.html`**
  - `tool_header(title, summary, formats=[], icon_name='file', requires=None, requires_hint=None, note=None)`
  - When `requires` is set to a dot-path inside `/api/system-status` `dependencies` (e.g. `'ffmpeg.available'`, `'ghostscript.available'`, `'ms_office.word'`, `'ms_office.excel'`, `'ms_office.powerpoint'`, `'realesrgan.available'`, `'winrar.create_rar'`, `'social_tools.yt_dlp'`, `'social_tools.gallery_dl'`, `'cookies.platforms.instagram.available'`, `'telegram.ready'`), `core/shell.js` automatically displays the warning banner if that local dependency is missing.
- **`app/templates/components/dropzone.html`**
  - `dropzone(accept='*', max_files=20, max_mb=200, title='Drop files here or click to browse', hint='', multiple=True, allow_folder=False, reorder=False)`
  - Renders keyboard-accessible `#dropzone`, `#file-input`, optional `#folder-btn`/`#folder-input`, optional `#sort-btn`, and `#file-list` queue.
- **`app/templates/components/action_bar.html`**
  - `action_bar(submit_label='Process', submit_icon='play', reset_label='Reset', disabled=True, show_reset=True)`
  - Renders `#alert-box`, `#progress-wrap` (`#status-text`, monospace `#percent-text`, `#progress-bar`), `#submit-btn`, and `#reset-btn`.
- **`app/templates/components/result_panel.html`**
  - `result_panel(title='Results', col_metric='Format', show_preview_hint=False)`
  - Renders `#results`, monospace `#results-summary`, `#zip-btn`, and `.ot-result-table` (`#results-body`).

### Key CSS Layout & Utility Classes (`app/static/css/design-system.css`)
- **Theme tokens:** `[data-theme="light"]` & `[data-theme="dark"]` (`--bg-canvas`, `--bg-surface`, `--bg-subtle`, `--bg-hover`, `--border-subtle`, `--border-strong`, `--text-primary`, `--text-secondary`, `--text-muted`, `--accent`, `--status-ok/warn/err`). Both `data-theme` and `data-bs-theme` stay synced automatically.
- **Page & Workspace containers:**
  - `.ot-page` — Centered workspace container (`max-width: 1120px`, responsive padding).
  - `.ot-workspace` — **2-column desktop tool pattern** (`minmax(0, 1.4fr) minmax(290px, 0.9fr)` on `>= 960px`, single-column stack below):
    - `.ot-workspace-main` — Left column (Dropzone + Results panel, or interactive ROI/preview stage).
    - `.ot-workspace-side` — Sticky right column (`position: sticky; top: calc(var(--topbar-h) + 18px)`) holding `.ot-panel` settings + `action_bar(...)`.
  - `.ot-workspace.ot-workspace--single` — Single-column centered (`max-width: 780px`) for URL/social tools without file dropzones.
- **Surfaces & Forms:** `.ot-panel`, `.ot-panel-title`, `.ot-field`, `.ot-label-row`, `.ot-label`, `.ot-input`, `.ot-select`, `.ot-range`, `.ot-hint`, `.ot-mono` (JetBrains Mono + `tabular-nums`).
- **Buttons & Badges:** `.ot-btn`, `.ot-btn--primary`, `.ot-btn--ghost`, `.ot-btn--danger`, `.ot-btn--sm`, `.ot-btn--full`, `.ot-icon-btn`, `.ot-badge`, `.ot-badge--mono`, `.ot-badge--accent`, `.ot-badge--ok`, `.ot-badge--warn`, `.ot-badge--err`, `.ot-hidden`.

### Shared Core JS API (`app/static/js/core/`, exposed on `window.OmniUI`)
- **`core/icons.js`**: `OmniUI.icon(name, size=16, cls='')` -> SVGElement.
- **`core/toast.js`**: `OmniUI.toast.show(msg, { type, duration })`, `.success(msg)`, `.error(msg)`, `.warning(msg)`, `.info(msg)`.
- **`core/http.js`**:
  - Automatic same-origin `X-CSRFToken` injection on `window.fetch` and XHR.
  - `OmniUI.http.parseError(payload, status)` — parses standardized `{ status, code, message }` (with `.error` fallback).
  - `OmniUI.http.upload(url, formData, { onProgress })` — XHR upload with progress -> `{ ok, status, data, error, code }`.
  - `OmniUI.http.fetchJson(url, options)` — content-type-safe JSON fetch.
  - `OmniUI.http.pollJob(statusUrl, { intervalMs, maxFailures, onProgress })` — reusable `202` async job poller.
- **`core/shell.js`**: Theme toggle, sidebar collapse/drawer, `Ctrl+K` Command Palette, `OmniUI.status.refresh(forceRefresh)` (hydrates topbar pill, `[data-requires]` banners, and Overview status panel), and Dashboard directory search/tabs.
- **`core/tool_form.js`**:
  - Auto-binds `#tool-form` upload queue, folder upload, reorder/natural sort, `filesChanged` CustomEvent (for `watermark.js`), range `<output data-output="...">` sync, upload/polling, and result table rendering.
  - **Declarative conditional controls (replaces inline `<script>` toggles):**
    - `data-hide-when="<controlId>=<value>"` (example in `image/convert.html`: `data-hide-when="target_format=png"`).
    - `data-show-when="<controlId>=<value>"` (ideal for `remove_bg`, `media/convert`, `pdf/split`).
    - `data-disable-when="<controlId>=<value>"` (ideal for `pdf/images_to_pdf` margin disable).


### Batch 1 Migration Log (Image Suite)
- **Migrated Templates (5/5 Image Suite parity):**
  - `app/templates/image/convert.html` — Verified blueprint parity (`data-ui="ot"`, `.ot-workspace`, zero inline CSS/JS).
  - `app/templates/image/compress.html` — Migrated to 2-column `.ot-workspace` with monospace quality badge and `Saved` metric column.
  - `app/templates/image/upscale.html` — Migrated with `requires='realesrgan.available'` + SSR `initially_missing` banner, model/scale (`2x`/`3x`/`4x`)/format controls, declarative `data-hide-when="output_format=png"`, and preserved HTTP `202` GPU polling.
  - `app/templates/image/remove_bg.html` — Migrated with accessible segmented radio control (`Transparent` vs `Solid color`), Light/Dark transparency checkerboard swatch preview, live monospace hex readout via `data-output="bg-color-hex"`, and declarative `data-show-when` toggles (removed legacy inline `<script>`).
  - `app/templates/image/watermark.html` — Migrated with `.ot-roi-canvas-frame.ot-checkerboard`, live monospace `#roi-readout`, presets, `Undo`/`Reset ROI` toolbar, 4-column coordinate inputs, and collapsible `<details class="ot-details">` advanced inpainting settings.
- **Updated Shared Assets:**
  - `app/static/css/design-system.css` — Added checkerboard `.ot-checkerboard` (also applied to `.ot-result-thumb`), `.ot-field-row`, `.ot-field-row--4`, `.ot-segmented`, `.ot-color-input`, `.ot-swatch-bar`, `.ot-note-box`, `.ot-details`, and `.ot-roi-*` primitives.
  - `app/static/js/core/tool_form.js` — Added `input[type=color][data-output]` hex readout sync and multi-radio `change` listener binding in `bindConditionalRule`.
  - `app/templates/components/tool_header.html` — Added optional `initially_missing=False` flag for instant SSR dependency banners synced with `/api/system-status`.
  - `app/static/js/watermark.js` — Switched visibility toggles to `.ot-hidden`, added `#roi-empty`, live `#roi-readout`, ROI history stack (`#roi-undo` / `#roi-reset`), and guarded `getBoundingClientRect()` zero dimensions.
- **Manual Click-Test Edge Cases:**
  1. `/image/remove-bg`: Toggle **Transparent** <-> **Solid color** back and forth to verify color picker + JPG quality appear/hide cleanly, pick a hex color and confirm monospace `#RRGGBB` updates live, and check PNG thumbnail legibility on checkerboard in both Light & Dark themes.
  2. `/image/watermark`: Upload a JPG/PNG (test drag-drawing across image edges, preset buttons, **Undo**, **Reset ROI**, and manual numeric edits); also upload a `.heic` to verify `#roi-no-preview` notice displays without breaking presets.
  3. `/image/upscale`: Switch Output format to **PNG** (quality slider hides declaratively), verify inline Real-ESRGAN banner appears only when unavailable, and confirm live `202` progress bar updates during GPU jobs.


### Batch 2 Migration Log (Document & PDF Suite)
- **Migrated Templates (13/13 Document & PDF Suite parity):**
  - `app/templates/pdf/images_to_pdf.html` — Reorderable dropzone (`data-reorder="true"`), page size A4/Letter/Image, declarative `data-disable-when="page_size=image"` margin selector.
  - `app/templates/pdf/pdf_to_image.html` — Monospace DPI selector, format toggle, declarative `data-hide-when="format=png"` quality slider.
  - `app/templates/pdf/merge.html` — Reorderable multi-PDF dropzone, output filename field, `Pages` metric panel.
  - `app/templates/pdf/split.html` — Every-page vs range mode with declarative `data-show-when="mode=range"` monospace page-range input.
  - `app/templates/pdf/compress.html` — Live `requires='ghostscript.available'` dependency notice and compression preset selector.
  - `app/templates/pdf/lock_unlock.html` — Masked `type="password"` input with declarative `[data-toggle-password="pdf_password"]` eye toggle and `novalidate`.
  - `app/templates/pdf/watermark.html` — Diagonal stamp text input with monospace angle/opacity hint.
  - `app/templates/pdf/word_to_pdf.html` — Fixed stale LibreOffice/`.doc` copy to Microsoft Word COM & `.docx` only, wired `requires='ms_office.word'` + SSR `initially_missing`.
  - `app/templates/pdf/pdf_to_word.html` — Text-based PDF vs OCR note and `max_pages` dropzone hint.
  - `app/templates/office/excel_to_pdf.html` — Wired `requires='ms_office.excel'` + SSR `initially_missing`.
  - `app/templates/office/ppt_to_pdf.html` — Wired `requires='ms_office.powerpoint'` + SSR `initially_missing`.
  - `app/templates/office/pdf_to_ppt.html` — `150 DPI` / `16:9` slide info panel and `max_pages` dropzone hint.
  - `app/templates/pdf/organize.html` — Full 2-column `.ot-workspace` with generous left CSS-Grid canvas, sticky toolbar & color-coded source legend, sticky right live-stats panel, native accessible `#zoomModal` (zero Bootstrap modal dependency), and pinned `sortablejs@1.15.6` inside `{% block scripts %}`.
- **Updated Shared Assets & Custom JS:**
  - `app/templates/components/icons.html` & `app/static/js/core/icons.js` — Added `eye`, `eye-off`, `zoom-in`, `rotate-cw`.
  - `app/static/css/design-system.css` — Added `.ot-input-wrap`, `.ot-input-action`, `.ot-org-*`, `.ot-pdf-src-0..5`, `.ot-sortable-ghost`, and `.ot-modal-*` primitives.
  - `app/static/js/core/tool_form.js` — Added declarative `[data-toggle-password]` reveal toggle.
  - `app/static/js/organize.js` — Implemented drag-and-drop + keyboard upload, XHR upload progress via `OmniUI.http.upload`, SortableJS `1.15.6` reordering, per-page 90° rotation, deletion guard with `OmniUI.toast`, live monospace stats, source color legend, native zoom modal with rotation & `Esc` close, and in-place **Start over** reset.
- **Manual Click-Test Edge Cases:**
  1. `/pdf/organize`: Upload 2+ PDFs via drag-and-drop AND click, verify color-coded top border + legend chips match, drag cards to reorder, rotate a page 90°/180°/270° and open Zoom preview (confirm rotation carries into modal), delete down to 1 page (toast warning blocks deleting last page), export PDF and verify download + **Download again** link.
  2. `/pdf/images-to-pdf`: Toggle **Page size** between **Image size** and **A4/Letter** (confirm margin disables/enables declaratively) and reorder queued images with arrows / **Sort by name**.
  3. `/pdf/split` & `/pdf/pdf-to-image`: Switch Split mode to **Extract page range** (monospace input reveals) and switch PDF to Image format to **PNG** (quality slider hides).
  4. `/pdf/lock-unlock`: Verify password starts masked (`••••`) and eye toggle reveals/hides cleanly in both Light & Dark themes.


### Batch 3 Migration Log & Final Polish (Media, Archive, Social & Global Cleanup)
- **Migrated Templates (10/10 remaining pages — 28/28 tools + Overview now on OmniToolbox Design System):**
  - **Media Suite (2-column `.ot-workspace`):**
    - `app/templates/media/convertmedia.html` — Preserved `target`/`preset`/`bitrate`, declarative `data-hide-when="target=mp3"` / `data-show-when="target=mp3"`, parallel worker note, live `requires='ffmpeg.available'` banner.
    - `app/templates/media/compressmedia.html` — Preserved `preset`, live `requires='ffmpeg.available'` banner, `Saved` metric column.
  - **Archive Suite (2-column `.ot-workspace`):**
    - `app/templates/zip/folder.html` — Unified Create Archive (`ZIP`/`7Z`/`RAR`) copy, folder structure preservation (`allow_folder=True`), restored previously missing `compression` select (`data-show-when="format=zip"`), live `requires='winrar.create_rar'` inline notice, disabled `.rar` option when WinRAR unavailable.
    - `app/templates/zip/extract.html` — Accepts `.zip,.rar,.7z`, Zip Slip / password notes, live `requires='winrar.extract_rar'` inline notice.
  - **Social & Scraper Suite (focused `.ot-workspace.ot-workspace--single`, unified `static/js/social.js`):**
    - `app/templates/social/instagram.html` — Preserved `url` + `mode` (`all`, `story_both`, `story_video`, `story_thumbnail`), declarative `data-show-when-prefix="ig-mode=story"` hint, `requires='social_tools.gallery_dl,cookies.platforms.instagram.available'`.
    - `app/templates/social/youtube.html` — Preserved `url` + `mode` (`mp4_1080`, `mp4_720`, `mp4_480`, `mp3`), `requires='social_tools.yt_dlp,ffmpeg.available'`.
    - `app/templates/social/tiktok.html` — Preserved `url` + `mode` (`all`, `video`, `photo`), `requires='social_tools.gallery_dl'`.
    - `app/templates/social/twitter.html` — Preserved `url` + `mode` (`all`, `video`, `photo`), `requires='social_tools.gallery_dl,cookies.platforms.twitter.available'`.
    - `app/templates/social/twitter_scrape.html` — Preserved `query` + `limit` (`5–100`, default `20`), CSV + media ZIP notice, `requires='social_tools.gallery_dl,cookies.platforms.twitter.available'`.
    - `app/templates/social/telegram.html` — Async job (`data-social-mode="async"`, `data-poll-ms="2000"`), preserved `url` + `limit` (`10`/`50`/`100`/`500`), live `requires='telegram.ready'` + SSR checklist (`Telethon` / `.env API credentials` / `login session file`), guaranteed `#submit-btn` re-enable in `finally`.
- **Shared Assets & Global Cleanup:**
  - Created `app/static/js/social.js` — Shared sync + async social controller using `OmniUI.http.fetchJson`, `OmniUI.http.pollJob`, `OmniUI.toast`, `OmniUI.icon`, safe DOM construction, unified 5-column error `colSpan=4`, and `#zip-btn` support.
  - Updated `app/controllers/social_controller.py` (`telegram_page`) to pass `lib_ready`, `configured`, `session_present`, and `ready = lib_ready and configured and session_present`.
  - Updated `app/static/js/core/shell.js` to support comma-separated AND paths in `[data-requires]` and removed `data-bs-theme` sync.
  - Updated `app/static/css/design-system.css` — Removed temporary legacy harmonization block; added `.ot-social-text-wrap`, `.ot-input--lg`, `.ot-select--lg`, `.ot-social-form-grid`, `.ot-inline-dep-note`, `.ot-checklist`, `.ot-check-item`.
  - Updated `app/templates/base.html` — Removed Bootstrap 5 CSS/JS CDN links, Bootstrap Icons CDN, `data-bs-theme`, and `css/style.css`.
  - Cleaned legacy `d-none` / `bi-*` / `min-w-0` branches from `app/static/js/core/tool_form.js` and `app/static/js/watermark.js`.
  - Deleted orphaned `app/static/js/main.js` and `app/static/css/style.css`.
- **Automated Verification Summary (`python -m compileall`, `node --check`, `verify_all_suites.py`):**
  - `29/29` GET routes (`/` + all `28` tools) returned HTTP `200` with zero inline `style=` and zero inline `<script>` inside `<main>`.
  - `29` sidebar links and `29` `Ctrl+K` Command Palette entries resolved cleanly with zero dead links.
  - `43` template/JS files scanned: zero UI emojis, zero `bi-*` classes, zero `card shadow-sm`, zero `alert-danger`, zero `d-none`, zero `data-bs-theme`, zero active Bootstrap references, zero `main.js` / `style.css` references.
  - All `10` Batch 3 form contracts preserved; `GET /api/system-status` returned all `8` dependency keys; end-to-end ZIP create + download and ZIP extract passed; standardized `{ status: "error", code, message }` rejection passed for empty media upload, invalid social URLs, and missing CSRF (`403`).
  - All `8` JS files passed `node --check`.
- **Remaining Intentional Backlog (Outside Prompt 4 Scope):**
  - `P1-09` `[Docs]` — Sync `README.md` and create `setup_telegram.py`.
  - `P2-05` `[Security]` — Deployment security headers, production `SECRET_KEY` guard, `ProxyFix`, and env-configurable rate-limit storage.
  - `P2-06` `[Backend]` — Optional external job queue / LibreOffice Linux fallback for multi-worker cloud deployment.
  - `P2-07` `[Backend]` — Automated `pytest` regression suite.

### Final Localhost Smoke-Test Checklist (`http://127.0.0.1:5000`)
1. **Overview & Shell:** Toggle Light/Dark theme (reload to confirm zero flash), collapse sidebar on desktop and test mobile drawer (<1024px), press `Ctrl+K` to jump to `heic`, `mp3`, `merge`, `telegram`, and click **Refresh** on Local Environment Status.
2. **Image Suite:** Convert HEIC/PNG -> JPG, compress an image, check Upscaler Real-ESRGAN banner & `2x/3x/4x` job progress, toggle `Transparent` vs `Solid color` on Background Remover, and draw/undo/reset a mask on Watermark Remover.
3. **Document & PDF Suite:** Reorder images in Image to PDF (`page_size=Image size` disables margins), switch PDF to Image format to PNG (quality hides), toggle Split PDF range mode, reveal/mask password on Lock/Unlock PDF, drag-and-drop/rotate/zoom/export in Organize PDF, and check Ghostscript / MS Office banners on Compress PDF & Word/Excel/PPT to PDF.
4. **Media Suite:** Switch Convert Media target to `MP3` (preset hides, bitrate shows) and back to `MP4`; confirm FFmpeg banner reflects actual local installation; run a short video convert & compress.
5. **Archive Suite:** Use **Select folder** on Create Archive to keep nested folders, verify `ZIP compression` hides when switching to `7Z`, confirm `.rar` disables cleanly if WinRAR is missing, and extract a `.zip`/`.7z`/`.rar` archive.
6. **Social & Scrapers:** Test Instagram Story hint (`story_*` modes), verify YouTube/TikTok/Twitter cookie/CLI notices, paste an invalid URL to confirm standardized error toast renders cleanly, and check Telegram setup checklist (`Telethon` / `.env` / `session`) + Light/Dark contrast on all cards and result tables.


---

## Execution Log (Final Docs, Security Headers & Tests)

### Completed Items
- **`P1-09` `[Docs]`** — Synced `README.md`, added `setup_telegram.py`, and confirmed zero stale user-facing LibreOffice / `.doc` copy across `index.html`, `tool_registry.py`, and `word_to_pdf.html`.
- **`P2-05` `[Security]`** — Added HTTP security headers + per-request nonce-based CSP, production `SECRET_KEY` fail-fast guard, env-configurable `RATELIMIT_STORAGE_URI`, and gated `ProxyFix` (`TRUST_PROXY_HOPS`).
- **`P2-07` `[Backend]`** — Added offline-safe `pytest` test suite under `tests/` and separated `pytest>=8.0,<9` into `requirements-dev.txt`.
- **Intentionally Deferred:** `P2-06` remains `- [ ]` for future multi-worker cloud / non-Windows deployment.

### Files Created
- `setup_telegram.py` — Interactive one-time Telethon login helper writing to `session/telegram_session.session`.
- `requirements-dev.txt` — Includes `-r requirements.txt` and `pytest>=8.0,<9`.
- `tests/conftest.py` — Isolated `tmp_path` Flask app/client and CSRF header fixtures.
- `tests/test_security.py` — URL/flag/SSRF, Zip Slip/absolute/drive/symlink/Zip Bomb, magic-byte, CSRF, CSP nonce, security headers, production `SECRET_KEY` guard, and `ProxyFix` tests.
- `tests/test_api.py` — All 29 `GET` routes, `/api/system-status` cache behavior, `400`/`403`/`404`/`405` JSON error schema, ZIP round-trip, PNG→JPG conversion, and Organize PDF invalid JSON validation.
- `tests/test_jobs.py` — `JobManager` standard and Telegram-style variable-count completion (`auto_progress=False`) and `cleanup_old_jobs` active-ID skipping.

### Files Modified
- `app/__init__.py` — Added `_get_csp_nonce()`, `_build_csp()`, `@app.after_request` security headers, production `SECRET_KEY` guard, and gated `ProxyFix`.
- `app/config.py` — Added `FLASK_ENV`, `RATELIMIT_STORAGE_URI`, and `TRUST_PROXY_HOPS`.
- `app/extensions.py` — Read `RATELIMIT_STORAGE_URI` from environment (default `"memory://"`).
- `app/templates/base.html` — Added `nonce="{{ csp_nonce() }}"` to the early `<head>` theme-init inline `<script>`.
- `.env.example` — Documented `TRUST_PROXY_HOPS=0` and `RATELIMIT_STORAGE_URI=memory://`.
- `README.md` — Full sync with current features, frontend stack, system dependencies, `.env` defaults, `setup_telegram.py`, security architecture, and `pytest -v`.

### Verification Results
- `python -m compileall -q app run.py setup_telegram.py`: **passed**.
- `python -m pytest -v` (Python 3.12.2, `pytest 8.4.2`, Windows): **`42 passed in 3.57s`**.

### CSP Verification Notes
- Policy enforced on all responses:
  - `default-src 'self'`
  - `script-src 'self' 'nonce-<per-request>' https://cdn.jsdelivr.net` (no `'unsafe-inline'`)
  - `style-src 'self' https://fonts.googleapis.com`
  - `font-src 'self' https://fonts.gstatic.com data:`
  - `img-src 'self' data: blob:`
  - `connect-src 'self'`
  - `object-src 'none'; base-uri 'self'; frame-ancestors 'self'; form-action 'self'`
- Confirmed zero JS files use `setAttribute("style", ...)` or inline `style=` markup; CSSOM writes (`progressBar.style.width`, zoom rotation `style.transform`) continue working cleanly under strict `style-src`.
