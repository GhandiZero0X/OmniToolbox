import html as html_lib
import json
import re
from pathlib import Path

import pytest
from flask import url_for

from app.utils.i18n import (
    LANGUAGE_COOKIE_NAME,
    LANGUAGE_SHORT_CODES,
    SUPPORTED_LANGUAGES,
    get_client_translations,
    is_safe_redirect_url,
    t,
)
from app.utils.tool_registry import TOOLS

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")
_RAW_KEY_LEAK_RE = re.compile(
    r"\b(?:common|nav|topbar|dashboard|status|dropzone|actions|results|history|presets|chain|errors)\.[a-z0-9_]+(?:\.[a-z0-9_]+)+"
    r"|\btools\.[a-z0-9_-]+\.[a-z0-9_]+"
)


def _flatten_entries(data: dict, prefix: str = "") -> dict[str, str]:
    entries: dict[str, str] = {}
    for k, v in data.items():
        full = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            entries.update(_flatten_entries(v, full))
        else:
            entries[full] = v
    return entries


def test_translation_catalogs_have_full_key_and_placeholder_parity():
    assert list(SUPPORTED_LANGUAGES.keys()) == ["en", "id", "ja"]
    assert LANGUAGE_SHORT_CODES == {"en": "EN", "id": "ID", "ja": "JA"}

    base_dir = Path(__file__).resolve().parent.parent / "app" / "translations"
    catalogs = {
        code: json.loads((base_dir / f"{code}.json").read_text(encoding="utf-8"))
        for code in SUPPORTED_LANGUAGES
    }
    flattened = {code: _flatten_entries(data) for code, data in catalogs.items()}
    en_entries = flattened["en"]
    en_keys = set(en_entries.keys())

    # Every value in en.json must be a non-empty string
    empty_en = sorted(k for k, v in en_entries.items() if not isinstance(v, str) or not v.strip())
    assert not empty_en, f"Empty/non-string values in en.json: {empty_en}"

    for code, entries in flattened.items():
        if code == "en":
            continue
        loc_keys = set(entries.keys())
        missing = sorted(en_keys - loc_keys)
        extra = sorted(loc_keys - en_keys)
        assert not missing and not extra, (
            f"Translation key mismatch in {code}.json! Missing: {missing}; Extra: {extra}"
        )

        empty_loc = sorted(k for k, v in entries.items() if not isinstance(v, str) or not v.strip())
        assert not empty_loc, f"Empty/non-string values in {code}.json: {empty_loc}"

        placeholder_mismatches = {}
        for key in sorted(en_keys):
            en_val = en_entries[key]
            loc_val = entries[key]
            en_ph = sorted(set(_PLACEHOLDER_RE.findall(en_val)))
            loc_ph = sorted(set(_PLACEHOLDER_RE.findall(loc_val)))
            if en_ph != loc_ph:
                placeholder_mismatches[key] = {"en": en_ph, code: loc_ph}
        assert not placeholder_mismatches, f"Placeholder mismatches in {code}.json: {placeholder_mismatches}"

    for ns in (
        "nav", "topbar", "dashboard", "status", "dropzone", "actions",
        "results", "history", "presets", "chain", "tools", "errors", "common",
    ):
        for code, data in catalogs.items():
            assert ns in data, f"Namespace '{ns}' missing from {code}.json"


def test_t_lookup_placeholders_and_fallbacks():
    assert t("nav.suites.image", lang="en") == "Image"
    assert t("nav.suites.image", lang="id") == "Gambar"
    assert t("nav.suites.image", lang="ja") == "画像"
    assert t("topbar.engines_pill", lang="en", ready=5, total=6) == "Engines 5/6"
    assert t("topbar.engines_pill", lang="id", ready=5, total=6) == "Mesin 5/6"
    assert t("topbar.engines_pill", lang="ja", ready=5, total=6) == "エンジン 5/6"
    # Missing placeholder never crashes
    assert t("topbar.engines_pill", lang="ja", ready=5) == "エンジン 5/{total}"
    # Missing key falls back to raw key
    assert t("nonexistent.deep.key", lang="ja") == "nonexistent.deep.key"

    merged_id = get_client_translations("id")
    assert merged_id["nav"]["suites"]["image"] == "Gambar"
    assert merged_id["tools"]["image-convert"]["name"] == "Konversi Gambar"

    merged_ja = get_client_translations("ja")
    assert merged_ja["nav"]["suites"]["image"] == "画像"
    assert merged_ja["tools"]["image-convert"]["name"] == "画像変換"


