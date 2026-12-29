"""Real headless Chromium End-to-End (E2E) workflow tests for OmniToolbox."""
from __future__ import annotations

import re
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

pytestmark = pytest.mark.e2e


def _expect(locator):
    from playwright.sync_api import expect

    return expect(locator)


def _create_sample_png(path: Path, size: tuple[int, int] = (96, 64), color: tuple[int, int, int] = (37, 99, 235)) -> Path:
    Image.new("RGB", size, color=color).save(path, format="PNG")
    return path


def _create_sample_pdf(path: Path, page_labels: list[str]) -> Path:
    doc = pymupdf.open()
    for label in page_labels:
        page = doc.new_page(width=420, height=595)
        page.insert_text((48, 84), label, fontsize=22)
    doc.save(path)
    doc.close()
    return path


def test_csp_and_console_clean_across_suites(page, live_server_url):
    routes = [
        "/",
        "/image/convert",
        "/media/trim",
        "/pdf/organize",
        "/zip/folder",
        "/social/youtube",
        "/utils/data-formatter",
        "/ai/ocr",
    ]

    for route in routes:
        resp = page.goto(f"{live_server_url}{route}", wait_until="networkidle")
        assert resp is not None and resp.status == 200, f"GET {route} returned {resp.status if resp else None}"
        assert page.locator("svg.ot-svg").count() >= 5, f"Expected rendered inline SVG icons on {route}"
        assert not page.omni_csp_violations, f"CSP violations on {route}: {page.omni_csp_violations}"
        assert not page.omni_page_errors, f"Page errors on {route}: {page.omni_page_errors}"
        assert not page.omni_console_errors, f"Console errors on {route}: {page.omni_console_errors}"


def test_light_dark_theme_toggle_persists(page, live_server_url):
    page.goto(f"{live_server_url}/", wait_until="networkidle")

    html_el = page.locator("html")
    initial_theme = html_el.get_attribute("data-theme")
    assert initial_theme in ("light", "dark")

    toggled_theme = "dark" if initial_theme == "light" else "light"
    page.locator("#theme-toggle").click()
    _expect(html_el).to_have_attribute("data-theme", toggled_theme)

    page.reload(wait_until="networkidle")
    _expect(html_el).to_have_attribute("data-theme", toggled_theme)

    # Toggle back and confirm round-trip works cleanly
    page.locator("#theme-toggle").click()
    _expect(html_el).to_have_attribute("data-theme", initial_theme)


def test_trilingual_language_switcher_en_id_ja(page, live_server_url):
    page.goto(f"{live_server_url}/", wait_until="networkidle")

    html_el = page.locator("html")
    _expect(html_el).to_have_attribute("lang", "en")
    _expect(page.locator("#ot-lang-toggle")).to_contain_text("EN")
    _expect(page.locator(".ot-dir-title")).to_have_text("Tools")

    # Switch EN -> ID
    page.locator("#ot-lang-toggle").click()
    _expect(page.locator("#ot-lang-menu")).to_be_visible()
    with page.expect_navigation(wait_until="networkidle"):
        page.locator('#ot-lang-menu [data-lang-choice="id"]').click()

    _expect(html_el).to_have_attribute("lang", "id")
    _expect(page.locator("#ot-lang-toggle")).to_contain_text("ID")
    _expect(page.locator(".ot-dir-title")).to_have_text("Alat")
    _expect(page.locator("#local-environment")).to_contain_text("Status Lingkungan Lokal")

    # Confirm Indonesian persists across navigation
    page.goto(f"{live_server_url}/image/convert", wait_until="networkidle")
    _expect(html_el).to_have_attribute("lang", "id")
    _expect(page.locator(".ot-tool-title")).to_have_text("Konversi Gambar")

    # Switch ID -> JA
    page.locator("#ot-lang-toggle").click()
    _expect(page.locator("#ot-lang-menu")).to_be_visible()
    with page.expect_navigation(wait_until="networkidle"):
        page.locator('#ot-lang-menu [data-lang-choice="ja"]').click()

    _expect(html_el).to_have_attribute("lang", "ja")
    _expect(page.locator("#ot-lang-toggle")).to_contain_text("JA")
    _expect(page.locator(".ot-tool-title")).to_have_text("画像変換")

    # Confirm Japanese persists back on Overview
    page.goto(f"{live_server_url}/", wait_until="networkidle")
    _expect(html_el).to_have_attribute("lang", "ja")
    _expect(page.locator(".ot-dir-title")).to_have_text("ツール一覧")


