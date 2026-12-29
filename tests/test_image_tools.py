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
