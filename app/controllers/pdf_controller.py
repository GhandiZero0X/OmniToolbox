import shutil
from pathlib import Path
from flask import Blueprint, current_app, jsonify, render_template, request, url_for
from werkzeug.utils import secure_filename

from ..extensions import limiter
from ..services import image_service, pdf_service, pdf_tools_service
from ..utils.file_utils import merge_results, save_uploaded_files, is_valid_job_id, write_job_meta
from .helpers import build_job_response, error_response, get_upload_files, new_job_dirs, resolve_elapsed_seconds

bp = Blueprint("pdf", __name__, url_prefix="/pdf")


@bp.get("/compress")
def compress_page():
    return render_template(
        "pdf/compress.html",
        max_files=current_app.config["MAX_FILES_PER_REQUEST"],
        max_mb=current_app.config["MAX_UPLOAD_MB"],
        presets=pdf_service.PRESETS,
        default_preset=pdf_service.DEFAULT_PRESET,
    )


@bp.post("/compress/process")
@limiter.limit("10 per minute")
def compress_process():
    cfg = current_app.config

    gs_path = pdf_service.find_ghostscript(cfg["GHOSTSCRIPT_PATH"])
    if not gs_path:
        return error_response(
            "Ghostscript tidak ditemukan di server. Install Ghostscript, "
            "lalu atur GHOSTSCRIPT_PATH di file .env.",
            503,
            code="dependency_missing",
        )

    files, error = get_upload_files()
    if error:
        return error_response(error, 400)

    preset = request.form.get("preset", pdf_service.DEFAULT_PRESET)
    if preset not in pdf_service.PRESETS:
        preset = pdf_service.DEFAULT_PRESET

    job_id, upload_dir, output_dir = new_job_dirs()

    try:
        entries = save_uploaded_files(
            files, upload_dir, {".pdf"}, validator=pdf_service.is_pdf_file
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = pdf_service.compress_pdfs(
            valid_entries, output_dir, preset, gs_path,
            cfg["PDF_TIMEOUT_SECONDS"], cfg["PDF_WORKERS"],
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir)


# ---------------------------------------------------------
# Gambar -> PDF
# ---------------------------------------------------------

def _clean_pdf_name(raw: str) -> str:
    name = (raw or "").strip()
    if name.lower().endswith(".pdf"):
        name = name[:-4]
    return secure_filename(name)[:80] or "dokumen"


@bp.get("/images-to-pdf")
def images_to_pdf_page():
    return render_template(
        "pdf/images_to_pdf.html",
        max_files=current_app.config["MAX_FILES_MERGE"],
        max_mb=current_app.config["MAX_UPLOAD_MB"],
        accept=",".join(sorted(image_service.SUPPORTED_INPUT)),
        page_sizes=pdf_service.PAGE_SIZES,
    )


@bp.post("/images-to-pdf/process")
@limiter.limit("10 per minute")
def images_to_pdf_process():
    cfg = current_app.config

    files, error = get_upload_files(cfg["MAX_FILES_MERGE"])
    if error:
        return error_response(error, 400)

    page_size = request.form.get("page_size", "image")
    if page_size not in pdf_service.PAGE_SIZES:
        page_size = "image"

    try:
        margin_mm = float(request.form.get("margin", 0))
    except (TypeError, ValueError):
        margin_mm = 0
    margin_mm = max(0, min(pdf_service.MAX_MARGIN_MM, margin_mm))

    pdf_name = _clean_pdf_name(request.form.get("pdf_name"))
    job_id, upload_dir, output_dir = new_job_dirs()
    output_path = output_dir / f"{pdf_name}.pdf"

    try:
        entries = save_uploaded_files(
            files, upload_dir, image_service.SUPPORTED_INPUT,
            validator=image_service.is_image_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        outcome = pdf_service.images_to_pdf(
            valid_entries, output_path, upload_dir / "_work",
            page_size, margin_mm, cfg["IMAGE_WORKERS"],
        )
        used_size = sum(e["path"].stat().st_size for e in outcome["used"])
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    if outcome["error"]:
        return error_response(outcome["error"], 500)

    results = []
    if outcome["pages"]:
        results.append({
            "name": f"{pdf_name}.pdf",
            "status": "success",
            "output": output_path.name,
            "original_size": used_size,
            "new_size": output_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": f"{outcome['pages']} hal.",
        })

    # File yang ditolak saat upload + gambar yang gagal dibaca
    for entry in entries:
        if entry["path"] is None:
            results.append({"name": entry["original_name"], "status": "failed", "error": entry["error"]})
    for failure in outcome["failed"]:
        results.append({"name": failure["name"], "status": "failed", "error": failure["error"]})

    return build_job_response(job_id, results, output_dir, show_savings=False)

# =========================================================
# MERGE PDF
# =========================================================

@bp.get("/merge")
def merge_page():
    return render_template(
        "pdf/merge.html",
        max_files=current_app.config["MAX_FILES_MERGE"],
        max_mb=current_app.config["MAX_UPLOAD_MB"],
    )


@bp.post("/merge/process")
@limiter.limit("10 per minute")
def merge_process():
    cfg = current_app.config

    files, error = get_upload_files(cfg["MAX_FILES_MERGE"])
    if error:
        return error_response(error, 400)
    if len(files) < 2:
        return error_response("Butuh minimal 2 file PDF untuk digabung.", 400)

    pdf_name = _clean_pdf_name(request.form.get("pdf_name"))
    job_id, upload_dir, output_dir = new_job_dirs()
    output_path = output_dir / f"{pdf_name}.pdf"

    total_in = 0
    try:
        entries = save_uploaded_files(
            files, upload_dir, {".pdf"}, validator=pdf_service.is_pdf_file
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        outcome = pdf_service.merge_pdfs(valid_entries, output_path)
        total_in = sum(e["path"].stat().st_size for e in outcome["used"])
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    if outcome["error"]:
        return error_response(outcome["error"], 400, "merge_failed")

    results = []
    if outcome["used"]:
        results.append({
            "name": output_path.name,
            "status": "success",
            "output": output_path.name,
            "original_size": total_in,
            "new_size": output_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": f"{outcome['pages']} hal.",
        })
    for entry in entries:
        if entry["path"] is None:
            results.append({"name": entry["original_name"], "status": "failed",
                            "error": entry["error"]})
    for failure in outcome["failed"]:
        results.append({"name": failure["name"], "status": "failed",
                        "error": failure["error"]})

    return build_job_response(job_id, results, output_dir, show_savings=False)


# =========================================================
# PDF -> GAMBAR
# =========================================================

@bp.get("/pdf-to-image")
def pdf_to_image_page():
    cfg = current_app.config
    return render_template(
        "pdf/pdf_to_image.html",
        max_files=cfg["MAX_FILES_PER_REQUEST"],
        max_mb=cfg["MAX_UPLOAD_MB"],
        max_pages=cfg["PDF_RENDER_MAX_PAGES"],
        dpi_choices=pdf_service.PDF_RENDER_DPI,
        default_dpi=pdf_service.DEFAULT_RENDER_DPI,
    )


@bp.post("/pdf-to-image/process")
@limiter.limit("10 per minute")
def pdf_to_image_process():
    cfg = current_app.config

    files, error = get_upload_files()
    if error:
        return error_response(error, 400)

    dpi_choice = request.form.get("dpi", pdf_service.DEFAULT_RENDER_DPI)
    if dpi_choice not in pdf_service.PDF_RENDER_DPI:
        dpi_choice = pdf_service.DEFAULT_RENDER_DPI
    dpi = pdf_service.PDF_RENDER_DPI[dpi_choice]

    fmt = request.form.get("format", pdf_service.DEFAULT_RENDER_FORMAT)
    if fmt not in pdf_service.RENDER_FORMATS:
        fmt = pdf_service.DEFAULT_RENDER_FORMAT

    quality = image_service.clamp_quality(request.form.get("quality"), default=90)

    job_id, upload_dir, output_dir = new_job_dirs()

    try:
        entries = save_uploaded_files(
            files, upload_dir, {".pdf"}, validator=pdf_service.is_pdf_file
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = pdf_service.render_pdfs(
            valid_entries, output_dir, dpi, fmt, quality,
            cfg["PDF_RENDER_MAX_PAGES"], cfg["PDF_WORKERS"],
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    rejected = [
        {"name": e["original_name"], "status": "failed", "error": e["error"]}
        for e in entries if e["path"] is None
    ]
    results = processed + rejected

    return build_job_response(job_id, results, output_dir,
                              show_savings=False, previews=True)

# =========================================================
# WORD -> PDF (via Microsoft Word / docx2pdf)
# =========================================================

WORD_MAX_FILES = 10


@bp.get("/word-to-pdf")
def word_to_pdf_page():
    cfg = current_app.config
    ready = pdf_service.is_word_via_com_available()
    return render_template(
        "pdf/word_to_pdf.html",
        max_files=WORD_MAX_FILES,
        max_mb=cfg["MAX_UPLOAD_MB"],
        soffice_ready=ready,             # nama template lama, isinya sekarang "word_ready"
        setup_hint=pdf_service.WORD_SETUP_HINT,
    )


@bp.post("/word-to-pdf/process")
@limiter.limit("5 per minute")
def word_to_pdf_process():
    cfg = current_app.config

    if not pdf_service.is_word_via_com_available():
        return error_response(pdf_service.WORD_SETUP_HINT, 503, "dependency_missing")

    files, error = get_upload_files(WORD_MAX_FILES)
    if error:
        return error_response(error, 400)

    job_id, upload_dir, output_dir = new_job_dirs()

    try:
        entries = save_uploaded_files(
            files, upload_dir, pdf_service.WORD_INPUT_EXTENSIONS,
            validator=pdf_service.is_word_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = pdf_service.word_to_pdfs(
            valid_entries, output_dir, cfg["WORD_TIMEOUT_SECONDS"],
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False)


# =========================================================
# PDF -> WORD
# =========================================================

PDF_TO_WORD_MAX_FILES = 5


@bp.get("/pdf-to-word")
def pdf_to_word_page():
    cfg = current_app.config
    return render_template(
        "pdf/pdf_to_word.html",
        max_files=PDF_TO_WORD_MAX_FILES,
        max_mb=cfg["MAX_UPLOAD_MB"],
        max_pages=cfg["PDF_TO_WORD_MAX_PAGES"],
    )


@bp.post("/pdf-to-word/process")
@limiter.limit("3 per minute")
def pdf_to_word_process():
    cfg = current_app.config

    files, error = get_upload_files(PDF_TO_WORD_MAX_FILES)
    if error:
        return error_response(error, 400)

    job_id, upload_dir, output_dir = new_job_dirs()

    try:
        entries = save_uploaded_files(
            files, upload_dir, {".pdf"}, validator=pdf_service.is_pdf_file
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = pdf_service.pdf_to_words(
            valid_entries, output_dir,
            cfg["PDF_TO_WORD_MAX_PAGES"], cfg["PDF_WORKERS"],
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False)

# =========================================================
# SPLIT PDF
# =========================================================

SPLIT_MAX_FILES = 10


@bp.get("/split")
def split_page():
    cfg = current_app.config
    return render_template(
        "pdf/split.html",
        max_files=SPLIT_MAX_FILES,
        max_mb=cfg["MAX_UPLOAD_MB"],
    )


@bp.post("/split/process")
@limiter.limit("10 per minute")
def split_process():
    files, error = get_upload_files(SPLIT_MAX_FILES)
    if error:
        return error_response(error, 400)

    mode = request.form.get("mode", "every_page")
    if mode not in ("every_page", "range"):
        mode = "every_page"

    page_range = request.form.get("page_range", "")

    job_id, upload_dir, output_dir = new_job_dirs()

    try:
        entries = save_uploaded_files(
            files, upload_dir, {".pdf"}, validator=pdf_service.is_pdf_file
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        
        processed = pdf_service.split_pdfs(
            valid_entries, output_dir, mode, page_range
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    # Gabungkan hasil file yang ditolak (jika format salah) dengan hasil proses
    rejected = [
        {"name": e["original_name"], "status": "failed", "error": e["error"]}
        for e in entries if e["path"] is None
    ]
    results = processed + rejected

    return build_job_response(job_id, results, output_dir, show_savings=False)

# =========================================================
# ORGANIZE PDF
# =========================================================

@bp.get("/organize")
def organize_page():
    return render_template("pdf/organize.html")


@bp.post("/organize/upload")
@limiter.limit("10 per minute")
def organize_upload():
    """Terima BANYAK file PDF sekaligus dengan validasi magic bytes & batas halaman."""
    cfg = current_app.config
    files, error = get_upload_files(max_files=10)
    if error:
        return error_response(error, 400)

    job_id, upload_dir, output_dir = new_job_dirs()
    pdf_paths = []

    try:
        entries = save_uploaded_files(
            files, upload_dir, {".pdf"}, validator=pdf_service.is_pdf_file
        )
        rejected = [e for e in entries if e["path"] is None]
        if rejected:
            raise ValueError(f"File '{rejected[0]['original_name']}' bukan PDF valid.")

        for i, entry in enumerate(entries):
            dest = upload_dir / f"source_{i}.pdf"
            if entry["path"].resolve() != dest.resolve():
                shutil.move(str(entry["path"]), str(dest))
            pdf_paths.append(dest)

        thumbs_dir = output_dir / "thumbs"
        thumbnails = pdf_service.extract_pdf_thumbnails(
            pdf_paths, thumbs_dir, max_pages=cfg["PDF_RENDER_MAX_PAGES"]
        )

        # Pindahkan source PDF ke output_dir agar bisa dibaca saat save
        for i, p in enumerate(pdf_paths):
            shutil.move(str(p), str(output_dir / f"source_{i}.pdf"))

    except ValueError as exc:
        shutil.rmtree(upload_dir, ignore_errors=True)
        shutil.rmtree(output_dir, ignore_errors=True)
        return error_response(str(exc), 400)
    except Exception:
        shutil.rmtree(upload_dir, ignore_errors=True)
        shutil.rmtree(output_dir, ignore_errors=True)
        return error_response("Gagal memproses file PDF.", 500)
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    thumb_urls = [
        {
            "file_id": t["file_id"],
            "page_index": t["page_index"],
            "url": url_for("main.preview", job_id=job_id, filename=f"thumbs/{t['filename']}")
        }
        for t in thumbnails
    ]

    return jsonify({
        "job_id": job_id,
        "total": len(thumbnails),
        "thumbnails": thumb_urls
    })


@bp.post("/organize/save/<job_id>")
@limiter.limit("20 per minute")
def organize_save(job_id):
    """Simpan PDF gabungan dari beberapa file."""
    if not is_valid_job_id(job_id):
        return error_response("Job ID tidak valid.", 400)

    output_dir = Path(current_app.config["OUTPUT_FOLDER"]) / job_id

    source_files = sorted(output_dir.glob("source_*.pdf"), key=lambda p: int(p.stem.split("_")[1]))
    if not source_files:
        return error_response("File asli tidak ditemukan atau sesi kedaluwarsa.", 404)

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("operations"), list) or not data["operations"]:
        return error_response("Data operasi tidak valid.", 400)

    sanitized_ops = []
    for op in data["operations"]:
        if not isinstance(op, dict):
            return error_response("Format operasi halaman tidak valid.", 400)
        file_id = op.get("file_id")
        page_index = op.get("page_index")
        rotation = op.get("rotation", 0)
        if not isinstance(file_id, int) or isinstance(file_id, bool) or not (0 <= file_id < len(source_files)):
            return error_response("Index file tidak valid.", 400)
        if not isinstance(page_index, int) or isinstance(page_index, bool) or page_index < 0:
            return error_response("Index halaman tidak valid.", 400)
        if not isinstance(rotation, int) or isinstance(rotation, bool) or rotation not in (0, 90, 180, 270):
            return error_response("Nilai rotasi harus 0, 90, 180, atau 270.", 400)
        sanitized_ops.append({"file_id": file_id, "page_index": page_index, "rotation": rotation})

    final_path = output_dir / "organized.pdf"

    try:
        pdf_service.save_organized_pdf(source_files, final_path, sanitized_ops)
    except ValueError as exc:
        return error_response(str(exc), 400)
    except Exception:
        return error_response("Gagal menyimpan PDF gabungan.", 500)

    download_url = url_for("main.download", job_id=job_id, filename="organized.pdf")

    for p in source_files:
        p.unlink(missing_ok=True)
    shutil.rmtree(output_dir / "thumbs", ignore_errors=True)

    final_size = final_path.stat().st_size
    write_job_meta(
        output_dir=output_dir,
        job_id=job_id,
        tool_name="Organize PDF",
        tool_endpoint="pdf.organize_page",
        files=[{"name": "organized.pdf", "filename": "organized.pdf", "size": final_size, "download_url": download_url}],
        elapsed_seconds=resolve_elapsed_seconds(),
    )

    return jsonify({
        "success": True,
        "download_url": download_url,
        "final_size": final_size
    })

# =========================================================
# KUNCI & BUKA KUNCI PDF
# =========================================================

@bp.get("/lock-unlock")
def lock_unlock_page():
    return render_template("pdf/lock_unlock.html", max_files=10, max_mb=current_app.config["MAX_UPLOAD_MB"])

@bp.post("/lock-unlock/process")
@limiter.limit("10 per minute")
def lock_unlock_process():
    action = request.form.get("action", "lock")
    password = request.form.get("password", "").strip()
    
    if not password:
        return error_response("Password tidak boleh kosong.", 400)

    files, error = get_upload_files(10)
    if error:
        return error_response(error, 400)

    job_id, upload_dir, output_dir = new_job_dirs()

    try:
        entries = save_uploaded_files(files, upload_dir, {".pdf"}, validator=pdf_service.is_pdf_file)
        valid_entries = [e for e in entries if e["path"] is not None]
        
        processed = []
        for e in valid_entries:
            if action == "lock":
                res = pdf_service.lock_pdf(e["path"], output_dir, e["original_name"], password)
            else:
                res = pdf_service.unlock_pdf(e["path"], output_dir, e["original_name"], password)
            processed.append(res)
            
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False)

# =========================================================
# WATERMARK PDF
# =========================================================

@bp.get("/watermark")
def watermark_page():
    return render_template("pdf/watermark.html", max_files=10, max_mb=current_app.config["MAX_UPLOAD_MB"])

@bp.post("/watermark/process")
@limiter.limit("10 per minute")
def watermark_process():
    text = request.form.get("text", "RAHASIA").strip()
    if not text:
        text = "RAHASIA"

    files, error = get_upload_files(10)
    if error:
        return error_response(error, 400)

    job_id, upload_dir, output_dir = new_job_dirs()

    try:
        entries = save_uploaded_files(files, upload_dir, {".pdf"}, validator=pdf_service.is_pdf_file)
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = [pdf_service.watermark_pdf(e["path"], output_dir, e["original_name"], text) for e in valid_entries]
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False)


# =========================================================
# 1. VISUAL PDF SIGN / STAMP
# =========================================================

@bp.get("/sign")
def sign_page():
    return render_template(
        "pdf/sign.html",
        max_mb=current_app.config["MAX_UPLOAD_MB"],
        max_pages=current_app.config["PDF_RENDER_MAX_PAGES"],
    )


@bp.post("/sign/upload")
@limiter.limit("10 per minute")
def sign_upload():
    cfg = current_app.config
    files, error = get_upload_files(max_files=1)
    if error:
        return error_response(error, 400)

    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        entries = save_uploaded_files(
            files, upload_dir, {".pdf"}, validator=pdf_service.is_pdf_file
        )
        if not entries or entries[0]["path"] is None:
            msg = entries[0]["error"] if entries else "File bukan PDF valid."
            raise ValueError(msg)

        source_pdf = output_dir / "source.pdf"
        shutil.move(str(entries[0]["path"]), str(source_pdf))

        pages_meta = pdf_tools_service.render_sign_previews(
            source_pdf, output_dir / "pages", max_pages=cfg["PDF_RENDER_MAX_PAGES"]
        )
    except ValueError as exc:
        shutil.rmtree(upload_dir, ignore_errors=True)
        shutil.rmtree(output_dir, ignore_errors=True)
        return error_response(str(exc), 400)
    except Exception:
        shutil.rmtree(upload_dir, ignore_errors=True)
        shutil.rmtree(output_dir, ignore_errors=True)
        return error_response("Gagal merender halaman PDF.", 500)
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    pages = [
        {
            "index": p["index"],
            "width": p["width"],
            "height": p["height"],
            "preview_url": url_for("main.preview", job_id=job_id, filename=f"pages/{p['filename']}"),
        }
        for p in pages_meta
    ]
    return jsonify(job_id=job_id, page_count=len(pages), pages=pages)


@bp.post("/sign/apply/<job_id>")
@limiter.limit("20 per minute")
def sign_apply(job_id):
    if not is_valid_job_id(job_id):
        return error_response("Job ID tidak valid.", 400)

    output_dir = Path(current_app.config["OUTPUT_FOLDER"]) / job_id
    source_pdf = output_dir / "source.pdf"
    if not source_pdf.is_file():
        return error_response("Sesi PDF tidak ditemukan atau sudah kedaluwarsa.", 404, "not_found")

    stamp_file = request.files.get("stamp_file")
    if not stamp_file or not stamp_file.filename:
        return error_response("Pilih atau gambar tanda tangan/stempel terlebih dahulu.", 400)

    try:
        x = float(request.form.get("x", ""))
        y = float(request.form.get("y", ""))
        width = float(request.form.get("width", ""))
        height = float(request.form.get("height", ""))
        opacity = int(request.form.get("opacity", 100))
        page_index = int(request.form.get("page_index", 0))
    except (TypeError, ValueError):
        return error_response("Parameter koordinat, halaman, atau opacity tidak valid.", 400, "invalid_coordinates")

    apply_all = request.form.get("apply_all_pages", "").lower() in ("1", "true", "on", "yes")

    tmp_stamp_dir = Path(current_app.config["UPLOAD_FOLDER"]) / f"sign_{job_id}"
    try:
        entries = save_uploaded_files(
            [stamp_file], tmp_stamp_dir, {".png", ".webp"}, validator=image_service.is_image_file
        )
        if not entries or entries[0]["path"] is None:
            msg = entries[0]["error"] if entries else "File tanda tangan harus PNG atau WebP yang valid."
            return error_response(msg, 400, "invalid_image")

        signed_pdf = output_dir / "signed.pdf"
        outcome = pdf_tools_service.apply_pdf_signature(
            source_pdf=source_pdf,
            output_pdf=signed_pdf,
            stamp_path=entries[0]["path"],
            page_index=page_index,
            apply_all_pages=apply_all,
            x=x,
            y=y,
            width=width,
            height=height,
            opacity=opacity,
        )
    except ValueError as exc:
        return error_response(str(exc), 400, "invalid_coordinates")
    except Exception:
        return error_response("Gagal menerapkan tanda tangan ke PDF.", 500)
    finally:
        shutil.rmtree(tmp_stamp_dir, ignore_errors=True)

    download_url = url_for("main.download", job_id=job_id, filename="signed.pdf")
    write_job_meta(
        output_dir=output_dir,
        job_id=job_id,
        tool_name="Sign / Stamp PDF",
        tool_endpoint="pdf.sign_page",
        files=[{"name": "signed.pdf", "filename": "signed.pdf", "size": outcome["final_size"], "download_url": download_url}],
        elapsed_seconds=resolve_elapsed_seconds(),
    )

    return jsonify(
        success=True,
        download_url=download_url,
        final_size=outcome["final_size"],
        pages_signed=outcome["pages_signed"],
    )


# =========================================================
# 2. ADD PAGE NUMBERS / HEADER-FOOTER
# =========================================================

@bp.get("/page-numbers")
def page_numbers_page():
    return render_template(
        "pdf/page_numbers.html",
        max_files=current_app.config["MAX_FILES_PER_REQUEST"],
        max_mb=current_app.config["MAX_UPLOAD_MB"],
        colors=pdf_tools_service.PAGE_NUMBER_COLORS,
    )


@bp.post("/page-numbers/process")
@limiter.limit("10 per minute")
def page_numbers_process():
    cfg = current_app.config
    files, error = get_upload_files(cfg["MAX_FILES_PER_REQUEST"])
    if error:
        return error_response(error, 400)

    position = request.form.get("position", "bottom-center")
    if position not in pdf_tools_service.PAGE_NUMBER_POSITIONS:
        return error_response("Posisi penomoran halaman tidak valid.", 400)

    format_preset = request.form.get("format_preset", "slash")
    if format_preset == "custom":
        raw_template = request.form.get("custom_format", "")
    elif format_preset in pdf_tools_service.PAGE_NUMBER_PRESETS:
        raw_template = pdf_tools_service.PAGE_NUMBER_PRESETS[format_preset]
    else:
        raw_template = format_preset

    template, tpl_err = pdf_tools_service.validate_number_template(raw_template)
    if tpl_err:
        return error_response(tpl_err, 400, "invalid_template")

    try:
        start_number = int(request.form.get("start_number", 1))
        font_size = float(request.form.get("font_size", 10))
        margin_pt = float(request.form.get("margin_pt", 28))
    except (TypeError, ValueError):
        return error_response("Parameter angka mulai/ukuran font/margin tidak valid.", 400)

    color = request.form.get("color", "#111827")
    if color.lower() not in pdf_tools_service.PAGE_NUMBER_COLORS:
        color = "#111827"

    opts = pdf_tools_service.PageNumberOptions(
        position=position,
        template=template,
        start_number=max(1, min(99999, start_number)),
        skip_first_page=request.form.get("skip_first_page") in ("1", "true", "on", "yes"),
        font_size=max(8.0, min(24.0, font_size)),
        margin_pt=max(12.0, min(72.0, margin_pt)),
        color=color,
        header_text=request.form.get("header_text", ""),
        footer_text=request.form.get("footer_text", ""),
    )

    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        entries = save_uploaded_files(files, upload_dir, {".pdf"}, validator=pdf_service.is_pdf_file)
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = pdf_tools_service.add_page_numbers_many(
            valid_entries, output_dir, opts, max_workers=cfg["PDF_WORKERS"]
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False)


# =========================================================
# 3. EXTRACT TEXT & EMBEDDED IMAGES
# =========================================================

@bp.get("/extract")
def extract_page():
    return render_template(
        "pdf/extract.html",
        max_files=current_app.config["MAX_FILES_PER_REQUEST"],
        max_mb=current_app.config["MAX_UPLOAD_MB"],
    )


@bp.post("/extract/process")
@limiter.limit("10 per minute")
def extract_process():
    cfg = current_app.config
    files, error = get_upload_files(cfg["MAX_FILES_PER_REQUEST"])
    if error:
        return error_response(error, 400)

    mode = request.form.get("mode", "text")
    if mode not in pdf_tools_service.EXTRACT_MODES:
        return error_response("Mode ekstraksi tidak valid.", 400)

    text_format = request.form.get("text_format", "txt")
    if text_format not in pdf_tools_service.EXTRACT_TEXT_FORMATS:
        text_format = "txt"

    skip_tiny = request.form.get("min_size") in ("1", "true", "on", "yes")

    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        entries = save_uploaded_files(files, upload_dir, {".pdf"}, validator=pdf_service.is_pdf_file)
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = pdf_tools_service.extract_pdfs(
            valid_entries, output_dir, mode, text_format=text_format,
            skip_tiny=skip_tiny, max_workers=cfg["PDF_WORKERS"],
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False)