def test_locale_resolution_priority(client, csrf_headers):
    # 1. Default -> en
    r_default = client.get("/")
    assert '<html lang="en"' in r_default.get_data(as_text=True)

    # 2. Accept-Language header -> ja / id
    r_header_ja = client.get("/", headers={"Accept-Language": "ja-JP,ja;q=0.9,en;q=0.5"})
    assert '<html lang="ja"' in r_header_ja.get_data(as_text=True)

    r_header_id = client.get("/", headers={"Accept-Language": "id-ID,id;q=0.9,en;q=0.5"})
    assert '<html lang="id"' in r_header_id.get_data(as_text=True)

    # 3. Cookie overrides Accept-Language
    client.set_cookie(LANGUAGE_COOKIE_NAME, "ja")
    r_cookie = client.get("/", headers={"Accept-Language": "id-ID,id;q=0.9"})
    assert '<html lang="ja"' in r_cookie.get_data(as_text=True)

    # 4. Session overrides cookie
    r_set = client.post("/api/set-language", headers=csrf_headers, json={"lang": "id"})
    assert r_set.status_code == 200
    assert r_set.get_json()["lang"] == "id"
    client.set_cookie(LANGUAGE_COOKIE_NAME, "ja")
    r_session = client.get("/")
    assert '<html lang="id"' in r_session.get_data(as_text=True)


def test_set_language_api_csrf_validation_and_cookie(client, csrf_headers):
    # Missing CSRF -> 403
    no_csrf = client.post("/api/set-language", json={"lang": "ja"})
    assert no_csrf.status_code == 403
    assert no_csrf.get_json()["code"] == "csrf_error"

    # Invalid language -> 400
    bad_lang = client.post("/api/set-language", headers=csrf_headers, json={"lang": "fr"})
    assert bad_lang.status_code == 400
    assert bad_lang.get_json()["code"] == "invalid_language"

    # Valid languages (id, ja, en) -> 200 + persistent cookie
    for code in ("id", "ja", "en"):
        ok = client.post("/api/set-language", headers=csrf_headers, json={"lang": code})
        assert ok.status_code == 200
        assert ok.get_json() == {"status": "ok", "lang": code, "label": SUPPORTED_LANGUAGES[code]}
        cookie_header = ok.headers.get("Set-Cookie", "")
        assert f"ot_lang={code}" in cookie_header
        assert "SameSite=Lax" in cookie_header
        assert "Max-Age=31536000" in cookie_header


@pytest.mark.parametrize(
    "candidate,expected",
    [
        ("/image/convert", True),
        ("/image/convert?tab=1", True),
        ("https://evil.example.com", False),
        ("//evil.example.com/path", False),
        ("/\\evil.example.com", False),
        ("javascript:alert(1)", False),
        ("", False),
    ],
)
def test_safe_redirect_validation(candidate, expected):
    assert is_safe_redirect_url(candidate) is expected


def test_get_set_lang_redirect_and_open_redirect_protection(client):
    r_ok = client.get("/set-lang/ja?next=/image/convert")
    assert r_ok.status_code == 302
    assert r_ok.headers["Location"].endswith("/image/convert")
    assert "ot_lang=ja" in r_ok.headers.get("Set-Cookie", "")

    r_evil = client.get("/set-lang/en?next=https://evil.example.com/phish")
    assert r_evil.status_code == 302
    assert r_evil.headers["Location"].endswith("/")

    r_evil_short = client.get("/set-lang/id?next=https://evil.com")
    assert r_evil_short.status_code == 302
    assert r_evil_short.headers["Location"].endswith("/")

    r_proto = client.get("/set-lang/ja?next=//evil.example.com")
    assert r_proto.status_code == 302
    assert r_proto.headers["Location"].endswith("/")

    r_bad = client.get("/set-lang/zz")
    assert r_bad.status_code == 400


def test_trilingual_command_palette_search_keywords(client, csrf_headers):
    for lang in ("en", "id", "ja"):
        resp_set = client.post("/api/set-language", headers=csrf_headers, json={"lang": lang})
        assert resp_set.status_code == 200
        home = client.get("/")
        assert home.status_code == 200
        html = home.get_data(as_text=True)

        m_idx = re.search(r'<script id="ot-tool-index" type="application/json">(.*?)</script>', html, flags=re.S)
        assert m_idx
        index = json.loads(m_idx.group(1))
        merge_entry = next(item for item in index if item["id"] == "pdf-merge")
        kw = merge_entry["keywords"]
        assert "merge" in kw
        assert "gabung" in kw
        assert "結合" in kw


