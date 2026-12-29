"""
OmniToolbox Windows System Tray Desktop Launcher.

Responsibilities:
1. Immediate `--office-worker` CLI dispatch (prevents PyInstaller subprocess fork-bombs).
2. Windowless `sys.stdout` / `sys.stderr` guard with rotating log file in `%LOCALAPPDATA%\\OmniToolbox\\logs\\desktop.log`.
3. Single-instance detection via Windows named mutex (`CreateMutexW`) + localhost health probe.
4. Dynamic localhost port selection (`5000`, fallback `5001-5020`, then OS ephemeral free port).
5. Background threaded Werkzeug server (`make_server`) + automatic browser launch once ready.
6. Windows System Tray icon & menu powered by `pystray` and Pillow.
"""
from __future__ import annotations

import ctypes
import io
import json
import logging
import logging.handlers
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Iterable

HOST = "127.0.0.1"
DEFAULT_PORT = 5000
FALLBACK_PORT_START = 5001
FALLBACK_PORT_END = 5020
MUTEX_NAME = "Local\\OmniToolbox_SingleInstance_Mutex"
ERROR_ALREADY_EXISTS = 183
RUNNING_PORT_FILENAME = ".running_port"

logger = logging.getLogger("omnitoolbox.desktop")


# ---------------------------------------------------------------------------
# 1. Subprocess Worker Dispatch (must remain lightweight and run first)
# ---------------------------------------------------------------------------
def dispatch_office_worker(argv: list[str] | None = None) -> int | None:
    """
    If invoked with `--office-worker` as argv[1], delegate immediately to
    `app.services._office_worker.main()` and return its exit code.
    Returns None when not invoked in worker mode.
    """
    args = list(sys.argv if argv is None else argv)
    if len(args) <= 1 or args[1] != "--office-worker":
        return None

    original_argv = sys.argv
    try:
        sys.argv = [args[0], *args[2:]]
        from app.services import _office_worker

        result = _office_worker.main()
        return int(result) if isinstance(result, int) else 0
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else (0 if code is None else 1)
    except Exception as exc:  # noqa: BLE001
        if sys.stderr is not None:
            print(str(exc), file=sys.stderr)
        return 1
    finally:
        sys.argv = original_argv


# ---------------------------------------------------------------------------
# 2. User-Data Paths & Windowless stdout/stderr Guard
# ---------------------------------------------------------------------------
def get_desktop_data_dir() -> Path:
    """Return `%LOCALAPPDATA%\\OmniToolbox` (never writes to the PyInstaller bundle)."""
    from app.config import get_user_data_dir

    return get_user_data_dir()


class _RotatingLogStream(io.TextIOBase):
    """Thread-safe file-like stream writing stdout/stderr text into a RotatingFileHandler."""

    def __init__(self, handler: logging.handlers.RotatingFileHandler, stream_name: str = "STDOUT") -> None:
        self._handler = handler
        self._stream_name = stream_name
        self._lock = threading.Lock()
        self._buffer = ""

    @property
    def encoding(self) -> str:
        return "utf-8"

    def writable(self) -> bool:
        return True

    def isatty(self) -> bool:
        return False

    def _emit_line(self, line: str) -> None:
        record = logging.LogRecord(
            name=f"omnitoolbox.{self._stream_name.lower()}",
            level=logging.INFO if self._stream_name == "STDOUT" else logging.WARNING,
            pathname=__file__,
            lineno=0,
            msg="%s",
            args=(line,),
            exc_info=None,
        )
        try:
            self._handler.emit(record)
        except Exception:  # noqa: BLE001
            pass

    def write(self, data: str) -> int:
        if not data:
            return 0
        text = str(data)
        with self._lock:
            self._buffer += text.replace("\r\n", "\n")
            while "\n" in self._buffer:
                line, self._buffer = self._buffer.split("\n", 1)
                if line.strip():
                    self._emit_line(line)
        return len(text)

    def flush(self) -> None:
        with self._lock:
            if self._buffer.strip():
                self._emit_line(self._buffer.rstrip("\r\n"))
            self._buffer = ""
            try:
                self._handler.flush()
            except Exception:  # noqa: BLE001
                pass


