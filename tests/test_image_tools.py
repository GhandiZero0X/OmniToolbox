import io
import json
import re
import zipfile

import pytest
from PIL import Image
from PIL.ExifTags import IFD


def _make_png_bytes(width: int = 400, height: int = 300, color=(37, 99, 235, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (width, height), color=color).save(buf, format="PNG")
    return buf.getvalue()


def _make_jpeg_with_exif(width: int = 320, height: int = 240) -> bytes:
    img = Image.new("RGB", (width, height), color=(52, 120, 246))
    exif = Image.Exif()
    exif[271] = "OmniCam"          # Make
    exif[272] = "TestModel X1"     # Model
    exif[305] = "OmniSoft 1.0"     # Software
    exif_ifd = exif.get_ifd(IFD.Exif)
    exif_ifd[36867] = "2026:12:29 12:30:00"  # DateTimeOriginal
    exif_ifd[34855] = 400                    # ISOSpeedRatings
    gps_ifd = exif.get_ifd(IFD.GPSInfo)
    gps_ifd[1] = "S"                         # GPSLatitudeRef
    gps_ifd[2] = (6.0, 12.0, 30.0)           # GPSLatitude
    gps_ifd[3] = "E"                         # GPSLongitudeRef
    gps_ifd[4] = (106.0, 50.0, 42.0)         # GPSLongitude

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92, exif=exif.tobytes())
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. All 4 new Image Suite GET routes comply with strict CSP & zero inline CSS/JS
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "path,expected_fields",
    [
        ("/image/resize", ["mode", "width", "height", "keep_aspect", "percent", "preset", "fit", "bg_color", "output_format"]),
        ("/image/exif", ["quality"]),
        ("/image/watermark-add", ["mode", "text", "font_scale", "text_color", "logo_file", "logo_scale", "opacity", "position", "margin"]),
        ("/image/favicon", ["fit_mode", "bg_mode", "bg_color", "app_name", "theme_color"]),
    ],
)
def test_new_image_pages_render_cleanly(client, path, expected_fields):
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
# 2. Batch Resize & Crop Presets (including Indonesian Pas Foto 300 DPI)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "preset,expected_size",
    [
        ("1:1", (1080, 1080)),
        ("4:5", (1080, 1350)),
        ("16:9", (1920, 1080)),
        ("9:16", (1080, 1920)),
        ("pas_2x3", (236, 354)),
        ("pas_3x4", (354, 472)),
        ("pas_4x6", (472, 709)),
    ],
)
def test_resize_presets_exact_dimensions(client, csrf_headers, preset, expected_size):
    resp = client.post(
        "/image/resize/process",
        headers=csrf_headers,
        data={
            "mode": "preset",
            "preset": preset,
            "fit": "cover",
            "output_format": "png",
            "files": (io.BytesIO(_make_png_bytes(600, 400)), "photo.png"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["summary"]["success"] == 1

    dl = client.get(data["results"][0]["url"])
    assert dl.status_code == 200
    with Image.open(io.BytesIO(dl.data)) as out_img:
        assert out_img.size == expected_size


def test_resize_pixels_and_percent_and_contain(client, csrf_headers):
    # Pixels with keep_aspect
    r_px = client.post(
        "/image/resize/process",
        headers=csrf_headers,
        data={
            "mode": "pixels",
            "width": "200",
            "height": "",
            "keep_aspect": "1",
            "output_format": "png",
            "files": (io.BytesIO(_make_png_bytes(400, 200)), "wide.png"),
        },
        content_type="multipart/form-data",
    )
    assert r_px.status_code == 200
    dl_px = client.get(r_px.get_json()["results"][0]["url"])
    with Image.open(io.BytesIO(dl_px.data)) as out:
        assert out.size == (200, 100)

    # Percent 50%
    r_pct = client.post(
        "/image/resize/process",
        headers=csrf_headers,
        data={
            "mode": "percent",
            "percent": "50",
            "output_format": "jpg",
            "files": (io.BytesIO(_make_png_bytes(300, 200)), "half.png"),
        },
        content_type="multipart/form-data",
    )
    assert r_pct.status_code == 200
    dl_pct = client.get(r_pct.get_json()["results"][0]["url"])
    with Image.open(io.BytesIO(dl_pct.data)) as out:
        assert out.size == (150, 100)

    # Contain pad on Pas Foto 3x4
    r_con = client.post(
        "/image/resize/process",
        headers=csrf_headers,
        data={
            "mode": "preset",
            "preset": "pas_3x4",
            "fit": "contain",
            "bg_color": "#cc0000",
            "output_format": "jpg",
            "files": (io.BytesIO(_make_png_bytes(400, 200)), "pad.png"),
        },
        content_type="multipart/form-data",
    )
    assert r_con.status_code == 200
    dl_con = client.get(r_con.get_json()["results"][0]["url"])
    with Image.open(io.BytesIO(dl_con.data)) as out:
        assert out.size == (354, 472)


# ---------------------------------------------------------------------------
# 3. EXIF inspection & verified metadata stripping
# ---------------------------------------------------------------------------
def test_exif_inspect_and_strip_removes_all_tags_and_gps(client, csrf_headers):
    jpeg_with_exif = _make_jpeg_with_exif()

    # Inspect detects camera + GPS
    ins = client.post(
        "/image/exif/inspect",
        headers=csrf_headers,
        data={"files": (io.BytesIO(jpeg_with_exif), "gps_photo.jpg")},
        content_type="multipart/form-data",
    )
    assert ins.status_code == 200
    item = ins.get_json()["items"][0]
    assert item["status"] == "success"
    assert item["make"] == "OmniCam"
    assert item["model"] == "TestModel X1"
    assert item["software"] == "OmniSoft 1.0"
    assert item["gps_present"] is True
    assert item["gps_lat"] == pytest.approx(-6.208333, abs=1e-4)
    assert item["gps_lon"] == pytest.approx(106.845, abs=1e-4)

    # Strip removes all metadata
    strip_resp = client.post(
        "/image/exif/process",
        headers=csrf_headers,
        data={"quality": "95", "files": (io.BytesIO(jpeg_with_exif), "gps_photo.jpg")},
        content_type="multipart/form-data",
    )
    assert strip_resp.status_code == 200
    sdata = strip_resp.get_json()
    assert sdata["summary"]["success"] == 1

    clean_bytes = client.get(sdata["results"][0]["url"]).data
    with Image.open(io.BytesIO(clean_bytes)) as clean_img:
        assert len(clean_img.getexif()) == 0

    re_ins = client.post(
        "/image/exif/inspect",
        headers=csrf_headers,
        data={"files": (io.BytesIO(clean_bytes), "clean.jpg")},
        content_type="multipart/form-data",
    )
    re_item = re_ins.get_json()["items"][0]
    assert re_item["gps_present"] is False
    assert re_item["tag_count"] == 0
    assert re_item["make"] == ""


# ---------------------------------------------------------------------------
# 4. Watermark Adder (text, tile, logo & invalid logo rejection)
# ---------------------------------------------------------------------------
def test_watermark_add_text_and_tile(client, csrf_headers):
    for pos in ("bottom-right", "tile"):
        resp = client.post(
            "/image/watermark-add/process",
            headers=csrf_headers,
            data={
                "mode": "text",
                "text": "Sample Copy",
                "font_scale": "120",
                "text_color": "#ffffff",
                "opacity": "70",
                "position": pos,
                "margin": "20",
                "output_format": "png",
                "files": (io.BytesIO(_make_png_bytes(400, 300, (30, 41, 59, 255))), "bg.png"),
            },
            content_type="multipart/form-data",
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["summary"]["success"] == 1
        assert data["results"][0]["badge"] == "TEXT"
        out_bytes = client.get(data["results"][0]["url"]).data
        with Image.open(io.BytesIO(out_bytes)) as out_img:
            assert out_img.size == (400, 300)


def test_watermark_add_logo_and_rejects_bad_logo(client, csrf_headers):
    missing_logo = client.post(
        "/image/watermark-add/process",
        headers=csrf_headers,
        data={"mode": "logo", "files": (io.BytesIO(_make_png_bytes(300, 200)), "bg.png")},
        content_type="multipart/form-data",
    )
    assert missing_logo.status_code == 400

    bad_logo = client.post(
        "/image/watermark-add/process",
        headers=csrf_headers,
        data={
            "mode": "logo",
            "files": (io.BytesIO(_make_png_bytes(300, 200)), "bg.png"),
            "logo_file": (io.BytesIO(b"not-a-logo"), "fake.png"),
        },
        content_type="multipart/form-data",
    )
    assert bad_logo.status_code == 400
    assert bad_logo.get_json()["code"] == "invalid_logo"

    ok = client.post(
        "/image/watermark-add/process",
        headers=csrf_headers,
        data={
            "mode": "logo",
            "logo_scale": "25",
            "opacity": "65",
            "position": "center",
            "output_format": "png",
            "files": (io.BytesIO(_make_png_bytes(400, 300, (15, 23, 42, 255))), "bg.png"),
            "logo_file": (io.BytesIO(_make_png_bytes(100, 100, (255, 255, 255, 200))), "logo.png"),
        },
        content_type="multipart/form-data",
    )
    assert ok.status_code == 200
    data = ok.get_json()
    assert data["summary"]["success"] == 1
    assert data["results"][0]["badge"] == "LOGO"


# ---------------------------------------------------------------------------
# 5. Favicon & App Icon Pack ZIP contents verification
# ---------------------------------------------------------------------------
def test_favicon_pack_zip_contents_and_sizes(client, csrf_headers):
    resp = client.post(
        "/image/favicon/process",
        headers=csrf_headers,
        data={
            "fit_mode": "contain",
            "bg_mode": "transparent",
            "app_name": "My Demo App",
            "theme_color": "#2563eb",
            "files": (io.BytesIO(_make_png_bytes(512, 320, (37, 99, 235, 255))), "logo.png"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["summary"]["success"] == 1
    assert '<link rel="manifest" href="/site.webmanifest">' in data["snippet"]

    zip_bytes = client.get(data["results"][0]["url"]).data
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = set(zf.namelist())
        expected = {
            "favicon.ico",
            "favicon-16x16.png",
            "favicon-32x32.png",
            "favicon-48x48.png",
            "apple-touch-icon.png",
            "android-chrome-192x192.png",
            "android-chrome-512x512.png",
            "site.webmanifest",
            "favicon-snippet.html",
        }
        assert expected.issubset(names)

        for fname, size in [
            ("favicon-16x16.png", (16, 16)),
            ("favicon-32x32.png", (32, 32)),
            ("favicon-48x48.png", (48, 48)),
            ("apple-touch-icon.png", (180, 180)),
            ("android-chrome-192x192.png", (192, 192)),
            ("android-chrome-512x512.png", (512, 512)),
        ]:
            with Image.open(io.BytesIO(zf.read(fname))) as icon_img:
                assert icon_img.size == size

        manifest = json.loads(zf.read("site.webmanifest").decode("utf-8"))
        assert manifest["name"] == "My Demo App"
        assert manifest["theme_color"] == "#2563eb"
        assert len(manifest["icons"]) == 2


# ---------------------------------------------------------------------------
# 6. AI Upscale Vulkan GPU detection, explicit override & direct output
# ---------------------------------------------------------------------------
def test_vulkan_gpu_parsing_and_discrete_preference():
    from app.services import upscale_service

    sample_stderr = (
        "[0 Intel(R) UHD Graphics]  queueC=0[1]  queueG=0[1]  queueT=0[1]\n"
        "[0 Intel(R) UHD Graphics]  bugsbn1=0  bugbilz=0  bugcopc=0  bugihfa=0\n"
        "[1 NVIDIA GeForce RTX 3050 Laptop GPU]  queueC=2[8]  queueG=0[16]  queueT=1[2]\n"
        "[1 NVIDIA GeForce RTX 3050 Laptop GPU]  subgroup=32  basic=1  vote=1\n"
        "[2 Microsoft Basic Render Driver]  queueC=0[1]\n"
    )
    gpus = upscale_service.parse_vulkan_gpus(sample_stderr)
    assert gpus == [
        {"id": "0", "name": "Intel(R) UHD Graphics", "discrete": False},
        {"id": "1", "name": "NVIDIA GeForce RTX 3050 Laptop GPU", "discrete": True},
        {"id": "2", "name": "Microsoft Basic Render Driver", "discrete": False},
    ]

    best = upscale_service.select_best_gpu(gpus)
    assert best is not None
    assert best["id"] == "1"
    assert "RTX 3050" in best["name"]

    # Integrated AMD APU vs discrete Radeon RX
    amd_gpus = upscale_service.parse_vulkan_gpus(
        "[0 AMD Radeon(TM) Graphics]  queueC=0[1]\n"
        "[1 AMD Radeon RX 6600M]  queueC=2[8]\n"
    )
    assert upscale_service.select_best_gpu(amd_gpus)["id"] == "1"

    # Empty / no GPU lines -> graceful fallback
    assert upscale_service.parse_vulkan_gpus("0,00%\ndone\n") == []
    assert upscale_service.select_best_gpu([]) is None


def test_get_runner_auto_and_explicit_gpu_and_fallback(tmp_path, monkeypatch):
    from app.services import upscale_service

    exe = tmp_path / ("realesrgan-ncnn-vulkan.exe" if upscale_service.os.name == "nt" else "realesrgan-ncnn-vulkan")
    exe.write_bytes(b"stub")

    gpus = [
        {"id": "0", "name": "Intel(R) UHD Graphics", "discrete": False},
        {"id": "1", "name": "NVIDIA GeForce RTX 3050 Laptop GPU", "discrete": True},
    ]
    monkeypatch.setattr(upscale_service, "detect_vulkan_gpus", lambda _exe: list(gpus))

    base_cfg = {
        "BASE_DIR": tmp_path,
        "REALESRGAN_PATH": str(exe),
        "UPSCALE_TILE_SIZE": 128,
        "UPSCALE_TIMEOUT_SECONDS": 900,
    }

    # Empty and "auto" both select discrete GPU 1
    for setting in ("", "auto"):
        runner = upscale_service.get_runner({**base_cfg, "UPSCALE_GPU_ID": setting})
        assert runner is not None
        assert runner.gpu_id == "1"
        assert runner.gpu_name == "NVIDIA GeForce RTX 3050 Laptop GPU"

    # Explicit setting is always respected
    explicit_runner = upscale_service.get_runner({**base_cfg, "UPSCALE_GPU_ID": "0"})
    assert explicit_runner is not None
    assert explicit_runner.gpu_id == "0"
    assert explicit_runner.gpu_name == "Intel(R) UHD Graphics"

    # Fallback when detection finds no GPU lines: gpu_id stays empty (never -1)
    monkeypatch.setattr(upscale_service, "detect_vulkan_gpus", lambda _exe: [])
    fallback_runner = upscale_service.get_runner({**base_cfg, "UPSCALE_GPU_ID": ""})
    assert fallback_runner is not None
    assert fallback_runner.gpu_id == ""


def test_run_realesrgan_passes_selected_gpu_and_format(tmp_path, monkeypatch):
    from app.services import upscale_service

    exe = tmp_path / "realesrgan-ncnn-vulkan.exe"
    exe.write_bytes(b"stub")
    in_file = tmp_path / "in.png"
    in_file.write_bytes(_make_png_bytes(8, 8))
    out_file = tmp_path / "out.webp"

    recorded_cmds = []

    def fake_run(cmd, **_kwargs):
        recorded_cmds.append(cmd)
        out_path = cmd[cmd.index("-o") + 1]
        with open(out_path, "wb") as f:
            f.write(_make_png_bytes(16, 16))

        class _Done:
            returncode = 0
            stdout = ""
            stderr = ""

        return _Done()

    monkeypatch.setattr(upscale_service.subprocess, "run", fake_run)

    runner_gpu1 = upscale_service.Runner(exe=exe, tile=128, gpu_id="1", gpu_name="RTX 3050")
    upscale_service.run_realesrgan(runner_gpu1, in_file, out_file, "realesrgan-x4plus", 2, output_format="webp")
    cmd = recorded_cmds[-1]
    assert "-g" in cmd and cmd[cmd.index("-g") + 1] == "1"
    assert "-f" in cmd and cmd[cmd.index("-f") + 1] == "webp"

    runner_no_gpu = upscale_service.Runner(exe=exe, tile=128, gpu_id="")
    upscale_service.run_realesrgan(runner_no_gpu, in_file, out_file, "realesrgan-x4plus", 2, output_format="png")
    cmd_no_gpu = recorded_cmds[-1]
    assert "-g" not in cmd_no_gpu
    assert "-1" not in cmd_no_gpu


def test_upscale_image_skips_reencode_when_direct_output_possible(tmp_path, monkeypatch):
    from app.services import image_service, upscale_service

    exe = tmp_path / "realesrgan-ncnn-vulkan.exe"
    exe.write_bytes(b"stub")
    runner = upscale_service.Runner(exe=exe, tile=128, gpu_id="1", gpu_name="RTX 3050")

    src_path = tmp_path / "photo.png"
    Image.new("RGB", (20, 10), (40, 80, 120)).save(src_path, "PNG")
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    work_dir = tmp_path / "work"

    save_calls = []
    orig_save_image = image_service.save_image

    def spy_save_image(*args, **kwargs):
        save_calls.append((args, kwargs))
        return orig_save_image(*args, **kwargs)

    monkeypatch.setattr(image_service, "save_image", spy_save_image)

    def fake_run_realesrgan(r, input_path, output_path, model, scale, output_format="png"):
        fmt = {"png": "PNG", "jpg": "JPEG", "webp": "WEBP"}[output_format]
        Image.new("RGB", (20 * scale, 10 * scale), (40, 80, 120)).save(output_path, fmt)

    monkeypatch.setattr(upscale_service, "run_realesrgan", fake_run_realesrgan)

    # PNG output without alpha/ICC writes directly without calling image_service.save_image(optimize=True)
    res_png = upscale_service.upscale_image(
        src_path, out_dir, "photo.png",
        upscale_service.UpscaleOptions(scale=2, output_format="png", quality=95),
        runner, work_dir, max_input_px=10_000_000, max_output_px=50_000_000,
    )
    assert res_png["status"] == "success"
    assert res_png["output"] == "photo_x2.png"
    assert (out_dir / "photo_x2.png").is_file()
    assert save_calls == []

    # JPG with custom quality=75 re-encodes via image_service.save_image at requested quality
    res_jpg = upscale_service.upscale_image(
        src_path, out_dir, "photo.png",
        upscale_service.UpscaleOptions(scale=2, output_format="jpg", quality=75),
        runner, work_dir, max_input_px=10_000_000, max_output_px=50_000_000,
    )
    assert res_jpg["status"] == "success"
    assert len(save_calls) == 1
    assert save_calls[0][0][2] == "JPEG"
    assert save_calls[0][0][3] == 75
