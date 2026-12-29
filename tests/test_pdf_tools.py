import io
import re
import zipfile

import pymupdf
import pytest
from PIL import Image


def _make_pdf_bytes(page_texts: list[str], embed_png: bytes | None = None, tiny_png: bytes | None = None) -> bytes:
    with pymupdf.open() as doc:
        for idx, text in enumerate(page_texts):
            page = doc.new_page(width=595, height=842)
            page.insert_text((72, 100), text, fontsize=14)
            if idx == 0 and embed_png is not None:
                page.insert_image(pymupdf.Rect(72, 140, 272, 290), stream=embed_png)
            if idx == 0 and tiny_png is not None:
                page.insert_image(pymupdf.Rect(300, 140, 316, 156), stream=tiny_png)
        return doc.tobytes()


def _make_png(width: int = 160, height: int = 80, color=(29, 78, 216, 220)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (width, height), color=color).save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. All 3 new PDF GET routes comply with strict CSP & zero inline CSS/JS
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "path,expected_markers",
    [
        ("/pdf/sign", ['id="sign-dropzone"', 'id="sign-pad"', 'id="sign-apply-btn"', "js/pdf_sign.js"]),
        ("/pdf/page-numbers", ['name="position"', 'name="format_preset"', 'name="start_number"', 'name="skip_first_page"', 'name="header_text"', 'name="footer_text"']),
        ("/pdf/extract", ['name="mode"', 'name="text_format"', 'name="min_size"']),
    ],
)
def test_new_pdf_pages_render_cleanly(client, path, expected_markers):
    resp = client.get(path)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    main_match = re.search(r"<main\b[^>]*>(.*?)</main>", html, flags=re.S | re.I)
    assert main_match, f"{path} missing <main>"
    main_html = main_match.group(1)
    assert not re.search(r"\sstyle\s*=", main_html, flags=re.I)
    assert not re.search(r"<script\b", main_html, flags=re.I)

    for marker in expected_markers:
        assert marker in html, f"{path} missing {marker}"


# ---------------------------------------------------------------------------
# 2. Visual PDF Sign: upload -> preview -> apply -> coordinate validation
# ---------------------------------------------------------------------------
def test_pdf_sign_upload_and_apply_end_to_end(client, csrf_headers):
    pdf_bytes = _make_pdf_bytes(["Contract Page 1", "Contract Page 2"])
    up = client.post(
        "/pdf/sign/upload",
        headers=csrf_headers,
        data={"files": (io.BytesIO(pdf_bytes), "contract.pdf")},
        content_type="multipart/form-data",
    )
    assert up.status_code == 200
    udata = up.get_json()
    job_id = udata["job_id"]
    assert udata["page_count"] == 2
    assert len(udata["pages"]) == 2

    # Preview PNG serves cleanly
    prev = client.get(udata["pages"][0]["preview_url"])
    assert prev.status_code == 200
    assert prev.data.startswith(b"\x89PNG")

    # Apply signature to all pages with opacity < 100
    stamp_png = _make_png(180, 70)
    app_resp = client.post(
        f"/pdf/sign/apply/{job_id}",
        headers=csrf_headers,
        data={
            "stamp_file": (io.BytesIO(stamp_png), "sig.png"),
            "page_index": "0",
            "apply_all_pages": "1",
            "x": "0.60",
            "y": "0.75",
            "width": "0.25",
            "height": "0.10",
            "opacity": "80",
        },
        content_type="multipart/form-data",
    )
    assert app_resp.status_code == 200
    adata = app_resp.get_json()
    assert adata["success"] is True
    assert adata["pages_signed"] == 2

    signed_bytes = client.get(adata["download_url"]).data
    with pymupdf.open(stream=signed_bytes, filetype="pdf") as signed_doc:
        assert len(signed_doc) == 2
        assert len(signed_doc[0].get_images()) >= 1
        assert len(signed_doc[1].get_images()) >= 1