def test_command_palette_ctrl_k_navigation(page, live_server_url):
    page.goto(f"{live_server_url}/", wait_until="networkidle")

    cmdk_modal = page.locator("#ot-cmdk")
    cmdk_input = page.locator("#ot-cmdk-input")
    _expect(cmdk_modal).to_be_hidden()

    page.keyboard.press("Control+k")
    _expect(cmdk_modal).to_be_visible()
    _expect(cmdk_input).to_be_focused()

    cmdk_input.fill("organize")
    top_match = page.locator("#ot-cmdk-list .ot-cmdk-item").first
    _expect(top_match).to_be_visible()
    _expect(top_match).to_contain_text("Organize PDF")

    with page.expect_navigation(wait_until="networkidle"):
        cmdk_input.press("Enter")

    assert page.url.endswith("/pdf/organize")
    _expect(page.locator(".ot-tool-title")).to_have_text("Organize PDF")


def test_image_convert_processing_time_and_tool_chaining(page, live_server_url, tmp_path):
    sample_png = _create_sample_png(tmp_path / "banner.png")

    page.goto(f"{live_server_url}/image/convert", wait_until="networkidle")
    page.locator("#file-input").set_input_files(str(sample_png))
    _expect(page.locator("#file-list .ot-file-item")).to_have_count(1)
    _expect(page.locator("#submit-btn")).to_be_enabled()

    page.locator("#submit-btn").click()
    _expect(page.locator("#results")).to_be_visible()

    duration_badge = page.locator("#results-summary .ot-duration-badge")
    _expect(duration_badge).to_be_visible()
    _expect(duration_badge).to_have_text(re.compile(r"^\d+\.\d{2}s$"))

    # Open "Send to" menu and chain output into Resize & Crop Preset
    send_btn = page.locator("#results-body .ot-chain-wrap > button").first
    _expect(send_btn).to_be_visible()
    send_btn.click()

    resize_link = page.locator('#results-body .ot-chain-menu a.ot-chain-item[href^="/image/resize?"]').first
    _expect(resize_link).to_be_visible()
    with page.expect_navigation(wait_until="networkidle"):
        resize_link.click()

    assert page.url.endswith("/image/resize")
    chained_item = page.locator("#file-list .ot-file-item").first
    _expect(chained_item).to_be_visible()
    _expect(chained_item).to_contain_text("banner.jpg")
    _expect(page.locator("#submit-btn")).to_be_enabled()


def test_recent_jobs_history_drawer_and_delete(page, live_server_url, tmp_path):
    sample_png = _create_sample_png(tmp_path / "history_card.png")

    page.goto(f"{live_server_url}/image/convert", wait_until="networkidle")
    page.locator("#file-input").set_input_files(str(sample_png))
    page.locator("#submit-btn").click()
    _expect(page.locator("#results")).to_be_visible()

    # Open topbar History slide-over drawer
    page.locator("#ot-history-toggle").click()
    drawer = page.locator("#ot-history-drawer")
    _expect(drawer).to_be_visible()

    # Locate the card containing our newly converted output file
    target_card = page.locator("#ot-history-list .ot-history-card").filter(has_text="history_card.png").first
    _expect(target_card).to_be_visible()
    _expect(target_card.locator(".ot-history-card-title")).to_have_text("Convert Image")

    card_duration = target_card.locator(".ot-duration-badge")
    _expect(card_duration).to_be_visible()
    _expect(card_duration).to_have_text(re.compile(r"^\d+\.\d{2}s$"))

    # Delete the job from the History drawer and verify it disappears
    target_card.locator(".ot-history-card-right button.ot-btn--danger").click()
    _expect(page.locator("#ot-history-list .ot-history-card").filter(has_text="history_card.png")).to_have_count(0)


