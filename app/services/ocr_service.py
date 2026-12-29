"""
Local OCR Engine for Images & Scanned PDFs (pytesseract + Tesseract binary + PyMuPDF).

Strict lazy imports: Flask boots cleanly with zero errors even when pytesseract
or the Tesseract OCR binary is not installed.
"""
import importlib.util
import io
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

import pillow_heif
import pymupdf
from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter

from . import image_service

pillow_heif.register_heif_opener()

logger = logging.getLogger("omnitoolbox.ocr")

OCR_LANG_RE = re.compile(r"^[a-z]{3}(\+[a-z]{3})*$")
OCR_OUTPUT_MODES = {"text", "searchable_pdf"}
OCR_TEXT_FORMATS = {"txt", "md"}
OCR_DPI_CHOICES = {150, 200, 300}
SUPPORTED_INPUT = image_service.SUPPORTED_INPUT | {".pdf"}

SETUP_HINT = (
    "Requires pytesseract (`pip install -r requirements-ai.txt`) and Tesseract OCR "
    "(Windows: `winget install UB-Mannheim.TesseractOCR`). For Indonesian OCR, place "
    "`ind.traineddata` in Tesseract's `tessdata` directory."
)


def is_pytesseract_available() -> bool:
    return importlib.util.find_spec("pytesseract") is not None


def find_tesseract(configured: str = "") -> "str | None":
    candidates = []
    if configured:
        candidates.append(configured)
    candidates.append("tesseract")
    if os.name == "nt":
        candidates.extend([
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        ])

    for cand in candidates:
        p = Path(cand)
        if p.is_file():
            return str(p)
        found = shutil.which(cand)
        if found:
            return found
    return None


def list_tesseract_languages(tesseract_bin: "str | None") -> list[str]:
    if not tesseract_bin:
        return []
    kwargs = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}
    try:
        proc = subprocess.run(
            [tesseract_bin, "--list-langs"],
            capture_output=True,
            text=True,
            timeout=10,
            **kwargs,
        )
        if proc.returncode != 0:
            return []
        langs = []
        for line in (proc.stdout or "").splitlines():
            code = line.strip()
            if re.fullmatch(r"[a-z]{3}(?:_[a-z]+)?", code) and code != "osd":
                langs.append(code)
        return sorted(set(langs))
    except Exception:  # noqa: BLE001
        return []


def validate_ocr_language(raw: str) -> tuple["str | None", "str | None"]:
    cleaned = (raw or "").strip().lower()
    if not cleaned or not OCR_LANG_RE.fullmatch(cleaned):
        return None, "Invalid OCR language code. Use 3-letter codes like 'eng', 'ind', or 'eng+ind'."
    return cleaned, None


def _load_pytesseract(tesseract_bin: str):
    import pytesseract  # lazy import

    pytesseract.pytesseract.tesseract_cmd = tesseract_bin
    return pytesseract


def _ocr_single_image_file(
    path: Path,
    output_dir: Path,
    original_name: str,
    pytesseract_mod,
    language: str,
    output_mode: str,
    text_format: str,
) -> tuple[dict, str]:
    original_size = path.stat().st_size
    with Image.open(path) as src:
        img = ImageOps.exif_transpose(src)
        img.load()

    if output_mode == "searchable_pdf":
        pdf_bytes = pytesseract_mod.image_to_pdf_or_hocr(img, lang=language, extension="pdf")
        out_name = f"{path.stem}_ocr.pdf"
        out_path = output_dir / out_name
        out_path.write_bytes(pdf_bytes)
        return (
            {
                "name": original_name,
                "status": "success",
                "output": out_name,
                "original_size": original_size,
                "new_size": out_path.stat().st_size,
                "saved_percent": 0,
                "kept_original": False,
                "badge": "PDF",
                "info": f"OCR ({language}) · 1 page",
            },
            "",
        )

    text = (pytesseract_mod.image_to_string(img, lang=language) or "").strip()
    ext = "md" if text_format == "md" else "txt"
    out_name = f"{path.stem}_ocr.{ext}"
    out_path = output_dir / out_name
    out_path.write_text(text + "\n", encoding="utf-8")
    return (
        {
            "name": original_name,
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": ext.upper(),
            "info": f"{len(text):,} chars · {language}",
        },
        text,
    )


