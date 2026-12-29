"""
Konversi video/audio dengan FFmpeg (system binary).

Mendukung:
  - MOV/MP4/AVI/MKV/WebM/3GP  ->  MP4   (H.264 + AAC, paling kompatibel)
  - MOV/MP4/...               ->  MOV   (H.264 + AAC)
  - MOV/MP4/...               ->  MP3   (ekstrak audio saja)

FFmpeg dipanggil via subprocess dengan -loglevel error agar output tidak membanjiri log.
"""
import math
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from ..utils.validators import is_audio_file  # noqa: F401 - re-exported

SUPPORTED_INPUT = {".mov", ".mp4", ".m4v", ".avi", ".mkv", ".webm", ".3gp"}
VIDEO_OUTPUT_FORMATS = {"mp4", "mov"}
AUDIO_OUTPUT_FORMATS = {"mp3"}
ALL_OUTPUT_FORMATS = VIDEO_OUTPUT_FORMATS | AUDIO_OUTPUT_FORMATS

AUDIO_SUPPORTED_INPUT = {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"}
AUDIO_CONVERT_FORMATS = {"mp3", "wav", "flac", "m4a", "ogg"}
AUDIO_LOSSLESS_FORMATS = {"wav", "flac"}
AUDIO_CONVERT_BITRATES = ["128k", "192k", "256k", "320k"]

TRIM_MODES = {"copy", "reencode"}
GIF_OUTPUT_FORMATS = {"gif", "webp"}
GIF_FPS_MIN, GIF_FPS_MAX, GIF_FPS_DEFAULT = 5, 30, 12
GIF_WIDTH_MIN, GIF_WIDTH_MAX, GIF_WIDTH_DEFAULT = 160, 1280, 480
GIF_WEBP_QUALITY_MIN, GIF_WEBP_QUALITY_MAX, GIF_WEBP_QUALITY_DEFAULT = 10, 100, 75

AUDIO_TRACK_MODES = {"mute", "replace"}
AUDIO_LENGTH_MODES = {"shortest", "loop_audio"}

_TS_PLAIN_RE = re.compile(r"^\d+(?:\.\d{1,3})?$")
_TS_MMSS_RE = re.compile(r"^(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?$")
_TS_HHMMSS_RE = re.compile(r"^(\d{1,3}):(\d{2}):(\d{2})(?:\.(\d{1,3}))?$")

# Preset H.264 -> (label, argumen ffmpeg)
VIDEO_PRESETS = {
    "fast": ("Cepat (kualitas cukup)", ["-preset", "veryfast", "-crf", "24"]),
    "balanced": ("Seimbang (disarankan)", ["-preset", "medium", "-crf", "20"]),
    "best": ("Kualitas terbaik (lambat)", ["-preset", "slow", "-crf", "18"]),
}
DEFAULT_PRESET = "balanced"

AUDIO_BITRATES = {"128k", "192k", "256k", "320k"}
DEFAULT_BITRATE = "192k"

FFMPEG_SETUP_HINT = (
    "FFmpeg tidak ditemukan. Install FFmpeg (Windows: `winget install Gyan.FFmpeg -e`) "
    "atau atur FFMPEG_PATH di file .env."
)


# =========================================================
# Deteksi FFmpeg
# =========================================================

def find_ffmpeg(configured: str = "") -> "str | None":
    """Cari executable FFmpeg. Mengembalikan path lengkap atau None."""
    candidates = []
    if configured:
        candidates.append(configured)

    candidates += ["ffmpeg.exe", "ffmpeg"] if os.name == "nt" else ["ffmpeg"]

    for candidate in candidates:
        p = Path(candidate)
        if p.is_file():
            return str(p)
        found = shutil.which(candidate)
        if found:
            return found

    return None


def is_video_file(path) -> bool:
    """Cek signature file video via header magic bytes (cepat, tanpa ffprobe)."""
    try:
        with open(path, "rb") as fh:
            header = fh.read(12)
    except OSError:
        return False

    # MP4 / MOV / M4V: box ftyp pada offset 4
    if len(header) >= 8 and header[4:8] == b"ftyp":
        return True
    # AVI: RIFF....AVI
    if header[:4] == b"RIFF" and header[8:12] == b"AVI ":
        return True
    # MKV / WebM: EBML header
    if header[:4] == b"\x1a\x45\xdf\xa3":
        return True
    # 3GP: ftyp3gp (sama seperti MP4, sudah tertangkap di atas)
    return False


# =========================================================
# Konversi satu file
# =========================================================

def convert_one(path, output_dir, original_name: str, ffmpeg: str,
                target_format: str, preset: str, bitrate: str,
                timeout: int = 600) -> dict:
    """Konversi satu file. Tidak melempar error, hasilnya berupa dict."""
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}

    if target_format not in ALL_OUTPUT_FORMATS:
        result["error"] = "Format tujuan tidak didukung."
        return result

    out_name = f"{path.stem}.{target_format}"
    out_path = output_dir / out_name

    cmd = [ffmpeg, "-y", "-i", str(path), "-hide_banner", "-loglevel", "error"]

    if target_format == "mp3":
        cmd += ["-vn", "-acodec", "libmp3lame", "-b:a", bitrate]
    elif target_format == "mp4":
        preset_args = VIDEO_PRESETS.get(preset, VIDEO_PRESETS[DEFAULT_PRESET])[1]
        cmd += [
            "-c:v", "libx264", *preset_args,
            "-pix_fmt", "yuv420p",        # wajib untuk player lama / Safari
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",    # streaming friendly
        ]
    elif target_format == "mov":
        preset_args = VIDEO_PRESETS.get(preset, VIDEO_PRESETS[DEFAULT_PRESET])[1]
        cmd += ["-c:v", "libx264", *preset_args, "-c:a", "aac", "-b:a", "128k"]

    cmd.append(str(out_path))

    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    try:
        original_size = path.stat().st_size
        completed = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, **kwargs,
        )

        if completed.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
            out_path.unlink(missing_ok=True)
            detail = (completed.stderr or completed.stdout or "").strip()
            detail = detail.splitlines()[-1][:200] if detail else ""
            result["error"] = f"FFmpeg gagal: {detail}" if detail else "Konversi gagal."
            return result

        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": target_format.upper(),
        })
    except subprocess.TimeoutExpired:
        out_path.unlink(missing_ok=True)
        result["error"] = (
            f"Proses melebihi batas waktu {timeout} detik. Video terlalu besar/panjang."
        )
    except Exception as exc:  # noqa: BLE001
        out_path.unlink(missing_ok=True)
        result["error"] = f"Gagal mengonversi: {exc}"

    return result


