import shutil
from functools import partial

from flask import Blueprint, current_app, jsonify, render_template, request, url_for

from ..extensions import limiter
from ..services import social_service, telegram_service
from ..services.job_service import Job
from ..services.social_service import SocialError
from ..utils.file_utils import is_valid_job_id
from ..utils.validators import (
    INSTAGRAM_HOSTS,
    TELEGRAM_HOSTS,
    TIKTOK_HOSTS,
    TWITTER_HOSTS,
    YOUTUBE_HOSTS,
    validate_social_url,
)
from .helpers import build_job_payload, build_job_response, error_response, new_job_dirs

bp = Blueprint("social", __name__, url_prefix="/social")


@bp.get("/instagram")
def instagram_page():
    return render_template("social/instagram.html")


@bp.post("/instagram/process")
@limiter.limit("5 per minute")
def instagram_process():
    url, err = validate_social_url(request.form.get("url", ""), INSTAGRAM_HOSTS)
    if err:
        return error_response(err, 400, "invalid_url")

    mode = request.form.get("mode", "all").strip()
    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        results = social_service.download_instagram(url, output_dir, mode)
    except SocialError as exc:
        shutil.rmtree(output_dir, ignore_errors=True)
        return error_response(exc.message, exc.status_code, exc.code)
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    return build_job_response(job_id, results, output_dir, show_savings=False, previews=True)


@bp.get("/youtube")
def youtube_page():
    return render_template("social/youtube.html")


@bp.post("/youtube/process")
@limiter.limit("3 per minute")
def youtube_process():
    url, err = validate_social_url(request.form.get("url", ""), YOUTUBE_HOSTS)
    if err:
        return error_response(err, 400, "invalid_url")

    mode = request.form.get("mode", "mp4_720").strip()
    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        results = social_service.download_youtube(url, output_dir, mode)
    except SocialError as exc:
        shutil.rmtree(output_dir, ignore_errors=True)
        return error_response(exc.message, exc.status_code, exc.code)
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    return build_job_response(job_id, results, output_dir, show_savings=False)


@bp.get("/tiktok")
def tiktok_page():
    return render_template("social/tiktok.html")


@bp.post("/tiktok/process")
@limiter.limit("5 per minute")
def tiktok_process():
    url, err = validate_social_url(request.form.get("url", ""), TIKTOK_HOSTS)
    if err:
        return error_response(err, 400, "invalid_url")

    mode = request.form.get("mode", "all").strip()
    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        results = social_service.download_tiktok(url, output_dir, mode)
    except SocialError as exc:
        shutil.rmtree(output_dir, ignore_errors=True)
        return error_response(exc.message, exc.status_code, exc.code)
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    return build_job_response(job_id, results, output_dir, show_savings=False)


@bp.get("/twitter")
def twitter_page():
    return render_template("social/twitter.html")


@bp.post("/twitter/process")
@limiter.limit("5 per minute")
def twitter_process():
    url, err = validate_social_url(request.form.get("url", ""), TWITTER_HOSTS)
    if err:
        return error_response(err, 400, "invalid_url")

    mode = request.form.get("mode", "all").strip()
    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        results = social_service.download_twitter(url, output_dir, mode)
    except SocialError as exc:
        shutil.rmtree(output_dir, ignore_errors=True)
        return error_response(exc.message, exc.status_code, exc.code)
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    return build_job_response(job_id, results, output_dir, show_savings=False)


@bp.get("/twitter-scrape")
def twitter_scrape_page():
    return render_template("social/twitter_scrape.html")


@bp.post("/twitter-scrape/process")
@limiter.limit("3 per minute")
def twitter_scrape_process():
    query = request.form.get("query", "").strip()
    if not query:
        return error_response("Kata kunci atau username tidak boleh kosong.", 400, "invalid_query")

    try:
        limit = int(request.form.get("limit", 20))
    except (TypeError, ValueError):
        limit = 20
    limit = max(5, min(limit, 100))

    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        results = social_service.scrape_twitter(query, limit, output_dir)
    except SocialError as exc:
        shutil.rmtree(output_dir, ignore_errors=True)
        return error_response(exc.message, exc.status_code, exc.code)
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    return build_job_response(job_id, results, output_dir, show_savings=False)


@bp.get("/telegram")
def telegram_page():
    cfg = current_app.config
    lib_ready = telegram_service.is_telethon_available()
    configured = bool(cfg.get("TELEGRAM_API_ID") and cfg.get("TELEGRAM_API_HASH"))
    session_present = telegram_service.has_telegram_session()
    ready = lib_ready and configured and session_present
    return render_template(
        "social/telegram.html",
        ready=ready,
        lib_ready=lib_ready,
        configured=configured,
        session_present=session_present,
        max_messages=cfg.get("TELEGRAM_MAX_MESSAGES", 50),
    )


@bp.post("/telegram/process")
@limiter.limit("3 per minute")
def telegram_process():
    cfg = current_app.config
    url, err = validate_social_url(request.form.get("url", ""), TELEGRAM_HOSTS)
    if err:
        return error_response(err, 400, "invalid_url")

    if not telegram_service.is_telethon_available():
        return error_response(
            "Library Telethon belum terpasang di server.",
            503,
            code="dependency_missing",
        )

    if not cfg.get("TELEGRAM_API_ID") or not cfg.get("TELEGRAM_API_HASH"):
        return error_response(
            "API Telegram belum dikonfigurasi di .env.",
            503,
            code="dependency_missing",
        )

    max_messages = max(1, int(cfg.get("TELEGRAM_MAX_MESSAGES", 50)))
    try:
        limit = int(request.form.get("limit", max_messages))
    except (TypeError, ValueError):
        return error_response("Nilai batas unduhan tidak valid.", 400, "invalid_limit")
    limit = max(1, min(limit, max_messages))

    manager = current_app.extensions["io_job_manager"]
    if not manager.has_room(1):
        return error_response("Antrean sedang penuh. Coba lagi nanti.", 503, "queue_full")

    job_id, upload_dir, output_dir = new_job_dirs()
    job = Job(job_id, entries=None, output_dir=output_dir, total=limit, auto_progress=False)

    task_func = partial(
        telegram_service.process_telegram_download,
        url,
        output_dir,
        cfg["TELEGRAM_API_ID"],
        cfg["TELEGRAM_API_HASH"],
        limit,
        progress_cb=lambda done, total=None: manager.update_progress(job, done=done, total=total),
    )

    manager.submit(
        job,
        [("Telegram", task_func)],
        on_finish=lambda: shutil.rmtree(upload_dir, ignore_errors=True),
    )

    return jsonify(
        job_id=job_id,
        total=limit,
        status_url=url_for("social.telegram_status", job_id=job_id),
    ), 202


@bp.get("/telegram/status/<job_id>")
@limiter.exempt
def telegram_status(job_id):
    job = current_app.extensions["io_job_manager"].get(job_id) if is_valid_job_id(job_id) else None
    if job is None:
        return error_response("Proses tidak ditemukan atau sudah kedaluwarsa.", 404, "not_found")

    if job.state != "done":
        return jsonify(job.to_dict())

    payload = build_job_payload(
        job_id, job.final_results(), job.output_dir, show_savings=False, elapsed_seconds=job.elapsed_seconds
    )
    return jsonify(state="done", **payload)
