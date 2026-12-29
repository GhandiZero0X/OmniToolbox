import shutil

from flask import Blueprint, current_app, jsonify, render_template, request, url_for

from ..extensions import limiter
from ..services import data_service, image_service, rename_service
from ..utils.file_utils import save_uploaded_files, write_job_meta
from .helpers import build_job_payload, error_response, get_upload_files, new_job_dirs, resolve_elapsed_seconds

bp = Blueprint("utils", __name__, url_prefix="/utils")


# =========================================================
# 1. DATA FORMATTER & CONVERTER + IMAGE <-> BASE64
# =========================================================

@bp.get("/data-formatter")
def data_formatter_page():
    return render_template(
        "utils/data_formatter.html",
        max_mb=current_app.config["MAX_UPLOAD_MB"],
        img_accept=",".join(sorted(image_service.SUPPORTED_INPUT)),
        data_accept=",".join(sorted(data_service.ALLOWED_DATA_EXTS)),
    )


@bp.post("/data-formatter/process")
@limiter.limit("30 per minute")
def data_formatter_process():
    raw_text = ""
    filename_hint = ""

    uploaded = request.files.get("file")
    if uploaded and uploaded.filename:
        filename_hint = uploaded.filename
        raw_bytes = uploaded.read(data_service.MAX_TEXT_BYTES + 1)
        if len(raw_bytes) > data_service.MAX_TEXT_BYTES:
            return error_response("Uploaded text file exceeds the 5 MB limit.", 400, "payload_too_large")
        try:
            raw_text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            return error_response("File must be valid UTF-8 text.", 400, "invalid_encoding")
    else:
        raw_text = request.form.get("raw_text", "")

    input_format = request.form.get("input_format", "auto")
    output_format = request.form.get("output_format", "json")
    action = request.form.get("action", "beautify")
    indent = request.form.get("indent", "2")

    try:
        result = data_service.process_structured_data(
            raw_text=raw_text,
            input_format=input_format,
            output_format=output_format,
            action=action,
            indent=indent,
            filename_hint=filename_hint,
        )
    except data_service.DataError as exc:
        return error_response(exc.message, exc.status_code, exc.code)
    except Exception:  # noqa: BLE001
        return error_response("Failed to process structured data.", 500, "internal_error")

    return jsonify(result)


@bp.post("/data-formatter/image-base64")
@limiter.limit("20 per minute")
def data_formatter_image_base64():
    direction = request.form.get("direction", "encode").lower()

    if direction == "encode":
        upload = request.files.get("image_file")
        if not upload or not upload.filename:
            return error_response("Select an image file to encode.", 400, "empty_upload")

        _job_id, upload_dir, output_dir = new_job_dirs()
        try:
            entries = save_uploaded_files(
                [upload], upload_dir, image_service.SUPPORTED_INPUT,
                validator=image_service.is_image_file,
            )
            if not entries or entries[0]["path"] is None:
                msg = entries[0]["error"] if entries else "Invalid image file."
                return error_response(msg, 400, "invalid_image")
            result = data_service.image_to_base64(entries[0]["path"], entries[0]["original_name"])
        except data_service.DataError as exc:
            return error_response(exc.message, exc.status_code, exc.code)
        except Exception:  # noqa: BLE001
            return error_response("Failed to encode image.", 500, "internal_error")
        finally:
            shutil.rmtree(upload_dir, ignore_errors=True)
            shutil.rmtree(output_dir, ignore_errors=True)

        return jsonify(result)

    if direction == "decode":
        raw_b64 = request.form.get("base64_input", "")
        job_id, upload_dir, output_dir = new_job_dirs()
        try:
            info = data_service.base64_to_image(raw_b64, output_dir)
            dl_url = url_for("main.download", job_id=job_id, filename=info["output"])
            preview_url = (
                url_for("main.preview", job_id=job_id, filename=info["output"])
                if info["output"].lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
                else None
            )
            write_job_meta(
                output_dir=output_dir,
                job_id=job_id,
                tool_name="Data Formatter (Base64)",
                tool_endpoint="utils.data_formatter_page",
                files=[{"name": info["output"], "filename": info["output"], "size": info["bytes"], "download_url": dl_url}],
                elapsed_seconds=resolve_elapsed_seconds(),
            )
            return jsonify(
                status="ok",
                direction="decode",
                job_id=job_id,
                url=dl_url,
                preview_url=preview_url,
                **info,
            )
        except data_service.DataError as exc:
            shutil.rmtree(output_dir, ignore_errors=True)
            return error_response(exc.message, exc.status_code, exc.code)
        except Exception:  # noqa: BLE001
            shutil.rmtree(output_dir, ignore_errors=True)
            return error_response("Failed to decode Base64 image.", 500, "internal_error")
        finally:
            shutil.rmtree(upload_dir, ignore_errors=True)

    return error_response("Invalid direction. Use 'encode' or 'decode'.", 400, "bad_request")


