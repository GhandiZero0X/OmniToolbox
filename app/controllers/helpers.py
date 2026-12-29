import math
import time
from pathlib import Path

from flask import current_app, g, has_request_context, jsonify, request, url_for

from ..services.archive_service import make_zip
from ..utils.file_utils import human_size, new_job_id, write_job_meta
from ..utils.tool_registry import resolve_tool_for_endpoint

ZIP_NAME = "OmniToolbox_hasil.zip"
PREVIEW_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

_DEFAULT_ERROR_CODES = {
    400: "bad_request",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    413: "payload_too_large",
    429: "rate_limited",
    500: "internal_error",
    502: "upstream_error",
    503: "service_unavailable",
    504: "timeout",
}


def error_response(message: str, status_code: int = 400, code: str | None = None):
    """
    Format error JSON terstandar:
      {"status": "error", "code": "...", "message": "...", "error": "..."}
    Field 'error' dipertahankan sebagai alias kompatibilitas untuk template lama.
    """
    resolved_code = code or _DEFAULT_ERROR_CODES.get(status_code, "error")
    return jsonify({
        "status": "error",
        "code": resolved_code,
        "message": message,
        "error": message,
    }), status_code


def new_job_dirs():
    """Buat job baru: (job_id, folder upload sementara, folder output)."""
    cfg = current_app.config
    job_id = new_job_id()
    upload_dir = Path(cfg["UPLOAD_FOLDER"]) / job_id
    output_dir = Path(cfg["OUTPUT_FOLDER"]) / job_id
    output_dir.mkdir(parents=True, exist_ok=True)
    return job_id, upload_dir, output_dir


def get_upload_files(max_files=None):
    """Ambil file dari request. Mengembalikan (files, pesan_error)."""
    limit = max_files or current_app.config["MAX_FILES_PER_REQUEST"]
    files = [f for f in request.files.getlist("files") if f and f.filename]
    if not files:
        return None, "Belum ada file yang dipilih."
    if len(files) > limit:
        return None, f"Maksimal {limit} file sekali proses."
    return files, None


def resolve_elapsed_seconds(elapsed_seconds: float | None = None) -> float | None:
    """
    Hitung durasi proses dalam detik (dibulatkan 2 desimal, minimal 0.01 saat > 0).
    Jika tidak diberikan secara eksplisit, gunakan g.request_start_time.
    """
    raw: float | None = None
    if elapsed_seconds is not None and not isinstance(elapsed_seconds, bool):
        try:
            parsed = float(elapsed_seconds)
            if math.isfinite(parsed) and parsed >= 0:
                raw = parsed
        except (TypeError, ValueError):
            raw = None
    elif has_request_context():
        start_time = getattr(g, "request_start_time", None)
        if start_time is not None:
            raw = max(0.0, time.perf_counter() - float(start_time))

    if raw is None:
        return None
    rounded = round(raw, 2)
    return 0.01 if raw > 0 and rounded == 0.0 else rounded


def build_job_payload(job_id: str, results: list, output_dir, show_savings: bool = True,
                      previews: bool = False, elapsed_seconds: float | None = None) -> dict:
    """
    Susun data hasil proses untuk frontend (lengkap dengan link unduhan).
    Aman dipanggil berulang kali untuk job yang sama (ZIP hanya dibuat sekali).

    show_savings=True  -> fitur kompres (menampilkan persen hemat)
    show_savings=False -> fitur konversi/edit (ukuran bisa naik atau turun)
    previews=True      -> sertakan link pratinjau untuk hasil berupa gambar
    """
    output_dir = Path(output_dir)
    resolved_elapsed = resolve_elapsed_seconds(elapsed_seconds)
    success = [r for r in results if r["status"] == "success"]
    failed = [r for r in results if r["status"] != "success"]

    for item in success:
        item["url"] = url_for("main.download", job_id=job_id, filename=item["output"])
        item["original_size_h"] = human_size(item["original_size"])
        item["new_size_h"] = human_size(item["new_size"])
        if previews and Path(item["output"]).suffix.lower() in PREVIEW_EXTENSIONS:
            item["preview_url"] = url_for("main.preview", job_id=job_id, filename=item["output"])
            if item.get("thumb"):
                item["thumb_url"] = url_for("main.preview", job_id=job_id, filename=item["thumb"])

    # Lebih dari satu file berhasil: sediakan ZIP
    zip_url = None
    if len(success) >= 2:
        zip_path = output_dir / ZIP_NAME
        if not zip_path.exists():
            make_zip(zip_path, [output_dir / item["output"] for item in success])
        zip_url = url_for("main.download", job_id=job_id, filename=ZIP_NAME)

    total_original = sum(item["original_size"] for item in success)
    total_new = sum(item["new_size"] for item in success)
    saved_percent = (1 - total_new / total_original) * 100 if total_original else 0

    if success:
        tool_info = resolve_tool_for_endpoint(request.endpoint if request else None)
        meta_files = [
            {
                "name": item.get("name") or item["output"],
                "filename": item["output"],
                "size": item["new_size"],
                "download_url": item["url"],
            }
            for item in success
            if item.get("output")
        ]
        write_job_meta(
            output_dir=output_dir,
            job_id=job_id,
            tool_name=tool_info["name"] if tool_info else "OmniToolbox",
            tool_endpoint=tool_info["endpoint"] if tool_info else "",
            files=meta_files,
            zip_url=zip_url,
            elapsed_seconds=resolved_elapsed,
        )

    return {
        "job_id": job_id,
        "results": results,
        "zip_url": zip_url,
        "elapsed_seconds": resolved_elapsed,
        "summary": {
            "success": len(success),
            "failed": len(failed),
            "original_size_h": human_size(total_original),
            "new_size_h": human_size(total_new),
            "saved_percent": round(max(saved_percent, 0.0), 1),
            "show_savings": show_savings,
        },
    }


def build_job_response(job_id: str, results: list, output_dir, show_savings: bool = True,
                       previews: bool = False, elapsed_seconds: float | None = None):
    """Versi JSON dari build_job_payload (untuk proses yang selesai dalam satu request)."""
    return jsonify(build_job_payload(job_id, results, output_dir, show_savings, previews, elapsed_seconds))
