import base64
import io
import json
import re
import zipfile

import pytest
import yaml
from PIL import Image


def _make_png_bytes(width: int = 24, height: int = 16, color=(37, 99, 235, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (width, height), color=color).save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. Both GET routes render cleanly with strict CSP & zero inline CSS/JS
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "path,markers",
    [
        ("/utils/data-formatter", ['id="df-input"', 'id="df-output"', 'id="b64-encode-btn"', "js/data_formatter.js"]),
        ("/utils/bulk-rename", ['name="prefix"', 'name="suffix"', 'name="find_text"', 'name="use_regex"', 'name="numbering"', "js/bulk_rename.js"]),
    ],
)
def test_utils_pages_render_cleanly(client, path, markers):
    resp = client.get(path)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    main_match = re.search(r"<main\b[^>]*>(.*?)</main>", html, flags=re.S | re.I)
    assert main_match, f"{path} missing <main>"
    main_html = main_match.group(1)
    assert not re.search(r"\sstyle\s*=", main_html, flags=re.I)
    assert not re.search(r"<script\b", main_html, flags=re.I)

    for marker in markers:
        assert marker in html, f"{path} missing {marker}"


# ---------------------------------------------------------------------------
# 2. Data Formatter & Converter: JSON <-> YAML <-> XML <-> CSV + XXE defense
# ---------------------------------------------------------------------------
def test_data_formatter_conversions_roundtrip(client, csrf_headers):
    sample = [
        {"id": 1, "name": "Alpha", "meta": {"env": "local"}},
        {"id": 2, "name": "Beta", "meta": {"env": "prod"}},
    ]
    raw_json = json.dumps(sample)

    # JSON -> YAML
    r_yaml = client.post(
        "/utils/data-formatter/process",
        headers=csrf_headers,
        data={"raw_text": raw_json, "input_format": "json", "output_format": "yaml", "action": "convert"},
    )
    assert r_yaml.status_code == 200
    yaml_out = r_yaml.get_json()["output"]
    assert yaml.safe_load(yaml_out) == sample

    # YAML -> JSON (minify)
    r_min = client.post(
        "/utils/data-formatter/process",
        headers=csrf_headers,
        data={"raw_text": raw_json, "input_format": "json", "action": "minify"},
    )
    assert r_min.status_code == 200
    assert "\n" not in r_min.get_json()["output"]

    # JSON -> CSV (with nested dict flattening)
    r_csv = client.post(
        "/utils/data-formatter/process",
        headers=csrf_headers,
        data={"raw_text": raw_json, "input_format": "json", "output_format": "csv", "action": "convert"},
    )
    assert r_csv.status_code == 200
    csv_out = r_csv.get_json()["output"]
    assert "id,name,meta.env" in csv_out
    assert "1,Alpha,local" in csv_out

    # CSV -> JSON
    r_back = client.post(
        "/utils/data-formatter/process",
        headers=csrf_headers,
        data={"raw_text": csv_out, "input_format": "csv", "output_format": "json", "action": "convert"},
    )
    assert r_back.status_code == 200
    assert json.loads(r_back.get_json()["output"])[0]["meta.env"] == "local"

    # JSON -> XML -> JSON
    r_xml = client.post(
        "/utils/data-formatter/process",
        headers=csrf_headers,
        data={"raw_text": json.dumps({"user": {"name": "Ada", "role": "dev"}}), "input_format": "json", "output_format": "xml", "action": "convert"},
    )
    assert r_xml.status_code == 200
    xml_out = r_xml.get_json()["output"]
    assert "<name>Ada</name>" in xml_out

    r_xml_back = client.post(
        "/utils/data-formatter/process",
        headers=csrf_headers,
        data={"raw_text": xml_out, "input_format": "xml", "output_format": "json", "action": "convert"},
    )
    assert r_xml_back.status_code == 200
    assert json.loads(r_xml_back.get_json()["output"])["user"]["name"] == "Ada"


def test_data_formatter_rejects_syntax_errors_and_non_tabular_csv(client, csrf_headers):
    bad_json = client.post(
        "/utils/data-formatter/process",
        headers=csrf_headers,
        data={"raw_text": '{"a": 1,}', "input_format": "json", "action": "validate"},
    )
    assert bad_json.status_code == 400
    body = bad_json.get_json()
    assert body["status"] == "error"
    assert body["code"] == "syntax_error"
    assert "line" in body["message"].lower()

    non_tab = client.post(
        "/utils/data-formatter/process",
        headers=csrf_headers,
        data={"raw_text": "[1, 2, 3]", "input_format": "json", "output_format": "csv", "action": "convert"},
    )
    assert non_tab.status_code == 400
    assert non_tab.get_json()["code"] == "non_tabular"


