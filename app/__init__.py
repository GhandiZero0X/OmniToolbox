import atexit
import hmac
import logging
import os
import secrets
import threading
import time
from pathlib import Path

from flask import Flask, g, request, session
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import (
    Config,
    ensure_user_data_dirs,
    is_frozen,
    load_or_create_secret_key,
    load_runtime_env,
    resolve_runtime_paths,
)
from .controllers.helpers import error_response
from .extensions import limiter
from .services.job_service import JobManager
from .utils.file_utils import cleanup_old_jobs
from .utils.i18n import LANGUAGE_SHORT_CODES, SUPPORTED_LANGUAGES, get_client_translations, get_locale, t
from .utils.tool_registry import build_nav_context

logger = logging.getLogger("omnitoolbox")

_CLEANUP_INTERVAL_SECONDS = 60
_CSRF_SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}
_PLACEHOLDER_SECRETS = {"dev-secret-change-me", "change-this-to-a-random-string"}


def _get_csp_nonce() -> str:
    nonce = getattr(g, "_csp_nonce", None)
    if not nonce:
        nonce = secrets.token_urlsafe(16)
        g._csp_nonce = nonce
    return nonce


def _build_csp(nonce: str) -> str:
    return "; ".join([
        "default-src 'self'",
        f"script-src 'self' 'nonce-{nonce}' https://cdn.jsdelivr.net",
        "style-src 'self' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com data:",
        "img-src 'self' data: blob:",
        "media-src 'self' blob:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "frame-ancestors 'self'",
        "form-action 'self'",
    ])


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


def _start_cleanup_daemon(app: Flask, managers: list[JobManager]) -> None:
    stop_event = threading.Event()
    folders = [app.config["UPLOAD_FOLDER"], app.config["OUTPUT_FOLDER"]]
    retention = app.config["FILE_RETENTION_MINUTES"]

    def _run_cleanup_once(upload_only_age_minutes: int | None = None) -> None:
        active = set()
        for mgr in managers:
            active |= mgr.active_job_ids()
        if upload_only_age_minutes is not None:
            cleanup_old_jobs([app.config["UPLOAD_FOLDER"]], upload_only_age_minutes, active_job_ids=active)
        else:
            cleanup_old_jobs(folders, retention, active_job_ids=active)
        for mgr in managers:
            mgr.purge(retention)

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
        for mgr in managers:
            mgr.shutdown()

    atexit.register(_shutdown)
    app.extensions["cleanup_stop_event"] = stop_event


