import shutil
from flask import Blueprint, current_app, jsonify, render_template, request, url_for
from ..extensions import limiter
from ..services import social_service, telegram_service
from ..services.job_service import Job
from functools import partial
from .helpers import build_job_response, new_job_dirs

bp = Blueprint("social", __name__, url_prefix="/social")

@bp.get("/instagram")
def instagram_page():
    return render_template("social/instagram.html")

@bp.post("/instagram/process")
@limiter.limit("5 per minute")
def instagram_process():
    url = request.form.get("url", "").strip()
    mode = request.form.get("mode", "all").strip() # TAMBAHKAN INI

    if not url:
        return jsonify(error="URL tidak boleh kosong."), 400

    if "instagram.com" not in url:
        return jsonify(error="URL harus berupa link Instagram yang valid."), 400

    job_id, upload_dir, output_dir = new_job_dirs()
    
    try:
        # Kirim mode ke service
        results = social_service.download_instagram(url, output_dir, mode)
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    if isinstance(results, dict) and "error" in results:
        return jsonify(error=results["error"]), 500

    return build_job_response(job_id, results, output_dir, show_savings=False, previews=True)

@bp.get("/youtube")
def youtube_page():
    return render_template("social/youtube.html")

@bp.post("/youtube/process")
@limiter.limit("3 per minute") # Limit lebih ketat karena video YouTube biasanya besar
def youtube_process():
    url = request.form.get("url", "").strip()
    mode = request.form.get("mode", "mp4_720").strip()

    if not url:
        return jsonify(error="URL tidak boleh kosong."), 400

    if "youtube.com" not in url and "youtu.be" not in url:
        return jsonify(error="URL harus berupa link YouTube yang valid."), 400

    job_id, upload_dir, output_dir = new_job_dirs()
    
    try:
        results = social_service.download_youtube(url, output_dir, mode)
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    if isinstance(results, dict) and "error" in results:
        return jsonify(error=results["error"]), 500

    return build_job_response(job_id, results, output_dir, show_savings=False)

@bp.get("/tiktok")
def tiktok_page():
    return render_template("social/tiktok.html")

@bp.post("/tiktok/process")
@limiter.limit("5 per minute")
def tiktok_process():
    url = request.form.get("url", "").strip()
    mode = request.form.get("mode", "all").strip()

    if not url:
        return jsonify(error="URL tidak boleh kosong."), 400

    if "tiktok.com" not in url:
        return jsonify(error="URL harus berupa link TikTok yang valid."), 400

    job_id, upload_dir, output_dir = new_job_dirs()
    
    try:
        results = social_service.download_tiktok(url, output_dir, mode)
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    if isinstance(results, dict) and "error" in results:
        return jsonify(error=results["error"]), 500

    return build_job_response(job_id, results, output_dir, show_savings=False)

@bp.get("/twitter")
def twitter_page():
    return render_template("social/twitter.html")

@bp.post("/twitter/process")
@limiter.limit("5 per minute")
def twitter_process():
    url = request.form.get("url", "").strip()
    mode = request.form.get("mode", "all").strip()

    if not url:
        return jsonify(error="URL tidak boleh kosong."), 400

    if "twitter.com" not in url and "x.com" not in url:
        return jsonify(error="URL harus berupa link Twitter (x.com atau twitter.com) yang valid."), 400

    job_id, upload_dir, output_dir = new_job_dirs()
    
    try:
        results = social_service.download_twitter(url, output_dir, mode)
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    if isinstance(results, dict) and "error" in results:
        return jsonify(error=results["error"]), 500

    return build_job_response(job_id, results, output_dir, show_savings=False)

@bp.get("/twitter-scrape")
def twitter_scrape_page():
    return render_template("social/twitter_scrape.html")

@bp.post("/twitter-scrape/process")
@limiter.limit("3 per minute")
def twitter_scrape_process():
    query = request.form.get("query", "").strip()
    try:
        limit = int(request.form.get("limit", 20))
    except ValueError:
        limit = 20

    if not query:
        return jsonify(error="Kata kunci atau username tidak boleh kosong."), 400

    # Batasi limit maksimal agar server tidak crash
    limit = max(5, min(limit, 100))

    job_id, upload_dir, output_dir = new_job_dirs()
    
    try:
        outcome = social_service.scrape_twitter(query, limit, output_dir)
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    if "error" in outcome:
        return jsonify(error=outcome["error"]), 500

    return build_job_response(job_id, outcome["results"], output_dir, show_savings=False)

@bp.get("/telegram")
def telegram_page():
    cfg = current_app.config
    # Cek apakah library telethon & config sudah siap
    ready = bool(cfg.get("TELEGRAM_API_ID") and cfg.get("TELEGRAM_API_HASH"))
    return render_template("social/telegram.html", ready=ready, max_messages=cfg.get("TELEGRAM_MAX_MESSAGES", 50))

@bp.post("/telegram/process")
@limiter.limit("3 per minute")
def telegram_process():
    cfg = current_app.config
    url = request.form.get("url", "").strip()
    limit = int(request.form.get("limit", cfg.get("TELEGRAM_MAX_MESSAGES", 50)))

    if not url or "t.me" not in url:
        return jsonify(error="URL Telegram tidak valid."), 400

    if not cfg.get("TELEGRAM_API_ID") or not cfg.get("TELEGRAM_API_HASH"):
        return jsonify(error="API Telegram belum dikonfigurasi di .env"), 503

    # Gunakan JobManager yang sudah ada
    manager = current_app.extensions["job_manager"]
    if not manager.has_room(1):
        return jsonify(error="Antrean sedang penuh. Coba lagi nanti."), 503

    job_id, upload_dir, output_dir = new_job_dirs()
    
    # Buat entri dummy untuk JobManager
    entries = [{"original_name": "Telegram", "path": None, "error": None}]
    
    task_func = partial(
        telegram_service.process_telegram_download,
        url, output_dir, cfg["TELEGRAM_API_ID"], cfg["TELEGRAM_API_HASH"], limit
    )
    
    job = Job(job_id, entries, output_dir, total=limit) # Total estimasi = limit pesan
    job.processed = [None] # Inisialisasi list hasil
    
    # Callback untuk memasukkan hasil ke job.processed
    def run_task():
        res = task_func(job=job)
        job.processed[0] = res # Simpan hasil ke index pertama
        return res

    manager.submit(job, [("Telegram", run_task)], on_finish=lambda: shutil.rmtree(upload_dir, ignore_errors=True))

    return jsonify(
        job_id=job_id, 
        status_url=url_for("social.telegram_status", job_id=job_id)
    ), 202

@bp.get("/telegram/status/<job_id>")
@limiter.exempt
def telegram_status(job_id):
    from ..utils.file_utils import is_valid_job_id
    job = current_app.extensions["job_manager"].get(job_id) if is_valid_job_id(job_id) else None
    if job is None:
        return jsonify(error="Proses tidak ditemukan atau kedaluwarsa."), 404

    if job.state != "done":
        return jsonify(state="running", done=job.done, total=job.total)

    payload = build_job_response(job_id, job.final_results(), job.output_dir, show_savings=False).json
    return jsonify(state="done", **payload)