def configure_windowless_logging(data_dir: Path | None = None) -> Path:
    """
    Guard `sys.stdout` / `sys.stderr` when running under PyInstaller `--noconsole`
    by redirecting missing streams to `%LOCALAPPDATA%\\OmniToolbox\\logs\\desktop.log`.
    """
    root = Path(data_dir) if data_dir is not None else get_desktop_data_dir()
    log_dir = root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "desktop.log"

    handler = logging.handlers.RotatingFileHandler(
        log_path,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s %(name)s: %(message)s"))

    if not any(
        isinstance(existing, logging.handlers.RotatingFileHandler)
        and Path(getattr(existing, "baseFilename", "")) == log_path
        for existing in logger.handlers
    ):
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)

    if sys.stdout is None:
        sys.stdout = _RotatingLogStream(handler, "STDOUT")
    if sys.stderr is None:
        sys.stderr = _RotatingLogStream(handler, "STDERR")

    return log_path


# ---------------------------------------------------------------------------
# 3. Single-Instance Mutex & Dynamic Port Discovery
# ---------------------------------------------------------------------------
class SingleInstanceMutex:
    """Windows named mutex guard using `CreateMutexW` (no-op on non-Windows)."""

    def __init__(self, name: str = MUTEX_NAME) -> None:
        self.name = name
        self._handle: int | None = None
        self.already_exists: bool = False

    def acquire(self) -> bool:
        """Acquire mutex; returns True if this is the first instance, False if already running."""
        if os.name != "nt":
            self.already_exists = False
            return True

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p

        handle = kernel32.CreateMutexW(None, False, self.name)
        last_error = ctypes.get_last_error()
        if not handle:
            logger.warning("CreateMutexW failed (error=%s); continuing without mutex.", last_error)
            return True

        self._handle = int(handle)
        if last_error == ERROR_ALREADY_EXISTS:
            self.already_exists = True
            return False

        self.already_exists = False
        return True

    def release(self) -> None:
        if os.name != "nt" or not self._handle:
            return
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = ctypes.c_bool
            kernel32.CloseHandle(ctypes.c_void_p(self._handle))
        except Exception:  # noqa: BLE001
            pass
        finally:
            self._handle = None


def _read_recorded_port(data_dir: Path) -> int | None:
    port_file = data_dir / RUNNING_PORT_FILENAME
    if not port_file.is_file():
        return None
    try:
        value = int(port_file.read_text(encoding="utf-8").strip())
        if 1 <= value <= 65535:
            return value
    except (OSError, ValueError):
        pass
    return None


def _write_recorded_port(data_dir: Path, port: int) -> None:
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        (data_dir / RUNNING_PORT_FILENAME).write_text(str(int(port)), encoding="utf-8")
    except OSError as exc:
        logger.warning("Could not persist running port file: %s", exc)


def _clear_recorded_port(data_dir: Path) -> None:
    try:
        (data_dir / RUNNING_PORT_FILENAME).unlink(missing_ok=True)
    except OSError:
        pass


def probe_system_status(port: int, host: str = HOST, timeout: float = 0.5) -> bool:
    """Return True if an OmniToolbox server responds 200 OK on `/api/system-status`."""
    try:
        with socket.create_connection((host, int(port)), timeout=min(timeout, 0.2)):
            pass
    except OSError:
        return False

    url = f"http://{host}:{int(port)}/api/system-status"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if getattr(resp, "status", None) != 200:
                return False
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            return isinstance(payload, dict) and payload.get("status") == "ok" and "dependencies" in payload
    except (urllib.error.URLError, OSError, ValueError):
        return False


