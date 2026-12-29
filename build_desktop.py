"""
Automated Windows Desktop Build, Packaging & Smoke Test Pipeline for OmniToolbox.

Steps:
1. Convert `app/static/img/Logo.png` into multi-size `build/omnitoolbox.ico`.
2. Run PyInstaller (`--noconfirm --clean`) with `OmniToolbox.spec` (--onedir, windowed).
3. Archive `dist/OmniToolbox/` into `dist/OmniToolbox-Portable-win64.zip` (ZIP_DEFLATED).
4. Smoke-test `dist/OmniToolbox/OmniToolbox.exe` on localhost port 5099 and verify
   `GET /api/system-status` returns HTTP 200 with expected JSON schema.
5. Compile `installer/OmniToolbox.iss` via Inno Setup 6 (`ISCC.exe`) if installed.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
LOGO_PATH = ROOT / "app" / "static" / "img" / "Logo.png"
BUILD_DIR = ROOT / "build"
DIST_DIR = ROOT / "dist"
ICON_PATH = BUILD_DIR / "omnitoolbox.ico"
SPEC_PATH = ROOT / "OmniToolbox.spec"
APP_DIST_DIR = DIST_DIR / "OmniToolbox"
EXE_PATH = APP_DIST_DIR / "OmniToolbox.exe"
PORTABLE_ZIP_PATH = DIST_DIR / "OmniToolbox-Portable-win64.zip"
ISS_PATH = ROOT / "installer" / "OmniToolbox.iss"
INNO_CANDIDATES = [
    Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
    Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
]

ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
SMOKE_PORT = 5099
REQUIRED_DEP_KEYS = {
    "ffmpeg",
    "ghostscript",
    "ms_office",
    "social_tools",
    "realesrgan",
    "winrar",
    "telegram",
    "cookies",
    "whisper",
    "ocr",
}


def generate_windows_icon(logo_path: Path = LOGO_PATH, icon_path: Path = ICON_PATH) -> Path:
    """Convert PNG logo into a multi-resolution Windows `.ico` file."""
    if not logo_path.is_file():
        raise FileNotFoundError(f"Logo file not found: {logo_path}")

    icon_path.parent.mkdir(parents=True, exist_ok=True)
    resampling = getattr(Image, "Resampling", Image).LANCZOS
    with Image.open(logo_path) as img:
        rgba = img.convert("RGBA")
        # Ensure square canvas without distortion before generating mip sizes
        max_side = max(rgba.size)
        if rgba.size[0] != rgba.size[1]:
            canvas = Image.new("RGBA", (max_side, max_side), (0, 0, 0, 0))
            offset = ((max_side - rgba.size[0]) // 2, (max_side - rgba.size[1]) // 2)
            canvas.paste(rgba, offset)
            rgba = canvas
        if rgba.size[0] < 256:
            rgba = rgba.resize((256, 256), resampling)
        rgba.save(icon_path, format="ICO", sizes=ICO_SIZES)

    size_kb = icon_path.stat().st_size / 1024
    print(f"[1/5] Generated icon: {icon_path} ({size_kb:.1f} KB, sizes={[s[0] for s in ICO_SIZES]})")
    return icon_path


def run_pyinstaller(spec_path: Path = SPEC_PATH) -> Path:
    """Invoke PyInstaller in clean `--onedir` mode using `OmniToolbox.spec`."""
    if not spec_path.is_file():
        raise FileNotFoundError(f"Spec file not found: {spec_path}")

    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(spec_path)]
    print(f"[2/5] Running PyInstaller: {' '.join(cmd)}")
    completed = subprocess.run(cmd, cwd=str(ROOT), check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"PyInstaller failed with exit code {completed.returncode}.")
    if not EXE_PATH.is_file():
        raise RuntimeError(f"Expected executable not found after build: {EXE_PATH}")

    total_bytes = sum(p.stat().st_size for p in APP_DIST_DIR.rglob("*") if p.is_file())
    print(f"[2/5] Built bundle: {APP_DIST_DIR} ({total_bytes / (1024 * 1024):.1f} MB uncompressed)")
    return EXE_PATH


def package_portable_zip(source_dir: Path = APP_DIST_DIR, zip_path: Path = PORTABLE_ZIP_PATH) -> Path:
    """Compress `dist/OmniToolbox/` into `dist/OmniToolbox-Portable-win64.zip`."""
    if not source_dir.is_dir():
        raise FileNotFoundError(f"Build output directory not found: {source_dir}")

    zip_path.parent.mkdir(parents=True, exist_ok=True)
    zip_path.unlink(missing_ok=True)

    print(f"[3/5] Packaging portable archive: {zip_path}")
    file_count = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(source_dir.rglob("*")):
            if file_path.is_file():
                arcname = file_path.relative_to(source_dir.parent)
                zf.write(file_path, arcname=str(arcname))
                file_count += 1

    zip_mb = zip_path.stat().st_size / (1024 * 1024)
    print(f"[3/5] Created {zip_path.name} ({zip_mb:.1f} MB, {file_count} files)")
    return zip_path


def _terminate_process(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:  # noqa: BLE001
            pass
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def smoke_test_executable(exe_path: Path = EXE_PATH, port: int = SMOKE_PORT, timeout: float = 35.0) -> dict:
    """
    Boot the frozen `OmniToolbox.exe` on `port` with an isolated LOCALAPPDATA directory,
    poll `/api/system-status` until HTTP 200, validate JSON schema, and shut down cleanly.
    """
    url = f"http://127.0.0.1:{port}/api/system-status"
    print(f"[4/5] Smoke-testing {exe_path.name} at {url} ...")

    with tempfile.TemporaryDirectory(prefix="omni_smoke_") as temp_localappdata:
        env = os.environ.copy()
        env["LOCALAPPDATA"] = temp_localappdata
        env["PORT"] = str(port)
        env["OMNITOOLBOX_NO_BROWSER"] = "1"
        env["OMNITOOLBOX_MUTEX_NAME"] = f"Local\\OmniToolbox_SmokeTest_{port}"

        proc = subprocess.Popen(
            [str(exe_path)],
            cwd=str(exe_path.parent),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            deadline = time.monotonic() + timeout
            last_error: Exception | None = None
            payload: dict | None = None

            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    log_path = Path(temp_localappdata) / "OmniToolbox" / "logs" / "desktop.log"
                    log_tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:] if log_path.is_file() else ""
                    raise RuntimeError(
                        f"OmniToolbox.exe exited early with code {proc.returncode}.\nDesktop log:\n{log_tail}"
                    )
                try:
                    with urllib.request.urlopen(url, timeout=2.0) as resp:
                        if resp.status == 200:
                            payload = json.loads(resp.read().decode("utf-8"))
                            break
                except (urllib.error.URLError, OSError, ValueError) as exc:
                    last_error = exc
                time.sleep(0.35)

            if payload is None:
                log_path = Path(temp_localappdata) / "OmniToolbox" / "logs" / "desktop.log"
                log_tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:] if log_path.is_file() else ""
                raise RuntimeError(
                    f"Smoke test timed out after {timeout}s waiting for {url} (last error: {last_error}).\n"
                    f"Desktop log:\n{log_tail}"
                )

            if payload.get("status") != "ok":
                raise RuntimeError(f"Unexpected status field in response: {payload!r}")
            deps = payload.get("dependencies")
            if not isinstance(deps, dict):
                raise RuntimeError(f"Missing dependencies object in response: {payload!r}")
            missing_keys = sorted(REQUIRED_DEP_KEYS - set(deps.keys()))
            if missing_keys:
                raise RuntimeError(f"Missing expected dependency keys: {missing_keys}")

            data_dir = Path(temp_localappdata) / "OmniToolbox"
            if not (data_dir / ".secret_key").is_file():
                raise RuntimeError("Frozen app did not persist .secret_key in LOCALAPPDATA.")
            for sub in ("uploads", "outputs", "session", "tools", "logs"):
                if not (data_dir / sub).is_dir():
                    raise RuntimeError(f"Frozen app did not create runtime folder: {sub}")

            print(
                f"[4/5] Smoke test PASSED! HTTP 200 OK | status={payload['status']} | "
                f"platform={payload.get('platform')} | deps={len(deps)} keys verified"
            )
            return payload
        finally:
            _terminate_process(proc)


def find_inno_setup() -> Path | None:
    for candidate in INNO_CANDIDATES:
        if candidate.is_file():
            return candidate
    found = shutil.which("ISCC.exe") or shutil.which("iscc")
    return Path(found) if found else None


def build_inno_installer(iss_path: Path = ISS_PATH) -> Path | None:
    """Compile `installer/OmniToolbox.iss` if Inno Setup 6 (`ISCC.exe`) is available."""
    if not iss_path.is_file():
        print(f"[5/5] Installer script not found at {iss_path}; skipping.")
        return None

    iscc = find_inno_setup()
    if iscc is None:
        print(
            "[5/5] Inno Setup 6 (ISCC.exe) is not installed on this machine.\n"
            f"      Portable archive is ready: {PORTABLE_ZIP_PATH}\n"
            f"      To build the Windows Setup installer, install Inno Setup 6 and run:\n"
            f'      "C:\\Program Files (x86)\\Inno Setup 6\\ISCC.exe" "{iss_path}"'
        )
        return None

    print(f"[5/5] Compiling Inno Setup installer with {iscc} ...")
    completed = subprocess.run([str(iscc), str(iss_path)], cwd=str(ROOT), check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"Inno Setup compilation failed with exit code {completed.returncode}.")

    setup_exe = DIST_DIR / "OmniToolbox-Setup-win64.exe"
    if setup_exe.is_file():
        setup_mb = setup_exe.stat().st_size / (1024 * 1024)
        print(f"[5/5] Built installer: {setup_exe} ({setup_mb:.1f} MB)")
        return setup_exe
    return None


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Build and verify OmniToolbox Windows Desktop.")
    parser.add_argument("--skip-smoke", action="store_true", help="Build and package without launching the exe smoke test.")
    parser.add_argument("--smoke-only", action="store_true", help="Run only the smoke test against dist/OmniToolbox/OmniToolbox.exe.")
    args = parser.parse_args()

    print("=== OmniToolbox Windows Desktop Build Pipeline ===")
    if args.smoke_only:
        smoke_test_executable()
        print("=== Smoke test complete ===")
        return 0

    generate_windows_icon()
    run_pyinstaller()
    package_portable_zip()
    if not args.skip_smoke:
        smoke_test_executable()
    build_inno_installer()
    print("=== Build complete ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