def _ocr_single_pdf_file(
    path: Path,
    output_dir: Path,
    original_name: str,
    pytesseract_mod,
    language: str,
    output_mode: str,
    text_format: str,
    dpi: int,
    max_pages: int,
    page_progress_cb=None,
) -> tuple[dict, str]:
    original_size = path.stat().st_size
    zoom = dpi / 72.0
    mat = pymupdf.Matrix(zoom, zoom)

    text_sections: list[str] = []
    writer = PdfWriter() if output_mode == "searchable_pdf" else None
    page_count = 0

    with pymupdf.open(str(path)) as doc:
        if doc.is_encrypted and not doc.authenticate(""):
            raise ValueError("PDF is encrypted. Unlock it before running OCR.")
        page_count = len(doc)
        if page_count == 0:
            raise ValueError("PDF has no pages.")
        if page_count > max_pages:
            raise ValueError(f"PDF has {page_count} pages, exceeding the limit of {max_pages}.")

        for idx in range(page_count):
            pix = doc[idx].get_pixmap(matrix=mat, alpha=False)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

            if output_mode == "searchable_pdf":
                page_pdf_bytes = pytesseract_mod.image_to_pdf_or_hocr(img, lang=language, extension="pdf")
                reader = PdfReader(io.BytesIO(page_pdf_bytes))
                for p in reader.pages:
                    writer.add_page(p)
            else:
                page_text = (pytesseract_mod.image_to_string(img, lang=language) or "").strip()
                if text_format == "md":
                    text_sections.append(f"## --- Page {idx + 1} ---\n\n{page_text}")
                else:
                    text_sections.append(f"--- Page {idx + 1} ---\n{page_text}")

            if page_progress_cb:
                page_progress_cb()

    if output_mode == "searchable_pdf":
        out_name = f"{path.stem}_searchable.pdf"
        out_path = output_dir / out_name
        with open(out_path, "wb") as fh:
            writer.write(fh)
        return (
            {
                "name": original_name,
                "status": "success",
                "output": out_name,
                "original_size": original_size,
                "new_size": out_path.stat().st_size,
                "saved_percent": 0,
                "kept_original": False,
                "badge": "PDF",
                "info": f"{page_count} pages · searchable ({language})",
            },
            "",
        )

    full_text = "\n\n".join(text_sections) + "\n"
    ext = "md" if text_format == "md" else "txt"
    out_name = f"{path.stem}_ocr.{ext}"
    out_path = output_dir / out_name
    out_path.write_text(full_text, encoding="utf-8")
    return (
        {
            "name": original_name,
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": ext.upper(),
            "info": f"{page_count} pages · {len(full_text):,} chars ({language})",
        },
        full_text,
    )


def run_ocr_batch(
    entries: list[dict],
    output_dir: Path,
    tesseract_bin: str,
    language: str = "eng",
    output_mode: str = "text",
    text_format: str = "txt",
    dpi: int = 200,
    max_pages: int = 100,
    progress_cb=None,
) -> dict:
    """Process a batch of images and/or PDFs with Tesseract OCR and live page-by-page progress."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    pytesseract_mod = _load_pytesseract(tesseract_bin)

    # Pre-count total work units (pages for PDFs, 1 per image) for accurate progress
    total_units = 0
    for entry in entries:
        if entry["path"] is None:
            continue
        if entry["path"].suffix.lower() == ".pdf":
            try:
                with pymupdf.open(str(entry["path"])) as doc:
                    total_units += max(1, min(len(doc), max_pages))
            except Exception:  # noqa: BLE001
                total_units += 1
        else:
            total_units += 1

    total_units = max(1, total_units)
    done_units = 0
    if progress_cb:
        progress_cb(0, total_units)

    def _tick():
        nonlocal done_units
        done_units += 1
        if progress_cb:
            progress_cb(min(done_units, total_units), total_units)

    results = []
    preview_chunks = []

    for entry in entries:
        if entry["path"] is None:
            results.append({"name": entry["original_name"], "status": "failed", "error": entry["error"]})
            continue

        p = entry["path"]
        try:
            if p.suffix.lower() == ".pdf":
                res, txt = _ocr_single_pdf_file(
                    p, output_dir, entry["original_name"], pytesseract_mod,
                    language, output_mode, text_format, dpi, max_pages,
                    page_progress_cb=_tick,
                )
            else:
                res, txt = _ocr_single_image_file(
                    p, output_dir, entry["original_name"], pytesseract_mod,
                    language, output_mode, text_format,
                )
                _tick()
            results.append(res)
            if txt:
                preview_chunks.append(f"=== {entry['original_name']} ===\n{txt}")
        except ValueError as exc:
            results.append({"name": entry["original_name"], "status": "failed", "error": str(exc)})
            _tick()
        except Exception as exc:  # noqa: BLE001
            logger.warning("OCR failed for '%s': %s", entry["original_name"], exc)
            results.append({"name": entry["original_name"], "status": "failed", "error": "OCR processing failed (verify language traineddata is installed)."})
            _tick()

    preview_text = "\n\n".join(preview_chunks)[:10000]
    return {"results": results, "preview_text": preview_text}
