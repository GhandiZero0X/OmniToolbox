import io
import json
import os
import time

from PIL import Image

from app.services.job_service import Job
from app.utils.file_utils import JOB_META_FILENAME
from app.utils.tool_registry import TOOLS


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (24, 24), color=(37, 99, 235)).save(buf, format="PNG")
    return buf.getvalue()


def test_chain_map_matches_tool_registry(client):
    resp = client.get("/api/tools/chain-map")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    tools = data["tools"]
    assert len(tools) >= 20

    valid_endpoints = {t["endpoint"] for t in TOOLS}
    for item in tools:
        assert item["endpoint"] in valid_endpoints
        assert item["accepts_ext"]
        assert item["url"].startswith("/")
        assert client.get(item["url"]).status_code == 200


def test_recent_jobs_lists_outputs_and_blocks_job_meta_download(app, client, csrf_headers):
    conv = client.post(
        "/image/convert/process",
        headers=csrf_headers,
        data={
            "target_format": "jpg",
            "quality": "90",
            "files": (io.BytesIO(_png_bytes()), "sample.png"),
        },
        content_type="multipart/form-data",
    )
    assert conv.status_code == 200
    conv_json = conv.get_json()
    job_id = conv_json["job_id"]
    assert isinstance(conv_json["elapsed_seconds"], (int, float))
    assert not isinstance(conv_json["elapsed_seconds"], bool)
    assert conv_json["elapsed_seconds"] > 0

    # .job_meta.json exists on disk, stores elapsed_seconds, and MUST NEVER be downloadable
    meta_path = app.config["OUTPUT_FOLDER"] / job_id / JOB_META_FILENAME
    assert meta_path.is_file()
    meta_data = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta_data["elapsed_seconds"] == conv_json["elapsed_seconds"]
    meta_dl = client.get(f"/download/{job_id}/{JOB_META_FILENAME}")
    assert meta_dl.status_code == 404
    meta_prev = client.get(f"/preview/{job_id}/{JOB_META_FILENAME}")
    assert meta_prev.status_code == 404

    # Expired job should be excluded
    expired_id = "e" * 32
    exp_dir = app.config["OUTPUT_FOLDER"] / expired_id
    exp_dir.mkdir(parents=True, exist_ok=True)
    (exp_dir / "old.txt").write_bytes(b"old")
    old_ts = time.time() - (app.config["FILE_RETENTION_MINUTES"] * 60 + 120)
    (exp_dir / JOB_META_FILENAME).write_text(
        json.dumps({
            "job_id": expired_id,
            "tool_name": "Old Tool",
            "tool_endpoint": "",
            "created_at": old_ts,
            "files": [{"name": "old.txt", "filename": "old.txt", "size": 3, "download_url": f"/download/{expired_id}/old.txt"}],
            "zip_url": None,
        }),
        encoding="utf-8",
    )
    os.utime(exp_dir / "old.txt", (old_ts, old_ts))

    # Legacy job without elapsed_seconds should still surface elapsed_seconds: null
    legacy_id = "d" * 32
    legacy_dir = app.config["OUTPUT_FOLDER"] / legacy_id
    legacy_dir.mkdir(parents=True, exist_ok=True)
    (legacy_dir / "legacy.txt").write_bytes(b"ok")
    (legacy_dir / JOB_META_FILENAME).write_text(
        json.dumps({
            "job_id": legacy_id,
            "tool_name": "Legacy Tool",
            "tool_endpoint": "",
            "created_at": time.time(),
            "files": [{"name": "legacy.txt", "filename": "legacy.txt", "size": 2, "download_url": f"/download/{legacy_id}/legacy.txt"}],
            "zip_url": None,
        }),
        encoding="utf-8",
    )

    rec = client.get("/api/recent-jobs")
    assert rec.status_code == 200
    body = rec.get_json()
    assert body["status"] == "ok"
    ids = [j["job_id"] for j in body["jobs"]]
    assert job_id in ids
    assert legacy_id in ids
    assert expired_id not in ids

    job_entry = next(j for j in body["jobs"] if j["job_id"] == job_id)
    assert job_entry["tool_name"] == "Convert Image"
    assert job_entry["elapsed_seconds"] == conv_json["elapsed_seconds"]
    assert 0 < job_entry["expires_in_seconds"] <= app.config["FILE_RETENTION_MINUTES"] * 60
    filenames = [f["filename"] for f in job_entry["files"]]
    assert JOB_META_FILENAME not in filenames
    assert any(fn.endswith(".jpg") for fn in filenames)

    legacy_entry = next(j for j in body["jobs"] if j["job_id"] == legacy_id)
    assert legacy_entry["elapsed_seconds"] is None


