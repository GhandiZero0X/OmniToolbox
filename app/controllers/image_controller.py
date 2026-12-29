import shutil
from functools import partial

from flask import Blueprint, current_app, jsonify, render_template, request, url_for

from ..extensions import limiter
from ..services import image_service, image_tools_service, upscale_service, watermark_service, bg_service
from ..services.job_service import Job
from ..utils.file_utils import merge_results, save_uploaded_files
from .helpers import (
    build_job_payload,
    build_job_response,
    error_response,
    get_upload_files,
    new_job_dirs,
)

bp = Blueprint("image", __name__, url_prefix="/image")


def _page_context() -> dict:
    return {
        "max_files": current_app.config["MAX_FILES_PER_REQUEST"],
        "max_mb": current_app.config["MAX_UPLOAD_MB"],
        "accept": ",".join(sorted(image_service.SUPPORTED_INPUT)),
    }


# ---------------------------------------------------------
# Kompres gambar
# ---------------------------------------------------------

@bp.get("/compress")
def compress_page():
    return render_template("image/compress.html", **_page_context())


@bp.post("/compress/process")
@limiter.limit("20 per minute")
def compress_process():
    cfg = current_app.config

    files, error = get_upload_files()
    if error:
        return error_response(error, 400)

    quality = image_service.clamp_quality(request.form.get("quality"))
    output_choice = request.form.get("output_format", "original")
    if output_choice not in image_service.OUTPUT_FORMATS:
        output_choice = "original"

    job_id, upload_dir, output_dir = new_job_dirs()

    try:
        entries = save_uploaded_files(
            files, upload_dir, image_service.SUPPORTED_INPUT,
            validator=image_service.is_image_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = image_service.compress_images(
            valid_entries, output_dir, quality, output_choice, cfg["IMAGE_WORKERS"]
        )
    finally:
        # File asli langsung dihapus setelah diproses
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir)


# ---------------------------------------------------------
# Konversi format gambar (JPG / JPEG / PNG / WebP / HEIC)
# ---------------------------------------------------------

@bp.get("/convert")
def convert_page():
    return render_template("image/convert.html", **_page_context())


