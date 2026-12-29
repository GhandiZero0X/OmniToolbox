import logging
import os
import re
import shutil
import stat
import subprocess
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath

import py7zr
import rarfile

from ..utils.validators import is_archive_file  # noqa: F401 - re-exported

logger = logging.getLogger("omnitoolbox.archive")

DEFAULT_MAX_EXTRACT_BYTES = 500 * 1024 * 1024  # 500 MB
DEFAULT_MAX_EXTRACT_FILES = 2000
_COPY_CHUNK_SIZE = 1024 * 1024  # 1 MB


def make_zip(zip_path, files) -> Path:
    """Bungkus beberapa file menjadi satu ZIP (nama di dalam ZIP = nama file)."""
    zip_path = Path(zip_path)
    # Gambar/PDF hasil kompres sudah padat, jadi tidak perlu dikompres lagi.
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
        for file in files:
            zf.write(file, arcname=Path(file).name)
    return zip_path


# =========================================================
# ZIP FOLDER (dari upload web, struktur folder dipertahankan)
# =========================================================

COMPRESSION_LEVELS = {
    "deflate": ("Kompres (lebih kecil, agak lambat)", zipfile.ZIP_DEFLATED),
    "store": ("Cepat (tanpa kompresi, cocok foto/video)", zipfile.ZIP_STORED),
}
DEFAULT_COMPRESSION = "deflate"


def clean_zip_name(raw: str) -> str:
    """Sanitasi nama file arsip dari input user (anti path traversal)."""
    name = (raw or "").strip()
    lower = name.lower()
    for suffix in (".zip", ".7z", ".rar"):
        if lower.endswith(suffix):
            name = name[:-len(suffix)]
            break
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-")
    return name[:80] or "arsip"


def _safe_arcname(filename: str):
    """
    Bersihkan path relatif di dalam arsip.
    - normalisasi separator ke '/'
    - buang komponen kosong / '.' / '..' (anti path traversal)
    - buang karakter berbahaya Windows
    Return PurePosixPath atau None jika tidak valid.
    """
    name = (filename or "").replace("\\", "/").lstrip("/")
    parts = []
    for part in PurePosixPath(name).parts:
        if part in ("", ".", ".."):
            continue
        cleaned = re.sub(r'[<>:"|?*\x00-\x1f]', "_", part).strip()
        if cleaned:
            parts.append(cleaned)
    return PurePosixPath(*parts) if parts else None