def test_delete_recent_job_csrf_validation_active_guard_and_cleanup(app, client, csrf_headers):
    # Create a finished job
    conv = client.post(
        "/image/convert/process",
        headers=csrf_headers,
        data={
            "target_format": "webp",
            "quality": "85",
            "files": (io.BytesIO(_png_bytes()), "card.png"),
        },
        content_type="multipart/form-data",
    )
    job_id = conv.get_json()["job_id"]
    job_dir = app.config["OUTPUT_FOLDER"] / job_id
    assert job_dir.is_dir()

    # 1. Missing CSRF -> 403
    no_csrf = client.delete(f"/api/recent-jobs/{job_id}")
    assert no_csrf.status_code == 403
    assert no_csrf.get_json()["code"] == "csrf_error"

    # 2. Invalid / traversal job IDs -> 400
    for bad_id in ("not-a-hex-id", "1234", "g" * 32):
        r_bad = client.delete(f"/api/recent-jobs/{bad_id}", headers=csrf_headers)
        assert r_bad.status_code == 400
        assert r_bad.get_json()["code"] == "invalid_job_id"

    # 3. Active running job -> 409 and directory preserved
    active_id = "f" * 32
    active_dir = app.config["OUTPUT_FOLDER"] / active_id
    active_dir.mkdir(parents=True, exist_ok=True)
    (active_dir / "working.bin").write_bytes(b"in-progress")
    mgr = app.extensions["job_manager"]
    active_job = Job(active_id, entries=None, output_dir=active_dir, total=1)
    active_job.state = "running"
    mgr._jobs[active_id] = active_job
    try:
        r_act = client.delete(f"/api/recent-jobs/{active_id}", headers=csrf_headers)
        assert r_act.status_code == 409
        assert r_act.get_json()["code"] == "job_active"
        assert active_dir.is_dir()
    finally:
        mgr._jobs.pop(active_id, None)

    # 4. Finished idle job -> 200 and deleted
    r_ok = client.delete(f"/api/recent-jobs/{job_id}", headers=csrf_headers)
    assert r_ok.status_code == 200
    assert r_ok.get_json()["deleted"] == job_id
    assert not job_dir.exists()

    # 5. Deleting again -> 404
    r_404 = client.delete(f"/api/recent-jobs/{job_id}", headers=csrf_headers)
    assert r_404.status_code == 404


def test_shell_embeds_history_drawer_chain_map_and_presets_script(client):
    resp = client.get("/image/convert")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="ot-history-toggle"' in html
    assert 'id="ot-history-drawer"' in html
    assert 'id="ot-chain-map"' in html
    assert "js/core/chain.js" in html
    assert "js/core/presets.js" in html


def test_async_status_endpoint_propagates_job_elapsed_seconds(app, client):
    job_id = "c" * 32
    out_dir = app.config["OUTPUT_FOLDER"] / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "upscaled.png"
    out_file.write_bytes(_png_bytes())

    mgr = app.extensions["job_manager"]
    job = Job(job_id, entries=None, output_dir=out_dir, total=1)
    job.done = 1
    job.elapsed_seconds = 12.4
    job.state = "done"
    job.processed = [{
        "name": "sample.png",
        "status": "success",
        "output": "upscaled.png",
        "original_size": 100,
        "new_size": out_file.stat().st_size,
    }]
    mgr._jobs[job_id] = job
    try:
        resp = client.get(f"/image/upscale/status/{job_id}")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["state"] == "done"
        assert data["elapsed_seconds"] == 12.4

        meta_data = json.loads((out_dir / JOB_META_FILENAME).read_text(encoding="utf-8"))
        assert meta_data["elapsed_seconds"] == 12.4

        rec = client.get("/api/recent-jobs").get_json()
        entry = next(j for j in rec["jobs"] if j["job_id"] == job_id)
        assert entry["elapsed_seconds"] == 12.4
    finally:
        mgr._jobs.pop(job_id, None)
