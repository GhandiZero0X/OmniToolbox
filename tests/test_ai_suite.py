import io
import os
import re
import subprocess
import time
from pathlib import Path

import pymupdf
import pytest
from PIL import Image
from pypdf import PdfReader

from app import create_app
from app.config import Config
from app.utils.file_utils import JOB_META_FILENAME

_FAKE_MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"


def _make_png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 32), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _make_pdf(pages: int = 2) -> bytes:
    with pymupdf.open() as doc:
        for i in range(pages):
            p = doc.new_page(width=400, height=300)
            p.insert_text((40, 80), f"Scan page {i + 1}", fontsize=14)
        return doc.tobytes()


def _poll_until_done(client, status_url: str, timeout: float = 8.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = client.get(status_url)
        assert resp.status_code == 200
        data = resp.get_json()
        if data.get("state") == "done":
            return data
        time.sleep(0.03)
    pytest.fail(f"Async AI job did not finish within {timeout}s")


# ---------------------------------------------------------------------------
# 1. Clean boot when optional AI deps are absent + GET routes + system-status
# ---------------------------------------------------------------------------
def test_app_boots_cleanly_without_optional_ai_libs(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.whisper_service.is_whisper_available", lambda: False)
    monkeypatch.setattr("app.services.ocr_service.is_pytesseract_available", lambda: False)
    monkeypatch.setattr("app.services.ocr_service.find_tesseract", lambda _cfg="": None)

    class IsolatedCfg(Config):
        TESTING = True
        FLASK_ENV = "testing"
        SECRET_KEY = "test-ai-boot-secret"
        UPLOAD_FOLDER = tmp_path / "up"
        OUTPUT_FOLDER = tmp_path / "out"

    test_app = create_app(IsolatedCfg)
    try:
        c = test_app.test_client()
        assert c.get("/ai/transcribe").status_code == 200
        assert c.get("/ai/ocr").status_code == 200

        st = c.get("/api/system-status?refresh=1").get_json()["dependencies"]
        assert st["whisper"]["available"] is False
        assert st["whisper"]["ready"] is False
        assert st["ocr"]["available"] is False
        assert st["ocr"]["pytesseract"] is False
        assert st["ocr"]["tesseract_bin"] is False
        assert st["ocr"]["languages"] == []
    finally:
        for key in ("job_manager", "io_job_manager", "ai_job_manager"):
            test_app.extensions[key].shutdown()


@pytest.mark.parametrize(
    "path,markers",
    [
        ("/ai/transcribe", ['name="model_size"', 'name="language"', 'name="output_formats"', 'name="burn_subtitles"', "js/ai_transcribe.js"]),
        ("/ai/ocr", ['name="language"', 'name="output_mode"', 'name="text_format"', 'name="dpi"', "js/ai_ocr.js"]),
    ],
)
def test_ai_pages_comply_with_strict_csp(client, path, markers):
    resp = client.get(path)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    main_match = re.search(r"<main\b[^>]*>(.*?)</main>", html, flags=re.S | re.I)
    assert main_match
    main_html = main_match.group(1)
    assert not re.search(r"\sstyle\s*=", main_html, flags=re.I)
    assert not re.search(r"<script\b", main_html, flags=re.I)
    for m in markers:
        assert m in html


# ---------------------------------------------------------------------------
# 2. 503 dependency_missing & 400 param validation
# ---------------------------------------------------------------------------
def test_ai_endpoints_return_503_when_dependencies_missing(client, csrf_headers, monkeypatch):
    monkeypatch.setattr("app.services.whisper_service.is_whisper_available", lambda: False)
    r1 = client.post(
        "/ai/transcribe/process",
        headers=csrf_headers,
        data={"files": (io.BytesIO(_FAKE_MP4), "clip.mp4")},
        content_type="multipart/form-data",
    )
    assert r1.status_code == 503
    assert r1.get_json()["code"] == "dependency_missing"

    monkeypatch.setattr("app.services.ocr_service.is_pytesseract_available", lambda: False)
    r2 = client.post(
        "/ai/ocr/process",
        headers=csrf_headers,
        data={"files": (io.BytesIO(_make_png()), "scan.png")},
        content_type="multipart/form-data",
    )
    assert r2.status_code == 503
    assert r2.get_json()["code"] == "dependency_missing"


def test_ai_endpoints_reject_invalid_model_and_language(client, csrf_headers, monkeypatch):
    monkeypatch.setattr("app.services.whisper_service.is_whisper_available", lambda: True)
    monkeypatch.setattr("app.services.video_service.find_ffmpeg", lambda _cfg="": "ffmpeg")

    bad_model = client.post(
        "/ai/transcribe/process",
        headers=csrf_headers,
        data={"model_size": "large-v3-evil", "files": (io.BytesIO(_FAKE_MP4), "clip.mp4")},
        content_type="multipart/form-data",
    )
    assert bad_model.status_code == 400
    assert bad_model.get_json()["code"] == "invalid_model"

    bad_lang = client.post(
        "/ai/transcribe/process",
        headers=csrf_headers,
        data={"model_size": "tiny", "language": "xx;rm -rf /", "files": (io.BytesIO(_FAKE_MP4), "clip.mp4")},
        content_type="multipart/form-data",
    )
    assert bad_lang.status_code == 400
    assert bad_lang.get_json()["code"] == "invalid_language"

    monkeypatch.setattr("app.services.ocr_service.is_pytesseract_available", lambda: True)
    monkeypatch.setattr("app.services.ocr_service.find_tesseract", lambda _cfg="": "tesseract")

    bad_ocr_lang = client.post(
        "/ai/ocr/process",
        headers=csrf_headers,
        data={"language": "eng;whoami", "files": (io.BytesIO(_make_png()), "scan.png")},
        content_type="multipart/form-data",
    )
    assert bad_ocr_lang.status_code == 400
    assert bad_ocr_lang.get_json()["code"] == "invalid_language"


# ---------------------------------------------------------------------------
# 3. End-to-end mocked Whisper async job (TXT, SRT, VTT + Burn Subtitles)
# ---------------------------------------------------------------------------
def test_whisper_async_job_generates_subtitles_and_burns_safely(app, client, csrf_headers, monkeypatch):
    monkeypatch.setattr("app.services.whisper_service.is_whisper_available", lambda: True)
    monkeypatch.setattr("app.services.video_service.find_ffmpeg", lambda _cfg="": "ffmpeg")

    ffmpeg_calls = []

    def fake_subprocess_run(cmd, **kwargs):
        ffmpeg_calls.append((cmd, kwargs))
        out_path = Path(cmd[-1])
        out_path.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt " if out_path.suffix == ".wav" else _FAKE_MP4)

        class _Done:
            returncode = 0
            stderr = ""
            stdout = ""

        return _Done()

    class FakeSeg:
        def __init__(self, start, end, text):
            self.start = start
            self.end = end
            self.text = text

    class FakeInfo:
        duration = 6.0
        language = "en"

    class FakeModel:
        def transcribe(self, _path, language=None, vad_filter=True):
            return [FakeSeg(0.0, 2.5, "Hello OmniToolbox"), FakeSeg(2.6, 5.5, "Local AI works.")], FakeInfo()

    monkeypatch.setattr("app.services.whisper_service.subprocess.run", fake_subprocess_run)
    monkeypatch.setattr("app.services.whisper_service.get_whisper_model", lambda *_a, **_kw: FakeModel())

    start_resp = client.post(
        "/ai/transcribe/process",
        headers=csrf_headers,
        data={
            "model_size": "tiny",
            "language": "en",
            "output_formats": ["txt", "srt", "vtt"],
            "burn_subtitles": "1",
            "files": (io.BytesIO(_FAKE_MP4), "demo.mp4"),
        },
        content_type="multipart/form-data",
    )
    assert start_resp.status_code == 202
    sdata = start_resp.get_json()
    job_id = sdata["job_id"]

    done = _poll_until_done(client, sdata["status_url"])
    assert done["summary"]["success"] == 4
    assert "Hello OmniToolbox" in done["preview_text"]
    assert done["detected_language"] == "en"
    assert done["segment_count"] == 2
    assert (app.config["OUTPUT_FOLDER"] / job_id / JOB_META_FILENAME).is_file()

    by_badge = {r["badge"]: r for r in done["results"]}
    srt_text = client.get(by_badge["SRT"]["url"]).data.decode("utf-8")
    assert "00:00:00,000 --> 00:00:02,500" in srt_text
    assert "Hello OmniToolbox" in srt_text

    vtt_text = client.get(by_badge["VTT"]["url"]).data.decode("utf-8")
    assert vtt_text.startswith("WEBVTT")
    assert "00:00:02.600 --> 00:00:05.500" in vtt_text

    # Verify burn_subtitles used cwd=work_dir + relative subtitles=subs.srt (no Windows drive colon)
    burn_cmd, burn_kw = ffmpeg_calls[1]
    assert burn_kw.get("shell", False) is False
    assert burn_kw.get("cwd")
    assert "subtitles=subs.srt" in burn_cmd
    if os.name == "nt":
        assert burn_kw.get("creationflags") == getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------------------
# 4. End-to-end mocked OCR async job (Copyable Text & Searchable PDF merge)
# ---------------------------------------------------------------------------
def test_ocr_async_job_text_and_searchable_pdf(app, client, csrf_headers, monkeypatch):
    monkeypatch.setattr("app.services.ocr_service.is_pytesseract_available", lambda: True)
    monkeypatch.setattr("app.services.ocr_service.find_tesseract", lambda _cfg="": "tesseract")

    single_page_pdf = _make_pdf(pages=1)

    class FakePytesseract:
        @staticmethod
        def image_to_string(_img, lang="eng"):
            return f"Recognized ({lang}) sample text"

        @staticmethod
        def image_to_pdf_or_hocr(_img, lang="eng", extension="pdf"):
            return single_page_pdf

    monkeypatch.setattr("app.services.ocr_service._load_pytesseract", lambda _bin: FakePytesseract)

    # 4a. Copyable text mode on PNG
    r_txt = client.post(
        "/ai/ocr/process",
        headers=csrf_headers,
        data={
            "language": "eng+ind",
            "output_mode": "text",
            "text_format": "txt",
            "files": (io.BytesIO(_make_png()), "receipt.png"),
        },
        content_type="multipart/form-data",
    )
    assert r_txt.status_code == 202
    done_txt = _poll_until_done(client, r_txt.get_json()["status_url"])
    assert done_txt["summary"]["success"] == 1
    assert "Recognized (eng+ind) sample text" in done_txt["preview_text"]

    # 4b. Searchable PDF mode on 2-page PDF -> merged 2-page output PDF
    r_pdf = client.post(
        "/ai/ocr/process",
        headers=csrf_headers,
        data={
            "language": "eng",
            "output_mode": "searchable_pdf",
            "dpi": "150",
            "files": (io.BytesIO(_make_pdf(pages=2)), "scanned.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert r_pdf.status_code == 202
    s_pdf = r_pdf.get_json()
    done_pdf = _poll_until_done(client, s_pdf["status_url"])
    assert done_pdf["summary"]["success"] == 1
    assert (app.config["OUTPUT_FOLDER"] / s_pdf["job_id"] / JOB_META_FILENAME).is_file()

    merged_bytes = client.get(done_pdf["results"][0]["url"]).data
    reader = PdfReader(io.BytesIO(merged_bytes))
    assert len(reader.pages) == 2
