# OmniToolbox — Architecture & Engineering Case Studies

This document details three core engineering challenges solved while building **OmniToolbox** — a localhost-first, private utility workspace featuring **43 tools across 7 suites**, **3 UI languages (`EN` / `ID` / `JA`)**, **0 frontend build steps**, and **176 automated `pytest` tests** across **10 test modules**.

Every pattern below is taken directly from the repository source code.

---

## Case Study 1: Defense-in-Depth Security for Local-First Media & Archive Utilities

### Problem Statement

Local utility apps are often treated as "trusted because they run on `127.0.0.1`." In practice, a localhost web server still processes **untrusted inputs**: user-supplied social URLs, uploaded archives downloaded from the internet, spoofed file extensions, and browser-initiated cross-site requests from other open tabs.

Passing these inputs naively to CLI wrappers (`yt-dlp`, `gallery-dl`, `rar.exe`), archive extractors (`zipfile`, `py7zr`, `rarfile`), or HTML templates exposes the host machine to:

- **CLI argument injection & SSRF** (e.g., passing `--exec=...` or `http://169.254.169.254/...` as a video URL).
- **Zip Slip, symlink arbitrary-file-read, and Zip Bombs** inside compressed archives.
- **Spoofed uploads** (e.g., malicious scripts renamed to `.png`, `.docx`, or `.mp3`).
- **Cross-site request forgery (CSRF) and inline-script XSS** against the local Flask server.

### Architecture & Implementation

#### 1. Strict URL Allowlisting & CLI Flag Terminators

Before any external CLI binary runs, [`app/utils/validators.py`](../app/utils/validators.py) funnels social URLs through `validate_social_url(url, allowed_hosts)`:

- Rejects empty inputs, leading dashes (`cleaned.startswith("-")`), whitespace, and ASCII control characters (`ord(ch) < 32` or `127`).
- Enforces `http`/`https` schemes only.
- Rejects `localhost`, `*.local`, and **all raw IP literals** via `ipaddress.ip_address(host)` to prevent SSRF against loopback or link-local metadata endpoints.
- Requires an exact hostname match against platform allowlists (`INSTAGRAM_HOSTS`, `YOUTUBE_HOSTS`, `TIKTOK_HOSTS`, `TWITTER_HOSTS`, `TELEGRAM_HOSTS`).

In [`app/services/social_service.py`](../app/services/social_service.py), every invocation of `yt-dlp` and `gallery-dl` (and `rar.exe` in `archive_service.py`) uses argument lists (never `shell=True`), explicit timeouts, `CREATE_NO_WINDOW` on Windows via `_subprocess_kwargs()`, and a POSIX **`--` end-of-options terminator** before the target URL or path:

```python
cmd = [
    gdl_path,
    "-d", str(output_dir),
    "--cookies", str(cookie_path),
    "--",
    clean_url,
]
```

For X/Twitter search scraping (`scrape_twitter`), `@username` values must match `_USERNAME_PATTERN` (`^[A-Za-z0-9_]{1,30}$`), while free-text queries are percent-encoded with `urllib.parse.quote(query, safe="")` before forming the URL.

#### 2. Hardened Archive Extraction (`.zip`, `.7z`, `.rar`)

[`app/services/archive_service.py`](../app/services/archive_service.py) applies a layered validation pipeline across all three archive formats (`extract_archive` / `extract_archives_to_zip`), with configurable caps defaulting to `DEFAULT_MAX_EXTRACT_BYTES = 500 MB` and `DEFAULT_MAX_EXTRACT_FILES = 2000`:

| Threat | Defense in `archive_service.py` |
| :--- | :--- |
| **Zip Slip / Traversal** | `_safe_extract_target()` rejects null bytes, leading `/` or `\`, Windows drive letters (`PureWindowsPath.drive`), any `..` path segment, and verifies `target.resolve()` stays inside `extract_dir.resolve()`. |
| **Symlink Escape / Read** | Rejects symlink entries pre-extraction (`stat.S_ISLNK(info.external_attr >> 16)` for ZIP, `info.is_symlink` for 7z/RAR), re-checks with `os.walk(..., followlinks=False)` in `_post_extract_check()`, and skips symlinks during ZIP repacking. |
| **Zip Bombs** | Enforces both declared size/count limits pre-extraction **and** actual streamed byte counts in `_COPY_CHUNK_SIZE = 1 MB` chunks during `_extract_zip_safe()` (defending against lying ZIP headers). |
| **Ghost / Dirty Cleanup** | Any `ValueError` or extractor exception removes the staging directory via `shutil.rmtree(extract_dir, ignore_errors=True)` before propagating a safe error message. |

For archive creation, `clean_zip_name()` sanitizes user-provided filenames and `_safe_arcname()` strips traversal segments and Windows-forbidden characters.

#### 3. Magic-Byte & OOXML Structural Validation

Rather than trusting `Content-Type` or extensions, [`app/utils/validators.py`](../app/utils/validators.py) verifies actual file bytes before processing:

- **Images (`is_image_file`):** Checks JPEG, PNG, WebP (`RIFF...WEBP`), BMP, and HEIC/HEIF (`ftyp` + `_HEIF_BRANDS`) headers, then confirms structural integrity via `Pillow`'s `img.verify()`.
- **Office (`is_word_file`, `is_excel_file`, `is_ppt_file`):** Validates legacy `.xls`/`.ppt` against `_OLE2_MAGIC`, and validates `.docx`/`.xlsx`/`.pptx` via `_has_ooxml_entries()` — confirming the ZIP container holds `[Content_Types].xml` plus the expected part (`word/document.xml`, `xl/workbook.xml`, or `ppt/presentation.xml`).
- **Audio & Video (`is_audio_file`, `is_video_file`):** Inspects `ftyp` brands (`_M4A_BRANDS`), `AVI`, `EBML`, `fLaC`, `OggS`, `WAVE`, `ID3`, and MPEG/AAC frame sync bits — fast validation without spawning `ffprobe`.
- **PDF & Archives (`is_pdf_file`, `is_archive_file`):** Checks `%PDF-` within the first 1024 bytes and extension-matched ZIP/RAR4/RAR5/7z magic bytes.

#### 4. CSRF Protection, Per-Request Nonce CSP & Production Guards

In [`app/__init__.py`](../app/__init__.py):

- **CSRF (`verify_csrf`):** Every non-safe HTTP method (`POST`, `PUT`, `PATCH`, `DELETE`, etc.) compares `X-CSRFToken` (or form `csrf_token`) against `session["_csrf_token"]` using constant-time `hmac.compare_digest()`, returning HTTP `403` (`code: "csrf_error"`) on mismatch.
- **Strict Nonce CSP (`_get_csp_nonce`, `_build_csp`):** Generates a fresh `secrets.token_urlsafe(16)` nonce per request and injects it into `script-src 'self' 'nonce-{nonce}' https://cdn.jsdelivr.net` — **no `'unsafe-inline'`** in `script-src`. Also locks down `object-src 'none'`, `base-uri 'self'`, `frame-ancestors 'self'`, `form-action 'self'`, `img-src 'self' data: blob:`, and `media-src 'self' blob:`.
- **Security Headers (`apply_security_headers`):** Applies `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, and `Referrer-Policy: strict-origin-when-cross-origin` on every response.
- **Production Startup Guard:** When `FLASK_ENV != "development"` (and not `TESTING`), `create_app()` refuses to boot with empty or placeholder secrets (`_PLACEHOLDER_SECRETS`). Reverse-proxy deployments opt into `ProxyFix` strictly via `TRUST_PROXY_HOPS > 0`.

### Trade-offs & Test Coverage

- **Trade-off:** Disabling `'unsafe-inline'` forces minor discipline on every Jinja template (no inline `onclick` or un-nonced `<script>` tags), and checking both declared and streamed sizes adds a tiny I/O pass during extraction. Both trade-offs are negligible compared to preventing XSS and Zip Bombs.
- **Verification:** Enforced automatically by `tests/test_security.py`, `tests/test_media.py`, `tests/test_ai_suite.py`, and `tests/test_utils_suite.py` (including XXE/Billion Laughs checks via `defusedxml` and ReDoS guards in Bulk Renamer).

---

## Case Study 2: Taming Windows COM Automation (`win32com.client`) & Process Hygiene

### Problem Statement

For high-fidelity `.docx`, `.xlsx`/`.xls`, and `.pptx`/`.ppt` → PDF conversion on Windows, Microsoft Office's native rendering engine via COM (`win32com.client`) produces far more accurate layouts than lightweight pure-Python converters. However, calling Office COM directly inside Flask request threads introduces severe operational hazards:

1. **Apartment-threading & concurrency failures:** Office COM servers are single-threaded/not thread-safe. Concurrent requests can collide or fail with COM busy/call-rejected errors such as `RPC_E_CALL_REJECTED`.
2. **Silent modal dialog hangs:** Protected-view prompts, macro warnings, or external link update dialogs block COM calls indefinitely when `Visible = False`.
3. **Orphaned zombie processes:** When a Python thread times out or throws mid-call, `WINWORD.EXE`, `EXCEL.EXE`, or `POWERPNT.EXE` can stay alive invisibly, leaking RAM and holding file locks.
4. **Crashes from in-process COM teardown:** Unreleased COM proxies or unclosed PDF handles leak resources over long-running sessions.

### Architecture & Implementation

```mermaid
flowchart LR
    A["Flask Request Thread"] --> B["COM_LOCK.acquire()"]
    B --> C["subprocess.Popen\npython -m app.services._office_worker"]
    C --> D["pythoncom.CoInitialize()\nDispatchEx(Word/Excel/PowerPoint)"]
    D --> E["Suppress Alerts, Macros & Links\nEmit OFFICE_PID:<pid>"]
    E --> F{"Finished within\ntimeout?"}
    F -- "Yes" --> G["Close(False), Quit(),\ngc.collect(), CoUninitialize()"]
    F -- "TimeoutExpired" --> H["proc.kill() +\ntaskkill /F /PID <office_pid>"]
    G --> I["Release COM_LOCK & Return"]
    H --> I
