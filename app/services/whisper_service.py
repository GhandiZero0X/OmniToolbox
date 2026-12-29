"""
Local Audio / Video Transcriber & Subtitle Generator (faster-whisper + FFmpeg).

Strict lazy imports: Flask boots cleanly with zero errors even when faster-whisper
is not installed. Heavy models are cached thread-safely behind _model_lock.
"""
import importlib.util
import logging
import os
import subprocess
import threading
from pathlib import Path

from . import video_service

logger = logging.getLogger("omnitoolbox.whisper")

WHISPER_MODELS = ("tiny", "base", "small", "medium")
WHISPER_LANGUAGES = {
    "auto": "Auto-detect",
    "id": "Indonesian (id)",
    "en": "English (en)",
    "ja": "Japanese (ja)",
    "zh": "Chinese (zh)",
    "ko": "Korean (ko)",
    "es": "Spanish (es)",
    "fr": "French (fr)",
    "de": "German (de)",
}
SUBTITLE_FORMATS = {"txt", "srt", "vtt"}
SUPPORTED_INPUT = video_service.SUPPORTED_INPUT | video_service.AUDIO_SUPPORTED_INPUT

SETUP_HINT = (
    "Requires faster-whisper (install via `pip install -r requirements-ai.txt`) "
    "and FFmpeg on PATH (Windows: `winget install Gyan.FFmpeg -e`)."
)

_model_lock = threading.Lock()
_model_cache: dict[tuple[str, str, str], object] = {}


def is_whisper_available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def _popen_kwargs() -> dict:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def get_whisper_model(model_size: str, device: str = "auto", compute_type: str = "int8"):
    """Thread-safe lazy loader for faster_whisper.WhisperModel."""
    key = (model_size, device, compute_type)
    with _model_lock:
        if key not in _model_cache:
            from faster_whisper import WhisperModel  # lazy import

            _model_cache[key] = WhisperModel(model_size, device=device, compute_type=compute_type)
        return _model_cache[key]


def format_srt_timestamp(seconds: float) -> str:
    ms_total = max(0, int(round(float(seconds) * 1000)))
    hrs, rem = divmod(ms_total, 3600000)
    mins, rem = divmod(rem, 60000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def format_vtt_timestamp(seconds: float) -> str:
    ms_total = max(0, int(round(float(seconds) * 1000)))
    hrs, rem = divmod(ms_total, 3600000)
    mins, rem = divmod(rem, 60000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d}.{ms:03d}"


def render_txt(segments: list[dict]) -> str:
    return "\n".join(seg["text"] for seg in segments if seg["text"]).strip() + "\n"


def render_srt(segments: list[dict]) -> str:
    blocks = []
    for idx, seg in enumerate(segments, start=1):
        blocks.append(
            f"{idx}\n{format_srt_timestamp(seg['start'])} --> {format_srt_timestamp(seg['end'])}\n{seg['text']}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def render_vtt(segments: list[dict]) -> str:
    blocks = ["WEBVTT"]
    for seg in segments:
        blocks.append(
            f"{format_vtt_timestamp(seg['start'])} --> {format_vtt_timestamp(seg['end'])}\n{seg['text']}"
        )
    return "\n\n".join(blocks) + "\n"


def _extract_wav_16k(input_path: Path, wav_path: Path, ffmpeg: str, timeout: int) -> None:
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(input_path),
        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
        str(wav_path),
    ]
    completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **_popen_kwargs())
    if completed.returncode != 0 or not wav_path.is_file() or wav_path.stat().st_size == 0:
        detail = (completed.stderr or "").strip().splitlines()[-1][:200] if completed.stderr else ""
        raise RuntimeError(f"FFmpeg audio extraction failed{': ' + detail if detail else '.'}")