def convert_many(entries, output_dir, ffmpeg: str, target_format: str,
                 preset: str, bitrate: str, timeout: int = 600,
                 max_workers: int = 2) -> list:
    """Konversi banyak file secara paralel. Urutan hasil = urutan input."""
    results = [None] * len(entries)
    if not entries:
        return results

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
        future_to_index = {
            executor.submit(
                convert_one, e["path"], output_dir, e["original_name"],
                ffmpeg, target_format, preset, bitrate, timeout,
            ): i
            for i, e in enumerate(entries)
        }
        for future in as_completed(future_to_index):
            results[future_to_index[future]] = future.result()

    return results

# =========================================================
# KOMPRES VIDEO
# =========================================================

# CRF (Constant Rate Factor) untuk x264:
# 18 = Visual lossless (sangat bagus, ukuran besar)
# 23 = Default (bagus)
# 28 = Kompresi sedang (ukuran jauh lebih kecil, kualitas oke)
# 32 = Kompresi tinggi (agak blur, untuk menghemat ruang ekstrem)
COMPRESS_PRESETS = {
    "light": {"label": "Kualitas Tinggi (Ukuran agak besar)", "crf": 23},
    "balanced": {"label": "Seimbang (Disarankan)", "crf": 28},
    "heavy": {"label": "Ukuran Sangat Kecil (Kualitas menurun)", "crf": 32},
}
DEFAULT_COMPRESS_PRESET = "balanced"