def test_organize_pdf_rotate_and_drag_reorder(page, live_server_url, tmp_path):
    pdf_a = _create_sample_pdf(tmp_path / "alpha.pdf", ["Alpha Page 1", "Alpha Page 2"])
    pdf_b = _create_sample_pdf(tmp_path / "beta.pdf", ["Beta Page 1", "Beta Page 2"])

    page.goto(f"{live_server_url}/pdf/organize", wait_until="networkidle")
    page.locator("#file-input").set_input_files([str(pdf_a), str(pdf_b)])

    _expect(page.locator("#editor-section")).to_be_visible()
    cards = page.locator("#page-grid .ot-org-card")
    _expect(cards).to_have_count(4)
    _expect(page.locator("#page-count")).to_have_text("4")
    _expect(page.locator("#source-count")).to_have_text("2")
    _expect(page.locator("#rotated-count")).to_have_text("0")

    def card_signatures() -> list[tuple[str | None, str | None, str | None]]:
        return [
            (
                cards.nth(i).get_attribute("data-file-id"),
                cards.nth(i).get_attribute("data-page-index"),
                cards.nth(i).get_attribute("data-rotation"),
            )
            for i in range(cards.count())
        ]

    # Rotate first page card 90 degrees
    cards.nth(0).locator('button[aria-label="Rotate page 90 degrees"]').click()
    _expect(cards.nth(0)).to_have_attribute("data-rotation", "90")
    _expect(page.locator("#rotated-count")).to_have_text("1")

    before = card_signatures()
    assert before[0][2] == "90"

    # Perform real mouse drag-and-drop swapping card 0 with card 1 in the SortableJS grid
    src_box = cards.nth(0).bounding_box()
    dst_box = cards.nth(1).bounding_box()
    assert src_box is not None and dst_box is not None

    page.mouse.move(src_box["x"] + src_box["width"] / 2, src_box["y"] + src_box["height"] / 2)
    page.mouse.down()
    page.mouse.move(dst_box["x"] + dst_box["width"] * 0.75, dst_box["y"] + dst_box["height"] / 2, steps=15)
    page.mouse.up()

    after = card_signatures()
    assert after != before, f"Expected SortableJS drag-and-drop to reorder cards, got unchanged order: {after}"
    assert after[0][:2] == before[1][:2]
    assert after[1] == before[0]
    _expect(page.locator("#rotated-count")).to_have_text("1")


def test_visual_pdf_sign_canvas_draw_and_apply(page, live_server_url, tmp_path):
    sample_pdf = _create_sample_pdf(tmp_path / "contract.pdf", ["Agreement Signature Page"])

    page.goto(f"{live_server_url}/pdf/sign", wait_until="networkidle")
    page.locator("#sign-pdf-input").set_input_files(str(sample_pdf))

    _expect(page.locator("#sign-editor-section")).to_be_visible()
    _expect(page.locator("#sign-page-img")).to_be_visible()
    _expect(page.locator("#sign-apply-btn")).to_be_disabled()

    # Draw a multi-point signature stroke directly on the <canvas> signature pad
    pad = page.locator("#sign-pad")
    _expect(pad).to_be_visible()
    pad_box = pad.bounding_box()
    assert pad_box is not None

    start_x = pad_box["x"] + pad_box["width"] * 0.18
    mid_y = pad_box["y"] + pad_box["height"] * 0.55
    page.mouse.move(start_x, mid_y)
    page.mouse.down()
    page.mouse.move(pad_box["x"] + pad_box["width"] * 0.36, pad_box["y"] + pad_box["height"] * 0.28, steps=6)
    page.mouse.move(pad_box["x"] + pad_box["width"] * 0.54, pad_box["y"] + pad_box["height"] * 0.72, steps=6)
    page.mouse.move(pad_box["x"] + pad_box["width"] * 0.78, pad_box["y"] + pad_box["height"] * 0.42, steps=6)
    page.mouse.up()

    # Signature preview renders on overlay and Apply button unlocks
    _expect(page.locator("#sign-overlay-img")).to_be_visible()
    _expect(page.locator("#sign-apply-btn")).to_be_enabled()

    page.locator("#sign-apply-btn").click()

    download_link = page.locator("#sign-download-link")
    _expect(download_link).to_be_visible()
    href = download_link.get_attribute("href")
    assert href is not None and href.startswith("/download/") and href.endswith("/signed.pdf")

    # Verify the signed PDF endpoint serves valid PDF bytes
    signed_resp = page.request.get(f"{live_server_url}{href}")
    assert signed_resp.status == 200
    assert signed_resp.body().startswith(b"%PDF-")
