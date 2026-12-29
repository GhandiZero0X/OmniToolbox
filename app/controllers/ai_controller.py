import shutil
from functools import partial

from flask import Blueprint, current_app, jsonify, render_template, request, url_for

from ..extensions import limiter
from ..services import image_service, ocr_service, pdf_service, video_service, whisper_service
from ..services.job_service import Job
from ..utils.file_utils import is_valid_job_id, save_uploaded_files
from ..utils.validators import is_audio_file, is_video_file
from .helpers import build_job_payload, error_response, get_upload_files, new_job_dirs

bp = Blueprint("ai", __name__, url_prefix="/ai")


def _is_media_file(path) -> bool:
    return is_video_file(path) or is_audio_file(path)


def _is_ocr_input(path) -> bool:
    if path.suffix.lower() == ".pdf":
        return pdf_service.is_pdf_file(path)
    return image_service.is_image_file(path)


# =========================================================
# 1. AUDIO / VIDEO TRANSCRIBER & SUBTITLE GENERATOR (Whisper)
# =========================================================

@bp.get("/transcribe")
def transcribe_page():
    cfg = current_app.config
    whisper_ok = whisper_service.is_whisper_available()
    ffmpeg_ok = video_service.find_ffmpeg(cfg["FFMPEG_PATH"]) is not None
    default_model = cfg.get("WHISPER_MODEL_DEFAULT", "base")
    if default_model not in whisper_service.WHISPER_MODELS:
        default_model = "base"

    return render_template(
        "ai/transcribe.html",
        max_files=1,
        max_mb=cfg["MAX_UPLOAD_MB"],
        accept=",".join(sorted(whisper_service.SUPPORTED_INPUT)),
        models=whisper_service.WHISPER_MODELS,
        default_model=default_model,
        languages=whisper_service.WHISPER_LANGUAGES,
        whisper_ready=whisper_ok and ffmpeg_ok,
        whisper_lib_ready=whisper_ok,
        ffmpeg_ready=ffmpeg_ok,
        setup_hint=whisper_service.SETUP_HINT,
    )


@bp.post("/transcribe/process")
@limiter.limit("3 per minute")
def transcribe_process():
    cfg = current_app.config
    ffmpeg = video_service.find_ffmpeg(cfg["FFMPEG_PATH"])
    if not whisper_service.is_whisper_available() or not ffmpeg:
        return error_response(whisper_service.SETUP_HINT, 503, "dependency_missing")

    files, error = get_upload_files(1)
    if error:
        return error_response(error, 400)

    model_size = (request.form.get("model_size") or cfg.get("WHISPER_MODEL_DEFAULT", "base")).strip().lower()
    if model_size not in whisper_service.WHISPER_MODELS:
        return error_response("Invalid Whisper model size. Choose tiny, base, small, or medium.", 400, "invalid_model")

    language = (request.form.get("language") or "auto").strip().lower()
    if language not in whisper_service.WHISPER_LANGUAGES:
        return error_response("Unsupported language selection.", 400, "invalid_language")

    raw_formats = request.form.getlist("output_formats")
    output_formats = {f.strip().lower() for f in raw_formats if f.strip().lower() in whisper_service.SUBTITLE_FORMATS}
    if not output_formats:
        output_formats = {"txt", "srt"}

    burn_subtitles = request.form.get("burn_subtitles") in ("1", "true", "on", "yes")

    manager = current_app.extensions["ai_job_manager"]
    if not manager.has_room(1):
        return error_response("Local AI queue is busy. Please try again shortly.", 503, "queue_full")

    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        entries = save_uploaded_files(
            files, upload_dir, whisper_service.SUPPORTED_INPUT, validator=_is_media_file
        )
        if not entries or entries[0]["path"] is None:
            reason = entries[0]["error"] if entries else "Invalid audio or video file."
            shutil.rmtree(upload_dir, ignore_errors=True)
            shutil.rmtree(output_dir, ignore_errors=True)
            return error_response(reason, 400, "invalid_media")
    except Exception:
        shutil.rmtree(upload_dir, ignore_errors=True)
        shutil.rmtree(output_dir, ignore_errors=True)
        raise

    media_entry = entries[0]
    media_path = media_entry["path"]
    is_vid = media_path.suffix.lower() in video_service.SUPPORTED_INPUT
    work_dir = upload_dir / "_work"

    job = Job(job_id, entries=None, output_dir=output_dir, total=100, auto_progress=False)

    task_func = partial(
        whisper_service.transcribe_media,
        media_path,
        output_dir,
        work_dir,
        media_entry["original_name"],
        ffmpeg,
        model_size=model_size,
        language=language,
        output_formats=output_formats,
        burn_subtitles=burn_subtitles,
        is_video=is_vid,
        device=cfg.get("WHISPER_DEVICE", "auto"),
        compute_type=cfg.get("WHISPER_COMPUTE_TYPE", "int8"),
        timeout=cfg["VIDEO_TIMEOUT_SECONDS"],
        progress_cb=lambda done, total=100: manager.update_progress(job, done=done, total=total),
    )

    manager.submit(
        job,
        [(media_entry["original_name"], task_func)],
        on_finish=lambda: shutil.rmtree(upload_dir, ignore_errors=True),
    )

    return jsonify(
        job_id=job_id,
        total=100,
        status_url=url_for("ai.transcribe_status", job_id=job_id),
    ), 202


