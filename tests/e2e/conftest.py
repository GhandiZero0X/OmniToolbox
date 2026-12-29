"""Playwright headless browser fixtures with live threaded Flask server and CSP audit."""
from __future__ import annotations

import shutil
import threading
from pathlib import Path

import pytest
from werkzeug.serving import make_server

from app import create_app
from app.config import Config

_CSP_INIT_SCRIPT = """
(() => {
  window.__omniCspViolations = [];
  document.addEventListener("securitypolicyviolation", (event) => {
    const entry = {
      violatedDirective: event.violatedDirective || event.effectiveDirective || "",
      blockedURI: event.blockedURI || "",
      sourceFile: event.sourceFile || "",
      lineNumber: event.lineNumber || 0,
      disposition: event.disposition || "",
      sample: event.sample || "",
    };
    window.__omniCspViolations.push(entry);
    if (typeof window.__omniReportCspViolation === "function") {
      try {
        window.__omniReportCspViolation(entry);
      } catch (_err) {}
    }
  });
})();
"""


@pytest.fixture(scope="session")
def live_server_url(tmp_path_factory: pytest.TempPathFactory):
    """Run the real OmniToolbox Flask app on an ephemeral localhost port."""
    tmp_root: Path = tmp_path_factory.mktemp("omni_e2e")
    upload_dir = tmp_root / "uploads"
    output_dir = tmp_root / "outputs"

    class E2EConfig(Config):
        TESTING = True
        FLASK_ENV = "development"
        SECRET_KEY = "e2e-test-secret-key-for-playwright-only"
        UPLOAD_FOLDER = upload_dir
        OUTPUT_FOLDER = output_dir
        CSRF_ENABLED = True
        RATELIMIT_STORAGE_URI = "memory://"
        TRUST_PROXY_HOPS = 0

    flask_app = create_app(E2EConfig)
    server = make_server("127.0.0.1", 0, flask_app, threaded=True)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, name="omni-e2e-server", daemon=True)
    thread.start()

    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        for key in ("job_manager", "io_job_manager", "ai_job_manager"):
            manager = flask_app.extensions.get(key)
            if manager is not None:
                manager.shutdown()
        shutil.rmtree(tmp_root, ignore_errors=True)


@pytest.fixture(scope="session")
def browser():
    """Launch a session-scoped headless Chromium instance, skipping cleanly if unavailable."""
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError:
        pytest.skip(
            "Playwright is not installed. Run: pip install -r requirements-e2e.txt && python -m playwright install chromium"
        )

    pw = sync_playwright().start()
    try:
        chromium = pw.chromium.launch(headless=True)
    except PlaywrightError as exc:
        pw.stop()
        pytest.skip(
            f"Playwright Chromium browser is not available ({exc}). Run: python -m playwright install chromium"
        )

    try:
        yield chromium
    finally:
        chromium.close()
        pw.stop()


@pytest.fixture()
def page(browser):
    """Function-scoped 1280x800 browser page auditing JS runtime errors and CSP violations."""
    context = browser.new_context(
        viewport={"width": 1280, "height": 800},
        accept_downloads=True,
        locale="en-US",
    )

    page_errors: list[str] = []
    console_errors: list[str] = []
    csp_violations: list[dict] = []

    context.expose_function("__omniReportCspViolation", lambda entry: csp_violations.append(entry))
    context.add_init_script(_CSP_INIT_SCRIPT)

    browser_page = context.new_page()
    browser_page.set_default_timeout(15000)
    browser_page.on("pageerror", lambda exc: page_errors.append(str(exc)))
    browser_page.on(
        "console",
        lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
    )

    # Expose audit buffers for explicit assertions inside individual tests
    browser_page.omni_page_errors = page_errors
    browser_page.omni_console_errors = console_errors
    browser_page.omni_csp_violations = csp_violations

    try:
        yield browser_page
    finally:
        context.close()

    assert not page_errors, f"Uncaught JS page errors detected: {page_errors}"
    assert not csp_violations, f"Content-Security-Policy violations detected: {csp_violations}"