def create_app(config_class=Config) -> Flask:
    frozen = is_frozen()
    runtime_paths = resolve_runtime_paths() if frozen else None

    if frozen and runtime_paths is not None:
        app = Flask(
            __name__,
            template_folder=str(runtime_paths["TEMPLATE_FOLDER"]),
            static_folder=str(runtime_paths["STATIC_FOLDER"]),
        )
    else:
        app = Flask(__name__)

    app.config.from_object(config_class)

    if frozen and runtime_paths is not None:
        explicit_overrides = set(getattr(config_class, "__dict__", {}).keys()) if config_class is not Config else set()
        for key in (
            "BASE_DIR",
            "BUNDLE_APP_DIR",
            "UPLOAD_FOLDER",
            "OUTPUT_FOLDER",
            "SESSION_FOLDER",
            "TOOLS_FOLDER",
            "TRANSLATIONS_FOLDER",
        ):
            if key not in explicit_overrides:
                app.config[key] = runtime_paths[key]

        data_dir = Path(app.config["BASE_DIR"])
        load_runtime_env(data_dir, override=False)

        if "FLASK_ENV" not in explicit_overrides:
            app.config["FLASK_ENV"] = os.getenv("FLASK_ENV", "production").strip().lower()

        if "SECRET_KEY" not in explicit_overrides:
            app.config["SECRET_KEY"] = load_or_create_secret_key(data_dir)

        for env_key in (
            "GHOSTSCRIPT_PATH",
            "REALESRGAN_PATH",
            "FFMPEG_PATH",
            "TELEGRAM_API_ID",
            "TELEGRAM_API_HASH",
            "TESSERACT_PATH",
        ):
            if env_key not in explicit_overrides and os.getenv(env_key):
                app.config[env_key] = os.getenv(env_key, "")

        ensure_user_data_dirs({
            "BASE_DIR": data_dir,
            "UPLOAD_FOLDER": Path(app.config["UPLOAD_FOLDER"]),
            "OUTPUT_FOLDER": Path(app.config["OUTPUT_FOLDER"]),
            "SESSION_FOLDER": Path(app.config["SESSION_FOLDER"]),
            "TOOLS_FOLDER": Path(app.config["TOOLS_FOLDER"]),
        })

    _configure_logging(app)

    env_name = str(app.config.get("FLASK_ENV") or os.getenv("FLASK_ENV") or "production").strip().lower()
    secret_key = app.config.get("SECRET_KEY")
    if env_name != "development" and not app.config.get("TESTING"):
        if not secret_key or not str(secret_key).strip() or str(secret_key).strip() in _PLACEHOLDER_SECRETS:
            raise RuntimeError(
                "SECRET_KEY must be set to a strong random value when FLASK_ENV is not 'development'."
            )

    proxy_hops = int(app.config.get("TRUST_PROXY_HOPS", 0) or 0)
    if proxy_hops > 0:
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=proxy_hops,
            x_proto=proxy_hops,
            x_host=proxy_hops,
            x_prefix=proxy_hops,
        )

    for folder in (app.config["UPLOAD_FOLDER"], app.config["OUTPUT_FOLDER"]):
        Path(folder).mkdir(parents=True, exist_ok=True)

    app.config.setdefault("RATELIMIT_STORAGE_URI", "memory://")
    limiter.init_app(app)

    # Antrean terpisah: GPU (Real-ESRGAN) vs I/O (Telegram) vs Local AI (Whisper/OCR)
    gpu_manager = JobManager(
        max_workers=app.config["UPSCALE_WORKERS"],
        max_queue=app.config["UPSCALE_MAX_QUEUE"],
    )
    io_manager = JobManager(max_workers=2, max_queue=20)
    ai_manager = JobManager(max_workers=max(1, app.config["AI_WORKERS"]), max_queue=10)
    app.extensions["job_manager"] = gpu_manager
    app.extensions["io_job_manager"] = io_manager
    app.extensions["ai_job_manager"] = ai_manager

    # Daftarkan controller (routes)
    from .controllers.ai_controller import bp as ai_bp
    from .controllers.image_controller import bp as image_bp
    from .controllers.main_controller import bp as main_bp
    from .controllers.media_controller import bp as media_bp
    from .controllers.office_controller import bp as office_bp
    from .controllers.pdf_controller import bp as pdf_bp
    from .controllers.social_controller import bp as social_bp
    from .controllers.utils_controller import bp as utils_bp
    from .controllers.zip_controller import bp as zip_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(image_bp)
    app.register_blueprint(pdf_bp)
    app.register_blueprint(zip_bp)
    app.register_blueprint(media_bp)
    app.register_blueprint(office_bp)
    app.register_blueprint(social_bp)
    app.register_blueprint(utils_bp)
    app.register_blueprint(ai_bp)

    if not app.config.get("TESTING"):
        _start_cleanup_daemon(app, [gpu_manager, io_manager, ai_manager])

    app.jinja_env.globals["t"] = t

    @app.context_processor
    def inject_globals():
        lang = get_locale()
        ctx = {
            "csrf_token": _get_csrf_token,
            "csp_nonce": _get_csp_nonce,
            "t": t,
            "current_lang": lang,
            "current_lang_short": LANGUAGE_SHORT_CODES.get(lang, lang.upper()),
            "supported_languages": SUPPORTED_LANGUAGES,
            "language_short_codes": LANGUAGE_SHORT_CODES,
            "client_translations": get_client_translations(lang),
        }
        ctx.update(build_nav_context(request.endpoint, lang=lang))
        return ctx

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if "Content-Security-Policy" not in response.headers:
            response.headers["Content-Security-Policy"] = _build_csp(_get_csp_nonce())
        return response

    @app.before_request
    def record_request_start():
        g.request_start_time = time.perf_counter()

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
                t("errors.csrf"),
                403,
                code="csrf_error",
            )
        return None

    @app.errorhandler(400)
    def bad_request(error):
        if _wants_json():
            return error_response(t("errors.bad_request"), 400, "bad_request")
        return error

    @app.errorhandler(403)
    def forbidden(error):
        if _wants_json():
            return error_response(t("errors.forbidden"), 403, "forbidden")
        return error

    @app.errorhandler(404)
    def not_found(error):
        if _wants_json():
            return error_response(t("errors.not_found"), 404, "not_found")
        return error

    @app.errorhandler(405)
    def method_not_allowed(error):
        if _wants_json():
            return error_response(t("errors.method_not_allowed"), 405, "method_not_allowed")
        return error

    @app.errorhandler(413)
    def too_large(error):
        mb = app.config["MAX_UPLOAD_MB"]
        if _wants_json():
            return error_response(t("errors.payload_too_large", mb=mb), 413, "payload_too_large")
        return error

    @app.errorhandler(429)
    def too_many_requests(error):
        if _wants_json():
            return error_response(t("errors.rate_limited"), 429, "rate_limited")
        return error

    @app.errorhandler(500)
    def internal_error(error):
        logger.exception("Unhandled server error: %s", error)
        if _wants_json():
            return error_response(t("errors.internal_error"), 500, "internal_error")
        return error

    return app
