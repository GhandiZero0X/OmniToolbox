import socket
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import desktop_launcher
from app import create_app
from app.config import (
    Config,
    get_base_dir,
    get_bundle_app_dir,
    load_or_create_secret_key,
    resolve_runtime_paths,
)
from app.services import _office_worker, office_service, social_service, telegram_service
from app.utils import i18n


def _shutdown_app_managers(flask_app) -> None:
    stop_event = flask_app.extensions.get("cleanup_stop_event")
    if stop_event is not None:
        stop_event.set()
    for key in ("job_manager", "io_job_manager", "ai_job_manager"):
        mgr = flask_app.extensions.get(key)
        if mgr is not None:
            mgr.shutdown()


# ---------------------------------------------------------------------------
# 1. Frozen-Mode Path Resolution & Persistent Secret Key
# ---------------------------------------------------------------------------
def test_frozen_path_resolution_uses_meipass_and_localappdata(monkeypatch, tmp_path: Path):
    fake_meipass = tmp_path / "meipass_bundle"
    fake_localappdata = tmp_path / "LocalAppData"

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(fake_localappdata))

    paths = resolve_runtime_paths()
    expected_data_dir = fake_localappdata / "OmniToolbox"
    expected_bundle_app = fake_meipass / "app"

    assert get_bundle_app_dir() == expected_bundle_app
    assert get_base_dir() == expected_data_dir
    assert paths["TEMPLATE_FOLDER"] == expected_bundle_app / "templates"
    assert paths["STATIC_FOLDER"] == expected_bundle_app / "static"
    assert paths["TRANSLATIONS_FOLDER"] == expected_bundle_app / "translations"
    assert paths["BASE_DIR"] == expected_data_dir
    assert paths["UPLOAD_FOLDER"] == expected_data_dir / "uploads"
    assert paths["OUTPUT_FOLDER"] == expected_data_dir / "outputs"
    assert paths["SESSION_FOLDER"] == expected_data_dir / "session"
    assert paths["TOOLS_FOLDER"] == expected_data_dir / "tools"
    assert paths["ENV_FILE"] == expected_data_dir / ".env"
    assert paths["SECRET_KEY_FILE"] == expected_data_dir / ".secret_key"

    # i18n, cookies, and telegram session resolve to bundle/user-data in frozen mode
    assert i18n._get_translations_dir() == expected_bundle_app / "translations"
    assert telegram_service.get_session_file() == expected_data_dir / "session" / "telegram_session"

    expected_data_dir.mkdir(parents=True, exist_ok=True)
    cookie_file = expected_data_dir / "cookies.txt"
    cookie_file.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    assert social_service.get_cookie_file("instagram") == cookie_file.resolve()


def test_create_app_frozen_creates_dirs_and_persists_secret_key(monkeypatch, tmp_path: Path):
    fake_meipass = tmp_path / "bundle"
    fake_localappdata = tmp_path / "LocalAppData"
    (fake_meipass / "app" / "templates").mkdir(parents=True, exist_ok=True)
    (fake_meipass / "app" / "static").mkdir(parents=True, exist_ok=True)
    (fake_meipass / "app" / "translations").mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(fake_localappdata))
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)

    app1 = create_app(Config)
    try:
        data_dir = fake_localappdata / "OmniToolbox"
        assert Path(app1.template_folder) == fake_meipass / "app" / "templates"
        assert Path(app1.static_folder) == fake_meipass / "app" / "static"
        assert Path(app1.config["BASE_DIR"]) == data_dir
        assert Path(app1.config["UPLOAD_FOLDER"]) == data_dir / "uploads"
        assert Path(app1.config["OUTPUT_FOLDER"]) == data_dir / "outputs"
        assert Path(app1.config["SESSION_FOLDER"]) == data_dir / "session"
        assert Path(app1.config["TOOLS_FOLDER"]) == data_dir / "tools"

        for subdir in ("uploads", "outputs", "session", "tools"):
            assert (data_dir / subdir).is_dir()

        secret_file = data_dir / ".secret_key"
        assert secret_file.is_file()
        persisted_secret = secret_file.read_text(encoding="utf-8").strip()
        assert len(persisted_secret) >= 32
        assert app1.config["SECRET_KEY"] == persisted_secret
        assert app1.config["FLASK_ENV"] == "production"
    finally:
        _shutdown_app_managers(app1)

    # Second launch must reuse the exact same persisted secret key
    app2 = create_app(Config)
    try:
        assert app2.config["SECRET_KEY"] == persisted_secret
    finally:
        _shutdown_app_managers(app2)


