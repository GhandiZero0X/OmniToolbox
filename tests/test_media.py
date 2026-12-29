import io
import os
import re
import subprocess
from pathlib import Path

import pytest

from app.services import video_service
from app.utils.validators import is_audio_file

_FAKE_MP4_BYTES = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
_FAKE_MP3_ID3 = b"ID3\x03\x00\x00\x00\x00\x00\x00dummy-audio-data"


def _make_dummy_runner(captured: list):
    def fake_run(cmd, **kwargs):
        captured.append((cmd, kwargs))
        out_path = Path(cmd[-1])
        out_path.write_bytes(b"ok-output")

        class _Done:
            returncode = 0
            stderr = ""
            stdout = ""

        return _Done()

    return fake_run


# ---------------------------------------------------------------------------
# 1. GET routes & strict CSP/template compliance for all 4 new Media tools
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "path,expected_fields",
    [
        ("/media/trim", ["start_time", "end_time", "mode"]),
        ("/media/to-gif", ["output_format", "fps", "width", "quality", "loop", "start_time", "end_time"]),
        ("/media/audio-convert", ["target_format", "bitrate", "start_time", "end_time"]),
        ("/media/audio-track", ["mode", "audio_file", "length_mode"]),
    ],
)
def test_new_media_pages_render_cleanly(client, path, expected_fields):
    resp = client.get(path)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    main_match = re.search(r"<main\b[^>]*>(.*?)</main>", html, flags=re.S | re.I)
    assert main_match, f"{path} missing <main>"
    main_html = main_match.group(1)
    assert not re.search(r"\sstyle\s*=", main_html, flags=re.I)
    assert not re.search(r"<script\b", main_html, flags=re.I)

    for field in expected_fields:
        assert f'name="{field}"' in html, f"{path} missing field name={field}"


# ---------------------------------------------------------------------------
# 2. is_audio_file magic-byte validation
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "filename,payload",
    [
        ("id3.mp3", b"ID3\x03\x00\x00\x00\x00\x00\x00xxxx"),
        ("sync.mp3", b"\xff\xfb\x90\x64" + b"\x00" * 16),
        ("sample.wav", b"RIFF$\x00\x00\x00WAVEfmt "),
        ("sample.flac", b"fLaC\x00\x00\x00\x22" + b"\x00" * 16),
        ("sample.ogg", b"OggS\x00\x02\x00\x00" + b"\x00" * 16),
        ("sample.m4a", b"\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00"),
        ("sample.aac", b"\xff\xf1\x50\x80" + b"\x00" * 16),
    ],
)
def test_is_audio_file_accepts_valid_signatures(tmp_path, filename, payload):
    p = tmp_path / filename
    p.write_bytes(payload)
    assert is_audio_file(p) is True


@pytest.mark.parametrize("filename", ["fake.mp3", "fake.wav", "fake.flac", "fake.ogg", "fake.m4a", "fake.aac"])
def test_is_audio_file_rejects_spoofed_text(tmp_path, filename):
    p = tmp_path / filename
    p.write_bytes(b"definitely not an audio file")
    assert is_audio_file(p) is False


# ---------------------------------------------------------------------------
# 3. Timestamp parsing & invalid timestamp rejection (400)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("0", 0.0),
        ("12.5", 12.5),
        ("01:30", 90.0),
        ("00:01:05.250", 65.25),
    ],
)
def test_parse_timestamp_valid(raw, expected):
    assert video_service.parse_timestamp(raw) == pytest.approx(expected)


@pytest.mark.parametrize("raw", ["", "-5", "abc", "00:75", "01:60:00", "--exec=1", "1:2:3:4", "10 20"])
def test_parse_timestamp_invalid(raw):
    assert video_service.parse_timestamp(raw) is None