def test_data_formatter_blocks_xxe_and_billion_laughs(client, csrf_headers):
    xxe = (
        '<?xml version="1.0"?>'
        '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        "<root>&xxe;</root>"
    )
    r_xxe = client.post(
        "/utils/data-formatter/process",
        headers=csrf_headers,
        data={"raw_text": xxe, "input_format": "xml", "action": "validate"},
    )
    assert r_xxe.status_code == 400
    assert r_xxe.get_json()["code"] == "unsafe_xml"

    laughs = (
        '<?xml version="1.0"?>'
        '<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;">]>'
        "<lolz>&lol2;</lolz>"
    )
    r_lol = client.post(
        "/utils/data-formatter/process",
        headers=csrf_headers,
        data={"raw_text": laughs, "input_format": "xml", "action": "validate"},
    )
    assert r_lol.status_code == 400
    assert r_lol.get_json()["code"] == "unsafe_xml"


def test_image_base64_roundtrip_and_rejects_bad_input(client, csrf_headers):
    png = _make_png_bytes(24, 16)
    enc = client.post(
        "/utils/data-formatter/image-base64",
        headers=csrf_headers,
        data={"direction": "encode", "image_file": (io.BytesIO(png), "icon.png")},
        content_type="multipart/form-data",
    )
    assert enc.status_code == 200
    edata = enc.get_json()
    assert edata["mime"] == "image/png"
    assert edata["data_uri"].startswith("data:image/png;base64,")
    assert "<img " in edata["html_img"]

    dec = client.post(
        "/utils/data-formatter/image-base64",
        headers=csrf_headers,
        data={"direction": "decode", "base64_input": edata["data_uri"]},
    )
    assert dec.status_code == 200
    ddata = dec.get_json()
    assert ddata["width"] == 24 and ddata["height"] == 16
    dl = client.get(ddata["url"])
    assert dl.status_code == 200
    with Image.open(io.BytesIO(dl.data)) as img:
        assert img.size == (24, 16)

    bad_b64 = client.post(
        "/utils/data-formatter/image-base64",
        headers=csrf_headers,
        data={"direction": "decode", "base64_input": "!!!not-base64!!!"},
    )
    assert bad_b64.status_code == 400

    non_img_b64 = base64.b64encode(b"plain text not an image").decode("ascii")
    bad_img = client.post(
        "/utils/data-formatter/image-base64",
        headers=csrf_headers,
        data={"direction": "decode", "base64_input": non_img_b64},
    )
    assert bad_img.status_code == 400
    assert bad_img.get_json()["code"] == "invalid_image"


# ---------------------------------------------------------------------------
# 3. Bulk File Renamer: rules, regex safety, sanitization & collision dedup
# ---------------------------------------------------------------------------
def test_bulk_rename_rules_numbering_dedup_and_traversal_sanitization(client, csrf_headers):
    files = [
        (io.BytesIO(b"one"), "../evil/My Photo.PNG"),
        (io.BytesIO(b"two"), "My Photo.PNG"),
        (io.BytesIO(b"three"), "sub/IMG-999.jpg"),
    ]
    resp = client.post(
        "/utils/bulk-rename/process",
        headers=csrf_headers,
        data={
            "files": files,
            "prefix": "pre_",
            "suffix": "_end",
            "case_mode": "snake",
            "numbering": "prefix",
            "start_num": "1",
            "pad_width": "3",
            "separator": "_",
            "extension_mode": "lower",
            "preserve_folders": "0",
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    data = resp.get_json()
    zip_bytes = client.get(data["results"][0]["url"]).data
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = zf.namelist()
        assert names == [
            "001_pre_my_photo_end.png",
            "002_pre_my_photo_end.png",
            "003_pre_img_999_end.jpg",
        ]
        for name in names:
            assert ".." not in name and "\\" not in name


def test_bulk_rename_duplicate_collision_and_regex(client, csrf_headers):
    files = [
        (io.BytesIO(b"a"), "report_2025.txt"),
        (io.BytesIO(b"b"), "report_2026.txt"),
    ]
    resp = client.post(
        "/utils/bulk-rename/process",
        headers=csrf_headers,
        data={
            "files": files,
            "find_text": r"\d{4}",
            "replace_text": "final",
            "use_regex": "1",
            "numbering": "none",
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    zip_bytes = client.get(resp.get_json()["results"][0]["url"]).data
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        assert zf.namelist() == ["report_final.txt", "report_final (1).txt"]


@pytest.mark.parametrize(
    "bad_regex,expected_code",
    [
        ("[unclosed", "invalid_regex"),
        ("(a+)+", "unsafe_regex"),
        ("a" * 205, "invalid_regex"),
    ],
)
def test_bulk_rename_rejects_invalid_and_unsafe_regex(client, csrf_headers, bad_regex, expected_code):
    resp = client.post(
        "/utils/bulk-rename/process",
        headers=csrf_headers,
        data={
            "files": (io.BytesIO(b"x"), "file.txt"),
            "find_text": bad_regex,
            "use_regex": "1",
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["status"] == "error"
    assert body["code"] == expected_code