```

#### 1. Registry-Only Availability Probes (Zero COM Spawn)

In [`app/services/office_service.py`](../app/services/office_service.py), `check_office_apps()` powers `/api/system-status` without ever launching Word, Excel, or PowerPoint. It verifies `win32com.client` importability (`_has_win32com()`) and checks `HKEY_CLASSES_ROOT` via `winreg.OpenKey` (`_prog_id_registered()`) for `Word.Application`, `Excel.Application`, and `PowerPoint.Application`.

#### 2. Global Serialization (`COM_LOCK`) & Serial Batching

All three Office converters (`word_to_pdf`, `excel_to_pdf`, `ppt_to_pdf`) route through a single entry point `run_office_com()` guarded by a module-level **`COM_LOCK = threading.Lock()`**. Batch helpers (`word_to_pdfs` in [`app/services/pdf_service.py`](../app/services/pdf_service.py) and `process_batch` in `office_service.py`) always execute serially so two Office instances never race on the same host.

#### 3. Isolated Subprocess Worker (`_office_worker.py`) & Targeted PID Cleanup

Rather than invoking COM inside the Flask worker process, `run_office_com()` launches [`app/services/_office_worker.py`](../app/services/_office_worker.py) as an isolated child process (`python -m app.services._office_worker <word|excel|ppt> <input> <output>`):

- **Hardened Office Flags:**
  - **Word (`_convert_word`):** `Visible = False`, `DisplayAlerts = 0`, `ConfirmConversions=False`, `ReadOnly=True`, `AddToRecentFiles=False`, `PasswordDocument=""` (prevents hanging on password prompts), exporting with `wdFormatPDF = 17`.
  - **Excel (`_convert_excel`):** `Visible = False`, `DisplayAlerts = False`, **`AutomationSecurity = 3`** (`msoAutomationSecurityForceDisable` — blocks VBA macros), **`UpdateLinks=0`** (blocks external link dialogs/network fetches), `ReadOnly=True`, `IgnoreReadOnlyRecommended=True`, exporting with `xlTypePDF = 0`.
  - **PowerPoint (`_convert_ppt`):** `ReadOnly=True`, `Untitled=False`, `WithWindow=False`, exporting with `ppSaveAsPDF = 32`.
- **PID Tracking & Bounded Timeout:** Immediately after launching the Office COM server, `_emit_office_pid()` resolves the window handle (`Hwnd` / `HWND`) via `win32process.GetWindowThreadProcessId()` and flushes `OFFICE_PID:<pid>` to stdout. If `proc.communicate(timeout=timeout)` raises `subprocess.TimeoutExpired`, `office_service.py` kills the Python worker **and** parses `OFFICE_PID` (from pre- or post-kill stdout) to terminate the exact hung Office instance via `_kill_pid()` (`taskkill /F /PID <pid>` with `CREATE_NO_WINDOW`) — leaving any unrelated user-open Word/Excel windows untouched.
- **Deterministic Teardown:** Each worker wraps execution in `try/finally` to call `Close(False)`, `Quit()`, clear references (`doc = None; word = None`), run `gc.collect()` to release COM wrappers before process exit, and call `pythoncom.CoUninitialize()`.

#### 4. Safe PyMuPDF (`fitz`) Resource Management

Alongside Office COM, [`app/services/pdf_service.py`](../app/services/pdf_service.py) and [`app/services/office_service.py`](../app/services/office_service.py) enforce explicit cleanup on PyMuPDF documents (`with fitz.open(str(path)) as doc:` in `pdf_to_word`, `extract_pdf_thumbnails`, and `pdf_to_ppt`, and `try/finally doc.close()` in `render_pdf`), preventing lingering file locks on Windows and memory bloat during batch page rendering. Ghostscript calls in `compress_pdf` also include `-dSAFER` and explicit timeouts.

### Trade-offs

- **Trade-off:** Serializing Office conversions through `COM_LOCK` and spawning a fresh subprocess adds ~1–2 seconds of cold-start overhead per file and limits throughput to 1 Office document at a time.
- **Why it pays off:** For a single-user localhost workspace, predictable reliability, macro safety, zero zombie processes, and guaranteed timeout recovery matter far more than multi-core COM concurrency.

---

## Case Study 3: Zero-Build-Step Workspace Architecture & Multi-Language i18n (`EN` / `ID` / `JA`)

### Problem Statement

Modern web apps frequently pull in Node.js, npm, Vite/Webpack, React, and i18n build plugins just to manage navigation, search, and translations. For OmniToolbox — a local Python tool meant to go from `git clone` to running in ~3 minutes — adding a frontend compilation pipeline would double setup friction, complicate offline use, and bloat the repository.

At the same time, scaling to **43 tools across 7 suites** with **3 full UI languages (`English`, `Bahasa Indonesia`, `日本語`)**, live search, dark mode, presets, history, and tool chaining requires disciplined structure so metadata and translations never drift out of sync.

### Architecture & Implementation

#### 1. Single Source of Truth (`app/utils/tool_registry.py`)

[`app/utils/tool_registry.py`](../app/utils/tool_registry.py) defines `SUITES` (7 tool suites + Overview) and `TOOLS` (43 entries), enriched with `_ACCEPTS_BY_ENDPOINT` and `_PROCESS_ENDPOINT_MAP`. One function — `build_nav_context(active_endpoint, lang)` — dynamically drives **five** workspace features from that single registry:

1. **Persistent Left Sidebar:** Suites, tool counts, icons, and active route highlight.
2. **Breadcrumbs & Page Metadata:** Consistent header/title resolution via `current_tool` and `current_suite`.
3. **Command Palette (`Ctrl+K` / `Cmd+K`):** Generates `tool_search_index` with **trilingual keywords** — `_localize_tool()` concatenates `name` and `keywords` across **all** `SUPPORTED_LANGUAGES` (`en`, `id`, `ja`), so users can search `"pas foto"`, `"compress"`, or Japanese terms regardless of their currently active UI language.
4. **Overview Dashboard Directory:** Powers suite filter tabs, instant search, and live dependency badges.
5. **Same-Origin Tool Chaining (`build_chain_catalog`):** Exposes `/api/tools/chain-map` and embeds `#ot-chain-map` so `app/static/js/core/chain.js` dynamically builds **"Send to..."** menus filtered strictly to tools whose `accepts_ext` matches the output file extension, then hands off files via safe `?chain_job=<32-hex>&chain_file=<encoded>` same-origin Blob fetches.