def test_create_app_frozen_loads_user_env_file(monkeypatch, tmp_path: Path):
    fake_meipass = tmp_path / "bundle"
    fake_localappdata = tmp_path / "LocalAppData"
    (fake_meipass / "app" / "templates").mkdir(parents=True, exist_ok=True)
    (fake_meipass / "app" / "static").mkdir(parents=True, exist_ok=True)
    data_dir = fake_localappdata / "OmniToolbox"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / ".env").write_text(
        "SECRET_KEY=custom-frozen-env-secret-key-999\nTELEGRAM_API_ID=123456\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(fake_localappdata))
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("TELEGRAM_API_ID", raising=False)

    app_inst = create_app(Config)
    try:
        assert app_inst.config["SECRET_KEY"] == "custom-frozen-env-secret-key-999"
        assert app_inst.config["TELEGRAM_API_ID"] == "123456"
        assert not (data_dir / ".secret_key").exists()
    finally:
        _shutdown_app_managers(app_inst)


def test_load_or_create_secret_key_ignores_placeholder_env(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("SECRET_KEY", "dev-secret-change-me")
    key = load_or_create_secret_key(tmp_path)
    assert key != "dev-secret-change-me"
    assert len(key) >= 32
    assert (tmp_path / ".secret_key").read_text(encoding="utf-8").strip() == key


# ---------------------------------------------------------------------------
# 2. Frozen Office COM Subprocess Worker Command Safety
# ---------------------------------------------------------------------------
def test_office_service_uses_office_worker_flag_when_frozen(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "OmniToolbox.exe"))

    src = tmp_path / "report.docx"
    src.write_bytes(b"fake-docx")
    dst = tmp_path / "out" / "report.pdf"
    dst.parent.mkdir(parents=True, exist_ok=True)

    cmd = office_service.build_office_worker_cmd("word", src.resolve(), dst.resolve())
    assert cmd == [
        str(tmp_path / "OmniToolbox.exe"),
        "--office-worker",
        "word",
        str(src.resolve()),
        str(dst.resolve()),
    ]
    assert "-m" not in cmd
    assert "app.services._office_worker" not in cmd

    captured = {}

    def fake_popen(popen_cmd, **kwargs):
        captured["cmd"] = popen_cmd
        captured["cwd"] = kwargs.get("cwd")
        dst.write_bytes(b"%PDF-1.4\n%%EOF\n")
        proc = MagicMock()
        proc.returncode = 0
        proc.communicate.return_value = ("OFFICE_PID:4321\n", "")
        return proc

    monkeypatch.setattr(office_service.subprocess, "Popen", fake_popen)

    ok, err = office_service.run_office_com("word", src, dst, timeout=30)
    assert ok is True
    assert err is None
    assert captured["cmd"][0] == str(tmp_path / "OmniToolbox.exe")
    assert captured["cmd"][1] == "--office-worker"
    assert captured["cmd"][2] == "word"


# ---------------------------------------------------------------------------
# 3. Desktop Launcher: Port Finder, CLI Dispatch, Logging Guard & Single-Instance
# ---------------------------------------------------------------------------
def test_find_available_port_prefers_free_and_falls_back(tmp_path: Path):
    # Bind an ephemeral socket to simulate an occupied preferred port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s1:
        s1.bind(("127.0.0.1", 0))
        s1.listen(1)
        busy_port = s1.getsockname()[1]

        chosen = desktop_launcher.find_available_port(
            preferred=busy_port,
            fallback_start=busy_port + 1,
            fallback_end=busy_port + 5,
            host="127.0.0.1",
        )
        assert chosen != busy_port
        assert chosen > 0


def test_find_available_port_uses_ephemeral_when_all_candidates_busy(monkeypatch):
    monkeypatch.setattr(desktop_launcher, "is_port_available", lambda _port, host="127.0.0.1": False)
    ephemeral = desktop_launcher.find_available_port(
        preferred=5000,
        fallback_start=5001,
        fallback_end=5005,
        host="127.0.0.1",
    )
    assert isinstance(ephemeral, int)
    assert ephemeral > 0
    assert ephemeral not in range(5000, 5006)


def test_dispatch_office_worker_cli_delegates_and_restores_argv(monkeypatch):
    # Non-worker invocation returns None
    assert desktop_launcher.dispatch_office_worker(["OmniToolbox.exe"]) is None
    assert desktop_launcher.dispatch_office_worker(["OmniToolbox.exe", "--other"]) is None

    seen = {}

    def fake_worker_main():
        seen["argv"] = list(sys.argv)
        return 0

    monkeypatch.setattr(_office_worker, "main", fake_worker_main)
    orig_argv = list(sys.argv)

    exit_code = desktop_launcher.dispatch_office_worker(
        ["OmniToolbox.exe", "--office-worker", "excel", "C:\\in.xlsx", "C:\\out.pdf"]
    )
    assert exit_code == 0
    assert seen["argv"] == ["OmniToolbox.exe", "excel", "C:\\in.xlsx", "C:\\out.pdf"]
    assert sys.argv == orig_argv


def test_office_worker_main_accepts_optional_flag_and_validates_args(capsys):
    assert _office_worker.main(["--office-worker", "unknown_kind", "in.docx", "out.pdf"]) == 2
    assert "Unknown kind" in capsys.readouterr().err
    assert _office_worker.main(["--office-worker", "word"]) == 2


def test_windowless_logging_guards_none_stdout_and_stderr(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)

    before_handlers = list(desktop_launcher.logger.handlers)
    log_path = desktop_launcher.configure_windowless_logging(tmp_path)
    try:
        assert log_path == tmp_path / "logs" / "desktop.log"
        assert sys.stdout is not None
        assert sys.stderr is not None

        print("hello from windowless stdout")
        print("warning from windowless stderr", file=sys.stderr)
        sys.stdout.flush()
        sys.stderr.flush()

        content = log_path.read_text(encoding="utf-8")
        assert "hello from windowless stdout" in content
        assert "warning from windowless stderr" in content
    finally:
        for handler in list(desktop_launcher.logger.handlers):
            if handler not in before_handlers:
                desktop_launcher.logger.removeHandler(handler)
                handler.close()


def test_load_tray_icon_image_returns_64x64_rgba():
    icon_img = desktop_launcher.load_tray_icon_image()
    assert icon_img.size == (64, 64)
    assert icon_img.mode == "RGBA"


def test_launch_desktop_opens_existing_instance_and_exits(monkeypatch, tmp_path: Path):
    opened_urls: list[str] = []
    before_handlers = list(desktop_launcher.logger.handlers)

    monkeypatch.setattr(desktop_launcher, "get_desktop_data_dir", lambda: tmp_path)
    monkeypatch.setattr(desktop_launcher.SingleInstanceMutex, "acquire", lambda self: False)
    monkeypatch.setattr(desktop_launcher.SingleInstanceMutex, "release", lambda self: None)
    monkeypatch.setattr(
        desktop_launcher,
        "find_running_instance_url",
        lambda **_kwargs: "http://127.0.0.1:5003/",
    )
    monkeypatch.setattr(desktop_launcher.webbrowser, "open", lambda url: opened_urls.append(url) or True)

    try:
        code = desktop_launcher.launch_desktop()
        assert code == 0
        assert opened_urls == ["http://127.0.0.1:5003/"]
    finally:
        for handler in list(desktop_launcher.logger.handlers):
            if handler not in before_handlers:
                desktop_launcher.logger.removeHandler(handler)
                handler.close()