def _stage_uploaded_files(files, work_dir: Path) -> tuple[int, int, list[dict]]:
    """
    Simpan FileStorage ke work_dir dengan struktur folder aman dan nama unik.
    Mengembalikan (jumlah_file, total_byte, daftar_gagal).
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    used_names: set[str] = set()
    count = 0
    total_bytes = 0
    failed: list[dict] = []

    for index, storage in enumerate(files):
        original = storage.filename or f"file_{index}"
        arcname = _safe_arcname(original)
        if arcname is None:
            failed.append({"name": original, "error": "Nama file tidak valid."})
            continue

        base_arc = arcname
        counter = 1
        while str(arcname).lower() in used_names:
            arcname = base_arc.with_name(f"{base_arc.stem}_{counter}{base_arc.suffix}")
            counter += 1
        used_names.add(str(arcname).lower())

        tmp = work_dir / Path(*arcname.parts)
        try:
            tmp.parent.mkdir(parents=True, exist_ok=True)
            storage.save(tmp)
            total_bytes += tmp.stat().st_size
            count += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("Gagal menyimpan file arsip '%s': %s", original, exc)
            failed.append({"name": original, "error": "Gagal menambahkan file ke arsip."})

    return count, total_bytes, failed


def zip_files(files, output_path, work_dir, compression: str = DEFAULT_COMPRESSION) -> dict:
    """
    ZIP kumpulan FileStorage. Jika filename berisi path relatif (mis. dari
    input folder <webkitdirectory>), struktur folder dipertahankan.
    """
    output_path = Path(output_path)
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    outcome = {"count": 0, "original_size": 0, "failed": [], "error": None}
    mode = COMPRESSION_LEVELS.get(compression, COMPRESSION_LEVELS[DEFAULT_COMPRESSION])[1]
    used_names: set[str] = set()

    try:
        with zipfile.ZipFile(output_path, "w", compression=mode, allowZip64=True) as zf:
            for index, storage in enumerate(files):
                original = storage.filename or f"file_{index}"
                arcname = _safe_arcname(original)

                if arcname is None:
                    outcome["failed"].append(
                        {"name": original, "error": "Nama file tidak valid."}
                    )
                    continue

                base_arc = arcname
                counter = 1
                while str(arcname).lower() in used_names:
                    arcname = base_arc.with_name(
                        f"{base_arc.stem}_{counter}{base_arc.suffix}"
                    )
                    counter += 1
                used_names.add(str(arcname).lower())

                tmp = work_dir / f"part_{index:05d}"
                try:
                    storage.save(tmp)
                    size = tmp.stat().st_size
                    zf.write(tmp, arcname=str(arcname))
                    outcome["count"] += 1
                    outcome["original_size"] += size
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Gagal menambahkan '%s' ke ZIP: %s", original, exc)
                    outcome["failed"].append(
                        {"name": original, "error": "Gagal menambahkan file ke ZIP."}
                    )
                finally:
                    tmp.unlink(missing_ok=True)

        if outcome["count"] == 0:
            output_path.unlink(missing_ok=True)
            outcome["error"] = "Tidak ada file yang bisa diarsipkan."
    except Exception as exc:  # noqa: BLE001
        logger.exception("Gagal membuat ZIP: %s", exc)
        outcome["error"] = "Gagal membuat file ZIP."
        output_path.unlink(missing_ok=True)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    return outcome


# =========================================================
# DETEKSI WINRAR / UNRAR (Untuk buat & ekstrak file RAR)
# =========================================================
def find_winrar() -> "str | None":
    """Cari file rar.exe dari WinRAR."""
    if os.name != "nt":
        return shutil.which("rar")

    candidates = [
        r"C:\Program Files\WinRAR\rar.exe",
        r"C:\Program Files (x86)\WinRAR\rar.exe",
    ]
    for c in candidates:
        if Path(c).is_file():
            return c
    return shutil.which("rar")


def find_unrar_tool() -> "str | None":
    """Cari tool ekstraksi RAR (unrar / bsdtar / 7z / UnRAR.exe)."""
    for tool in ("unrar", "bsdtar", "7z"):
        found = shutil.which(tool)
        if found:
            return found

    if os.name == "nt":
        candidates = [
            r"C:\Program Files\WinRAR\UnRAR.exe",
            r"C:\Program Files (x86)\WinRAR\UnRAR.exe",
            r"C:\Program Files\7-Zip\7z.exe",
            r"C:\Program Files (x86)\7-Zip\7z.exe",
        ]
        for c in candidates:
            if Path(c).is_file():
                return c
    return None


# =========================================================
# EKSTRAK ARSIP AMAN (Anti Zip Slip, Symlink & Zip Bomb)
# =========================================================
def _safe_extract_target(extract_dir: Path, member_name: str) -> Path:
    """Pastikan target ekstraksi tetap di dalam extract_dir."""
    if not member_name or "\x00" in member_name:
        raise ValueError("Entri arsip tidak valid.")

    if member_name.startswith(("/", "\\")):
        raise ValueError("Entri arsip tidak aman (path absolut ditolak).")

    if PureWindowsPath(member_name).drive:
        raise ValueError("Entri arsip tidak aman (drive letter ditolak).")

    normalized = member_name.replace("\\", "/")
    rel_parts = PurePosixPath(normalized).parts
    if any(part == ".." for part in rel_parts):
        raise ValueError("Entri arsip tidak aman (path traversal ditolak).")

    base = extract_dir.resolve()
    target = (base / Path(*[p for p in rel_parts if p not in ("", ".")])).resolve()
    if target != base and base not in target.parents:
        raise ValueError("Entri arsip tidak aman (path traversal ditolak).")
    return target


def _post_extract_check(extract_dir: Path, max_bytes: int, max_files: int) -> None:
    """Verifikasi pasca-ekstraksi: tidak ada symlink dan tidak melebihi batas ukuran/file."""
    base = extract_dir.resolve()
    total_bytes = 0
    file_count = 0

    for root, dirs, files in os.walk(base, followlinks=False):
        root_path = Path(root)
        for d in dirs:
            dir_path = root_path / d
            if dir_path.is_symlink():
                raise ValueError("Arsip mengandung symlink yang tidak diizinkan.")
        for f in files:
            file_path = root_path / f
            if file_path.is_symlink():
                raise ValueError("Arsip mengandung symlink yang tidak diizinkan.")
            resolved = file_path.resolve()
            if base not in resolved.parents:
                raise ValueError("Entri arsip keluar dari folder tujuan.")
            file_count += 1
            if file_count > max_files:
                raise ValueError(f"Jumlah file dalam arsip melebihi batas {max_files}.")
            total_bytes += file_path.stat().st_size
            if total_bytes > max_bytes:
                mb = max_bytes // (1024 * 1024)
                raise ValueError(f"Ukuran total isi arsip melebihi batas {mb} MB.")


def _extract_zip_safe(archive_path: Path, extract_dir: Path, max_bytes: int, max_files: int) -> None:
    base = extract_dir.resolve()
    with zipfile.ZipFile(archive_path, "r") as zf:
        infos = zf.infolist()
        file_count = 0
        declared_total = 0

        for info in infos:
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError("Arsip ZIP mengandung symlink yang tidak diizinkan.")
            _safe_extract_target(base, info.filename)
            if not info.is_dir():
                file_count += 1
                declared_total += max(0, info.file_size)

        if file_count > max_files:
            raise ValueError(f"Jumlah file dalam arsip melebihi batas {max_files}.")
        if declared_total > max_bytes:
            mb = max_bytes // (1024 * 1024)
            raise ValueError(f"Ukuran total isi arsip melebihi batas {mb} MB.")

        written_total = 0
        for info in infos:
            target = _safe_extract_target(base, info.filename)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(target, "wb") as dst:
                while True:
                    chunk = src.read(_COPY_CHUNK_SIZE)
                    if not chunk:
                        break
                    written_total += len(chunk)
                    if written_total > max_bytes:
                        mb = max_bytes // (1024 * 1024)
                        raise ValueError(f"Ukuran total isi arsip melebihi batas {mb} MB.")
                    dst.write(chunk)


def _extract_7z_safe(archive_path: Path, extract_dir: Path, max_bytes: int, max_files: int) -> None:
    base = extract_dir.resolve()
    with py7zr.SevenZipFile(archive_path, mode="r") as zf:
        infos = zf.list()
        file_count = 0
        declared_total = 0

        for info in infos:
            if getattr(info, "is_symlink", False):
                raise ValueError("Arsip 7Z mengandung symlink yang tidak diizinkan.")
            _safe_extract_target(base, info.filename)
            if not getattr(info, "is_directory", False):
                file_count += 1
                declared_total += max(0, int(getattr(info, "uncompressed", 0) or 0))

        if file_count > max_files:
            raise ValueError(f"Jumlah file dalam arsip melebihi batas {max_files}.")
        if declared_total > max_bytes:
            mb = max_bytes // (1024 * 1024)
            raise ValueError(f"Ukuran total isi arsip melebihi batas {mb} MB.")

        zf.extractall(path=base)

    _post_extract_check(base, max_bytes, max_files)


def _extract_rar_safe(archive_path: Path, extract_dir: Path, max_bytes: int, max_files: int) -> None:
    base = extract_dir.resolve()
    with rarfile.RarFile(archive_path) as rf:
        infos = rf.infolist()
        file_count = 0
        declared_total = 0

        for info in infos:
            if info.is_symlink():
                raise ValueError("Arsip RAR mengandung symlink yang tidak diizinkan.")
            _safe_extract_target(base, info.filename)
            if not info.is_dir():
                file_count += 1
                declared_total += max(0, int(getattr(info, "file_size", 0) or 0))

        if file_count > max_files:
            raise ValueError(f"Jumlah file dalam arsip melebihi batas {max_files}.")
        if declared_total > max_bytes:
            mb = max_bytes // (1024 * 1024)
            raise ValueError(f"Ukuran total isi arsip melebihi batas {mb} MB.")

        rf.extractall(path=base)

    _post_extract_check(base, max_bytes, max_files)


def extract_archive(
    archive_path,
    extract_dir,
    max_bytes: int = DEFAULT_MAX_EXTRACT_BYTES,
    max_files: int = DEFAULT_MAX_EXTRACT_FILES,
):
    """Ekstrak ZIP, RAR, atau 7z secara aman ke dalam folder tujuan."""
    archive_path = Path(archive_path)
    extract_dir = Path(extract_dir)
    extract_dir.mkdir(parents=True, exist_ok=True)

    ext = archive_path.suffix.lower()

    try:
        if ext == ".zip":
            _extract_zip_safe(archive_path, extract_dir, max_bytes, max_files)
        elif ext == ".7z":
            _extract_7z_safe(archive_path, extract_dir, max_bytes, max_files)
        elif ext == ".rar":
            _extract_rar_safe(archive_path, extract_dir, max_bytes, max_files)
        else:
            raise ValueError("Format arsip tidak didukung.")
    except ValueError:
        shutil.rmtree(extract_dir, ignore_errors=True)
        raise
    except Exception as exc:  # noqa: BLE001
        shutil.rmtree(extract_dir, ignore_errors=True)
        logger.warning("Gagal mengekstrak arsip '%s': %s", archive_path.name, exc)
        raise ValueError("Gagal mengekstrak arsip (mungkin berpassword atau rusak).")


def extract_archives_to_zip(
    entries,
    output_dir,
    work_dir,
    max_bytes: int = DEFAULT_MAX_EXTRACT_BYTES,
    max_files: int = DEFAULT_MAX_EXTRACT_FILES,
) -> dict:
    """
    Ekstrak arsip yang di-upload secara aman, lalu bungkus kembali isinya
    menjadi file ZIP baru (melewati symlink dan path di luar folder sementara).
    """
    output_dir = Path(output_dir)
    work_dir = Path(work_dir)
    outcome = {
        "count": 0,
        "original_size": 0,
        "succeeded": [],
        "failed": [],
        "error": None,
    }
    work_dir.mkdir(parents=True, exist_ok=True)

    for entry in entries:
        temp_extract = work_dir / f"ext_{entry['path'].stem}"
        output_zip = output_dir / f"{entry['path'].stem}_extracted.zip"
        try:
            extract_archive(entry["path"], temp_extract, max_bytes=max_bytes, max_files=max_files)
            base_extract = temp_extract.resolve()

            with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
                for root, dirs, files in os.walk(base_extract, followlinks=False):
                    root_path = Path(root)
                    dirs[:] = [d for d in dirs if not (root_path / d).is_symlink()]
                    for file in files:
                        file_path = root_path / file
                        if file_path.is_symlink():
                            continue
                        resolved = file_path.resolve()
                        if base_extract not in resolved.parents:
                            continue
                        arcname = resolved.relative_to(base_extract)
                        zf.write(resolved, arcname=str(arcname))

            orig_size = entry["path"].stat().st_size
            new_size = output_zip.stat().st_size
            outcome["count"] += 1
            outcome["original_size"] += orig_size
            outcome["succeeded"].append({
                "name": f"{entry['original_name']} (diekstrak)",
                "output": output_zip.name,
                "original_size": orig_size,
                "new_size": new_size,
            })
        except Exception as exc:  # noqa: BLE001
            output_zip.unlink(missing_ok=True)
            msg = str(exc) if isinstance(exc, ValueError) else "Gagal mengekstrak arsip."
            outcome["failed"].append({"name": entry["original_name"], "error": msg})
        finally:
            shutil.rmtree(temp_extract, ignore_errors=True)

    if outcome["count"] == 0:
        outcome["error"] = "Tidak ada arsip yang berhasil diekstrak."

    return outcome


# =========================================================
# KOMPRESI KE 7Z / RAR
# =========================================================
def compress_to_7z(files, output_path, work_dir) -> dict:
    """Bungkus kumpulan file menjadi .7z (mempertahankan struktur folder)."""
    output_path = Path(output_path)
    work_dir = Path(work_dir)
    outcome = {"status": "failed", "output": None, "count": 0, "original_size": 0, "failed": [], "error": None}

    try:
        count, total_bytes, failed = _stage_uploaded_files(files, work_dir)
        outcome["failed"] = failed
        if count == 0:
            outcome["error"] = "Tidak ada file yang bisa diarsipkan."
            return outcome

        with py7zr.SevenZipFile(output_path, "w") as archive:
            archive.writeall(work_dir, arcname="")

        outcome.update({
            "status": "success",
            "output": output_path.name,
            "count": count,
            "original_size": total_bytes,
            "error": None,
        })
    except Exception as exc:  # noqa: BLE001
        logger.exception("Gagal membuat arsip 7Z: %s", exc)
        output_path.unlink(missing_ok=True)
        outcome["error"] = "Gagal membuat arsip 7Z."
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    return outcome


def compress_to_rar(files, output_path, work_dir, rar_exe, timeout: int = 300) -> dict:
    """Bungkus file jadi .rar menggunakan WinRAR."""
    output_path = Path(output_path)
    work_dir = Path(work_dir)
    outcome = {"status": "failed", "output": None, "count": 0, "original_size": 0, "failed": [], "error": None}

    try:
        count, total_bytes, failed = _stage_uploaded_files(files, work_dir)
        outcome["failed"] = failed
        if count == 0:
            outcome["error"] = "Tidak ada file yang bisa diarsipkan."
            return outcome

        cmd = [rar_exe, "a", "-r", "-idq", "--", str(output_path.resolve()), "."]
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        completed = subprocess.run(
            cmd,
            cwd=str(work_dir.resolve()),
            capture_output=True,
            text=True,
            timeout=timeout,
            **kwargs,
        )
        if completed.returncode != 0 or not output_path.exists() or output_path.stat().st_size == 0:
            logger.warning("WinRAR gagal (code=%s): %s", completed.returncode, (completed.stderr or "")[:300])
            output_path.unlink(missing_ok=True)
            outcome["error"] = "WinRAR gagal membuat file RAR."
            return outcome

        outcome.update({
            "status": "success",
            "output": output_path.name,
            "count": count,
            "original_size": total_bytes,
            "error": None,
        })
    except subprocess.TimeoutExpired:
        output_path.unlink(missing_ok=True)
        outcome["error"] = "Proses pembuatan RAR melebihi batas waktu."
    except Exception as exc:  # noqa: BLE001
        logger.exception("Gagal membuat arsip RAR: %s", exc)
        output_path.unlink(missing_ok=True)
        outcome["error"] = "Gagal membuat arsip RAR."
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    return outcome
