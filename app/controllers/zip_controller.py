import shutil

from flask import Blueprint, current_app, render_template, request

from ..extensions import limiter
from ..services import archive_service
from ..utils.file_utils import save_uploaded_files
from .helpers import build_job_response, error_response, get_upload_files, new_job_dirs

bp = Blueprint("zip", __name__, url_prefix="/zip")


# 1. KOMPRES FOLDER/FILE KE ARSIP (ZIP, 7Z, RAR)
@bp.get("/folder")
def folder_page():
    cfg = current_app.config
    rar_exe = archive_service.find_winrar()
    return render_template(
        "zip/folder.html",
        max_files=cfg["MAX_FILES_MERGE"],
        max_mb=cfg["MAX_UPLOAD_MB"],
        compression_levels=archive_service.COMPRESSION_LEVELS,
        default_compression=archive_service.DEFAULT_COMPRESSION,
        winrar_ready=rar_exe is not None,
    )


@bp.post("/folder/process")
@limiter.limit("10 per minute")
def folder_process():
    cfg = current_app.config
    files, error = get_upload_files(cfg["MAX_FILES_MERGE"])
    if error:
        return error_response(error, 400)

    fmt = request.form.get("format", "zip").lower()
    if fmt not in ("zip", "7z", "rar"):
        return error_response("Format arsip tidak valid.", 400)

    zip_name = archive_service.clean_zip_name(request.form.get("zip_name"))
    job_id, upload_dir, output_dir = new_job_dirs()
    work_dir = upload_dir / "_work"

    try:
        if fmt == "7z":
            out_name = f"{zip_name}.7z"
            outcome = archive_service.compress_to_7z(files, output_dir / out_name, work_dir)
            badge = "7Z"
        elif fmt == "rar":
            rar_exe = archive_service.find_winrar()
            if not rar_exe:
                return error_response(
                    "WinRAR (rar.exe) tidak ditemukan. Tidak bisa membuat file RAR.",
                    503,
                    code="dependency_missing",
                )
            out_name = f"{zip_name}.rar"
            outcome = archive_service.compress_to_rar(files, output_dir / out_name, work_dir, rar_exe)
            badge = "RAR"
        else:
            out_name = f"{zip_name}.zip"
            outcome = archive_service.zip_files(
                files, output_dir / out_name, work_dir,
                request.form.get("compression", archive_service.DEFAULT_COMPRESSION),
            )
            badge = "ZIP"

        if outcome.get("error"):
            return error_response(outcome["error"], 400 if outcome.get("count", 0) == 0 else 500)

        out_path = output_dir / out_name
        if not out_path.is_file():
            return error_response("File arsip tidak berhasil dibuat.", 500)

        results = [{
            "name": out_name,
            "status": "success",
            "output": out_name,
            "original_size": outcome.get("original_size", 0),
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": badge,
        }]
        for failure in outcome.get("failed", []):
            results.append({"name": failure["name"], "status": "failed", "error": failure["error"]})
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    return build_job_response(job_id, results, output_dir, show_savings=False)


# 2. EKSTRAK ARSIP (ZIP, RAR, 7Z) KE ZIP BARU
@bp.get("/extract")
def extract_page():
    return render_template("zip/extract.html", max_files=20, max_mb=current_app.config["MAX_UPLOAD_MB"])


@bp.post("/extract/process")
@limiter.limit("10 per minute")
def extract_process():
    cfg = current_app.config
    files, error = get_upload_files(20)
    if error:
        return error_response(error, 400)

    job_id, upload_dir, output_dir = new_job_dirs()
    work_dir = upload_dir / "_work"

    try:
        entries = save_uploaded_files(
            files, upload_dir, {".zip", ".rar", ".7z"},
            validator=archive_service.is_archive_file,
        )
        valid = [e for e in entries if e["path"] is not None]

        max_bytes = cfg["ARCHIVE_MAX_EXTRACT_MB"] * 1024 * 1024
        max_files = cfg["ARCHIVE_MAX_EXTRACT_FILES"]
        outcome = archive_service.extract_archives_to_zip(
            valid, output_dir, work_dir, max_bytes=max_bytes, max_files=max_files,
        )

        results = []
        for item in outcome["succeeded"]:
            results.append({
                "name": item["name"],
                "status": "success",
                "output": item["output"],
                "original_size": item["original_size"],
                "new_size": item["new_size"],
                "saved_percent": 0,
                "kept_original": False,
                "badge": "ZIP",
            })

        for f in outcome["failed"]:
            results.append({"name": f["name"], "status": "failed", "error": f["error"]})

        for e in entries:
            if e["path"] is None:
                results.append({"name": e["original_name"], "status": "failed", "error": e["error"]})
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    return build_job_response(job_id, results, output_dir, show_savings=False)