@pytest.mark.parametrize(
    "endpoint,file_field,filename,payload,extra",
    [
        ("/media/trim/process", "files", "v.mp4", _FAKE_MP4_BYTES, {"start_time": "10", "end_time": "5", "mode": "copy"}),
        ("/media/trim/process", "files", "v.mp4", _FAKE_MP4_BYTES, {"start_time": "-1", "end_time": "5", "mode": "copy"}),
        ("/media/trim/process", "files", "v.mp4", _FAKE_MP4_BYTES, {"start_time": "", "end_time": "", "mode": "copy"}),
        ("/media/to-gif/process", "files", "v.mp4", _FAKE_MP4_BYTES, {"start_time": "20", "end_time": "10", "output_format": "gif"}),
        ("/media/to-gif/process", "files", "v.mp4", _FAKE_MP4_BYTES, {"start_time": "bad", "end_time": "10", "output_format": "gif"}),
        ("/media/audio-convert/process", "files", "a.mp3", _FAKE_MP3_ID3, {"start_time": "00:02:00", "end_time": "00:01:00", "target_format": "wav"}),
    ],
)
def test_invalid_timestamps_return_400(client, csrf_headers, monkeypatch, endpoint, file_field, filename, payload, extra):
    monkeypatch.setattr("app.services.video_service.find_ffmpeg", lambda _cfg="": "ffmpeg")
    data = {**extra, file_field: (io.BytesIO(payload), filename)}
    resp = client.post(endpoint, headers=csrf_headers, data=data, content_type="multipart/form-data")
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["status"] == "error"
    assert body["code"] == "invalid_timestamp"
    assert body["message"]


def test_audio_track_replace_requires_valid_audio_file(client, csrf_headers, monkeypatch):
    monkeypatch.setattr("app.services.video_service.find_ffmpeg", lambda _cfg="": "ffmpeg")

    missing = client.post(
        "/media/audio-track/process",
        headers=csrf_headers,
        data={"mode": "replace", "files": (io.BytesIO(_FAKE_MP4_BYTES), "clip.mp4")},
        content_type="multipart/form-data",
    )
    assert missing.status_code == 400
    assert missing.get_json()["status"] == "error"

    spoofed = client.post(
        "/media/audio-track/process",
        headers=csrf_headers,
        data={
            "mode": "replace",
            "files": (io.BytesIO(_FAKE_MP4_BYTES), "clip.mp4"),
            "audio_file": (io.BytesIO(b"not audio"), "fake.mp3"),
        },
        content_type="multipart/form-data",
    )
    assert spoofed.status_code == 400
    assert spoofed.get_json()["code"] == "invalid_audio"


# ---------------------------------------------------------------------------
# 4. Safe FFmpeg subprocess argument verification (mocked)
# ---------------------------------------------------------------------------
def _assert_safe_call(cmd, kwargs, expected_timeout):
    assert isinstance(cmd, list)
    assert kwargs.get("shell", False) is False
    assert kwargs.get("timeout") == expected_timeout
    if os.name == "nt":
        assert kwargs.get("creationflags") == getattr(subprocess, "CREATE_NO_WINDOW", 0)


def test_trim_video_command_args(tmp_path, monkeypatch):
    src = tmp_path / "clip.mp4"
    src.write_bytes(_FAKE_MP4_BYTES)
    out = tmp_path / "out"
    out.mkdir()

    captured = []
    monkeypatch.setattr("app.services.video_service.subprocess.run", _make_dummy_runner(captured))

    res_copy = video_service.trim_video(src, out, "clip.mp4", "ffmpeg", 2.0, 10.5, mode="copy", timeout=120)
    assert res_copy["status"] == "success"
    cmd_c, kw_c = captured[0]
    _assert_safe_call(cmd_c, kw_c, 120)
    assert "-c" in cmd_c and "copy" in cmd_c
    assert "-avoid_negative_ts" in cmd_c and "make_zero" in cmd_c
    assert cmd_c.index("-ss") < cmd_c.index("-i")

    res_re = video_service.trim_video(src, out, "clip.mp4", "ffmpeg", 2.0, 10.5, mode="reencode", timeout=120)
    assert res_re["status"] == "success"
    cmd_r, kw_r = captured[1]
    _assert_safe_call(cmd_r, kw_r, 120)
    assert "libx264" in cmd_r and "aac" in cmd_r
    assert cmd_r.index("-ss") > cmd_r.index("-i")


