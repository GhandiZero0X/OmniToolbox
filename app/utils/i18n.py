"""
Zero-compile JSON multi-language (i18n) engine for OmniToolbox.

Architecture:
- Translation catalogs live in `app/translations/<lang>.json`
- Dot-notation lookups with safe `{placeholder}` substitution
- Automatic fallback: active language -> "en" -> raw key (never crashes)
- Extensible `SUPPORTED_LANGUAGES` registry for adding new locales cleanly
"""
from __future__ import annotations

import copy
import json
import logging
import re
from pathlib import Path
from urllib.parse import urlsplit

from flask import has_request_context, request, session

from ..config import get_bundle_app_dir, is_frozen

logger = logging.getLogger("omnitoolbox.i18n")

DEFAULT_LANGUAGE = "en"
SUPPORTED_LANGUAGES: dict[str, str] = {
    "en": "English",
    "id": "Bahasa Indonesia",
    "ja": "日本語",
}
LANGUAGE_SHORT_CODES: dict[str, str] = {
    "en": "EN",
    "id": "ID",
    "ja": "JA",
}
LANGUAGE_COOKIE_NAME = "ot_lang"
LANGUAGE_COOKIE_MAX_AGE = 60 * 60 * 24 * 365  # 1 year

_TRANSLATIONS_DIR = Path(__file__).resolve().parent.parent / "translations"
_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")

_CATALOG_CACHE: dict[str, dict] = {}
_MERGED_CACHE: dict[str, dict] = {}


def normalize_lang(lang: str | None) -> str | None:
    """Normalize and validate a language code against SUPPORTED_LANGUAGES."""
    if not lang:
        return None
    cleaned = str(lang).strip().lower().replace("_", "-")
    if cleaned in SUPPORTED_LANGUAGES:
        return cleaned
    primary = cleaned.split("-", 1)[0]
    if primary in SUPPORTED_LANGUAGES:
        return primary
    return None


def _deep_merge(base: dict, override: dict) -> dict:
    """Deep-merge two nested dictionaries without mutating inputs."""
    merged = copy.deepcopy(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], val)
        else:
            merged[key] = copy.deepcopy(val)
    return merged


def _get_translations_dir() -> Path:
    if is_frozen():
        return get_bundle_app_dir() / "translations"
    return _TRANSLATIONS_DIR


def _load_catalog(lang: str) -> dict:
    if lang in _CATALOG_CACHE:
        return _CATALOG_CACHE[lang]

    path = _get_translations_dir() / f"{lang}.json"
    if not path.is_file():
        logger.warning("Translation catalog not found: %s", path)
        _CATALOG_CACHE[lang] = {}
        return _CATALOG_CACHE[lang]

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Failed to load translation catalog %s: %s", path, exc)
        data = {}

    _CATALOG_CACHE[lang] = data
    return data


def reload_translations() -> None:
    """Clear in-memory translation caches (useful in tests or hot reload)."""
    _CATALOG_CACHE.clear()
    _MERGED_CACHE.clear()


def get_locale() -> str:
    """
    Resolve the active locale in strict priority order:
      1. session["lang"]
      2. request.cookies["ot_lang"]
      3. request.accept_languages.best_match(SUPPORTED_LANGUAGES.keys())
      4. DEFAULT_LANGUAGE ("en")
    """
    if not has_request_context():
        return DEFAULT_LANGUAGE

    sess_lang = normalize_lang(session.get("lang"))
    if sess_lang:
        return sess_lang

    cookie_lang = normalize_lang(request.cookies.get(LANGUAGE_COOKIE_NAME))
    if cookie_lang:
        return cookie_lang

    header_match = request.accept_languages.best_match(list(SUPPORTED_LANGUAGES.keys()))
    header_lang = normalize_lang(header_match)
    if header_lang:
        return header_lang

    return DEFAULT_LANGUAGE


def _lookup(catalog: dict, key: str) -> str | None:
    node: object = catalog
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, str) else None


def _format_safe(template: str, kwargs: dict) -> str:
    if not kwargs:
        return template

    def _replace(match: re.Match) -> str:
        name = match.group(1)
        if name in kwargs and kwargs[name] is not None:
            return str(kwargs[name])
        return match.group(0)

    return _PLACEHOLDER_RE.sub(_replace, template)


def t(key: str, lang: str | None = None, **kwargs) -> str:
    """
    Translate a dot-notation key with safe placeholder interpolation
    and automatic fallback to English, then the raw key.
    """
    if not key:
        return ""

    active = normalize_lang(lang) or get_locale()
    value = _lookup(_load_catalog(active), key)
    if value is None and active != DEFAULT_LANGUAGE:
        value = _lookup(_load_catalog(DEFAULT_LANGUAGE), key)
    if value is None:
        return key
    return _format_safe(value, kwargs)


def get_client_translations(lang: str | None = None) -> dict:
    """
    Return the merged translation dictionary for frontend JS consumption
    (requested locale overlaid onto the English fallback dictionary).
    """
    active = normalize_lang(lang) or get_locale()
    if active in _MERGED_CACHE:
        return _MERGED_CACHE[active]

    en_catalog = _load_catalog(DEFAULT_LANGUAGE)
    if active == DEFAULT_LANGUAGE:
        merged = copy.deepcopy(en_catalog)
    else:
        merged = _deep_merge(en_catalog, _load_catalog(active))

    _MERGED_CACHE[active] = merged
    return merged


def is_safe_redirect_url(target: str | None) -> bool:
    """Validate that a redirect target is strictly a relative same-origin path."""
    if not target or not isinstance(target, str):
        return False
    cleaned = target.strip()
    if not cleaned or not cleaned.startswith("/"):
        return False
    # Block protocol-relative (//evil.com), backslash tricks (/\evil.com), or control chars
    if cleaned.startswith("//") or "\\" in cleaned or any(ord(ch) < 32 for ch in cleaned):
        return False
    parts = urlsplit(cleaned)
    return not parts.scheme and not parts.netloc and parts.path.startswith("/")
