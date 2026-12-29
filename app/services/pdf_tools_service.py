"""
Layanan alat tambahan Document & PDF Suite OmniToolbox:
  1. Visual PDF Sign / Stamp (render halaman preview + insert_image overlay dengan opacity)
  2. Add Page Numbers / Header-Footer (placeholder aman {page}/{total}, skip cover page)
  3. Extract Text (.txt / .md) & Embedded Images (deduplikasi xref + cap keamanan -> ZIP)
"""
import io
import logging
import math
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from PIL import Image, ImageColor, ImageOps

logger = logging.getLogger("omnitoolbox.pdf_tools")

SIGN_MAX_STAMP_MP = 25.0
SIGN_MAX_STAMP_PIXELS = int(SIGN_MAX_STAMP_MP * 1_000_000)

PAGE_NUMBER_POSITIONS = {
    "bottom-center", "bottom-right", "bottom-left",
    "top-center", "top-right", "top-left",
}
PAGE_NUMBER_PRESETS = {
    "slash": "{page} / {total}",
    "page_of": "Page {page} of {total}",
    "number_only": "{page}",
    "custom": "",
}
PAGE_NUMBER_COLORS = {
    "#111827": "Charcoal (#111827)",
    "#4b5563": "Slate (#4B5563)",
    "#1d4ed8": "Cobalt (#1D4ED8)",
}
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_BRACE_TOKEN_RE = re.compile(r"\{[^{}]*\}")

EXTRACT_MODES = {"text", "images"}
EXTRACT_TEXT_FORMATS = {"txt", "md"}
EXTRACT_MAX_IMAGES = 300
EXTRACT_MAX_TOTAL_BYTES = 150 * 1024 * 1024  # 150 MB safety cap
_SAFE_IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "gif", "jp2"}


def _hex_to_pdf_rgb(hex_color: str, default: str = "#111827") -> tuple[float, float, float]:
    val = (hex_color or "").strip().lower()
    safe = val if _HEX_RE.fullmatch(val) else default
    r, g, b = ImageColor.getrgb(safe)
    return (r / 255.0, g / 255.0, b / 255.0)


def _clean_plain_text(raw: str, max_len: int = 120) -> str:
    text = (raw or "").strip()
    text = "".join(ch if ch >= " " else " " for ch in text)
    return text[:max_len]


# =========================================================
# 1. VISUAL PDF SIGN / STAMP
# =========================================================

def render_sign_previews(pdf_path, pages_dir, max_pages: int = 100) -> list[dict]:
    """Render setiap halaman PDF menjadi PNG preview untuk stage tanda tangan."""
    pdf_path = Path(pdf_path)
    pages_dir = Path(pages_dir)
    pages_dir.mkdir(parents=True, exist_ok=True)

    pages_meta: list[dict] = []
    with pymupdf.open(str(pdf_path)) as doc:
        if doc.is_encrypted and not doc.authenticate(""):
            raise ValueError("PDF terenkripsi. Buka kunci PDF terlebih dahulu.")
        total = len(doc)
        if total == 0:
            raise ValueError("PDF tidak memiliki halaman.")
        if total > max_pages:
            raise ValueError(f"PDF memiliki {total} halaman, melebihi batas {max_pages} halaman.")

        for idx in range(total):
            page = doc[idx]
            rect = page.rect
            scale = min(1.5, 1100.0 / max(rect.width, 1.0))
            pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            fname = f"page_{idx}.png"
            pix.save(str(pages_dir / fname))
            pages_meta.append({
                "index": idx,
                "width": round(float(rect.width), 2),
                "height": round(float(rect.height), 2),
                "filename": fname,
            })

    return pages_meta