def compress_video(path, output_dir, original_name: str, ffmpeg: str, 
                   preset: str, timeout: int = 600) -> dict:
    """Kompres satu video menggunakan FFmpeg."""
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}

    crf_value = COMPRESS_PRESETS.get(preset, COMPRESS_PRESETS[DEFAULT_COMPRESS_PRESET])["crf"]
    
    out_name = f"{path.stem}_compressed.mp4"
    out_path = output_dir / out_name

    # Perintah FFmpeg untuk kompresi
    cmd = [
        ffmpeg, "-y", "-i", str(path),
        "-hide_banner", "-loglevel", "error",
        "-c:v", "libx264", "-crf", str(crf_value), "-preset", "faster",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        str(out_path)
    ]

    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    try:
        original_size = path.stat().st_size
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kwargs)

        if completed.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
            out_path.unlink(missing_ok=True)
            detail = (completed.stderr or completed.stdout or "").strip()
            detail = detail.splitlines()[-1][:200] if detail else ""
            result["error"] = f"FFmpeg gagal: {detail}" if detail else "Kompresi gagal."
            return result

        new_size = out_path.stat().st_size
        
        # Jika hasil kompresi malah lebih besar atau sama, gunakan file asli
        if new_size >= original_size:
            out_path.unlink(missing_ok=True) # Hapus file kompresi yang gagal
            
            # SALIN file asli ke folder output agar bisa diunduh
            out_name = path.name
            out_path = output_dir / out_name
            shutil.copyfile(path, out_path)
            
            new_size = original_size
            
            result.update({
                "name": original_name,
                "status": "success",
                "output": out_name,
                "original_size": original_size,
                "new_size": new_size,
                "saved_percent": 0,
                "kept_original": True,
                "badge": "Sama",
                "info": "File asli dipertahankan (tidak bisa dikompres lebih kecil)."
            })
            return result

        saved_percent = (1 - new_size / original_size) * 100
        
        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": new_size,
            "saved_percent": round(max(saved_percent, 0.0), 1),
            "kept_original": False,
            "badge": "MP4",
        })
    except subprocess.TimeoutExpired:
        out_path.unlink(missing_ok=True)
        result["error"] = f"Proses melebihi batas waktu {timeout} detik."
    except Exception as exc:
        out_path.unlink(missing_ok=True)
        result["error"] = f"Gagal mengompres: {exc}"

    return result

def compress_videos(entries, output_dir, ffmpeg: str, preset: str, timeout: int = 600, max_workers: int = 2) -> list:
    """Kompres banyak video secara paralel."""
    results = [None] * len(entries)
    if not entries:
        return results

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
        future_to_index = {
            executor.submit(
                compress_video, e["path"], output_dir, e["original_name"],
                ffmpeg, preset, timeout,
            ): i
            for i, e in enumerate(entries)
        }
        for future in as_completed(future_to_index):
            results[future_to_index[future]] = future.result()

    return results


# =========================================================
# SHARED HELPERS: TIMESTAMP & SUBPROCESS
# =========================================================

def _popen_kwargs() -> dict:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def _ffmpeg_error_detail(completed) -> str:
    detail = (completed.stderr or completed.stdout or "").strip()
    return detail.splitlines()[-1][:200] if detail else ""


def parse_timestamp(raw: str) -> "float | None":
    """
    Parse timestamp dalam format numeric seconds, MM:SS(.ms), atau HH:MM:SS(.ms).
    Mengembalikan float >= 0 atau None jika tidak valid.
    """
    s = (raw or "").strip()
    if not s or s.startswith("-"):
        return None
    if any(ch.isspace() or ord(ch) < 32 for ch in s):
        return None

    if _TS_PLAIN_RE.fullmatch(s):
        val = float(s)
        return val if math.isfinite(val) and val >= 0 else None

    m_mmss = _TS_MMSS_RE.fullmatch(s)
    if m_mmss:
        minutes = int(m_mmss.group(1))
        seconds = int(m_mmss.group(2))
        frac = float(f"0.{m_mmss.group(3)}") if m_mmss.group(3) else 0.0
        if seconds >= 60:
            return None
        return minutes * 60 + seconds + frac

    m_hhmmss = _TS_HHMMSS_RE.fullmatch(s)
    if m_hhmmss:
        hours = int(m_hhmmss.group(1))
        minutes = int(m_hhmmss.group(2))
        seconds = int(m_hhmmss.group(3))
        frac = float(f"0.{m_hhmmss.group(4)}") if m_hhmmss.group(4) else 0.0
        if minutes >= 60 or seconds >= 60:
            return None
        return hours * 3600 + minutes * 60 + seconds + frac

    return None


def format_timestamp(seconds: float) -> str:
    """Format detik tervalidasi sebagai string aman untuk argumen FFmpeg."""
    return f"{max(0.0, float(seconds)):.3f}"