@pytest.mark.parametrize(
    "bad_coords",
    [
        {"x": "-0.1", "y": "0.5", "width": "0.2", "height": "0.1"},
        {"x": "1.2", "y": "0.5", "width": "0.2", "height": "0.1"},
        {"x": "0.5", "y": "0.5", "width": "0", "height": "0.1"},
        {"x": "nan", "y": "0.5", "width": "0.2", "height": "0.1"},
    ],
)
def test_pdf_sign_rejects_invalid_coordinates_and_job_id(client, csrf_headers, bad_coords):
    bad_job = client.post(
        "/pdf/sign/apply/not-a-valid-job-id",
        headers=csrf_headers,
        data={"stamp_file": (io.BytesIO(_make_png()), "sig.png"), **bad_coords},
        content_type="multipart/form-data",
    )
    assert bad_job.status_code == 400

    up = client.post(
        "/pdf/sign/upload",
        headers=csrf_headers,
        data={"files": (io.BytesIO(_make_pdf_bytes(["Single Page"])), "one.pdf")},
        content_type="multipart/form-data",
    )
    job_id = up.get_json()["job_id"]

    resp = client.post(
        f"/pdf/sign/apply/{job_id}",
        headers=csrf_headers,
        data={
            "stamp_file": (io.BytesIO(_make_png()), "sig.png"),
            "page_index": "0",
            "opacity": "100",
            **bad_coords,
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    assert resp.get_json()["code"] == "invalid_coordinates"


# ---------------------------------------------------------------------------
# 3. Page Numbers & Header/Footer (skip cover + template injection defense)
# ---------------------------------------------------------------------------
def test_page_numbers_skip_first_page_and_header_footer(client, csrf_headers):
    pdf_bytes = _make_pdf_bytes(["Cover Title", "Body Page One", "Body Page Two"])
    resp = client.post(
        "/pdf/page-numbers/process",
        headers=csrf_headers,
        data={
            "position": "bottom-right",
            "format_preset": "page_of",
            "start_number": "1",
            "skip_first_page": "1",
            "font_size": "11",
            "margin_pt": "28",
            "color": "#111827",
            "header_text": "Annual Spec",
            "footer_text": "Confidential",
            "files": (io.BytesIO(pdf_bytes), "report.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["summary"]["success"] == 1
    assert data["results"][0]["badge"] == "2 PG"

    out_bytes = client.get(data["results"][0]["url"]).data
    with pymupdf.open(stream=out_bytes, filetype="pdf") as out_doc:
        p0_text = out_doc[0].get_text("text")
        p1_text = out_doc[1].get_text("text")
        p2_text = out_doc[2].get_text("text")
        assert "Page 1 of 2" not in p0_text
        assert "Annual Spec" not in p0_text
        assert "Page 1 of 2" in p1_text and "Annual Spec" in p1_text and "Confidential" in p1_text
        assert "Page 2 of 2" in p2_text


@pytest.mark.parametrize(
    "bad_template",
    [
        "{__class__}",
        "{page.__init__.__globals__}",
        "{0} of {1}",
        "Page {page",
        "{{page}}",
        "   ",
    ],
)
def test_page_numbers_rejects_unsafe_format_templates(client, csrf_headers, bad_template):
    resp = client.post(
        "/pdf/page-numbers/process",
        headers=csrf_headers,
        data={
            "position": "bottom-center",
            "format_preset": "custom",
            "custom_format": bad_template,
            "files": (io.BytesIO(_make_pdf_bytes(["Hello"])), "doc.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["status"] == "error"
    assert body["code"] == "invalid_template"


# ---------------------------------------------------------------------------
# 4. Extract Text (.txt / .md) & Embedded Images (ZIP + tiny icon filter)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text_format,ext", [("txt", ".txt"), ("md", ".md")])
def test_extract_pdf_text(client, csrf_headers, text_format, ext):
    pdf_bytes = _make_pdf_bytes(["Alpha paragraph", "Beta paragraph"])
    resp = client.post(
        "/pdf/extract/process",
        headers=csrf_headers,
        data={
            "mode": "text",
            "text_format": text_format,
            "files": (io.BytesIO(pdf_bytes), "notes.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["summary"]["success"] == 1
    assert data["results"][0]["url"].endswith(ext)

    text_out = client.get(data["results"][0]["url"]).data.decode("utf-8")
    assert "--- Page 1 ---" in text_out
    assert "Alpha paragraph" in text_out
    assert "--- Page 2 ---" in text_out
    assert "Beta paragraph" in text_out


def test_extract_pdf_embedded_images_and_tiny_filter(client, csrf_headers):
    big_png = _make_png(120, 90, (37, 99, 235, 255))
    tiny_png = _make_png(16, 16, (200, 30, 30, 255))
    pdf_bytes = _make_pdf_bytes(["Doc with images"], embed_png=big_png, tiny_png=tiny_png)

    # With tiny-icon filter enabled -> only the 120x90 image extracted
    resp = client.post(
        "/pdf/extract/process",
        headers=csrf_headers,
        data={
            "mode": "images",
            "min_size": "1",
            "files": (io.BytesIO(pdf_bytes), "assets.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["summary"]["success"] == 1
    assert data["results"][0]["badge"] == "1 IMG"

    zip_bytes = client.get(data["results"][0]["url"]).data
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = zf.namelist()
        assert len(names) == 1
        with Image.open(io.BytesIO(zf.read(names[0]))) as extracted_img:
            assert extracted_img.size == (120, 90)