#### 2. Zero-Compile JSON i18n Engine (`app/utils/i18n.py`)

[`app/utils/i18n.py`](../app/utils/i18n.py) powers server-side Jinja2 templates and client-side Vanilla JS from three flat-editable JSON files under `app/translations/`:

- `en.json` — **1,259 leaf keys** (`71.2 KB`)
- `id.json` — **1,259 leaf keys** (`74.0 KB`)
- `ja.json` — **1,259 leaf keys** (`86.3 KB`)

Key design choices:

- **Deterministic Locale Resolution (`get_locale`):** `session["lang"]` → `ot_lang` cookie (1-year max age) → `Accept-Language` best match → `DEFAULT_LANGUAGE` (`"en"`).
- **Resilient Lookup & Interpolation (`t`):** Dot-notation traversal with cached deep-merge fallback (`active locale` → `en` → raw key) and regex-based `_format_safe()` substitution so missing placeholders never raise `KeyError`.
- **Open-Redirect Protection (`is_safe_redirect_url`):** Validates the fallback `GET` language-switch redirect strictly allows relative same-origin paths (blocking `https://...`, `//evil.com`, backslashes, and control characters).

#### 3. CSP-Safe Hydration Bridge for Vanilla JS

Because OmniToolbox's strict nonce CSP blocks inline `<script>` execution without a nonce, [`app/templates/base.html`](../app/templates/base.html) passes backend state to the **21 modular Vanilla JS files** using **non-executable JSON data blocks**:

```html
<script id="ot-i18n-data" type="application/json">{{ client_translations | tojson }}</script>
<script id="ot-tool-index" type="application/json">{{ tool_search_index | tojson }}</script>
<script id="ot-chain-map" type="application/json">{{ tool_chain_map | tojson }}</script>
```

[`app/static/js/core/i18n.js`](../app/static/js/core/i18n.js) parses `#ot-i18n-data` on load and exposes `OmniUI.lang` and `OmniUI.t(key, vars, fallback)` across every core and tool module (`shell.js`, `chain.js`, `tool_form.js`, `presets.js`, `organize.js`, `pdf_sign.js`, etc.). Theme persistence (`omni-theme`) uses a single tiny nonce-protected pre-paint script in `<head>` to eliminate flash-of-wrong-theme (FOUC).

### Trade-offs & Quality Guardrails

- **Trade-off:** Embedding the full merged translation catalog (~71–86 KB uncompressed JSON) into every HTML response trades a few extra kilobytes on localhost for zero extra XHR round-trips and instant synchronous `OmniUI.t()` lookups in JS.
- **Verification:** `tests/test_i18n.py` programmatically guarantees **100% key and `{placeholder}` parity** across `en.json`, `id.json`, and `ja.json`, checks all 43 tools in `id` and `ja` for raw-key leakage, validates trilingual `Ctrl+K` keywords, and tests CSRF + open-redirect protection on language switching.

---

## Portfolio & LinkedIn Story Angles

Three ready-to-adapt outlines highlighting real engineering decisions and verified metrics (`43` tools across `7` suites, `3` languages / `1,259` keys, `0` frontend build steps, `176` automated `pytest` tests across `10` modules).

### 1. Security on `127.0.0.1` — "Why Localhost Still Needs Defense-in-Depth"

- **English Outline:**
  - *Hook:* "Running on `localhost` doesn't magically make file uploads, archive extraction, or CLI wrappers safe."
  - *Problem:* Built OmniToolbox (43 local utilities across 7 suites) wrapping `yt-dlp`, `gallery-dl`, FFmpeg, Ghostscript, and `.zip`/`.7z`/`.rar` extractors. Untrusted URLs and files still risk CLI flag injection, SSRF, Zip Slip, symlink escapes, Zip Bombs, CSRF, and XSS.
  - *Solution:* Strict hostname allowlists + `--` terminators, pre- & streamed-size archive checks with symlink rejection, magic-byte + OOXML structure checks, constant-time CSRF (`hmac.compare_digest`), and per-request nonce CSP with zero `'unsafe-inline'`.
  - *Proof / Metrics:* `176` automated offline-safe `pytest` tests (including security regression tests run on GitHub Actions CI for every push to `main` and `feat/**`).
- **Indonesian Outline:**
  - *Hook:* "Aplikasi yang jalan di `localhost` bukan berarti bebas risiko keamanan."
  - *Masalah:* OmniToolbox menggabungkan 43 utilitas lokal (7 suite) yang memproses URL sosial, arsip `.zip`/`.7z`/`.rar`, gambar, video, dan dokumen kantor dari berbagai sumber.
  - *Solusi:* Terapkan *defense-in-depth*: allowlist hostname + terminator `--` untuk `yt-dlp`/`gallery-dl`, proteksi Zip Slip, symlink, dan Zip Bomb (cek header + ukuran streaming 500 MB), validasi magic bytes/OOXML, CSRF constant-time, dan nonce CSP ketat tanpa `'unsafe-inline'`.
  - *Hasil:* Teruji otomatis dengan `176` tes `pytest` (10 modul) yang lolos penuh di GitHub Actions CI.