def validate_time_range(
    start_raw: str,
    end_raw: str,
    required: bool = False,
) -> tuple["float | None", "float | None", "str | None"]:
    """Validasi pasangan start_time / end_time sehingga 0 <= start < end."""
    s_clean = (start_raw or "").strip()
    e_clean = (end_raw or "").strip()

    if required and (not s_clean or not e_clean):
        return None, None, "Waktu mulai dan waktu selesai wajib diisi."

    start_val = None
    end_val = None

    if s_clean:
        start_val = parse_timestamp(s_clean)
        if start_val is None:
            return None, None, "Format waktu mulai tidak valid. Gunakan detik atau HH:MM:SS(.ms)."

    if e_clean:
        end_val = parse_timestamp(e_clean)
        if end_val is None:
            return None, None, "Format waktu selesai tidak valid. Gunakan detik atau HH:MM:SS(.ms)."

    if start_val is not None and end_val is not None and start_val >= end_val:
        return None, None, "Waktu mulai harus lebih kecil dari waktu selesai."

    if required and (start_val is None or end_val is None or end_val <= start_val):
        return None, None, "Rentang waktu tidak valid (harus 0 <= start < end)."

    return start_val, end_val, None


# =========================================================
# 1. VIDEO TRIMMER / CUTTER
# =========================================================

def trim_video(
    path,
    output_dir,
    original_name: str,
    ffmpeg: str,
    start_sec: float,
    end_sec: float,
    mode: str = "copy",
    timeout: int = 600,
) -> dict:
    """Potong video dengan fast stream copy atau frame-accurate H.264/AAC re-encode."""
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}

    if mode not in TRIM_MODES:
        result["error"] = "Mode pemotongan tidak valid."
        return result
    if start_sec < 0 or end_sec <= start_sec:
        result["error"] = "Rentang waktu pemotongan tidak valid."
        return result

    ext = path.suffix.lower()
    if mode == "reencode" and ext not in {".mp4", ".mov", ".m4v", ".mkv"}:
        ext = ".mp4"
    out_name = f"{path.stem}_trimmed{ext}"
    out_path = output_dir / out_name

    start_s = format_timestamp(start_sec)
    end_s = format_timestamp(end_sec)

    if mode == "copy":
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-ss", start_s, "-to", end_s,
            "-i", str(path),
            "-c", "copy", "-avoid_negative_ts", "make_zero",
        ]
        if ext in {".mp4", ".mov", ".m4v"}:
            cmd += ["-movflags", "+faststart"]
        cmd.append(str(out_path))
        badge = "COPY"
    else:
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(path),
            "-ss", start_s, "-to", end_s,
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
        ]
        if ext in {".mp4", ".mov", ".m4v"}:
            cmd += ["-movflags", "+faststart"]
        cmd.append(str(out_path))
        badge = ext.lstrip(".").upper()

    try:
        original_size = path.stat().st_size
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **_popen_kwargs())
        if completed.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
            out_path.unlink(missing_ok=True)
            detail = _ffmpeg_error_detail(completed)
            result["error"] = f"FFmpeg gagal: {detail}" if detail else "Pemotongan video gagal."
            return result

        new_size = out_path.stat().st_size
        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": new_size,
            "saved_percent": round(max((1 - new_size / original_size) * 100, 0.0), 1) if original_size else 0,
            "kept_original": False,
            "badge": badge,
            "info": f"{start_s}s -> {end_s}s",
        })
    except subprocess.TimeoutExpired:
        out_path.unlink(missing_ok=True)
        result["error"] = f"Proses melebihi batas waktu {timeout} detik."
    except Exception:  # noqa: BLE001
        out_path.unlink(missing_ok=True)
        result["error"] = "Gagal memotong video."

    return result


# =========================================================
# 2. VIDEO TO GIF / ANIMATED WEBP
# =========================================================