def _prepare_stamp_png(stamp_path: Path, opacity: int) -> bytes:
    """Muat gambar stempel/tanda tangan sebagai PNG RGBA dengan opacity yang diminta."""
    op = max(10, min(100, int(opacity)))
    with Image.open(stamp_path) as src:
        if src.width * src.height > SIGN_MAX_STAMP_PIXELS:
            raise ValueError(f"Resolusi gambar tanda tangan melebihi batas {int(SIGN_MAX_STAMP_MP)} MP.")
        rgba = ImageOps.exif_transpose(src).convert("RGBA")

    if op < 100:
        alpha = rgba.getchannel("A").point(lambda v: (v * op) // 100)
        rgba.putalpha(alpha)

    buf = io.BytesIO()
    rgba.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def apply_pdf_signature(
    source_pdf,
    output_pdf,
    stamp_path,
    page_index: int,
    apply_all_pages: bool,
    x: float,
    y: float,
    width: float,
    height: float,
    opacity: int = 100,
) -> dict:
    """Sisipkan gambar tanda tangan/stempel ke halaman PDF menggunakan koordinat ternormalisasi."""
    source_pdf = Path(source_pdf)
    output_pdf = Path(output_pdf)
    stamp_path = Path(stamp_path)

    for name, val in (("x", x), ("y", y), ("width", width), ("height", height)):
        if not isinstance(val, (int, float)) or not math.isfinite(val):
            raise ValueError(f"Koordinat '{name}' tidak valid.")

    if x < 0.0 or x > 1.0 or y < 0.0 or y > 1.0:
        raise ValueError("Koordinat x dan y harus berada di antara 0.0 dan 1.0.")
    if width <= 0.0 or width > 1.0 or height <= 0.0 or height > 1.0:
        raise ValueError("Lebar dan tinggi tanda tangan harus berada di antara 0.0 dan 1.0.")

    png_bytes = _prepare_stamp_png(stamp_path, opacity)

    with pymupdf.open(str(source_pdf)) as doc:
        total = len(doc)
        if total == 0:
            raise ValueError("PDF tidak memiliki halaman.")
        if not apply_all_pages and not (0 <= page_index < total):
            raise ValueError("Index halaman di luar jangkauan PDF.")

        targets = range(total) if apply_all_pages else [page_index]
        for idx in targets:
            page = doc[idx]
            pr = page.rect
            w_pt = max(4.0, min(pr.width, width * pr.width))
            h_pt = max(4.0, min(pr.height, height * pr.height))
            x0 = max(pr.x0, min(pr.x1 - w_pt, pr.x0 + x * pr.width))
            y0 = max(pr.y0, min(pr.y1 - h_pt, pr.y0 + y * pr.height))
            target_rect = pymupdf.Rect(x0, y0, x0 + w_pt, y0 + h_pt)
            page.insert_image(target_rect, stream=png_bytes, overlay=True)

        doc.save(str(output_pdf), deflate=True)

    return {
        "pages_signed": total if apply_all_pages else 1,
        "final_size": output_pdf.stat().st_size,
    }


# =========================================================
# 2. ADD PAGE NUMBERS / HEADER-FOOTER
# =========================================================

def validate_number_template(template: str) -> tuple[str | None, str | None]:
    """
    Validasi format penomoran halaman secara ketat.
    HANYA mengizinkan placeholder literal {page} dan {total} tanpa .format().
    """
    cleaned = _clean_plain_text(template, max_len=80)
    if not cleaned:
        return None, "Format nomor halaman tidak boleh kosong."

    tokens = _BRACE_TOKEN_RE.findall(cleaned)
    for tok in tokens:
        if tok not in ("{page}", "{total}"):
            return None, f"Placeholder '{tok}' tidak diizinkan. Hanya gunakan {{page}} dan {{total}}."

    # Tolak kurung kurawal tidak berpasangan atau bersarang (mis. '{{page}}' atau '{page')
    stripped = _BRACE_TOKEN_RE.sub("", cleaned)
    if "{" in stripped or "}" in stripped:
        return None, "Kurung kurawal pada format nomor halaman tidak valid."

    return cleaned, None


def render_number_template(template: str, page_num: int, total_num: int) -> str:
    """Substitusi placeholder aman tanpa memanggil str.format()."""
    return template.replace("{page}", str(page_num)).replace("{total}", str(total_num))


@dataclass
class PageNumberOptions:
    position: str = "bottom-center"
    template: str = "{page} / {total}"
    start_number: int = 1
    skip_first_page: bool = False
    font_size: float = 10.0
    margin_pt: float = 28.0
    color: str = "#111827"
    header_text: str = ""
    footer_text: str = ""


def _align_for_position(pos: str) -> int:
    if pos.endswith("-left"):
        return pymupdf.TEXT_ALIGN_LEFT
    if pos.endswith("-right"):
        return pymupdf.TEXT_ALIGN_RIGHT
    return pymupdf.TEXT_ALIGN_CENTER


def add_page_numbers(path, output_dir, original_name: str, opts: PageNumberOptions) -> dict:
    """Tambahkan nomor halaman dan/atau header-footer pada satu file PDF."""
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}
    out_name = f"{path.stem}_numbered.pdf"
    out_path = output_dir / out_name

    font_size = max(8.0, min(24.0, float(opts.font_size)))
    margin = max(12.0, min(72.0, float(opts.margin_pt)))
    start_num = max(1, min(99999, int(opts.start_number)))
    rgb = _hex_to_pdf_rgb(opts.color)
    header_txt = _clean_plain_text(opts.header_text, 120)
    footer_txt = _clean_plain_text(opts.footer_text, 120)
    is_top = opts.position.startswith("top-")
    num_align = _align_for_position(opts.position)

    try:
        original_size = path.stat().st_size
        stamped_pages = 0

        with pymupdf.open(str(path)) as doc:
            if doc.is_encrypted and not doc.authenticate(""):
                return {**result, "error": "PDF terenkripsi. Buka kunci terlebih dahulu."}
            total_pages = len(doc)
            if total_pages == 0:
                return {**result, "error": "PDF tidak memiliki halaman."}

            effective_total = max(1, total_pages - (1 if opts.skip_first_page and total_pages > 1 else 0))
            display_total = start_num + effective_total - 1
            box_h = font_size * 1.8

            for idx, page in enumerate(doc):
                if opts.skip_first_page and idx == 0:
                    continue

                page_num = start_num + (idx - 1 if opts.skip_first_page else idx)
                label = render_number_template(opts.template, page_num, display_total)

                pr = page.rect
                safe_m = min(margin, pr.width * 0.25, pr.height * 0.25)
                top_box = pymupdf.Rect(pr.x0 + safe_m, pr.y0 + safe_m, pr.x1 - safe_m, pr.y0 + safe_m + box_h)
                bot_box = pymupdf.Rect(pr.x0 + safe_m, pr.y1 - safe_m - box_h, pr.x1 - safe_m, pr.y1 - safe_m)

                num_box = top_box if is_top else bot_box
                page.insert_textbox(
                    num_box,
                    label,
                    fontsize=font_size,
                    fontname="helv",
                    color=rgb,
                    align=num_align,
                    overlay=True,
                )

                if header_txt:
                    hdr_align = (
                        pymupdf.TEXT_ALIGN_LEFT
                        if (is_top and num_align == pymupdf.TEXT_ALIGN_RIGHT)
                        else pymupdf.TEXT_ALIGN_RIGHT
                        if (is_top and num_align == pymupdf.TEXT_ALIGN_LEFT)
                        else pymupdf.TEXT_ALIGN_CENTER
                    )
                    hdr_box = (
                        pymupdf.Rect(top_box.x0, top_box.y0 + box_h, top_box.x1, top_box.y0 + box_h * 2)
                        if (is_top and num_align == pymupdf.TEXT_ALIGN_CENTER)
                        else top_box
                    )
                    page.insert_textbox(
                        hdr_box,
                        header_txt,
                        fontsize=font_size,
                        fontname="helv",
                        color=rgb,
                        align=hdr_align,
                        overlay=True,
                    )

                if footer_txt:
                    ftr_align = (
                        pymupdf.TEXT_ALIGN_LEFT
                        if ((not is_top) and num_align == pymupdf.TEXT_ALIGN_RIGHT)
                        else pymupdf.TEXT_ALIGN_RIGHT
                        if ((not is_top) and num_align == pymupdf.TEXT_ALIGN_LEFT)
                        else pymupdf.TEXT_ALIGN_CENTER
                    )
                    ftr_box = (
                        pymupdf.Rect(bot_box.x0, bot_box.y0 - box_h, bot_box.x1, bot_box.y0)
                        if ((not is_top) and num_align == pymupdf.TEXT_ALIGN_CENTER)
                        else bot_box
                    )
                    page.insert_textbox(
                        ftr_box,
                        footer_txt,
                        fontsize=font_size,
                        fontname="helv",
                        color=rgb,
                        align=ftr_align,
                        overlay=True,
                    )

                stamped_pages += 1

            doc.save(str(out_path), deflate=True)

        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": f"{stamped_pages} PG",
            "info": f"{opts.position} · start {start_num}",
        })
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gagal menambahkan nomor halaman '%s': %s", original_name, exc)
        out_path.unlink(missing_ok=True)
        result["error"] = "Gagal menambahkan nomor halaman pada PDF."

    return result


