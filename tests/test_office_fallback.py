import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.services import office_service, pdf_service, system_status_service


def test_find_libreoffice_prefers_soffice_then_libreoffice(monkeypatch):
    def fake_which_soffice(name):
        return "/usr/bin/soffice" if name == "soffice" else "/usr/bin/libreoffice"

    monkeypatch.setattr(office_service.shutil, "which", fake_which_soffice)
    assert office_service.find_libreoffice() == "/usr/bin/soffice"

    def fake_which_lo(name):
        return "/usr/bin/libreoffice" if name == "libreoffice" else None

    monkeypatch.setattr(office_service.shutil, "which", fake_which_lo)
    assert office_service.find_libreoffice() == "/usr/bin/libreoffice"

    monkeypatch.setattr(office_service.shutil, "which", lambda _name: None)
    assert office_service.find_libreoffice() is None


def test_check_office_apps_linux_reports_libreoffice(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(office_service.shutil, "which", lambda name: "/usr/bin/soffice" if name == "soffice" else None)

    status = office_service.check_office_apps()
    assert status["pywin32"] is False
    assert status["libreoffice"] == "/usr/bin/soffice"
    assert status["engine"] == "libreoffice"
    assert status["word"] is True
    assert status["excel"] is True
    assert status["powerpoint"] is True
    assert status["available"] is True
    assert pdf_service.is_word_via_com_available() is True


def test_check_office_apps_linux_missing_soffice(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(office_service.shutil, "which", lambda _name: None)

    status = office_service.check_office_apps()
    assert status["pywin32"] is False
    assert status["libreoffice"] is None
    assert status["engine"] is None
    assert status["word"] is False
    assert status["excel"] is False
    assert status["powerpoint"] is False
    assert status["available"] is False
    assert pdf_service.is_word_via_com_available() is False


@pytest.mark.parametrize(
    "kind,ext",
    [
        ("word", ".docx"),
        ("excel", ".xlsx"),
        ("excel", ".xls"),
        ("ppt", ".pptx"),
        ("ppt", ".ppt"),
    ],
)
def test_run_office_com_linux_invokes_soffice_headless(monkeypatch, tmp_path: Path, kind: str, ext: str):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(office_service.shutil, "which", lambda name: "/usr/bin/soffice" if name == "soffice" else None)

    src = tmp_path / f"sample{ext}"
    src.write_bytes(b"fake-office-bytes")
    out_dir = tmp_path / "out"
    dst = out_dir / "sample.pdf"

    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        expected_pdf = Path(cmd[cmd.index("--outdir") + 1]) / f"{Path(cmd[-1]).stem}.pdf"
        expected_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(office_service.subprocess, "run", fake_run)

    ok, err = office_service.run_office_com(kind, src, dst, timeout=45)
    assert ok is True
    assert err is None
    assert dst.exists() and dst.stat().st_size > 0

    assert captured["cmd"] == [
        "/usr/bin/soffice",
        "--headless",
        "--nologo",
        "--nofirststartwizard",
        "--convert-to",
        "pdf",
        "--outdir",
        str(out_dir.resolve()),
        str(src.resolve()),
    ]
    assert captured["kwargs"]["shell"] is False
    assert captured["kwargs"]["timeout"] == 45
    assert captured["kwargs"]["check"] is True


def test_run_office_com_linux_sanitizes_unsafe_filename(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(office_service.shutil, "which", lambda name: "/usr/bin/soffice" if name == "soffice" else None)

    src = tmp_path / "-weird file name$(whoami).docx"
    src.write_bytes(b"fake-docx")
    out_dir = tmp_path / "out"
    dst = out_dir / "desired.pdf"

    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        target = Path(cmd[-1])
        assert not target.name.startswith("-")
        assert " " not in target.name
        assert "$" not in target.name
        produced = Path(cmd[cmd.index("--outdir") + 1]) / f"{target.stem}.pdf"
        produced.write_bytes(b"%PDF-1.4\n%%EOF\n")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(office_service.subprocess, "run", fake_run)

    ok, err = office_service.run_office_com("word", src, dst, timeout=30)
    assert ok is True
    assert err is None
    assert dst.exists() and dst.stat().st_size > 0
    assert Path(captured["cmd"][-1]).parent != src.parent


def test_run_office_com_linux_handles_timeout_and_errors(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(sys, "platform", "linux")
    src = tmp_path / "doc.docx"
    src.write_bytes(b"fake")
    dst = tmp_path / "out" / "doc.pdf"

    # Missing soffice
    monkeypatch.setattr(office_service.shutil, "which", lambda _name: None)
    ok, err = office_service.run_office_com("word", src, dst, timeout=10)
    assert ok is False and err

    # Timeout
    monkeypatch.setattr(office_service.shutil, "which", lambda name: "/usr/bin/soffice" if name == "soffice" else None)

    def raise_timeout(cmd, **_kwargs):
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=10)

    monkeypatch.setattr(office_service.subprocess, "run", raise_timeout)
    ok, err = office_service.run_office_com("word", src, dst, timeout=10)
    assert ok is False and "10" in err
    assert not dst.exists()

    # CalledProcessError
    def raise_called_process(cmd, **_kwargs):
        raise subprocess.CalledProcessError(returncode=1, cmd=cmd, stderr="corrupt file")

    monkeypatch.setattr(office_service.subprocess, "run", raise_called_process)
    ok, err = office_service.run_office_com("excel", src, dst, timeout=10)
    assert ok is False and "Excel" in err
    assert not dst.exists()

    # Succeeds exit code 0 but produces no PDF
    monkeypatch.setattr(
        office_service.subprocess,
        "run",
        lambda cmd, **_kwargs: subprocess.CompletedProcess(cmd, 0, stdout="", stderr=""),
    )
    ok, err = office_service.run_office_com("ppt", src, dst, timeout=10)
    assert ok is False and "Ppt" in err


def test_run_office_com_win32_still_uses_com_worker(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(sys, "platform", "win32")
    src = tmp_path / "doc.docx"
    src.write_bytes(b"fake")
    dst = tmp_path / "out" / "doc.pdf"
    dst.parent.mkdir(parents=True, exist_ok=True)

    captured = {}

    def fake_popen(cmd, **_kwargs):
        captured["cmd"] = cmd
        dst.write_bytes(b"%PDF-1.4\n%%EOF\n")
        proc = MagicMock()
        proc.returncode = 0
        proc.communicate.return_value = ("OFFICE_PID:1234\n", "")
        return proc

    monkeypatch.setattr(office_service.subprocess, "Popen", fake_popen)

    ok, err = office_service.run_office_com("word", src, dst, timeout=30)
    assert ok is True
    assert err is None
    assert "app.services._office_worker" in captured["cmd"]


def test_system_status_reports_libreoffice_on_linux(app, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(
        office_service.shutil,
        "which",
        lambda name: "/usr/bin/soffice" if name == "soffice" else None,
    )

    payload = system_status_service.get_system_status(app.config, force_refresh=True)
    deps = payload["dependencies"]
    assert deps["ms_office"]["available"] is True
    assert deps["ms_office"]["engine"] == "libreoffice"
    assert deps["ms_office"]["libreoffice"] == "/usr/bin/soffice"
    assert deps["ms_office"]["word"] is True
    assert deps["ms_office"]["excel"] is True
    assert deps["ms_office"]["powerpoint"] is True
    assert deps["libreoffice"] == {"available": True, "path": "/usr/bin/soffice"}