def find_running_instance_url(
    data_dir: Path | None = None,
    ports: Iterable[int] | None = None,
    host: str = HOST,
    timeout: float = 0.5,
) -> str | None:
    """Probe localhost candidate ports and return the running OmniToolbox URL if found."""
    candidates: list[int] = []
    if data_dir is not None:
        recorded = _read_recorded_port(Path(data_dir))
        if recorded is not None:
            candidates.append(recorded)

    scan_ports = list(ports) if ports is not None else [DEFAULT_PORT, *range(FALLBACK_PORT_START, FALLBACK_PORT_END + 1)]
    for port in scan_ports:
        if port not in candidates:
            candidates.append(port)

    for port in candidates:
        if probe_system_status(port, host=host, timeout=timeout):
            return f"http://{host}:{port}/"
    return None


def is_port_available(port: int, host: str = HOST) -> bool:
    """Return True if TCP `host:port` can be bound exclusively right now."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if os.name == "nt" and exclusive is not None:
            try:
                sock.setsockopt(socket.SOL_SOCKET, exclusive, 1)
            except OSError:
                pass
        try:
            sock.bind((host, int(port)))
            return True
        except OSError:
            return False


def find_available_port(
    preferred: int = DEFAULT_PORT,
    fallback_start: int = FALLBACK_PORT_START,
    fallback_end: int = FALLBACK_PORT_END,
    host: str = HOST,
) -> int:
    """
    Pick `preferred` (default 5000) if free, else try `fallback_start..fallback_end`
    (default 5001-5020), else ask the OS for an ephemeral free localhost port.
    """
    candidates: list[int] = [int(preferred)]
    for candidate in range(int(fallback_start), int(fallback_end) + 1):
        if candidate not in candidates:
            candidates.append(candidate)

    for port in candidates:
        if is_port_available(port, host=host):
            return port

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def wait_for_server(
    port: int,
    server_thread: threading.Thread | None = None,
    host: str = HOST,
    timeout: float = 15.0,
    poll_interval: float = 0.15,
) -> bool:
    """Poll `/api/system-status` until HTTP 200 is returned or timeout expires."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server_thread is not None and not server_thread.is_alive():
            return False
        if probe_system_status(port, host=host, timeout=0.5):
            return True
        time.sleep(poll_interval)
    return False


# ---------------------------------------------------------------------------
# 4. System Tray Icon, Actions & Lifecycle
# ---------------------------------------------------------------------------
def load_tray_icon_image(logo_path: Path | None = None):
    """Load `app/static/img/Logo.png` and resize cleanly to 64x64 RGBA for Windows tray."""
    from PIL import Image

    if logo_path is None:
        from app.config import get_bundle_app_dir

        logo_path = get_bundle_app_dir() / "static" / "img" / "Logo.png"

    resampling = getattr(Image, "Resampling", Image).LANCZOS
    try:
        with Image.open(logo_path) as img:
            return img.convert("RGBA").resize((64, 64), resampling)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to load tray logo from %s: %s", logo_path, exc)
        return Image.new("RGBA", (64, 64), color=(37, 99, 235, 255))


def open_data_folder(data_dir: Path | None = None) -> None:
    """Ensure `%LOCALAPPDATA%\\OmniToolbox` exists and open it in Windows Explorer."""
    target = Path(data_dir) if data_dir is not None else get_desktop_data_dir()
    target.mkdir(parents=True, exist_ok=True)
    if hasattr(os, "startfile"):
        os.startfile(str(target))  # type: ignore[attr-defined]
    else:
        webbrowser.open(target.as_uri())


def _env_flag(name: str) -> bool:
    return (os.getenv(name) or "").strip().lower() in ("1", "true", "yes")


def _preferred_port() -> int:
    raw = (os.getenv("PORT") or "").strip()
    if raw:
        try:
            value = int(raw)
            if 1 <= value <= 65535:
                return value
        except ValueError:
            pass
    return DEFAULT_PORT


