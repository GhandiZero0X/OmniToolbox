import io
import os
import re
import stat
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from werkzeug.middleware.proxy_fix import ProxyFix

from app import create_app
from app.config import Config
from app.services.archive_service import extract_archive, extract_archives_to_zip
from app.services.social_service import SocialError, scrape_twitter
from app.utils.validators import (
    INSTAGRAM_HOSTS,
    TELEGRAM_HOSTS,
    TIKTOK_HOSTS,
    TWITTER_HOSTS,
    YOUTUBE_HOSTS,
    is_archive_file,
    is_excel_file,
    is_image_file,
    is_pdf_file,
    is_ppt_file,
    is_word_file,
    validate_social_url,
)


# ---------------------------------------------------------------------------
# 1. Social URL validation & CLI flag / SSRF injection prevention
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "url,allowed_hosts",
    [
        ("--exec=calc.exe#instagram.com", INSTAGRAM_HOSTS),
        ("-d https://www.instagram.com/reel/abc/", INSTAGRAM_HOSTS),
        ("file:///etc/passwd", YOUTUBE_HOSTS),
        ("javascript:alert(1)//youtube.com", YOUTUBE_HOSTS),
        ("http://127.0.0.1/?youtube.com", YOUTUBE_HOSTS),
        ("http://169.254.169.254/latest/meta-data/?x.com", TWITTER_HOSTS),
        ("http://localhost/video/1?tiktok.com", TIKTOK_HOSTS),
        ("https://evil.example.com/instagram.com/reel/1", INSTAGRAM_HOSTS),
        ("https://not-telegram.example.org/channel", TELEGRAM_HOSTS),
        ("https://instagram.com/reel/1\n--cookies=/etc/shadow", INSTAGRAM_HOSTS),
        ("https://youtube.com/watch?v=123 --exec=cmd", YOUTUBE_HOSTS),
        ("", INSTAGRAM_HOSTS),
    ],
)
def test_validate_social_url_rejects_malicious_inputs(url, allowed_hosts):
    cleaned, err = validate_social_url(url, allowed_hosts)
    assert cleaned is None
    assert err


@pytest.mark.parametrize(
    "url,allowed_hosts",
    [
        ("https://www.instagram.com/reel/ABC123/", INSTAGRAM_HOSTS),
        ("https://youtu.be/dQw4w9WgXcQ", YOUTUBE_HOSTS),
        ("https://www.tiktok.com/@user/video/1234567890", TIKTOK_HOSTS),
        ("https://x.com/example/status/1234567890", TWITTER_HOSTS),
        ("https://t.me/example_channel/42", TELEGRAM_HOSTS),
    ],
)
def test_validate_social_url_accepts_valid_links(url, allowed_hosts):
    cleaned, err = validate_social_url(url, allowed_hosts)
    assert err is None
    assert cleaned == url