def video_to_gif_one(
    path,
    output_dir,
    original_name: str,
    ffmpeg: str,
    output_format: str = "gif",
    fps: int = GIF_FPS_DEFAULT,
    width: int = GIF_WIDTH_DEFAULT,
    loop: int = 0,
    quality: int = GIF_WEBP_QUALITY_DEFAULT,
    start_sec: "float | None" = None,
    end_sec: "float | None" = None,
    timeout: int = 600,
) -> dict:
    """Konversi video ke GIF (palettegen+paletteuse) atau Animated WebP."""
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}

    if output_format not in GIF_OUTPUT_FORMATS:
        result["error"] = "Format output tidak didukung."
        return result

    fps_i = max(GIF_FPS_MIN, min(GIF_FPS_MAX, int(fps)))
    width_i = max(GIF_WIDTH_MIN, min(GIF_WIDTH_MAX, int(width)))
    loop_i = 0 if int(loop) == 0 else 1
    quality_i = max(GIF_WEBP_QUALITY_MIN, min(GIF_WEBP_QUALITY_MAX, int(quality)))

    out_name = f"{path.stem}.{output_format}"
    out_path = output_dir / out_name

    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    if start_sec is not None:
        cmd += ["-ss", format_timestamp(start_sec)]
    if end_sec is not None:
        cmd += ["-to", format_timestamp(end_sec)]
    cmd += ["-i", str(path)]

    if output_format == "gif":
        vf = f"fps={fps_i},scale={width_i}:-2:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse"
        cmd += ["-vf", vf, "-loop", str(loop_i), str(out_path)]
    else:
        vf = f"fps={fps_i},scale={width_i}:-2:flags=lanczos"
        cmd += [
            "-vf", vf, "-an",
            "-c:v", "libwebp", "-quality", str(quality_i),
            "-compression_level", "4", "-loop", str(loop_i),
            str(out_path),
        ]

    try:
        original_size = path.stat().st_size
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **_popen_kwargs())
        if completed.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
            out_path.unlink(missing_ok=True)
            detail = _ffmpeg_error_detail(completed)
            result["error"] = f"FFmpeg gagal: {detail}" if detail else "Konversi animasi gagal."
            return result

        new_size = out_path.stat().st_size
        saved_pct = round(max((1 - new_size / original_size) * 100, 0.0), 1) if original_size else 0
        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": new_size,
            "saved_percent": saved_pct,
            "kept_original": False,
            "badge": output_format.upper(),
            "info": f"{fps_i} fps · {width_i}px",
        })
    except subprocess.TimeoutExpired:
        out_path.unlink(missing_ok=True)
        result["error"] = f"Proses melebihi batas waktu {timeout} detik."
    except Exception:  # noqa: BLE001
        out_path.unlink(missing_ok=True)
        result["error"] = "Gagal mengonversi video ke animasi."

    return result


def video_to_gif_many(
    entries,
    output_dir,
    ffmpeg: str,
    output_format: str,
    fps: int,
    width: int,
    loop: int,
    quality: int,
    start_sec: "float | None",
    end_sec: "float | None",
    timeout: int = 600,
    max_workers: int = 2,
) -> list:
    results = [None] * len(entries)
    if not entries:
        return results

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
        future_to_index = {
            executor.submit(
                video_to_gif_one,
                e["path"], output_dir, e["original_name"], ffmpeg,
                output_format, fps, width, loop, quality, start_sec, end_sec, timeout,
            ): i
            for i, e in enumerate(entries)
        }
        for future in as_completed(future_to_index):
            results[future_to_index[future]] = future.result()

    return results


# =========================================================
# 3. AUDIO CONVERTER & TRIMMER
# =========================================================

def convert_audio_one(
    path,
    output_dir,
    original_name: str,
    ffmpeg: str,
    target_format: str,
    bitrate: str = DEFAULT_BITRATE,
    start_sec: "float | None" = None,
    end_sec: "float | None" = None,
    timeout: int = 600,
) -> dict:
    """Konversi dan/atau potong satu file audio."""
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}

    if target_format not in AUDIO_CONVERT_FORMATS:
        result["error"] = "Format audio tujuan tidak valid."
        return result
    if bitrate not in AUDIO_BITRATES:
        bitrate = DEFAULT_BITRATE

    stem = path.stem if path.suffix.lower() != f".{target_format}" else f"{path.stem}_converted"
    out_name = f"{stem}.{target_format}"
    out_path = output_dir / out_name

    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(path), "-vn"]
    if start_sec is not None:
        cmd += ["-ss", format_timestamp(start_sec)]
    if end_sec is not None:
        cmd += ["-to", format_timestamp(end_sec)]

    if target_format == "mp3":
        cmd += ["-c:a", "libmp3lame", "-b:a", bitrate]
    elif target_format == "wav":
        cmd += ["-c:a", "pcm_s16le"]
    elif target_format == "flac":
        cmd += ["-c:a", "flac"]
    elif target_format == "m4a":
        cmd += ["-c:a", "aac", "-b:a", bitrate]
    elif target_format == "ogg":
        cmd += ["-c:a", "libvorbis", "-b:a", bitrate]

    cmd.append(str(out_path))

    try:
        original_size = path.stat().st_size
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **_popen_kwargs())
        if completed.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
            out_path.unlink(missing_ok=True)
            detail = _ffmpeg_error_detail(completed)
            result["error"] = f"FFmpeg gagal: {detail}" if detail else "Konversi audio gagal."
            return result

        info = target_format.upper() if target_format in AUDIO_LOSSLESS_FORMATS else f"{target_format.upper()} · {bitrate}"
        if start_sec is not None or end_sec is not None:
            info += " · trimmed"

        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": target_format.upper(),
            "info": info,
        })
    except subprocess.TimeoutExpired:
        out_path.unlink(missing_ok=True)
        result["error"] = f"Proses melebihi batas waktu {timeout} detik."
    except Exception:  # noqa: BLE001
        out_path.unlink(missing_ok=True)
        result["error"] = "Gagal mengonversi audio."

    return result