@bp.get("/transcribe/status/<job_id>")
@limiter.exempt
def transcribe_status(job_id):
    job = current_app.extensions["ai_job_manager"].get(job_id) if is_valid_job_id(job_id) else None
    if job is None:
        return error_response("Transcription job not found or expired.", 404, "not_found")

    if job.state != "done":
        return jsonify(job.to_dict())

    raw = job.final_results()
    bundle = raw[0] if raw and isinstance(raw[0], dict) and "results" in raw[0] else {"results": raw, "preview_text": ""}
    results = bundle.get("results") or []

    payload = build_job_payload(
        job_id, results, job.output_dir, show_savings=False, elapsed_seconds=job.elapsed_seconds
    )
    payload["preview_text"] = bundle.get("preview_text", "")
    payload["detected_language"] = bundle.get("detected_language", "")
    payload["segment_count"] = bundle.get("segment_count", 0)
    return jsonify(state="done", **payload)


# =========================================================
# 2. OCR IMAGE & SCANNED PDF (Tesseract)
# =========================================================

@bp.get("/ocr")
def ocr_page():
    cfg = current_app.config
    pytess_ok = ocr_service.is_pytesseract_available()
    tess_bin = ocr_service.find_tesseract(cfg.get("TESSERACT_PATH", ""))
    return render_template(
        "ai/ocr.html",
        max_files=10,
        max_mb=cfg["MAX_UPLOAD_MB"],
        max_pages=cfg["PDF_RENDER_MAX_PAGES"],
        accept=",".join(sorted(ocr_service.SUPPORTED_INPUT)),
        ocr_ready=pytess_ok and (tess_bin is not None),
        setup_hint=ocr_service.SETUP_HINT,
    )


@bp.post("/ocr/process")
@limiter.limit("5 per minute")
def ocr_process():
    cfg = current_app.config
    tess_bin = ocr_service.find_tesseract(cfg.get("TESSERACT_PATH", ""))
    if not ocr_service.is_pytesseract_available() or not tess_bin:
        return error_response(ocr_service.SETUP_HINT, 503, "dependency_missing")

    files, error = get_upload_files(10)
    if error:
        return error_response(error, 400)

    language, lang_err = ocr_service.validate_ocr_language(request.form.get("language", "eng"))
    if lang_err:
        return error_response(lang_err, 400, "invalid_language")

    output_mode = (request.form.get("output_mode") or "text").strip().lower()
    if output_mode not in ocr_service.OCR_OUTPUT_MODES:
        return error_response("Invalid OCR output mode.", 400, "bad_request")

    text_format = (request.form.get("text_format") or "txt").strip().lower()
    if text_format not in ocr_service.OCR_TEXT_FORMATS:
        text_format = "txt"

    try:
        dpi = int(request.form.get("dpi", 200))
    except (TypeError, ValueError):
        dpi = 200
    if dpi not in ocr_service.OCR_DPI_CHOICES:
        dpi = 200

    manager = current_app.extensions["ai_job_manager"]
    if not manager.has_room(1):
        return error_response("Local AI queue is busy. Please try again shortly.", 503, "queue_full")

    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        entries = save_uploaded_files(
            files, upload_dir, ocr_service.SUPPORTED_INPUT, validator=_is_ocr_input
        )
    except Exception:
        shutil.rmtree(upload_dir, ignore_errors=True)
        shutil.rmtree(output_dir, ignore_errors=True)
        raise

    valid_count = sum(1 for e in entries if e["path"] is not None)
    if valid_count == 0:
        shutil.rmtree(upload_dir, ignore_errors=True)
        shutil.rmtree(output_dir, ignore_errors=True)
        first_err = entries[0]["error"] if entries else "No valid image or PDF files uploaded."
        return error_response(first_err, 400, "invalid_file")

    job = Job(job_id, entries=None, output_dir=output_dir, total=valid_count, auto_progress=False)

    task_func = partial(
        ocr_service.run_ocr_batch,
        entries,
        output_dir,
        tess_bin,
        language=language,
        output_mode=output_mode,
        text_format=text_format,
        dpi=dpi,
        max_pages=cfg["PDF_RENDER_MAX_PAGES"],
        progress_cb=lambda done, total=None: manager.update_progress(job, done=done, total=total),
    )

    manager.submit(
        job,
        [("OCR", task_func)],
        on_finish=lambda: shutil.rmtree(upload_dir, ignore_errors=True),
    )

    return jsonify(
        job_id=job_id,
        total=valid_count,
        status_url=url_for("ai.ocr_status", job_id=job_id),
    ), 202


@bp.get("/ocr/status/<job_id>")
@limiter.exempt
def ocr_status(job_id):
    job = current_app.extensions["ai_job_manager"].get(job_id) if is_valid_job_id(job_id) else None
    if job is None:
        return error_response("OCR job not found or expired.", 404, "not_found")

    if job.state != "done":
        return jsonify(job.to_dict())

    raw = job.final_results()
    bundle = raw[0] if raw and isinstance(raw[0], dict) and "results" in raw[0] else {"results": raw, "preview_text": ""}
    results = bundle.get("results") or []

    payload = build_job_payload(
        job_id, results, job.output_dir, show_savings=False, elapsed_seconds=job.elapsed_seconds
    )
    payload["preview_text"] = bundle.get("preview_text", "")
    return jsonify(state="done", **payload)