def test_scrape_twitter_rejects_unsafe_username_and_empty_query(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.social_service.shutil.which", lambda _name: "gallery-dl")

    with pytest.raises(SocialError) as exc_info:
        scrape_twitter("@bad/user;rm -rf /", 10, tmp_path / "out1")
    assert exc_info.value.status_code == 400
    assert exc_info.value.code == "invalid_query"

    with pytest.raises(SocialError) as exc_info2:
        scrape_twitter("   ", 10, tmp_path / "out2")
    assert exc_info2.value.status_code == 400


def test_scrape_twitter_encodes_query_and_uses_separator(tmp_path, monkeypatch):
    captured = {}

    def fake_which(_name):
        return "gallery-dl"

    class DummyProc:
        returncode = 1
        stderr = ""

    def fake_run(cmd, **_kwargs):
        captured["cmd"] = cmd
        return DummyProc()

    monkeypatch.setattr("app.services.social_service.shutil.which", fake_which)
    monkeypatch.setattr("app.services.social_service.subprocess.run", fake_run)

    with pytest.raises(SocialError):
        scrape_twitter("--exec=whoami #AI", 10, tmp_path / "out")

    cmd = captured["cmd"]
    sep_idx = cmd.index("--")
    target = cmd[sep_idx + 1]
    assert target.startswith("https://twitter.com/search?q=")
    assert not target.startswith("-")
    assert "%3Dwhoami%20%23AI" in target
    assert " " not in target
    assert "#" not in target


# ---------------------------------------------------------------------------
# 2. Archive extraction: Zip Slip, absolute paths, symlinks, Zip Bomb
# ---------------------------------------------------------------------------
def test_extract_zip_blocks_zip_slip(tmp_path):
    zip_path = tmp_path / "slip.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("../evil.txt", b"owned")

    with pytest.raises(ValueError, match="path traversal|tidak aman"):
        extract_archive(zip_path, tmp_path / "extract")

    assert not (tmp_path / "evil.txt").exists()


def test_extract_zip_blocks_absolute_and_drive_paths(tmp_path):
    abs_zip = tmp_path / "abs.zip"
    with zipfile.ZipFile(abs_zip, "w") as zf:
        zf.writestr("/etc/passwd", b"x")
    with pytest.raises(ValueError, match="absolut|tidak aman"):
        extract_archive(abs_zip, tmp_path / "extract_abs")

    drv_zip = tmp_path / "drv.zip"
    with zipfile.ZipFile(drv_zip, "w") as zf:
        zf.writestr("C:/Windows/win.ini", b"x")
    with pytest.raises(ValueError, match="drive|tidak aman"):
        extract_archive(drv_zip, tmp_path / "extract_drv")


def test_extract_zip_blocks_symlink_member(tmp_path):
    sym_zip = tmp_path / "symlink.zip"
    with zipfile.ZipFile(sym_zip, "w") as zf:
        info = zipfile.ZipInfo("link.txt")
        info.create_system = 3  # Unix
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/hosts")

    with pytest.raises(ValueError, match="symlink"):
        extract_archive(sym_zip, tmp_path / "extract_sym")


def test_extract_zip_blocks_zip_bomb_limits(tmp_path):
    bomb_zip = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.bin", b"A" * (2 * 1024 * 1024))

    with pytest.raises(ValueError, match="batas"):
        extract_archive(bomb_zip, tmp_path / "ext_size", max_bytes=512 * 1024, max_files=10)

    many_zip = tmp_path / "many.zip"
    with zipfile.ZipFile(many_zip, "w") as zf:
        for i in range(6):
            zf.writestr(f"f_{i}.txt", b"ok")

    with pytest.raises(ValueError, match="Jumlah file"):
        extract_archive(many_zip, tmp_path / "ext_count", max_bytes=1024 * 1024, max_files=3)


def test_extract_archives_to_zip_skips_symlinks_during_repack(tmp_path, monkeypatch):
    src_zip = tmp_path / "safe.zip"
    with zipfile.ZipFile(src_zip, "w") as zf:
        zf.writestr("inside.txt", b"safe-content")

    real_is_symlink = Path.is_symlink

    def fake_is_symlink(self):
        if self.name == "inside.txt":
            return True
        return real_is_symlink(self)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)

    out_dir = tmp_path / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    entries = [{"path": src_zip, "original_name": "safe.zip"}]
    outcome = extract_archives_to_zip(entries, out_dir, tmp_path / "work")
    assert outcome["count"] == 1
    out_zip = out_dir / "safe_extracted.zip"
    with zipfile.ZipFile(out_zip, "r") as zf:
        assert "inside.txt" not in zf.namelist()


# ---------------------------------------------------------------------------
# 3. Magic-byte upload validation
# ---------------------------------------------------------------------------
def test_magic_byte_validators_reject_spoofed_text_files(tmp_path):
    fake_png = tmp_path / "fake.png"
    fake_png.write_bytes(b"not a real image")
    assert not is_image_file(fake_png)

    fake_pdf = tmp_path / "fake.pdf"
    fake_pdf.write_bytes(b"plain text masquerading as pdf")
    assert not is_pdf_file(fake_pdf)

    fake_zip = tmp_path / "fake.zip"
    fake_zip.write_bytes(b"not a zip archive")
    assert not is_archive_file(fake_zip)

    fake_docx = tmp_path / "fake.docx"
    with zipfile.ZipFile(fake_docx, "w") as zf:
        zf.writestr("hello.txt", b"valid zip but not OOXML docx")
    assert not is_word_file(fake_docx)
    assert not is_excel_file(fake_docx)
    assert not is_ppt_file(fake_docx)