def test_video_to_gif_and_webp_command_args(tmp_path, monkeypatch):
    src = tmp_path / "clip.mp4"
    src.write_bytes(_FAKE_MP4_BYTES)
    out = tmp_path / "out"
    out.mkdir()

    captured = []
    monkeypatch.setattr("app.services.video_service.subprocess.run", _make_dummy_runner(captured))

    res_gif = video_service.video_to_gif_one(
        src, out, "clip.mp4", "ffmpeg",
        output_format="gif", fps=99, width=5000, loop=0, quality=80,
        start_sec=1.0, end_sec=4.0, timeout=90,
    )
    assert res_gif["status"] == "success"
    cmd_g, kw_g = captured[0]
    _assert_safe_call(cmd_g, kw_g, 90)
    vf = cmd_g[cmd_g.index("-vf") + 1]
    # Clamped integer values + two-stage palette filter
    assert "fps=30,scale=1280:-2:flags=lanczos" in vf
    assert "palettegen" in vf and "paletteuse" in vf
    assert cmd_g[cmd_g.index("-loop") + 1] == "0"

    res_webp = video_service.video_to_gif_one(
        src, out, "clip.mp4", "ffmpeg",
        output_format="webp", fps=1, width=50, loop=1, quality=70, timeout=90,
    )
    assert res_webp["status"] == "success"
    cmd_w, kw_w = captured[1]
    _assert_safe_call(cmd_w, kw_w, 90)
    assert "libwebp" in cmd_w
    assert cmd_w[cmd_w.index("-quality") + 1] == "70"
    assert cmd_w[cmd_w.index("-loop") + 1] == "1"
    vf_w = cmd_w[cmd_w.index("-vf") + 1]
    assert "fps=5,scale=160:-2:flags=lanczos" in vf_w


def test_convert_audio_command_args(tmp_path, monkeypatch):
    src = tmp_path / "song.mp3"
    src.write_bytes(_FAKE_MP3_ID3)
    out = tmp_path / "out"
    out.mkdir()

    captured = []
    monkeypatch.setattr("app.services.video_service.subprocess.run", _make_dummy_runner(captured))

    for fmt, expected_codec in [
        ("wav", "pcm_s16le"),
        ("flac", "flac"),
        ("m4a", "aac"),
        ("ogg", "libvorbis"),
        ("mp3", "libmp3lame"),
    ]:
        res = video_service.convert_audio_one(
            src, out, "song.mp3", "ffmpeg",
            target_format=fmt, bitrate="256k", start_sec=0.5, end_sec=3.0, timeout=60,
        )
        assert res["status"] == "success"
        cmd, kw = captured[-1]
        _assert_safe_call(cmd, kw, 60)
        assert expected_codec in cmd
        assert "-vn" in cmd
        if fmt in ("wav", "flac"):
            assert "-b:a" not in cmd
        else:
            assert cmd[cmd.index("-b:a") + 1] == "256k"


def test_edit_audio_track_command_args(tmp_path, monkeypatch):
    vid = tmp_path / "clip.mp4"
    vid.write_bytes(_FAKE_MP4_BYTES)
    aud = tmp_path / "track.mp3"
    aud.write_bytes(_FAKE_MP3_ID3)
    out = tmp_path / "out"
    out.mkdir()

    captured = []
    monkeypatch.setattr("app.services.video_service.subprocess.run", _make_dummy_runner(captured))

    res_mute = video_service.edit_audio_track_one(vid, out, "clip.mp4", "ffmpeg", mode="mute", timeout=75)
    assert res_mute["status"] == "success"
    cmd_m, kw_m = captured[0]
    _assert_safe_call(cmd_m, kw_m, 75)
    assert "-c:v" in cmd_m and "copy" in cmd_m and "-an" in cmd_m

    res_rep = video_service.edit_audio_track_one(
        vid, out, "clip.mp4", "ffmpeg",
        mode="replace", audio_path=aud, length_mode="shortest", timeout=75,
    )
    assert res_rep["status"] == "success"
    cmd_r, kw_r = captured[1]
    _assert_safe_call(cmd_r, kw_r, 75)
    assert "0:v:0" in cmd_r and "1:a:0" in cmd_r and "-shortest" in cmd_r
    assert "-stream_loop" not in cmd_r

    res_loop = video_service.edit_audio_track_one(
        vid, out, "clip.mp4", "ffmpeg",
        mode="replace", audio_path=aud, length_mode="loop_audio", timeout=75,
    )
    assert res_loop["status"] == "success"
    cmd_l, kw_l = captured[2]
    _assert_safe_call(cmd_l, kw_l, 75)
    assert "-stream_loop" in cmd_l and "-1" in cmd_l and "-shortest" in cmd_l
