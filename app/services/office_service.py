import io
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

from ..utils.validators import is_excel_file, is_ppt_file  # noqa: F401 - re-exported

logger = logging.getLogger("omnitoolbox.office")

BASE_DIR = Path(__file__).resolve().parent.parent.parent
EXCEL_EXTENSIONS = {".xls", ".xlsx"}
PPT_EXTENSIONS = {".ppt", ".pptx"}

# Office COM tidak thread-safe — semua konversi Word/Excel/PowerPoint diserialkan
COM_LOCK = threading.Lock()

OFFICE_SETUP_HINT = (
    "Microsoft Office (Word/Excel/PowerPoint) tidak terdeteksi. "
    "Fitur ini membutuhkan aplikasi Office yang terinstall di Windows."
)


def _has_win32com() -> bool:
    if os.name != "nt":
        return False
    try:
        import win32com.client  # noqa: F401
        return True
    except ImportError:
        return False


def _prog_id_registered(prog_id: str) -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, prog_id):
            return True
    except OSError:
        return False


def check_office_apps() -> dict:
    """Cek ringan (via registry Windows, tanpa spawn COM) ketersediaan aplikasi Office."""
    pywin32_ok = _has_win32com()
    word_ok = pywin32_ok and _prog_id_registered("Word.Application")
    excel_ok = pywin32_ok and _prog_id_registered("Excel.Application")
    ppt_ok = pywin32_ok and _prog_id_registered("PowerPoint.Application")
    return {
        "pywin32": pywin32_ok,
        "word": word_ok,
        "excel": excel_ok,
        "powerpoint": ppt_ok,
        "available": word_ok or excel_ok or ppt_ok,
    }


def is_office_available() -> bool:
    return check_office_apps()["available"]


def _kill_pid(pid: int) -> None:
    if os.name != "nt" or not pid:
        return
    try:
        subprocess.run(
            ["taskkill", "/F", "/PID", str(int(pid))],
            capture_output=True,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:  # noqa: BLE001
        pass


def run_office_com(kind: str, input_path: Path, output_path: Path, timeout: int = 120) -> tuple[bool, str | None]:
    """
    Jalankan konversi Office COM di subprocess terisolasi dengan lock global + timeout.
    Mengembalikan (sukses, pesan_error_aman).
    """
    src = Path(input_path).resolve()
    dst = Path(output_path).resolve()
    dst.unlink(missing_ok=True)

    cmd = [sys.executable, "-m", "app.services._office_worker", kind, str(src), str(dst)]
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    with COM_LOCK:
        proc = None
        office_pid = None
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(BASE_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                **kwargs,
            )
            stdout, stderr = proc.communicate(timeout=timeout)
            for line in (stdout or "").splitlines():
                if line.startswith("OFFICE_PID:"):
                    try:
                        office_pid = int(line.split(":", 1)[1].strip())
                    except ValueError:
                        pass

            if proc.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
                dst.unlink(missing_ok=True)
                logger.warning("Office COM (%s) gagal (code=%s): %s", kind, proc.returncode, (stderr or "")[:300])
                return False, f"Gagal mengonversi dokumen {kind.title()}. Pastikan file tidak rusak atau berpassword."

            return True, None
        except subprocess.TimeoutExpired:
            if proc is not None:
                try:
                    proc.kill()
                    out_after, _ = proc.communicate(timeout=5)
                    for line in (out_after or "").splitlines():
                        if line.startswith("OFFICE_PID:"):
                            try:
                                office_pid = int(line.split(":", 1)[1].strip())
                            except ValueError:
                                pass
                except Exception:  # noqa: BLE001
                    pass
            if office_pid:
                _kill_pid(office_pid)
            dst.unlink(missing_ok=True)
            logger.warning("Office COM (%s) timeout setelah %ss untuk %s", kind, timeout, src.name)
            return False, f"Proses konversi {kind.title()} melebihi batas waktu ({timeout} detik)."
        except Exception as exc:  # noqa: BLE001
            dst.unlink(missing_ok=True)
            logger.exception("Error menjalankan worker Office COM (%s): %s", kind, exc)
            return False, f"Gagal menjalankan konversi {kind.title()}."


# =========================================================
# EXCEL -> PDF
# =========================================================
def excel_to_pdf(path, output_dir, original_name: str, timeout: int = 120) -> dict:
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}
    out_path = output_dir / f"{path.stem}.pdf"

    ok, err = run_office_com("excel", path, out_path, timeout=timeout)
    if not ok:
        result["error"] = err
        return result

    result.update({
        "status": "success",
        "output": out_path.name,
        "original_size": path.stat().st_size,
        "new_size": out_path.stat().st_size,
        "saved_percent": 0,
        "kept_original": False,
        "badge": "PDF",
    })
    return result


# =========================================================
# POWERPOINT -> PDF
# =========================================================
def ppt_to_pdf(path, output_dir, original_name: str, timeout: int = 120) -> dict:
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}
    out_path = output_dir / f"{path.stem}.pdf"

    ok, err = run_office_com("ppt", path, out_path, timeout=timeout)
    if not ok:
        result["error"] = err
        return result

    result.update({
        "status": "success",
        "output": out_path.name,
        "original_size": path.stat().st_size,
        "new_size": out_path.stat().st_size,
        "saved_percent": 0,
        "kept_original": False,
        "badge": "PDF",
    })
    return result


# =========================================================
# PDF -> POWERPOINT
# =========================================================
def pdf_to_ppt(path, output_dir, original_name: str, max_pages: int = 50) -> dict:
    import fitz
    from pptx import Presentation
    from pptx.util import Inches

    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}
    out_path = output_dir / f"{path.stem}.pptx"

    try:
        with fitz.open(str(path)) as doc:
            page_count = len(doc)
            if page_count == 0:
                return {**result, "error": "PDF tidak memiliki halaman."}
            if page_count > max_pages:
                return {**result, "error": f"PDF memiliki {page_count} halaman, melebihi batas {max_pages}."}

            prs = Presentation()
            prs.slide_width = Inches(13.333)
            prs.slide_height = Inches(7.5)
            blank_slide_layout = prs.slide_layouts[6]

            zoom = 150 / 72.0  # Render di 150 DPI
            mat = fitz.Matrix(zoom, zoom)

            for i in range(page_count):
                page = doc.load_page(i)
                pix = page.get_pixmap(matrix=mat, alpha=False)
                img_stream = io.BytesIO(pix.tobytes("png"))
                slide = prs.slides.add_slide(blank_slide_layout)
                slide.shapes.add_picture(img_stream, 0, 0, width=prs.slide_width, height=prs.slide_height)

            prs.save(str(out_path))

        result.update({
            "status": "success",
            "output": out_path.name,
            "original_size": path.stat().st_size,
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": "PPTX",
            "info": f"{page_count} slide (berupa gambar)",
        })
    except Exception as exc:  # noqa: BLE001
        logger.exception("Gagal mengonversi PDF ke PPT '%s': %s", original_name, exc)
        out_path.unlink(missing_ok=True)
        result["error"] = "Gagal mengonversi PDF ke PowerPoint."

    return result


# =========================================================
# BATCH PROCESSING (SERIAL)
# =========================================================
def process_batch(func, entries, output_dir, *args, **kwargs):
    results = []
    for e in entries:
        results.append(func(e["path"], output_dir, e["original_name"], *args, **kwargs))
    return results