### 2. Windows COM Automation — "Taming Zombie `WINWORD.EXE` & `EXCEL.EXE` Processes"

- **English Outline:**
  - *Hook:* "Anyone who's automated Microsoft Office in Python has met the invisible zombie `WINWORD.EXE` eating RAM after a hung dialog."
  - *Problem:* Needed layout-faithful Word/Excel/PowerPoint → PDF conversion inside a multi-threaded Flask workspace without deadlocks, macro risks, or leaked Office processes.
  - *Solution:* Registry-only availability checks (`winreg` — zero COM spawn), global `COM_LOCK` serialization, isolated subprocess worker (`_office_worker.py`), suppressed alerts/macros/links (`AutomationSecurity = 3`, `UpdateLinks = 0`), plus `OFFICE_PID` tracking so timeouts kill **only** the hung process via `taskkill /F /PID`.
  - *Proof / Metrics:* Safe, deterministic teardown across all 16 PDF & Docs tools with zero interference to the user's open Office windows.
- **Indonesian Outline:**
  - *Hook:* "Pernah bikin konversi Office ke PDF di Python lalu `WINWORD.EXE` / `EXCEL.EXE` numpuk di Task Manager?"
  - *Masalah:* Otomasi COM (`win32com.client`) tidak thread-safe dan gampang *hang* oleh dialog modal, macro, atau link eksternal di dalam server Flask.
  - *Solusi:* Pisahkan konversi ke subprocess worker terisolasi (`_office_worker.py`) dengan `COM_LOCK` global, matikan macro & update link (`AutomationSecurity = 3`, `UpdateLinks = 0`), deteksi Office lewat registry tanpa spawn proses, serta kirim `OFFICE_PID` agar timeout bisa membersihkan PID spesifik dengan `taskkill` secara aman.
  - *Hasil:* Stabil untuk dipakai harian dalam 16 alat suite PDF & Docs OmniToolbox.

### 3. Zero-Build-Step Scale — "43 Tools, 3 Languages, 0 Webpack/Vite Configs"

- **English Outline:**
  - *Hook:* "You don't need a 500 MB `node_modules` folder to ship a fast, modern, multi-language web workspace."
  - *Problem:* Wanted OmniToolbox to go from `git clone` to running in ~3 minutes with dark mode, `Ctrl+K` command palette, drag-and-drop tool chaining, and full `EN`/`ID`/`JA` localization.
  - *Solution:* Single source of truth in `tool_registry.py` driving sidebar, breadcrumbs, trilingual `Ctrl+K` search, and Blob-based Tool Chaining; zero-compile JSON i18n (`1,259` keys × `3` locales) bridged cleanly into Vanilla JS via `<script type="application/json">` under strict nonce CSP.
  - *Proof / Metrics:* `43` tools, `7` suites, `3` languages (`1,259` keys with 100% parity tested in CI), `21` Vanilla JS files, **`0` frontend build steps**.
- **Indonesian Outline:**
  - *Hook:* "43 fitur, 3 bahasa (`EN`/`ID`/`JA`), *dark mode*, `Ctrl+K` *command palette*, dan *tool chaining* — semuanya tanpa Node, Webpack, atau Vite."
  - *Masalah:* Menjaga kemudahan setup lokal (`git clone` → jalan dalam ~3 menit) tanpa mengorbankan UX modern dan konsistensi translasi di puluhan halaman alat.
  - *Solusi:* Gunakan `tool_registry.py` sebagai *single source of truth* (navigasi, pencarian `Ctrl+K` trilingual, hingga menu *Send to...* berbasis Blob), dipadukan dengan engine JSON i18n (`1.259` key × 3 bahasa) dan jembatan `<script type="application/json">` yang aman terhadap nonce CSP ketat.
  - *Hasil:* `21` modul Vanilla JS bersih, `0` langkah build frontend, dan paritas key/placeholder 100% dijaga otomatis oleh `tests/test_i18n.py`.