def add_page_numbers_many(entries, output_dir, opts: PageNumberOptions, max_workers: int = 2) -> list:
    results = [None] * len(entries)
    if not entries:
        return results
    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
        futs = {
            executor.submit(add_page_numbers, e["path"], output_dir, e["original_name"], opts): i
            for i, e in enumerate(entries)
        }
        for fut in as_completed(futs):
            results[futs[fut]] = fut.result()
    return results


# =========================================================
# 3. EXTRACT TEXT & EMBEDDED IMAGES
# =========================================================

def extract_pdf_text(path, output_dir, original_name: str, text_format: str = "txt") -> dict:
    """Ekstrak teks halaman demi halaman dari PDF menjadi .txt atau .md."""
    path, output_dir = Path(path), Path(output_dir)
    ext = "md" if text_format == "md" else "txt"
    result = {"name": original_name, "status": "failed", "error": None}
    out_name = f"{path.stem}_extracted.{ext}"
    out_path = output_dir / out_name

    try:
        original_size = path.stat().st_size
        sections = []
        total_chars = 0

        with pymupdf.open(str(path)) as doc:
            if doc.is_encrypted and not doc.authenticate(""):
                return {**result, "error": "PDF terenkripsi. Buka kunci terlebih dahulu."}
            page_count = len(doc)
            if page_count == 0:
                return {**result, "error": "PDF tidak memiliki halaman."}

            for idx, page in enumerate(doc, start=1):
                body = (page.get_text("text") or "").strip()
                total_chars += len(body)
                if ext == "md":
                    sections.append(f"## --- Page {idx} ---\n\n{body}")
                else:
                    sections.append(f"--- Page {idx} ---\n{body}")

        content = "\n\n".join(sections) + "\n"
        out_path.write_text(content, encoding="utf-8")

        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": ext.upper(),
            "info": f"{page_count} page{'s' if page_count != 1 else ''} · {total_chars:,} chars",
        })
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gagal ekstrak teks PDF '%s': %s", original_name, exc)
        out_path.unlink(missing_ok=True)
        result["error"] = "Gagal mengekstrak teks dari PDF."

    return result


