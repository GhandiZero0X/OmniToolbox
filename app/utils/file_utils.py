import json
import math
import re
import shutil
import time
import uuid
from pathlib import Path

from werkzeug.utils import secure_filename

JOB_ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")
JOB_META_FILENAME = ".job_meta.json"


def new_job_id() -> str:
    return uuid.uuid4().hex


def is_valid_job_id(value: str) -> bool:
    return bool(JOB_ID_PATTERN.match(value or ""))


def get_extension(filename: str) -> str:
    return Path(filename).suffix.lower()


def safe_filename(filename: str, fallback: str = "file") -> str:
    """Nama file aman untuk disimpan di disk (tanpa spasi/karakter aneh)."""
    path = Path(filename)
    stem = secure_filename(path.stem) or fallback
    return stem + path.suffix.lower()


def unique_filename(name: str, used_stems: set) -> str:
    """Pastikan nama (tanpa ekstensi) unik di dalam satu job."""
    path = Path(name)
    stem, ext = path.stem, path.suffix
    candidate, counter = stem, 1
    while candidate.lower() in used_stems:
        candidate = f"{stem}_{counter}"
        counter += 1
    used_stems.add(candidate.lower())
    return candidate + ext


def human_size(size_bytes: float) -> str:
    size = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.2f} {unit}"
        size /= 1024
    return f"{size:.2f} GB"


def save_uploaded_files(files, dest_dir, allowed_extensions, validator=None) -> list:
    """
    Simpan file upload ke dest_dir dengan nama aman dan unik.

    Mengembalikan list sesuai urutan upload. Tiap item:
      {"original_name": str, "path": Path | None, "error": str | None}
    path = None berarti file ditolak (lihat 'error').
    """
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    allowed_text = ", ".join(sorted(allowed_extensions))

    used_stems = set()
    entries = []

    for storage in files:
        original_name = storage.filename or "file"

        if get_extension(original_name) not in allowed_extensions:
            entries.append({
                "original_name": original_name,
                "path": None,
                "error": f"Format tidak didukung. Gunakan: {allowed_text}",
            })
            continue

        disk_name = unique_filename(safe_filename(original_name), used_stems)
        path = dest_dir / disk_name
        storage.save(path)

        if validator and not validator(path):
            path.unlink(missing_ok=True)
            entries.append({
                "original_name": original_name,
                "path": None,
                "error": "File tidak valid atau rusak.",
            })
            continue

        entries.append({"original_name": original_name, "path": path, "error": None})

    return entries


def merge_results(entries: list, processed: list) -> list:
    """Gabungkan file yang ditolak saat upload dengan hasil proses, urutan tetap."""
    processed_iter = iter(processed)
    results = []
    for entry in entries:
        if entry["path"] is None:
            results.append({
                "name": entry["original_name"],
                "status": "failed",
                "error": entry["error"],
            })
        else:
            results.append(next(processed_iter))
    return results


def _latest_mtime(job_dir: Path) -> float:
    """Ambil waktu modifikasi terbaru di dalam folder job (aman untuk Windows)."""
    latest = 0.0
    try:
        latest = job_dir.stat().st_mtime
    except OSError:
        return 0.0

    for entry in job_dir.rglob("*"):
        try:
            mt = entry.stat().st_mtime
            if mt > latest:
                latest = mt
        except OSError:
            continue
    return latest


def cleanup_old_jobs(folders, max_age_minutes: int, active_job_ids: set | None = None) -> None:
    """
    Hapus sub-folder job yang lebih lama dari batas retensi.
    Folder milik job yang masih running/antre di active_job_ids dilewati.
    """
    cutoff = time.time() - max_age_minutes * 60
    active = active_job_ids or set()
    for folder in folders:
        folder = Path(folder)
        if not folder.exists():
            continue
        for job_dir in folder.iterdir():
            if not job_dir.is_dir():
                continue
            if job_dir.name in active:
                continue
            try:
                if _latest_mtime(job_dir) < cutoff:
                    shutil.rmtree(job_dir, ignore_errors=True)
            except OSError:
                pass