# =========================================================
# 2. BULK FILE RENAMER
# =========================================================

@bp.get("/bulk-rename")
def bulk_rename_page():
    cfg = current_app.config
    return render_template(
        "utils/bulk_rename.html",
        max_files=cfg["MAX_FILES_MERGE"],
        max_mb=cfg["MAX_UPLOAD_MB"],
    )


@bp.post("/bulk-rename/process")
@limiter.limit("15 per minute")
def bulk_rename_process():
    cfg = current_app.config
    files, error = get_upload_files(cfg["MAX_FILES_MERGE"])
    if error:
        return error_response(error, 400)

    try:
        start_num = int(request.form.get("start_num", 1))
        pad_width = int(request.form.get("pad_width", 3))
    except (TypeError, ValueError):
        return error_response("Start number and padding width must be integers.", 400, "invalid_rule")

    sep = request.form.get("separator", "_")
    if sep == "space":
        sep = " "

    opts = rename_service.RenameOptions(
        prefix=request.form.get("prefix", ""),
        suffix=request.form.get("suffix", ""),
        find_text=request.form.get("find_text", ""),
        replace_text=request.form.get("replace_text", ""),
        use_regex=request.form.get("use_regex") in ("1", "true", "on", "yes"),
        case_sensitive=request.form.get("case_sensitive") in ("1", "true", "on", "yes"),
        case_mode=request.form.get("case_mode", "keep"),
        numbering=request.form.get("numbering", "none"),
        start_num=start_num,
        pad_width=pad_width,
        separator=sep,
        extension_mode=request.form.get("extension_mode", "keep"),
        preserve_folders=request.form.get("preserve_folders") in ("1", "true", "on", "yes"),
    )

    job_id, upload_dir, output_dir = new_job_dirs()
    out_zip_name = "renamed_files.zip"
    try:
        outcome = rename_service.bulk_rename_to_zip(
            files, output_dir / out_zip_name, upload_dir / "_work", opts
        )
    except rename_service.RenameError as exc:
        shutil.rmtree(upload_dir, ignore_errors=True)
        shutil.rmtree(output_dir, ignore_errors=True)
        return error_response(exc.message, exc.status_code, exc.code)
    except Exception:  # noqa: BLE001
        shutil.rmtree(upload_dir, ignore_errors=True)
        shutil.rmtree(output_dir, ignore_errors=True)
        return error_response("Failed to rename and package files.", 500, "internal_error")
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = [{
        "name": out_zip_name,
        "status": "success",
        "output": out_zip_name,
        "original_size": outcome["original_size"],
        "new_size": outcome["new_size"],
        "saved_percent": 0,
        "kept_original": False,
        "badge": f"{outcome['count']} FILES",
        "info": f"{sum(1 for c in outcome['changes'] if c['changed'])} renamed",
    }]

    payload = build_job_payload(job_id, results, output_dir, show_savings=False)
    payload["changes"] = outcome["changes"]
    return jsonify(payload)