def extract_pdf_images(
    path,
    output_dir,
    original_name: str,
    skip_tiny: bool = True,
    min_px: int = 32,
    max_images: int = EXTRACT_MAX_IMAGES,
    max_total_bytes: int = EXTRACT_MAX_TOTAL_BYTES,
) -> dict:
    """Ekstrak gambar tertanam dari PDF (deduplikasi xref) ke dalam satu file ZIP."""
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}
    out_name = f"{path.stem}_images.zip"
    out_path = output_dir / out_name

    try:
        original_size = path.stat().st_size
        extracted_count = 0
        total_bytes = 0
        skipped_tiny = 0
        truncated = False

        with pymupdf.open(str(path)) as doc:
            if doc.is_encrypted and not doc.authenticate(""):
                return {**result, "error": "PDF terenkripsi. Buka kunci terlebih dahulu."}
            page_count = len(doc)
            if page_count == 0:
                return {**result, "error": "PDF tidak memiliki halaman."}

            seen_xrefs: set[int] = set()
            items: list[tuple[str, bytes]] = []

            for page_idx, page in enumerate(doc, start=1):
                for img_idx, img_info in enumerate(page.get_images(full=True), start=1):
                    xref = img_info[0]
                    if xref in seen_xrefs:
                        continue
                    seen_xrefs.add(xref)

                    if extracted_count >= max_images:
                        truncated = True
                        break

                    try:
                        extracted = doc.extract_image(xref)
                    except Exception:  # noqa: BLE001
                        continue
                    if not extracted:
                        continue

                    raw_bytes = extracted.get("image") or b""
                    if not raw_bytes:
                        continue

                    w = int(extracted.get("width") or 0)
                    h = int(extracted.get("height") or 0)
                    if skip_tiny and (w < min_px or h < min_px):
                        skipped_tiny += 1
                        continue

                    if total_bytes + len(raw_bytes) > max_total_bytes:
                        truncated = True
                        break

                    ext = str(extracted.get("ext") or "png").lower()
                    if ext not in _SAFE_IMAGE_EXTS:
                        ext = "png"

                    extracted_count += 1
                    total_bytes += len(raw_bytes)
                    items.append((f"page{page_idx:03d}_img{img_idx:02d}_xref{xref}.{ext}", raw_bytes))

                if truncated:
                    break

        if not items:
            note = f" ({skipped_tiny} tiny icon{'s' if skipped_tiny != 1 else ''} skipped)" if skipped_tiny else ""
            return {**result, "error": f"Tidak ada gambar tertanam yang ditemukan di PDF ini{note}."}

        with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
            for arcname, blob in items:
                zf.writestr(arcname, blob)

        info_text = f"{extracted_count} image{'s' if extracted_count != 1 else ''} · {page_count} page{'s' if page_count != 1 else ''}"
        if truncated:
            info_text += " · capped"

        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": f"{extracted_count} IMG",
            "info": info_text,
        })
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gagal ekstrak gambar PDF '%s': %s", original_name, exc)
        out_path.unlink(missing_ok=True)
        result["error"] = "Gagal mengekstrak gambar dari PDF."

    return result


def extract_pdfs(
    entries,
    output_dir,
    mode: str,
    text_format: str = "txt",
    skip_tiny: bool = True,
    max_workers: int = 2,
) -> list:
    results = [None] * len(entries)
    if not entries:
        return results
    fn = (
        (lambda e: extract_pdf_text(e["path"], output_dir, e["original_name"], text_format))
        if mode == "text"
        else (lambda e: extract_pdf_images(e["path"], output_dir, e["original_name"], skip_tiny=skip_tiny))
    )
    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
        futs = {executor.submit(fn, e): i for i, e in enumerate(entries)}
        for fut in as_completed(futs):
            results[futs[fut]] = fut.result()
    return results
