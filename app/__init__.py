import atexit
import hmac
import logging
import secrets
import threading
from pathlib import Path

from flask import Flask, request, session

from .config import Config
from .controllers.helpers import error_response
from .extensions import limiter
from .services.job_service import JobManager
from .utils.file_utils import cleanup_old_jobs
from .utils.tool_registry import build_nav_context

logger = logging.getLogger("omnitoolbox")

_CLEANUP_INTERVAL_SECONDS = 60
_CSRF_SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


def _configure_logging(app: Flask) -> None:
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s %(name)s: %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.DEBUG if app.debug else logging.INFO)


def _get_csrf_token() -> str:
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_hex(32)
        session["_csrf_token"] = token
    return token


def _wants_json() -> bool:
    return (
        request.path.startswith("/api/")
        or request.method not in _CSRF_SAFE_METHODS
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or request.accept_mimetypes.best == "application/json"
    )


def _start_cleanup_daemon(app: Flask, gpu_manager: JobManager, io_manager: JobManager) -> None:
    stop_event = threading.Event()
    folders = [app.config["UPLOAD_FOLDER"], app.config["OUTPUT_FOLDER"]]
    retention = app.config["FILE_RETENTION_MINUTES"]

    def _run_cleanup_once(upload_only_age_minutes: int | None = None) -> None:
        active = gpu_manager.active_job_ids() | io_manager.active_job_ids()
        if upload_only_age_minutes is not None:
            cleanup_old_jobs([app.config["UPLOAD_FOLDER"]], upload_only_age_minutes, active_job_ids=active)
        else:
            cleanup_old_jobs(folders, retention, active_job_ids=active)
        gpu_manager.purge(retention)
        io_manager.purge(retention)

    # Bersihkan sisa uploadyatim saat app baru menyala (aman jika server sebelumnya crash)
    _run_cleanup_once(upload_only_age_minutes=5)

    def _loop() -> None:
        while not stop_event.wait(_CLEANUP_INTERVAL_SECONDS):
            try:
                _run_cleanup_once()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Cleanup background gagal: %s", exc)

    thread = threading.Thread(target=_loop, name="omni-cleanup", daemon=True)
    thread.start()

    def _shutdown() -> None:
        stop_event.set()
        gpu_manager.shutdown()
        io_manager.shutdown()

    atexit.register(_shutdown)
    app.extensions["cleanup_stop_event"] = stop_event


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)
    _configure_logging(app)

    for folder in (app.config["UPLOAD_FOLDER"], app.config["OUTPUT_FOLDER"]):
        Path(folder).mkdir(parents=True, exist_ok=True)

    limiter.init_app(app)

    # Antrean terpisah: GPU (Real-ESRGAN) vs I/O (Telegram, dll) agar tidak saling memblokir
    gpu_manager = JobManager(
        max_workers=app.config["UPSCALE_WORKERS"],
        max_queue=app.config["UPSCALE_MAX_QUEUE"],
    )
    io_manager = JobManager(max_workers=2, max_queue=20)
    app.extensions["job_manager"] = gpu_manager
    app.extensions["io_job_manager"] = io_manager

    # Daftarkan controller (routes)
    from .controllers.image_controller import bp as image_bp
    from .controllers.main_controller import bp as main_bp
    from .controllers.media_controller import bp as media_bp
    from .controllers.office_controller import bp as office_bp
    from .controllers.pdf_controller import bp as pdf_bp
    from .controllers.social_controller import bp as social_bp
    from .controllers.zip_controller import bp as zip_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(image_bp)
    app.register_blueprint(pdf_bp)
    app.register_blueprint(zip_bp)
    app.register_blueprint(media_bp)
    app.register_blueprint(office_bp)
    app.register_blueprint(social_bp)

    if not app.config.get("TESTING"):
        _start_cleanup_daemon(app, gpu_manager, io_manager)

    @app.context_processor
    def inject_globals():
        ctx = {"csrf_token": _get_csrf_token}
        ctx.update(build_nav_context(request.endpoint))
        return ctx

    @app.before_request
    def verify_csrf():
        if not app.config.get("CSRF_ENABLED", True):
            return None
        if request.method in _CSRF_SAFE_METHODS:
            return None
        sent = request.headers.get("X-CSRFToken") or request.form.get("csrf_token")
        expected = session.get("_csrf_token")
        if not expected or not sent or not hmac.compare_digest(str(sent), str(expected)):
            return error_response(
                "Token keamanan (CSRF) tidak valid atau sesi kedaluwarsa. Muat ulang halaman lalu coba lagi.",
                403,
                code="csrf_error",
            )
        return None

    @app.errorhandler(400)
    def bad_request(error):
        if _wants_json():
            return error_response("Permintaan tidak valid.", 400, "bad_request")
        return error

    @app.errorhandler(403)
    def forbidden(error):
        if _wants_json():
            return error_response("Akses ditolak.", 403, "forbidden")
        return error

    @app.errorhandler(404)
    def not_found(error):
        if _wants_json():
            return error_response("Sumber daya tidak ditemukan.", 404, "not_found")
        return error

    @app.errorhandler(405)
    def method_not_allowed(error):
        if _wants_json():
            return error_response("Metode HTTP tidak diizinkan.", 405, "method_not_allowed")
        return error

    @app.errorhandler(413)
    def too_large(error):
        mb = app.config["MAX_UPLOAD_MB"]
        if _wants_json():
            return error_response(f"Total ukuran upload melebihi batas {mb} MB.", 413, "payload_too_large")
        return error

    @app.errorhandler(429)
    def too_many_requests(error):
        if _wants_json():
            return error_response("Terlalu banyak permintaan. Coba lagi sebentar lagi.", 429, "rate_limited")
        return error

    @app.errorhandler(500)
    def internal_error(error):
        logger.exception("Unhandled server error: %s", error)
        if _wants_json():
            return error_response("Terjadi kesalahan internal di server.", 500, "internal_error")
        return error

    return app