@pytest.mark.parametrize("lang", ["id", "ja"])
def test_all_43_tools_render_without_raw_key_leakage(app, client, csrf_headers, lang):
    resp_switch = client.post("/api/set-language", headers=csrf_headers, json={"lang": lang})
    assert resp_switch.status_code == 200

    with app.test_request_context():
        routes = [("/", "overview")] + [(url_for(tool["endpoint"]), tool["id"]) for tool in TOOLS]

    assert len(routes) == 44

    for path, label in routes:
        resp = client.get(path)
        assert resp.status_code == 200, f"GET {path} returned HTTP {resp.status_code} in '{lang}' mode"
        html = resp.get_data(as_text=True)
        assert f'<html lang="{lang}"' in html, f"{path} missing lang='{lang}'"

        # Strip <script type="application/json"> payloads before checking for raw key leakage
        visible_html = re.sub(
            r'<script\b[^>]*type="application/json"[^>]*>.*?</script>',
            "",
            html,
            flags=re.S | re.I,
        )
        leaks = _RAW_KEY_LEAK_RE.findall(visible_html)
        assert not leaks, f"Raw translation key leakage on {path} ({label}, {lang}): {leaks}"

        # Confirm CSP hygiene inside <main>
        main_match = re.search(r"<main\b[^>]*>(.*?)</main>", html, flags=re.S | re.I)
        assert main_match, f"{path} missing <main>"
        assert not re.search(r"\sstyle\s*=", main_match.group(1), flags=re.I)
        assert not re.search(r"<script\b", main_match.group(1), flags=re.I)


@pytest.mark.parametrize(
    "lang,path,expected_labels",
    [
        ("id", "/", ["Status Lingkungan Lokal", "Konversi Gambar", "Gambar", "PDF & Dokumen"]),
        ("id", "/image/convert", ["Konversi Gambar", "Pengaturan Keluaran", "Format tujuan", "Unduh semua (ZIP)"]),
        ("id", "/image/watermark", ["Hapus Teks / Watermark", "Area Target (ROI)", "Pengaturan Inpainting"]),
        ("id", "/media/trim", ["Potong Video", "Rentang Potongan", "Waktu mulai", "Set Awal"]),
        ("id", "/pdf/organize", ["Atur Halaman PDF", "Ringkasan Dokumen", "Halaman tersisa"]),
        ("id", "/pdf/sign", ["Tanda Tangan / Stempel PDF", "Papan tanda tangan", "Terapkan & Tandatangani PDF"]),
        ("id", "/zip/folder", ["Buat Arsip", "Pengaturan Arsip", "Format arsip"]),
        ("id", "/social/youtube", ["Pengunduh YouTube", "Tautan YouTube", "Format & kualitas"]),
        ("id", "/utils/data-formatter", ["Pemformat Data & Base64", "Data Terstruktur", "Entitas XXE / DTD diblokir"]),
        ("id", "/utils/bulk-rename", ["Ubah Nama Massal", "Pratinjau Ubah Nama Langsung", "Aturan Ubah Nama"]),
        ("id", "/ai/transcribe", ["Transkripsi & Subtitel", "Pengaturan Whisper", "Bahasa ucapan"]),
        ("id", "/ai/ocr", ["OCR Gambar & PDF Pindaian", "Pengaturan OCR", "Bahasa pengenalan"]),
        ("ja", "/", ["ローカル環境ステータス", "画像変換", "画像", "PDF・ドキュメント", "日本語"]),
        ("ja", "/image/convert", ["画像変換", "出力設定", "変換先フォーマット", "すべてダウンロード (ZIP)"]),
        ("ja", "/media/trim", ["動画トリミング", "切り出し範囲", "開始時刻", "開始点に設定"]),
        ("ja", "/pdf/merge", ["PDF結合", "結合設定", "出力ファイル名"]),
        ("ja", "/pdf/sign", ["PDF署名・スタンプ", "署名パッド", "署名を適用して保存"]),
        ("ja", "/zip/folder", ["アーカイブ作成", "アーカイブ設定", "アーカイブ形式"]),
        ("ja", "/social/youtube", ["YouTubeダウンローダー", "形式・画質", "動画 / 音声をダウンロード"]),
        ("ja", "/utils/data-formatter", ["データ整形・Base64変換", "構造化データ", "XXE / DTD エンティティ遮断済み"]),
        ("ja", "/utils/bulk-rename", ["一括リネーム", "リアルタイムリネームプレビュー", "リネームルール"]),
        ("ja", "/ai/transcribe", ["文字起こし・字幕作成", "Whisper設定", "音声の言語"]),
        ("ja", "/ai/ocr", ["OCR 画像・スキャンPDF", "OCR設定", "認識言語"]),
    ],
)
def test_representative_pages_across_all_suites_render_localized(client, csrf_headers, lang, path, expected_labels):
    resp_switch = client.post("/api/set-language", headers=csrf_headers, json={"lang": lang})
    assert resp_switch.status_code == 200

    resp = client.get(path)
    assert resp.status_code == 200
    rendered_text = html_lib.unescape(resp.get_data(as_text=True))
    for label in expected_labels:
        assert label in rendered_text, f"Expected '{lang}' label {label!r} not found on {path}"
