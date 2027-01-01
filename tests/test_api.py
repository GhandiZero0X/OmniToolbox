import io
import zipfile

from flask import url_for
from PIL import Image

from app.utils.tool_registry import TOOLS


def test_all_get_routes_return_200(app, client):
    endpoints = ["main.index"] + [tool["endpoint"] for tool in TOOLS]
    assert len(endpoints) == 44

    with app.test_request_context():
        urls = [url_for(ep) for ep in endpoints]

    for url in urls:
        resp = client.get(url)
        assert resp.status_code == 200, f"GET {url} returned HTTP {resp.status_code}"


def test_system_status_schema_and_cache_behavior(client):
    first = client.get("/api/system-status?refresh=1")
    assert first.status_code == 200
    data1 = first.get_json()
    assert data1["cached"] is False
    deps = data1["dependencies"]
    for key in ("ffmpeg", "ghostscript", "ms_office", "winrar", "realesrgan", "social_tools", "telegram", "cookies", "whisper", "ocr"):
        assert key in deps

    realesrgan_status = deps["realesrgan"]
    for key in ("available", "binary_found", "vulkan_runtime", "models", "gpus", "selected_gpu_id", "selected_gpu_name"):
        assert key in realesrgan_status
    assert isinstance(realesrgan_status["gpus"], list)

    second = client.get("/api/system-status")
    assert second.status_code == 200
    data2 = second.get_json()
    assert data2["cached"] is True

    refreshed = client.get("/api/system-status?refresh=1")
    assert refreshed.status_code == 200
    assert refreshed.get_json()["cached"] is False


def test_standardized_json_error_schema(client, csrf_headers):
    # 400
    r400 = client.post(
        "/social/instagram/process",
        headers=csrf_headers,
        data={"url": "https://evil.example.com/reel/1", "mode": "all"},
    )
    assert r400.status_code == 400
    b400 = r400.get_json()
    assert b400["status"] == "error" and b400["code"] == "invalid_url" and b400["message"]

    # 403
    r403 = client.post("/media/convert/process", data={"target": "mp4"})
    assert r403.status_code == 403
    b403 = r403.get_json()
    assert b403["status"] == "error" and b403["code"] == "csrf_error" and b403["message"]

    # 404 (JSON Accept header)
    r404 = client.get("/api/nonexistent-endpoint", headers={"Accept": "application/json"})
    assert r404.status_code == 404
    b404 = r404.get_json()
    assert b404["status"] == "error" and b404["code"] == "not_found" and b404["message"]

    # 405
    r405 = client.get("/media/convert/process", headers={"Accept": "application/json"})
    assert r405.status_code == 405
    b405 = r405.get_json()
    assert b405["status"] == "error" and b405["code"] == "method_not_allowed" and b405["message"]


def test_zip_create_and_extract_roundtrip(client, csrf_headers):
    create_resp = client.post(
        "/zip/folder/process",
        headers=csrf_headers,
        data={
            "zip_name": "pytest_bundle",
            "format": "zip",
            "compression": "deflate",
            "files": (io.BytesIO(b"hello-archive"), "nested/note.txt"),
        },
        content_type="multipart/form-data",
    )
    assert create_resp.status_code == 200
    cdata = create_resp.get_json()
    assert cdata["results"][0]["status"] == "success"

    dl_resp = client.get(cdata["results"][0]["url"])
    assert dl_resp.status_code == 200
    zip_bytes = dl_resp.data
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        assert "nested/note.txt" in zf.namelist()

    extract_resp = client.post(
        "/zip/extract/process",
        headers=csrf_headers,
        data={"files": (io.BytesIO(zip_bytes), "pytest_bundle.zip")},
        content_type="multipart/form-data",
    )
    assert extract_resp.status_code == 200
    edata = extract_resp.get_json()
    assert edata["results"][0]["status"] == "success"


def test_image_convert_smoke_in_memory_png_to_jpg(client, csrf_headers):
    png_buf = io.BytesIO()
    Image.new("RGBA", (32, 32), color=(37, 99, 235, 255)).save(png_buf, format="PNG")
    png_buf.seek(0)

    resp = client.post(
        "/image/convert/process",
        headers=csrf_headers,
        data={
            "target_format": "jpg",
            "quality": "90",
            "files": (png_buf, "sample.png"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["summary"]["success"] == 1
    assert data["results"][0]["status"] == "success"

    dl = client.get(data["results"][0]["url"])
    assert dl.status_code == 200
    with Image.open(io.BytesIO(dl.data)) as out_img:
        assert out_img.format == "JPEG"
        assert out_img.size == (32, 32)


def test_organize_save_invalid_json_returns_400(app, client, csrf_headers):
    job_id = "a" * 32
    job_dir = app.config["OUTPUT_FOLDER"] / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "source_0.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")

    # Missing JSON body / wrong content-type
    bad_ct = client.post(
        f"/pdf/organize/save/{job_id}",
        headers=csrf_headers,
        data="not-json",
        content_type="text/plain",
    )
    assert bad_ct.status_code == 400
    assert bad_ct.get_json()["status"] == "error"

    # Invalid operations schema (bad rotation)
    bad_op = client.post(
        f"/pdf/organize/save/{job_id}",
        headers=csrf_headers,
        json={"operations": [{"file_id": 0, "page_index": 0, "rotation": 45}]},
    )
    assert bad_op.status_code == 400
    assert bad_op.get_json()["status"] == "error"