def test_magic_byte_validators_accept_real_files(tmp_path):
    real_png = tmp_path / "real.png"
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color=(37, 99, 235)).save(buf, format="PNG")
    real_png.write_bytes(buf.getvalue())
    assert is_image_file(real_png)

    real_pdf = tmp_path / "real.pdf"
    real_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    assert is_pdf_file(real_pdf)

    real_zip = tmp_path / "real.zip"
    with zipfile.ZipFile(real_zip, "w") as zf:
        zf.writestr("a.txt", b"abc")
    assert is_archive_file(real_zip)

    real_docx = tmp_path / "real.docx"
    with zipfile.ZipFile(real_docx, "w") as zf:
        zf.writestr("[Content_Types].xml", b"<Types/>")
        zf.writestr("word/document.xml", b"<document/>")
    assert is_word_file(real_docx)


# ---------------------------------------------------------------------------
# 4. CSRF, security headers, CSP nonce, ProxyFix & production SECRET_KEY guard
# ---------------------------------------------------------------------------
def test_csrf_enforced_on_post_endpoints(client, csrf_headers):
    no_csrf = client.post("/image/convert/process", data={"target_format": "jpg"})
    assert no_csrf.status_code == 403
    body = no_csrf.get_json()
    assert body["status"] == "error"
    assert body["code"] == "csrf_error"
    assert body["message"]

    with_csrf = client.post("/image/convert/process", headers=csrf_headers, data={"target_format": "jpg"})
    # Passes CSRF; fails only because no files were uploaded (400)
    assert with_csrf.status_code == 400
    assert with_csrf.get_json()["code"] == "bad_request"


def test_security_headers_and_csp_nonce_match_template(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

    csp = resp.headers.get("Content-Security-Policy", "")
    assert "img-src 'self' data: blob:" in csp
    assert "media-src 'self' blob:" in csp
    assert "connect-src 'self'" in csp
    assert "https://cdn.jsdelivr.net" in csp
    assert "object-src 'none'" in csp

    m_header = re.search(r"'nonce-([^']+)'", csp)
    assert m_header, f"Expected CSP nonce in script-src: {csp}"
    nonce = m_header.group(1)
    assert f'<script nonce="{nonce}">' in resp.get_data(as_text=True)

    # Confirm script-src does not fall back to blanket unsafe-inline
    m_script = re.search(r"script-src\s+([^;]+)", csp)
    assert m_script and "'unsafe-inline'" not in m_script.group(1)


@pytest.mark.parametrize("bad_secret", ["", "   ", "dev-secret-change-me", "change-this-to-a-random-string"])
def test_production_rejects_default_or_empty_secret_key(tmp_path, bad_secret):
    class ProdBadConfig(Config):
        TESTING = False
        FLASK_ENV = "production"
        SECRET_KEY = bad_secret
        UPLOAD_FOLDER = tmp_path / "u"
        OUTPUT_FOLDER = tmp_path / "o"

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(ProdBadConfig)


def test_proxy_fix_disabled_by_default_and_enabled_when_configured(tmp_path):
    class NoProxyConfig(Config):
        TESTING = True
        FLASK_ENV = "testing"
        SECRET_KEY = "test-key"
        UPLOAD_FOLDER = tmp_path / "u1"
        OUTPUT_FOLDER = tmp_path / "o1"
        TRUST_PROXY_HOPS = 0

    class ProxyConfig(Config):
        TESTING = True
        FLASK_ENV = "testing"
        SECRET_KEY = "test-key"
        UPLOAD_FOLDER = tmp_path / "u2"
        OUTPUT_FOLDER = tmp_path / "o2"
        TRUST_PROXY_HOPS = 1

    app_no_proxy = create_app(NoProxyConfig)
    assert not isinstance(app_no_proxy.wsgi_app, ProxyFix)

    app_proxy = create_app(ProxyConfig)
    assert isinstance(app_proxy.wsgi_app, ProxyFix)
