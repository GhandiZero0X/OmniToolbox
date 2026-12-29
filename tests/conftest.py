import re
from pathlib import Path

import pytest

from app import create_app
from app.config import Config

_CSRF_META_RE = re.compile(r'<meta name="csrf-token" content="([^"]+)"')


@pytest.fixture()
def app(tmp_path: Path):
    """Create an isolated Flask app using tmp_path for uploads and outputs."""

    class TestConfig(Config):
        TESTING = True
        FLASK_ENV = "testing"
        SECRET_KEY = "test-secret-key-for-pytest-only"
        UPLOAD_FOLDER = tmp_path / "uploads"
        OUTPUT_FOLDER = tmp_path / "outputs"
        CSRF_ENABLED = True
        RATELIMIT_STORAGE_URI = "memory://"
        TRUST_PROXY_HOPS = 0

    flask_app = create_app(TestConfig)
    yield flask_app

    for key in ("job_manager", "io_job_manager", "ai_job_manager"):
        manager = flask_app.extensions.get(key)
        if manager is not None:
            manager.shutdown()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def csrf_headers(client):
    """Fetch a valid session CSRF token from the home page and return header dict."""
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    match = _CSRF_META_RE.search(html)
    assert match, "Missing csrf-token meta tag in rendered page"
    return {"X-CSRFToken": match.group(1)}
