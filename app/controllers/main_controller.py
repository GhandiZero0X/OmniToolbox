import shutil
from pathlib import Path

from flask import Blueprint, abort, current_app, jsonify, render_template, request, send_from_directory, url_for

from ..extensions import limiter
from ..services.system_status_service import get_system_status
from ..utils.file_utils import JOB_META_FILENAME, is_valid_job_id, list_recent_jobs
from ..utils.tool_registry import build_chain_catalog
from .helpers import PREVIEW_EXTENSIONS, ZIP_NAME, error_response

bp = Blueprint("main", __name__)


def _job_directory(job_id: str) -> Path:
    if not is_valid_job_id(job_id):
        abort(404)
    directory = Path(current_app.config["OUTPUT_FOLDER"]) / job_id
    if not directory.is_dir():
        abort(404)
    return directory


def _is_hidden_asset(filename: str) -> bool:
    parts = Path(filename).parts
    return any(p == JOB_META_FILENAME or p.startswith(".") for p in parts)


@bp.get("/")
def index():
    return render_template("index.html")


@bp.get("/api/system-status")
@limiter.limit("60 per minute")
def system_status():
    """Cek kesiapan dependensi lokal (di-cache TTL, ?refresh=1 untuk paksa cek ulang)."""
    refresh = request.args.get("refresh", "").lower() in ("1", "true", "yes")
    return jsonify(get_system_status(current_app.config, force_refresh=refresh))


@bp.get("/api/tools/chain-map")
@limiter.exempt
def tools_chain_map():
    """Katalog alat yang mendukung input file untuk fitur Tool Chaining (Send to Tool)."""
    return jsonify(status="ok", tools=build_chain_catalog())


@bp.get("/api/recent-jobs")
@limiter.exempt
def recent_jobs():
    """Daftar job terbaru di OUTPUT_FOLDER beserta sisa waktu retensi."""
    cfg = current_app.config
    jobs = list_recent_jobs(
        output_root=cfg["OUTPUT_FOLDER"],
        retention_minutes=cfg["FILE_RETENTION_MINUTES"],
        download_url_builder=lambda jid, fname: url_for("main.download", job_id=jid, filename=fname),
        max_jobs=30,
        zip_name=ZIP_NAME,
    )
    return jsonify(
        status="ok",
        retention_minutes=cfg["FILE_RETENTION_MINUTES"],
        jobs=jobs,
    )


@bp.delete("/api/recent-jobs/<job_id>")
@limiter.limit("30 per minute")
def delete_recent_job(job_id):
    """Hapus direktori output job yang sudah selesai secara aman (CSRF-protected)."""
    if not is_valid_job_id(job_id):
        return error_response("Job ID tidak valid.", 400, "invalid_job_id")

    active_ids = set()
    for key in ("job_manager", "io_job_manager", "ai_job_manager"):
        mgr = current_app.extensions.get(key)
        if mgr is not None:
            active_ids |= mgr.active_job_ids()

    if job_id in active_ids:
        return error_response("Job sedang berjalan dan tidak dapat dihapus sekarang.", 409, "job_active")

    out_dir = Path(current_app.config["OUTPUT_FOLDER"]) / job_id
    if not out_dir.is_dir():
        return error_response("Job tidak ditemukan atau sudah dihapus.", 404, "not_found")

    shutil.rmtree(out_dir, ignore_errors=True)
    up_dir = Path(current_app.config["UPLOAD_FOLDER"]) / job_id
    if up_dir.is_dir():
        shutil.rmtree(up_dir, ignore_errors=True)

    return jsonify(status="ok", deleted=job_id)


@bp.get("/download/<job_id>/<path:filename>")
@limiter.exempt
def download(job_id, filename):
    """Unduh file hasil proses. Menolak dotfiles/.job_meta.json dan path traversal."""
    if _is_hidden_asset(filename):
        abort(404)
    return send_from_directory(_job_directory(job_id), filename, as_attachment=True)


@bp.get("/preview/<job_id>/<path:filename>")
@limiter.exempt
def preview(job_id, filename):
    """Tampilkan hasil berupa gambar langsung di browser (hanya JPG/PNG/WebP)."""
    if _is_hidden_asset(filename) or Path(filename).suffix.lower() not in PREVIEW_EXTENSIONS:
        abort(404)
    return send_from_directory(_job_directory(job_id), filename, as_attachment=False)