def _burn_subtitles(
    input_video: Path,
    srt_text: str,
    work_dir: Path,
    output_mp4: Path,
    ffmpeg: str,
    timeout: int,
) -> None:
    """
    Burn SRT subtitles onto video using cwd=work_dir and a relative subtitle filename
    (`subtitles=subs.srt`) so Windows drive colons (C:\\) never break FFmpeg's filtergraph.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    subs_file = work_dir / "subs.srt"
    subs_file.write_text(srt_text, encoding="utf-8")

    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(input_video.resolve()),
        "-vf", "subtitles=subs.srt",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        str(output_mp4.resolve()),
    ]
    completed = subprocess.run(
        cmd,
        cwd=str(work_dir.resolve()),
        capture_output=True,
        text=True,
        timeout=timeout,
        **_popen_kwargs(),
    )
    if completed.returncode != 0 or not output_mp4.is_file() or output_mp4.stat().st_size == 0:
        output_mp4.unlink(missing_ok=True)
        detail = (completed.stderr or "").strip().splitlines()[-1][:200] if completed.stderr else ""
        raise RuntimeError(f"FFmpeg subtitle burn-in failed{': ' + detail if detail else '.'}")


def transcribe_media(
    input_path: Path,
    output_dir: Path,
    work_dir: Path,
    original_name: str,
    ffmpeg: str,
    model_size: str = "base",
    language: str = "auto",
    output_formats: set[str] | None = None,
    burn_subtitles: bool = False,
    is_video: bool = False,
    device: str = "auto",
    compute_type: str = "int8",
    timeout: int = 600,
    progress_cb=None,
) -> dict:
    """
    Run Whisper transcription in a worker thread.
    Returns {"results": [...], "preview_text": str, "detected_language": str, "segment_count": int}.
    """
    input_path = Path(input_path)
    output_dir = Path(output_dir)
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    selected_formats = (output_formats or {"txt", "srt"}) & SUBTITLE_FORMATS
    if not selected_formats:
        selected_formats = {"txt"}

    try:
        original_size = input_path.stat().st_size
        if progress_cb:
            progress_cb(5, 100)

        wav_path = work_dir / f"{input_path.stem}_16k.wav"
        _extract_wav_16k(input_path, wav_path, ffmpeg, timeout)
        if progress_cb:
            progress_cb(15, 100)

        model = get_whisper_model(model_size, device=device, compute_type=compute_type)
        lang_arg = None if (not language or language == "auto") else language
        raw_segments, info = model.transcribe(str(wav_path), language=lang_arg, vad_filter=True)

        total_dur = max(float(getattr(info, "duration", 0.0) or 0.0), 1.0)
        detected_lang = str(getattr(info, "language", lang_arg or "auto") or "auto")
        segments: list[dict] = []

        for seg in raw_segments:
            text = (getattr(seg, "text", "") or "").strip()
            start = float(getattr(seg, "start", 0.0) or 0.0)
            end = float(getattr(seg, "end", start) or start)
            if text:
                segments.append({"start": start, "end": end, "text": text})
            if progress_cb:
                pct = min(85, 15 + int((end / total_dur) * 70))
                progress_cb(pct, 100)

        if not segments:
            return {
                "results": [{"name": original_name, "status": "failed", "error": "No speech detected in this media file."}],
                "preview_text": "",
                "detected_language": detected_lang,
                "segment_count": 0,
            }

        txt_body = render_txt(segments)
        srt_body = render_srt(segments)
        vtt_body = render_vtt(segments)

        outputs = []
        stem = input_path.stem
        for fmt, body in (("txt", txt_body), ("srt", srt_body), ("vtt", vtt_body)):
            if fmt not in selected_formats:
                continue
            out_name = f"{stem}.{fmt}"
            out_path = output_dir / out_name
            out_path.write_text(body, encoding="utf-8")
            outputs.append({
                "name": out_name,
                "status": "success",
                "output": out_name,
                "original_size": original_size,
                "new_size": out_path.stat().st_size,
                "saved_percent": 0,
                "kept_original": False,
                "badge": fmt.upper(),
                "info": f"{len(segments)} segments · {detected_lang}",
            })

        if burn_subtitles and is_video:
            if progress_cb:
                progress_cb(90, 100)
            burned_name = f"{stem}_subtitled.mp4"
            burned_path = output_dir / burned_name
            _burn_subtitles(input_path, srt_body, work_dir, burned_path, ffmpeg, timeout)
            outputs.append({
                "name": burned_name,
                "status": "success",
                "output": burned_name,
                "original_size": original_size,
                "new_size": burned_path.stat().st_size,
                "saved_percent": 0,
                "kept_original": False,
                "badge": "MP4",
                "info": f"Burned subtitles · {detected_lang}",
            })

        if progress_cb:
            progress_cb(100, 100)

        preview = txt_body[:8000]
        return {
            "results": outputs,
            "preview_text": preview,
            "detected_language": detected_lang,
            "segment_count": len(segments),
        }
    except subprocess.TimeoutExpired:
        return {
            "results": [{"name": original_name, "status": "failed", "error": f"Processing timed out after {timeout}s."}],
            "preview_text": "",
            "detected_language": "",
            "segment_count": 0,
        }
    except RuntimeError as exc:
        logger.warning("Whisper transcription failed for '%s': %s", original_name, exc)
        return {
            "results": [{"name": original_name, "status": "failed", "error": str(exc)}],
            "preview_text": "",
            "detected_language": "",
            "segment_count": 0,
        }
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected Whisper error for '%s': %s", original_name, exc)
        return {
            "results": [{"name": original_name, "status": "failed", "error": "Failed to transcribe media file."}],
            "preview_text": "",
            "detected_language": "",
            "segment_count": 0,
        }
