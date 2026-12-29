import io
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from ..utils.file_utils import safe_filename
from ..utils.validators import is_excel_file, is_ppt_file  # noqa: F401 - re-exported

logger = logging.getLogger("omnitoolbox.office")

BASE_DIR = Path(__file__).resolve().parent.parent.parent
EXCEL_EXTENSIONS = {".xls", ".xlsx"}
PPT_EXTENSIONS = {".ppt", ".pptx"}

# Office COM tidak thread-safe — semua konversi Word/Excel/PowerPoint diserialkan
COM_LOCK = threading.Lock()

OFFICE_SETUP_HINT = (
    "Microsoft Office (Word/Excel/PowerPoint) di Windows atau LibreOffice headless (soffice) "
    "di Linux/Docker tidak terdeteksi."
)


def find_libreoffice() -> str | None:
    """Cari executable LibreOffice headless (`soffice` / `libreoffice`) di PATH."""
    for candidate in ("soffice", "libreoffice"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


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
    """Cek ringan ketersediaan engine Office (COM di Windows, LibreOffice headless di non-Windows)."""
    if sys.platform == "win32":
        pywin32_ok = _has_win32com()
        word_ok = pywin32_ok and _prog_id_registered("Word.Application")
        excel_ok = pywin32_ok and _prog_id_registered("Excel.Application")
        ppt_ok = pywin32_ok and _prog_id_registered("PowerPoint.Application")
        available = word_ok or excel_ok or ppt_ok
        return {
            "pywin32": pywin32_ok,
            "libreoffice": None,
            "engine": "com" if available else None,
            "word": word_ok,
            "excel": excel_ok,
            "powerpoint": ppt_ok,
            "available": available,
        }

    soffice_path = find_libreoffice()
    lo_ok = soffice_path is not None
    return {
        "pywin32": False,
        "libreoffice": soffice_path,
        "engine": "libreoffice" if lo_ok else None,
        "word": lo_ok,
        "excel": lo_ok,
        "powerpoint": lo_ok,
        "available": lo_ok,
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


def _sanitize_office_filename(name: str, suffix: str) -> str:
    cleaned = safe_filename(name, fallback="document").lstrip("-")
    stem = Path(cleaned).stem.lstrip("-.")
    ext = suffix.lower() if suffix else Path(cleaned).suffix.lower()
    if not stem:
        stem = "document"
    return f"{stem}{ext}"


def run_libreoffice(kind: str, input_path: Path, output_path: Path, timeout: int = 120) -> tuple[bool, str | None]:
    """
    Konversi dokumen (.docx, .xls/.xlsx, .ppt/.pptx) ke PDF via LibreOffice headless.
    Digunakan sebagai fallback di platform non-Windows (Linux/Docker/macOS).
    """
    soffice = find_libreoffice()
    if not soffice:
        return False, OFFICE_SETUP_HINT

    src = Path(input_path).resolve()
    dst = Path(output_path).resolve()
    output_dir = dst.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    dst.unlink(missing_ok=True)

    safe_name = _sanitize_office_filename(src.name, src.suffix)
    produced: Path | None = None

    with COM_LOCK, tempfile.TemporaryDirectory(prefix="omni_lo_") as tmp_dir:
        try:
            if src.name == safe_name:
                target_input = src
            else:
                target_input = Path(tmp_dir) / safe_name
                shutil.copy2(src, target_input)

            produced = output_dir / f"{target_input.stem}.pdf"
            if produced != dst:
                produced.unlink(missing_ok=True)

            cmd = [
                soffice,
                "--headless",
                "--nologo",
                "--nofirststartwizard",
                "--convert-to",
                "pdf",
                "--outdir",
                str(output_dir),
                str(target_input),
            ]
            subprocess.run(
                cmd,
                shell=False,
                timeout=timeout,
                check=True,
                capture_output=True,
                text=True,
            )

            if not produced.exists() or produced.stat().st_size == 0:
                produced.unlink(missing_ok=True)
                logger.warning("LibreOffice (%s) tidak menghasilkan PDF valid untuk %s", kind, safe_name)
                return False, f"Gagal mengonversi dokumen {kind.title()}. Pastikan file tidak rusak atau berpassword."

            if produced != dst:
                shutil.move(str(produced), str(dst))

            return True, None
        except subprocess.TimeoutExpired:
            if produced is not None:
                produced.unlink(missing_ok=True)
            dst.unlink(missing_ok=True)
            logger.warning("LibreOffice (%s) timeout setelah %ss untuk %s", kind, timeout, safe_name)
            return False, f"Proses konversi {kind.title()} melebihi batas waktu ({timeout} detik)."
        except subprocess.CalledProcessError as exc:
            if produced is not None:
                produced.unlink(missing_ok=True)
            dst.unlink(missing_ok=True)
            stderr = (exc.stderr or "")[:300]
            logger.warning("LibreOffice (%s) gagal (code=%s): %s", kind, exc.returncode, stderr)
            return False, f"Gagal mengonversi dokumen {kind.title()}. Pastikan file tidak rusak atau berpassword."
        except Exception as exc:  # noqa: BLE001
            if produced is not None:
                produced.unlink(missing_ok=True)
            dst.unlink(missing_ok=True)
            logger.exception("Error menjalankan LibreOffice (%s): %s", kind, exc)
            return False, f"Gagal menjalankan konversi {kind.title()}."


def build_office_worker_cmd(kind: str, src: Path, dst: Path) -> list[str]:
    """Bangun perintah subprocess worker Office COM untuk mode normal maupun PyInstaller frozen."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--office-worker", kind, str(src), str(dst)]
    return [sys.executable, "-m", "app.services._office_worker", kind, str(src), str(dst)]


def run_office_com(kind: str, input_path: Path, output_path: Path, timeout: int = 120) -> tuple[bool, str | None]:
    """
    Jalankan konversi Office -> PDF.
    - Windows (`sys.platform == "win32"`): COM worker terisolasi dengan lock global + timeout.
    - Non-Windows: fallback ke LibreOffice headless (`soffice` / `libreoffice`).
    Mengembalikan (sukses, pesan_error_aman).
    """
    if sys.platform != "win32":
        return run_libreoffice(kind, input_path, output_path, timeout=timeout)

    src = Path(input_path).resolve()
    dst = Path(output_path).resolve()
    dst.unlink(missing_ok=True)

    cmd = build_office_worker_cmd(kind, src, dst)
    worker_cwd = str(Path(sys.executable).resolve().parent) if getattr(sys, "frozen", False) else str(BASE_DIR)
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    with COM_LOCK:
        proc = None
        office_pid = None
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=worker_cwd,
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