@bp.post("/convert/process")
@limiter.limit("20 per minute")
def convert_process():
    cfg = current_app.config

    files, error = get_upload_files()
    if error:
        return error_response(error, 400)

    target = request.form.get("target_format", "jpg")
    if target not in image_service.CONVERT_FORMATS:
        return error_response("Format tujuan tidak valid.", 400)

    quality = image_service.clamp_quality(request.form.get("quality"), default=95)

    job_id, upload_dir, output_dir = new_job_dirs()

    try:
        entries = save_uploaded_files(
            files, upload_dir, image_service.SUPPORTED_INPUT,
            validator=image_service.is_image_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = image_service.convert_images(
            valid_entries, output_dir, target, quality, cfg["IMAGE_WORKERS"]
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False)


# ---------------------------------------------------------
# Hapus teks / watermark (inpainting)
# ---------------------------------------------------------

def _form_number(name: str, default: float, low: float, high: float) -> float:
    try:
        value = float(request.form.get(name, default))
    except (TypeError, ValueError):
        value = default
    return max(low, min(high, value))


@bp.get("/watermark")
def watermark_page():
    context = _page_context()
    context["accept"] = ",".join(sorted(watermark_service.SUPPORTED_INPUT))
    return render_template("image/watermark.html", **context)


@bp.post("/watermark/process")
@limiter.limit("10 per minute")
def watermark_process():
    cfg = current_app.config

    files, error = get_upload_files()
    if error:
        return error_response(error, 400)

    # Area teks dalam persen (kiri, atas, kanan, bawah)
    left = _form_number("roi_left", 3, 0, 100) / 100
    top = _form_number("roi_top", 93, 0, 100) / 100
    right = _form_number("roi_right", 46, 0, 100) / 100
    bottom = _form_number("roi_bottom", 99, 0, 100) / 100
    if right <= left or bottom <= top:
        return error_response("Area teks tidak valid. Pastikan kanan > kiri dan bawah > atas.", 400)

    mode = request.form.get("mode", "white")
    output_choice = request.form.get("output_format", "original")
    options = watermark_service.WatermarkOptions(
        roi=(left, top, right, bottom),
        mode=mode if mode in watermark_service.MODES else "white",
        threshold=int(_form_number("threshold", 235, 150, 250)),
        dilate=int(_form_number("dilate", 3, 0, 8)),
        radius=int(_form_number("radius", 5, 1, 15)),
        output_choice=output_choice if output_choice in watermark_service.OUTPUT_CHOICES else "original",
        quality=int(_form_number("quality", 95, 50, 100)),
    )

    job_id, upload_dir, output_dir = new_job_dirs()

    try:
        entries = save_uploaded_files(
            files, upload_dir, watermark_service.SUPPORTED_INPUT,
            validator=image_service.is_image_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = watermark_service.remove_watermarks(
            valid_entries, output_dir, options, cfg["IMAGE_WORKERS"]
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False, previews=True)



# ---------------------------------------------------------
# Upscale foto (Real-ESRGAN) - berjalan di latar belakang
# ---------------------------------------------------------

@bp.get("/upscale")
def upscale_page():
    cfg = current_app.config
    runner = upscale_service.get_runner(cfg)
    context = _page_context()
    context.update(
        accept=",".join(sorted(upscale_service.SUPPORTED_INPUT)),
        max_files=cfg["UPSCALE_MAX_FILES"],
        max_input_mp=cfg["UPSCALE_MAX_INPUT_MP"],
        models=upscale_service.available_models(runner),
        runner_ready=runner is not None,
        setup_hint=upscale_service.SETUP_HINT,
        scales=upscale_service.SCALES,
    )
    return render_template("image/upscale.html", **context)


@bp.post("/upscale/process")
@limiter.limit("5 per minute")
def upscale_process():
    cfg = current_app.config

    runner = upscale_service.get_runner(cfg)
    models = [name for name, _label in upscale_service.available_models(runner)]
    if runner is None or not models:
        return error_response(upscale_service.SETUP_HINT, 503, "dependency_missing")

    files, error = get_upload_files(cfg["UPSCALE_MAX_FILES"])
    if error:
        return error_response(error, 400)

    manager = current_app.extensions["job_manager"]
    if not manager.has_room(len(files)):
        return error_response("Antrean upscale sedang penuh. Coba lagi beberapa menit lagi.", 503, "queue_full")

    model = request.form.get("model", upscale_service.DEFAULT_MODEL)
    if model not in models:
        model = models[0]
    try:
        scale = int(request.form.get("scale", 4))
    except (TypeError, ValueError):
        scale = 4
    if scale not in upscale_service.SCALES:
        scale = 4
    output_format = request.form.get("output_format", "jpg")
    if output_format not in upscale_service.OUTPUT_FORMATS:
        output_format = "jpg"

    options = upscale_service.UpscaleOptions(
        model=model, scale=scale, output_format=output_format,
        quality=int(_form_number("quality", 95, 50, 100)),
    )

    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        entries = save_uploaded_files(
            files, upload_dir, upscale_service.SUPPORTED_INPUT,
            validator=image_service.is_image_file,
        )
    except Exception:
        shutil.rmtree(upload_dir, ignore_errors=True)
        raise

    max_input_px = int(cfg["UPSCALE_MAX_INPUT_MP"] * 1_000_000)
    max_output_px = int(cfg["UPSCALE_MAX_OUTPUT_MP"] * 1_000_000)
    work_dir = upload_dir / "_work"

    tasks = [
        (
            entry["original_name"],
            partial(
                upscale_service.upscale_image, entry["path"], output_dir, entry["original_name"],
                options, runner, work_dir, max_input_px, max_output_px,
            ),
        )
        for entry in entries if entry["path"] is not None
    ]

    job = Job(job_id, entries, output_dir, total=len(tasks))
    manager.submit(job, tasks, on_finish=lambda: shutil.rmtree(upload_dir, ignore_errors=True))

    return jsonify(
        job_id=job_id,
        total=len(tasks),
        status_url=url_for("image.upscale_status", job_id=job_id),
    ), 202


@bp.get("/upscale/status/<job_id>")
@limiter.exempt   # dipanggil berulang oleh browser untuk memantau progres
def upscale_status(job_id):
    from ..utils.file_utils import is_valid_job_id

    job = current_app.extensions["job_manager"].get(job_id) if is_valid_job_id(job_id) else None
    if job is None:
        return error_response("Proses tidak ditemukan atau sudah kedaluwarsa.", 404, "not_found")

    if job.state != "done":
        return jsonify(job.to_dict())

    payload = build_job_payload(
        job_id, job.final_results(), job.output_dir, show_savings=False, previews=True,
        elapsed_seconds=job.elapsed_seconds,
    )
    return jsonify(state="done", **payload)

# ---------------------------------------------------------
# Hapus Background
# ---------------------------------------------------------

@bp.get("/remove-bg")
def remove_bg_page():
    context = _page_context()
    # Menggunakan input image standar
    context["accept"] = ",".join(sorted(image_service.SUPPORTED_INPUT))
    return render_template("image/remove_bg.html", **context)


@bp.post("/remove-bg/process")
@limiter.limit("5 per minute") # Limit lebih ketat karena AI berat
def remove_bg_process():
    cfg = current_app.config

    files, error = get_upload_files()
    if error:
        return error_response(error, 400)

    bg_choice = request.form.get("bg_choice", "transparent")
    bg_color = request.form.get("bg_color", "#ffffff")
    
    # Validasi warna heksadesimal sederhana
    if not bg_color.startswith("#") or len(bg_color) != 7:
        bg_color = "#ffffff"

    quality = image_service.clamp_quality(request.form.get("quality"), default=95)

    job_id, upload_dir, output_dir = new_job_dirs()
    max_input_px = int(cfg["BG_MAX_INPUT_MP"] * 1_000_000)

    try:
        entries = save_uploaded_files(
            files, upload_dir, image_service.SUPPORTED_INPUT,
            validator=image_service.is_image_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        
        processed = bg_service.remove_backgrounds(
            valid_entries, output_dir, bg_choice, bg_color, quality,
            max_workers=1, max_input_px=max_input_px,
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False, previews=True)


# ---------------------------------------------------------
# 1. Batch Resize & Crop Preset
# ---------------------------------------------------------

@bp.get("/resize")
def resize_page():
    context = _page_context()
    context.update(
        presets=image_tools_service.RESIZE_PRESETS,
        min_dim=image_tools_service.MIN_DIM,
        max_dim=image_tools_service.MAX_DIM,
    )
    return render_template("image/resize.html", **context)


@bp.post("/resize/process")
@limiter.limit("20 per minute")
def resize_process():
    cfg = current_app.config
    files, error = get_upload_files()
    if error:
        return error_response(error, 400)

    mode = request.form.get("mode", "pixels")
    if mode not in image_tools_service.RESIZE_MODES:
        return error_response("Mode resize tidak valid.", 400)

    fit = request.form.get("fit", "cover")
    if fit not in image_tools_service.RESIZE_FIT_MODES:
        fit = "cover"

    output_format = request.form.get("output_format", "keep")
    if output_format not in image_tools_service.RESIZE_OUTPUT_FORMATS:
        output_format = "keep"

    raw_w = (request.form.get("width") or "").strip()
    raw_h = (request.form.get("height") or "").strip()
    width = int(_form_number("width", 1080, image_tools_service.MIN_DIM, image_tools_service.MAX_DIM)) if raw_w else None
    height = int(_form_number("height", 1080, image_tools_service.MIN_DIM, image_tools_service.MAX_DIM)) if raw_h else None

    opts = image_tools_service.ResizeOptions(
        mode=mode,
        width=width,
        height=height,
        keep_aspect=request.form.get("keep_aspect") in ("1", "true", "on", "yes"),
        percent=int(_form_number("percent", 50, 10, 200)),
        preset=request.form.get("preset", "1:1") if request.form.get("preset") in image_tools_service.RESIZE_PRESETS else "1:1",
        fit=fit,
        bg_color=image_tools_service.sanitize_hex_color(request.form.get("bg_color"), "#ffffff"),
        output_format=output_format,
        quality=image_service.clamp_quality(request.form.get("quality"), default=90),
    )

    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        entries = save_uploaded_files(
            files, upload_dir, image_service.SUPPORTED_INPUT,
            validator=image_service.is_image_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = image_tools_service.resize_images(
            valid_entries, output_dir, opts, cfg["IMAGE_WORKERS"]
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False, previews=True)


# ---------------------------------------------------------
# 2. EXIF & Metadata Stripper
# ---------------------------------------------------------

@bp.get("/exif")
def exif_page():
    return render_template("image/exif.html", **_page_context())


@bp.post("/exif/inspect")
@limiter.limit("30 per minute")
def exif_inspect():
    files, error = get_upload_files()
    if error:
        return error_response(error, 400)

    _job_id, upload_dir, output_dir = new_job_dirs()
    try:
        entries = save_uploaded_files(
            files, upload_dir, image_service.SUPPORTED_INPUT,
            validator=image_service.is_image_file,
        )
        items = []
        for entry in entries:
            if entry["path"] is None:
                items.append({
                    "name": entry["original_name"],
                    "status": "failed",
                    "error": entry["error"] or "File gambar tidak valid.",
                })
            else:
                items.append(image_tools_service.inspect_exif(entry["path"], entry["original_name"]))
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)
        shutil.rmtree(output_dir, ignore_errors=True)

    return jsonify(status="ok", items=items)


@bp.post("/exif/process")
@limiter.limit("20 per minute")
def exif_process():
    cfg = current_app.config
    files, error = get_upload_files()
    if error:
        return error_response(error, 400)

    quality = image_service.clamp_quality(request.form.get("quality"), default=95)
    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        entries = save_uploaded_files(
            files, upload_dir, image_service.SUPPORTED_INPUT,
            validator=image_service.is_image_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = image_tools_service.strip_exif_many(
            valid_entries, output_dir, quality, cfg["IMAGE_WORKERS"]
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=True, previews=True)


# ---------------------------------------------------------
# 3. Image Watermark Adder (Text / Logo)
# ---------------------------------------------------------

@bp.get("/watermark-add")
def watermark_add_page():
    return render_template("image/watermark_add.html", **_page_context())


@bp.post("/watermark-add/process")
@limiter.limit("10 per minute")
def watermark_add_process():
    cfg = current_app.config
    files, error = get_upload_files()
    if error:
        return error_response(error, 400)

    mode = request.form.get("mode", "text")
    if mode not in image_tools_service.WATERMARK_MODES:
        return error_response("Mode watermark tidak valid.", 400)

    position = request.form.get("position", "bottom-right")
    if position not in image_tools_service.WATERMARK_POSITIONS:
        position = "bottom-right"

    output_format = request.form.get("output_format", "keep")
    if output_format not in image_tools_service.RESIZE_OUTPUT_FORMATS:
        output_format = "keep"

    logo_upload = request.files.get("logo_file") if mode == "logo" else None
    if mode == "logo" and (not logo_upload or not logo_upload.filename):
        return error_response("Pilih file logo (PNG/WebP/JPG) terlebih dahulu.", 400)

    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        logo_path = None
        if mode == "logo" and logo_upload is not None:
            logo_entries = save_uploaded_files(
                [logo_upload], upload_dir / "logo",
                {".png", ".webp", ".jpg", ".jpeg"},
                validator=image_service.is_image_file,
            )
            if not logo_entries or logo_entries[0]["path"] is None:
                msg = logo_entries[0]["error"] if logo_entries else "File logo tidak valid."
                return error_response(msg, 400, "invalid_logo")
            logo_path = logo_entries[0]["path"]

        opts = image_tools_service.WatermarkAddOptions(
            mode=mode,
            text=request.form.get("text", "© OmniToolbox"),
            font_scale=int(_form_number("font_scale", 100, 25, 250)),
            text_color=image_tools_service.sanitize_hex_color(request.form.get("text_color"), "#ffffff"),
            opacity=int(_form_number("opacity", 60, 5, 100)),
            position=position,
            margin=int(_form_number("margin", 24, 0, 200)),
            logo_path=logo_path,
            logo_scale=int(_form_number("logo_scale", 20, 5, 60)),
            output_format=output_format,
            quality=image_service.clamp_quality(request.form.get("quality"), default=92),
        )

        entries = save_uploaded_files(
            files, upload_dir / "images", image_service.SUPPORTED_INPUT,
            validator=image_service.is_image_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = image_tools_service.apply_watermarks(
            valid_entries, output_dir, opts, cfg["IMAGE_WORKERS"]
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False, previews=True)


# ---------------------------------------------------------
# 4. Favicon & App Icon Generator
# ---------------------------------------------------------

@bp.get("/favicon")
def favicon_page():
    ctx = _page_context()
    ctx["max_files"] = 1
    return render_template("image/favicon.html", **ctx)


@bp.post("/favicon/process")
@limiter.limit("10 per minute")
def favicon_process():
    files, error = get_upload_files(1)
    if error:
        return error_response(error, 400)

    fit_mode = request.form.get("fit_mode", "cover")
    bg_mode = request.form.get("bg_mode", "transparent")
    bg_color = image_tools_service.sanitize_hex_color(request.form.get("bg_color"), "#ffffff")
    app_name = request.form.get("app_name", "OmniToolbox App")
    theme_color = image_tools_service.sanitize_hex_color(request.form.get("theme_color"), "#2563eb")

    job_id, upload_dir, output_dir = new_job_dirs()
    snippet = ""
    try:
        entries = save_uploaded_files(
            files, upload_dir, image_service.SUPPORTED_INPUT,
            validator=image_service.is_image_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = []
        for entry in valid_entries:
            res = image_tools_service.generate_favicon_pack(
                entry["path"], output_dir, entry["original_name"],
                fit_mode=fit_mode, bg_mode=bg_mode, bg_color=bg_color,
                app_name=app_name, theme_color=theme_color,
            )
            if res.get("snippet"):
                snippet = res.pop("snippet")
            processed.append(res)
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    payload = build_job_payload(job_id, results, output_dir, show_savings=False)
    if snippet:
        payload["snippet"] = snippet
    return jsonify(payload)