def write_job_meta(
    output_dir,
    job_id: str,
    tool_name: str,
    tool_endpoint: str,
    files: list[dict],
    zip_url: str | None = None,
    elapsed_seconds: float | None = None,
) -> None:
    """Tulis metadata ringkas job ke .job_meta.json untuk fitur Recent Jobs."""
    output_dir = Path(output_dir)
    if not output_dir.is_dir():
        return
    normalized_elapsed = None
    if elapsed_seconds is not None and not isinstance(elapsed_seconds, bool):
        try:
            parsed = float(elapsed_seconds)
            if math.isfinite(parsed) and parsed >= 0:
                normalized_elapsed = round(parsed, 2)
        except (TypeError, ValueError):
            normalized_elapsed = None
    meta = {
        "job_id": job_id,
        "tool_name": tool_name or "OmniToolbox",
        "tool_endpoint": tool_endpoint or "",
        "created_at": time.time(),
        "elapsed_seconds": normalized_elapsed,
        "files": files,
        "zip_url": zip_url,
    }
    meta_path = output_dir / JOB_META_FILENAME
    tmp_path = output_dir / f"{JOB_META_FILENAME}.tmp"
    try:
        tmp_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(meta_path)
    except OSError:
        tmp_path.unlink(missing_ok=True)


def list_recent_jobs(
    output_root,
    retention_minutes: int,
    download_url_builder,
    max_jobs: int = 30,
    zip_name: str = "OmniToolbox_hasil.zip",
) -> list[dict]:
    """
    Scan OUTPUT_FOLDER secara aman untuk direktori job 32-hex yang belum kedaluwarsa.
    Membaca .job_meta.json bila ada, atau fallback ke daftar file top-level (melewati dotfiles).
    """
    root = Path(output_root)
    if not root.is_dir():
        return []

    now = time.time()
    ttl_seconds = max(60, int(retention_minutes) * 60)
    jobs: list[dict] = []

    for job_dir in root.iterdir():
        if not job_dir.is_dir() or not is_valid_job_id(job_dir.name):
            continue

        job_id = job_dir.name
        meta_path = job_dir / JOB_META_FILENAME
        meta = None
        if meta_path.is_file():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta = loaded
            except (OSError, ValueError):
                meta = None

        created_at = None
        tool_name = "Recent Job"
        tool_endpoint = ""
        elapsed_seconds = None
        files_list: list[dict] = []
        zip_url = None

        if meta:
            try:
                created_at = float(meta.get("created_at") or 0)
            except (TypeError, ValueError):
                created_at = 0.0
            raw_elapsed = meta.get("elapsed_seconds")
            if raw_elapsed is not None and not isinstance(raw_elapsed, bool):
                try:
                    parsed_elapsed = float(raw_elapsed)
                    if math.isfinite(parsed_elapsed) and parsed_elapsed >= 0:
                        elapsed_seconds = round(parsed_elapsed, 2)
                except (TypeError, ValueError):
                    elapsed_seconds = None
            tool_name = str(meta.get("tool_name") or "Recent Job")[:80]
            tool_endpoint = str(meta.get("tool_endpoint") or "")[:80]
            raw_zip = meta.get("zip_url")
            if isinstance(raw_zip, str) and raw_zip.startswith("/") and (job_dir / zip_name).is_file():
                zip_url = raw_zip

            for entry in meta.get("files") or []:
                if not isinstance(entry, dict):
                    continue
                fname = str(entry.get("filename") or entry.get("name") or "")
                if not fname or fname.startswith(".") or "/" in fname or "\\" in fname:
                    continue
                fpath = job_dir / fname
                if not fpath.is_file():
                    continue
                size = fpath.stat().st_size
                files_list.append({
                    "name": str(entry.get("name") or fname)[:160],
                    "filename": fname,
                    "size": size,
                    "size_h": human_size(size),
                    "download_url": download_url_builder(job_id, fname),
                })

        # Fallback jika .job_meta.json tidak ada atau tidak berisi file valid
        if not files_list:
            for item in sorted(job_dir.iterdir(), key=lambda p: p.name):
                if not item.is_file():
                    continue
                if item.name.startswith(".") or item.name.startswith("thumb_") or item.name == "source.pdf" or item.name.startswith("source_"):
                    continue
                if item.name == zip_name:
                    zip_url = download_url_builder(job_id, item.name)
                    continue
                size = item.stat().st_size
                files_list.append({
                    "name": item.name,
                    "filename": item.name,
                    "size": size,
                    "size_h": human_size(size),
                    "download_url": download_url_builder(job_id, item.name),
                })

        if not files_list and not zip_url:
            continue

        if not created_at or created_at <= 0:
            created_at = _latest_mtime(job_dir)

        expires_in = int((created_at + ttl_seconds) - now)
        if expires_in <= 0:
            continue

        jobs.append({
            "job_id": job_id,
            "tool_name": tool_name,
            "tool_endpoint": tool_endpoint,
            "created_at": round(created_at, 3),
            "expires_in_seconds": expires_in,
            "elapsed_seconds": elapsed_seconds,
            "files": files_list,
            "zip_url": zip_url,
        })

    jobs.sort(key=lambda j: j["created_at"], reverse=True)
    return jobs[:max_jobs]