def launch_desktop() -> int:
    """Start OmniToolbox in the background and run the Windows system tray controller."""
    data_dir = get_desktop_data_dir()
    configure_windowless_logging(data_dir)

    preferred_port = _preferred_port()
    no_browser = _env_flag("OMNITOOLBOX_NO_BROWSER")
    mutex_name = (os.getenv("OMNITOOLBOX_MUTEX_NAME") or "").strip() or MUTEX_NAME

    mutex = SingleInstanceMutex(mutex_name)
    is_primary = mutex.acquire()

    if not is_primary:
        # Another instance owns the mutex; wait briefly if it is still booting, then open browser.
        running_url = None
        for _ in range(20):
            running_url = find_running_instance_url(data_dir=data_dir)
            if running_url:
                break
            time.sleep(0.15)
        target_url = running_url or f"http://{HOST}:{preferred_port}/"
        logger.info("Existing OmniToolbox instance detected; opening %s", target_url)
        if not no_browser:
            webbrowser.open(target_url)
        mutex.release()
        return 0

    try:
        # Also detect an already-running dev server (`python run.py`) on localhost.
        existing_url = find_running_instance_url(data_dir=data_dir, ports=[preferred_port])
        if existing_url:
            logger.info("Detected running OmniToolbox server at %s; opening browser.", existing_url)
            if not no_browser:
                webbrowser.open(existing_url)
            return 0

        port = find_available_port(preferred_port, FALLBACK_PORT_START, FALLBACK_PORT_END, host=HOST)
        base_url = f"http://{HOST}:{port}/"
        status_url = f"http://{HOST}:{port}/api/system-status"

        from werkzeug.serving import make_server
        import pystray

        from app import create_app

        flask_app = create_app()
        server = make_server(HOST, port, flask_app, threaded=True)
        server_thread = threading.Thread(target=server.serve_forever, name="omni-werkzeug", daemon=True)
        server_thread.start()

        if wait_for_server(port, server_thread=server_thread, host=HOST, timeout=15.0):
            _write_recorded_port(data_dir, port)
            logger.info("OmniToolbox desktop server ready at %s", base_url)
            if not no_browser:
                webbrowser.open(base_url)
        else:
            logger.error("OmniToolbox server did not become ready on %s within timeout.", base_url)
            try:
                server.shutdown()
                server.server_close()
            except Exception:  # noqa: BLE001
                pass
            return 1

        shutting_down = threading.Event()

        def _on_open_app(_icon, _item) -> None:
            webbrowser.open(base_url)

        def _on_open_status(_icon, _item) -> None:
            webbrowser.open(status_url)

        def _on_open_data_dir(_icon, _item) -> None:
            try:
                open_data_folder(data_dir)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to open data folder %s: %s", data_dir, exc)

        def _on_quit(icon, _item) -> None:
            if shutting_down.is_set():
                return
            shutting_down.set()
            logger.info("Shutting down OmniToolbox desktop server on port %s...", port)
            _clear_recorded_port(data_dir)
            try:
                server.shutdown()
                server.server_close()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Error while shutting down HTTP server: %s", exc)
            icon.stop()

        menu = pystray.Menu(
            pystray.MenuItem("Buka OmniToolbox", _on_open_app, default=True),
            pystray.MenuItem("Cek Engine Status", _on_open_status),
            pystray.MenuItem("Buka Folder Data", _on_open_data_dir),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Keluar", _on_quit),
        )

        tray_icon = pystray.Icon(
            name="OmniToolbox",
            icon=load_tray_icon_image(),
            title=f"OmniToolbox ({HOST}:{port})",
            menu=menu,
        )

        try:
            tray_icon.run()
        except Exception:
            logger.exception("System tray loop terminated unexpectedly.")
            raise
        finally:
            if not shutting_down.is_set():
                shutting_down.set()
                _clear_recorded_port(data_dir)
                try:
                    server.shutdown()
                    server.server_close()
                except Exception:  # noqa: BLE001
                    pass
        return 0
    finally:
        _clear_recorded_port(data_dir)
        mutex.release()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--office-worker":
        worker_code = dispatch_office_worker(sys.argv)
        sys.exit(0 if worker_code is None else worker_code)
    sys.exit(launch_desktop())