def convert_audio_many(
    entries,
    output_dir,
    ffmpeg: str,
    target_format: str,
    bitrate: str,
    start_sec: "float | None",
    end_sec: "float | None",
    timeout: int = 600,
    max_workers: int = 2,
) -> list:
    results = [None] * len(entries)
    if not entries:
        return results

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
        future_to_index = {
            executor.submit(
                convert_audio_one,
                e["path"], output_dir, e["original_name"], ffmpeg,
                target_format, bitrate, start_sec, end_sec, timeout,
            ): i
            for i, e in enumerate(entries)
        }
        for future in as_completed(future_to_index):
            results[future_to_index[future]] = future.result()

    return results


# =========================================================
# 4. MUTE / REPLACE AUDIO TRACK
# =========================================================

def edit_audio_track_one(
    path,
    output_dir,
    original_name: str,
    ffmpeg: str,
    mode: str = "mute",
    audio_path=None,
    length_mode: str = "shortest",
    timeout: int = 600,
) -> dict:
    """Hapus seluruh trek audio (-c:v copy -an) atau ganti dengan file audio baru."""
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}

    if mode not in AUDIO_TRACK_MODES:
        result["error"] = "Mode trek audio tidak valid."
        return result
    if mode == "replace" and (audio_path is None or not Path(audio_path).is_file()):
        result["error"] = "File audio pengganti tidak ditemukan."
        return result
    if length_mode not in AUDIO_LENGTH_MODES:
        length_mode = "shortest"

    ext = path.suffix.lower()
    if mode == "mute":
        out_name = f"{path.stem}_muted{ext}"
        out_path = output_dir / out_name
        cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(path), "-c:v", "copy", "-an"]
        if ext in {".mp4", ".mov", ".m4v"}:
            cmd += ["-movflags", "+faststart"]
        cmd.append(str(out_path))
        badge = "MUTED"
    else:
        out_ext = ".mp4" if ext == ".webm" else ext
        out_name = f"{path.stem}_audio_replaced{out_ext}"
        out_path = output_dir / out_name
        cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(path)]
        if length_mode == "loop_audio":
            cmd += ["-stream_loop", "-1"]
        cmd += [
            "-i", str(Path(audio_path)),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest",
        ]
        if out_ext in {".mp4", ".mov", ".m4v"}:
            cmd += ["-movflags", "+faststart"]
        cmd.append(str(out_path))
        badge = "REPLACED"

    try:
        original_size = path.stat().st_size
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **_popen_kwargs())
        if completed.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
            out_path.unlink(missing_ok=True)
            detail = _ffmpeg_error_detail(completed)
            result["error"] = f"FFmpeg gagal: {detail}" if detail else "Proses trek audio gagal."
            return result

        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": badge,
        })
    except subprocess.TimeoutExpired:
        out_path.unlink(missing_ok=True)
        result["error"] = f"Proses melebihi batas waktu {timeout} detik."
    except Exception:  # noqa: BLE001
        out_path.unlink(missing_ok=True)
        result["error"] = "Gagal memproses trek audio video."

    return result


def edit_audio_track_many(
    entries,
    output_dir,
    ffmpeg: str,
    mode: str,
    audio_path=None,
    length_mode: str = "shortest",
    timeout: int = 600,
    max_workers: int = 2,
) -> list:
    results = [None] * len(entries)
    if not entries:
        return results

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
        future_to_index = {
            executor.submit(
                edit_audio_track_one,
                e["path"], output_dir, e["original_name"], ffmpeg,
                mode, audio_path, length_mode, timeout,
            ): i
            for i, e in enumerate(entries)
        }
        for future in as_completed(future_to_index):
            results[future_to_index[future]] = future.result()

    return results