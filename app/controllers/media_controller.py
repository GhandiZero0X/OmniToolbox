import shutil

from flask import Blueprint, current_app, render_template, request

from ..extensions import limiter
from ..services import video_service
from ..utils.file_utils import merge_results, save_uploaded_files
from .helpers import build_job_response, error_response, get_upload_files, new_job_dirs

bp = Blueprint("media", __name__, url_prefix="/media")

MEDIA_MAX_FILES = 5


@bp.get("/convert")
def convert_page():
    cfg = current_app.config
    ffmpeg = video_service.find_ffmpeg(cfg["FFMPEG_PATH"])
    return render_template(
        "media/convertmedia.html",
        max_files=MEDIA_MAX_FILES,
        max_mb=cfg["MAX_UPLOAD_MB"],
        accept=",".join(sorted(video_service.SUPPORTED_INPUT)),
        ffmpeg_ready=ffmpeg is not None,
        setup_hint=video_service.FFMPEG_SETUP_HINT,
        video_presets=video_service.VIDEO_PRESETS,
        default_preset=video_service.DEFAULT_PRESET,
        audio_bitrates=sorted(video_service.AUDIO_BITRATES,
                              key=lambda x: int(x[:-1])),
        default_bitrate=video_service.DEFAULT_BITRATE,
        video_workers=cfg["VIDEO_WORKERS"],   # ← TAMBAH baris ini
    )


@bp.post("/convert/process")
@limiter.limit("5 per minute")
def convert_process():
    cfg = current_app.config

    ffmpeg = video_service.find_ffmpeg(cfg["FFMPEG_PATH"])
    if not ffmpeg:
        return error_response(video_service.FFMPEG_SETUP_HINT, 503, "dependency_missing")

    files, error = get_upload_files(MEDIA_MAX_FILES)
    if error:
        return error_response(error, 400)

    target = request.form.get("target", "mp4")
    if target not in video_service.ALL_OUTPUT_FORMATS:
        return error_response("Format tujuan tidak valid.", 400)

    preset = request.form.get("preset", video_service.DEFAULT_PRESET)
    if preset not in video_service.VIDEO_PRESETS:
        preset = video_service.DEFAULT_PRESET

    bitrate = request.form.get("bitrate", video_service.DEFAULT_BITRATE)
    if bitrate not in video_service.AUDIO_BITRATES:
        bitrate = video_service.DEFAULT_BITRATE

    job_id, upload_dir, output_dir = new_job_dirs()

    try:
        entries = save_uploaded_files(
            files, upload_dir, video_service.SUPPORTED_INPUT,
            validator=video_service.is_video_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = video_service.convert_many(
            valid_entries, output_dir, ffmpeg, target, preset, bitrate,
            cfg["VIDEO_TIMEOUT_SECONDS"], cfg["VIDEO_WORKERS"],
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False)

# =========================================================
# KOMPRES VIDEO
# =========================================================

@bp.get("/compress")
def compress_page():
    cfg = current_app.config
    ffmpeg = video_service.find_ffmpeg(cfg["FFMPEG_PATH"])
    return render_template(
        "media/compressmedia.html",
        max_files=MEDIA_MAX_FILES,
        max_mb=cfg["MAX_UPLOAD_MB"],
        accept=",".join(sorted(video_service.SUPPORTED_INPUT)),
        ffmpeg_ready=ffmpeg is not None,
        setup_hint=video_service.FFMPEG_SETUP_HINT,
        presets=video_service.COMPRESS_PRESETS,
        default_preset=video_service.DEFAULT_COMPRESS_PRESET,
    )

@bp.post("/compress/process")
@limiter.limit("3 per minute") # Limit ketat karena kompresi video sangat berat
def compress_process():
    cfg = current_app.config

    ffmpeg = video_service.find_ffmpeg(cfg["FFMPEG_PATH"])
    if not ffmpeg:
        return error_response(video_service.FFMPEG_SETUP_HINT, 503, "dependency_missing")

    files, error = get_upload_files(MEDIA_MAX_FILES)
    if error:
        return error_response(error, 400)

    preset = request.form.get("preset", video_service.DEFAULT_COMPRESS_PRESET)
    if preset not in video_service.COMPRESS_PRESETS:
        preset = video_service.DEFAULT_COMPRESS_PRESET

    job_id, upload_dir, output_dir = new_job_dirs()

    try:
        entries = save_uploaded_files(
            files, upload_dir, video_service.SUPPORTED_INPUT,
            validator=video_service.is_video_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        
        processed = video_service.compress_videos(
            valid_entries, output_dir, ffmpeg, preset,
            cfg["VIDEO_TIMEOUT_SECONDS"], cfg["VIDEO_WORKERS"],
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=True)
    # show_savings=True agar menampilkan persentase hemat ukuran


# =========================================================
# 1. VIDEO TRIMMER / CUTTER
# =========================================================

@bp.get("/trim")
def trim_page():
    cfg = current_app.config
    ffmpeg = video_service.find_ffmpeg(cfg["FFMPEG_PATH"])
    return render_template(
        "media/trim.html",
        max_files=1,
        max_mb=cfg["MAX_UPLOAD_MB"],
        accept=",".join(sorted(video_service.SUPPORTED_INPUT)),
        ffmpeg_ready=ffmpeg is not None,
        setup_hint=video_service.FFMPEG_SETUP_HINT,
    )


@bp.post("/trim/process")
@limiter.limit("5 per minute")
def trim_process():
    cfg = current_app.config
    ffmpeg = video_service.find_ffmpeg(cfg["FFMPEG_PATH"])
    if not ffmpeg:
        return error_response(video_service.FFMPEG_SETUP_HINT, 503, "dependency_missing")

    files, error = get_upload_files(1)
    if error:
        return error_response(error, 400)

    mode = request.form.get("mode", "copy")
    if mode not in video_service.TRIM_MODES:
        return error_response("Mode pemotongan tidak valid.", 400)

    start_sec, end_sec, ts_error = video_service.validate_time_range(
        request.form.get("start_time", ""),
        request.form.get("end_time", ""),
        required=True,
    )
    if ts_error:
        return error_response(ts_error, 400, "invalid_timestamp")

    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        entries = save_uploaded_files(
            files, upload_dir, video_service.SUPPORTED_INPUT,
            validator=video_service.is_video_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = [
            video_service.trim_video(
                e["path"], output_dir, e["original_name"],
                ffmpeg, start_sec, end_sec, mode, cfg["VIDEO_TIMEOUT_SECONDS"],
            )
            for e in valid_entries
        ]
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False)


# =========================================================
# 2. VIDEO TO GIF / ANIMATED WEBP
# =========================================================

@bp.get("/to-gif")
def to_gif_page():
    cfg = current_app.config
    ffmpeg = video_service.find_ffmpeg(cfg["FFMPEG_PATH"])
    return render_template(
        "media/to_gif.html",
        max_files=MEDIA_MAX_FILES,
        max_mb=cfg["MAX_UPLOAD_MB"],
        accept=",".join(sorted(video_service.SUPPORTED_INPUT)),
        ffmpeg_ready=ffmpeg is not None,
        setup_hint=video_service.FFMPEG_SETUP_HINT,
        fps_min=video_service.GIF_FPS_MIN,
        fps_max=video_service.GIF_FPS_MAX,
        fps_default=video_service.GIF_FPS_DEFAULT,
        width_min=video_service.GIF_WIDTH_MIN,
        width_max=video_service.GIF_WIDTH_MAX,
        width_default=video_service.GIF_WIDTH_DEFAULT,
        quality_default=video_service.GIF_WEBP_QUALITY_DEFAULT,
    )


@bp.post("/to-gif/process")
@limiter.limit("5 per minute")
def to_gif_process():
    cfg = current_app.config
    ffmpeg = video_service.find_ffmpeg(cfg["FFMPEG_PATH"])
    if not ffmpeg:
        return error_response(video_service.FFMPEG_SETUP_HINT, 503, "dependency_missing")

    files, error = get_upload_files(MEDIA_MAX_FILES)
    if error:
        return error_response(error, 400)

    output_format = request.form.get("output_format", "gif").lower()
    if output_format not in video_service.GIF_OUTPUT_FORMATS:
        return error_response("Format output tidak valid. Pilih GIF atau WebP.", 400)

    try:
        fps = int(request.form.get("fps", video_service.GIF_FPS_DEFAULT))
        width = int(request.form.get("width", video_service.GIF_WIDTH_DEFAULT))
        loop = int(request.form.get("loop", 0))
        quality = int(request.form.get("quality", video_service.GIF_WEBP_QUALITY_DEFAULT))
    except (TypeError, ValueError):
        return error_response("Parameter angka FPS/lebar/kualitas/loop tidak valid.", 400)

    fps = max(video_service.GIF_FPS_MIN, min(video_service.GIF_FPS_MAX, fps))
    width = max(video_service.GIF_WIDTH_MIN, min(video_service.GIF_WIDTH_MAX, width))
    loop = 0 if loop == 0 else 1
    quality = max(video_service.GIF_WEBP_QUALITY_MIN, min(video_service.GIF_WEBP_QUALITY_MAX, quality))

    start_sec, end_sec, ts_error = video_service.validate_time_range(
        request.form.get("start_time", ""),
        request.form.get("end_time", ""),
        required=False,
    )
    if ts_error:
        return error_response(ts_error, 400, "invalid_timestamp")

    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        entries = save_uploaded_files(
            files, upload_dir, video_service.SUPPORTED_INPUT,
            validator=video_service.is_video_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = video_service.video_to_gif_many(
            valid_entries, output_dir, ffmpeg, output_format,
            fps, width, loop, quality, start_sec, end_sec,
            cfg["VIDEO_TIMEOUT_SECONDS"], cfg["VIDEO_WORKERS"],
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False)


# =========================================================
# 3. AUDIO CONVERTER & TRIMMER
# =========================================================

@bp.get("/audio-convert")
def audio_convert_page():
    cfg = current_app.config
    ffmpeg = video_service.find_ffmpeg(cfg["FFMPEG_PATH"])
    return render_template(
        "media/audio_convert.html",
        max_files=10,
        max_mb=cfg["MAX_UPLOAD_MB"],
        accept=",".join(sorted(video_service.AUDIO_SUPPORTED_INPUT)),
        ffmpeg_ready=ffmpeg is not None,
        setup_hint=video_service.FFMPEG_SETUP_HINT,
        bitrates=video_service.AUDIO_CONVERT_BITRATES,
        default_bitrate=video_service.DEFAULT_BITRATE,
    )


@bp.post("/audio-convert/process")
@limiter.limit("8 per minute")
def audio_convert_process():
    cfg = current_app.config
    ffmpeg = video_service.find_ffmpeg(cfg["FFMPEG_PATH"])
    if not ffmpeg:
        return error_response(video_service.FFMPEG_SETUP_HINT, 503, "dependency_missing")

    files, error = get_upload_files(10)
    if error:
        return error_response(error, 400)

    target_format = request.form.get("target_format", "mp3").lower()
    if target_format not in video_service.AUDIO_CONVERT_FORMATS:
        return error_response("Format audio tujuan tidak valid.", 400)

    bitrate = request.form.get("bitrate", video_service.DEFAULT_BITRATE)
    if bitrate not in video_service.AUDIO_BITRATES:
        bitrate = video_service.DEFAULT_BITRATE

    start_sec, end_sec, ts_error = video_service.validate_time_range(
        request.form.get("start_time", ""),
        request.form.get("end_time", ""),
        required=False,
    )
    if ts_error:
        return error_response(ts_error, 400, "invalid_timestamp")

    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        entries = save_uploaded_files(
            files, upload_dir, video_service.AUDIO_SUPPORTED_INPUT,
            validator=video_service.is_audio_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = video_service.convert_audio_many(
            valid_entries, output_dir, ffmpeg, target_format, bitrate,
            start_sec, end_sec, cfg["VIDEO_TIMEOUT_SECONDS"], cfg["VIDEO_WORKERS"],
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False)


# =========================================================
# 4. MUTE / REPLACE AUDIO TRACK
# =========================================================

@bp.get("/audio-track")
def audio_track_page():
    cfg = current_app.config
    ffmpeg = video_service.find_ffmpeg(cfg["FFMPEG_PATH"])
    return render_template(
        "media/audio_track.html",
        max_files=MEDIA_MAX_FILES,
        max_mb=cfg["MAX_UPLOAD_MB"],
        accept=",".join(sorted(video_service.SUPPORTED_INPUT)),
        audio_accept=",".join(sorted(video_service.AUDIO_SUPPORTED_INPUT)),
        ffmpeg_ready=ffmpeg is not None,
        setup_hint=video_service.FFMPEG_SETUP_HINT,
    )


@bp.post("/audio-track/process")
@limiter.limit("5 per minute")
def audio_track_process():
    cfg = current_app.config
    ffmpeg = video_service.find_ffmpeg(cfg["FFMPEG_PATH"])
    if not ffmpeg:
        return error_response(video_service.FFMPEG_SETUP_HINT, 503, "dependency_missing")

    files, error = get_upload_files(MEDIA_MAX_FILES)
    if error:
        return error_response(error, 400)

    mode = request.form.get("mode", "mute")
    if mode not in video_service.AUDIO_TRACK_MODES:
        return error_response("Mode trek audio tidak valid.", 400)

    length_mode = request.form.get("length_mode", "shortest")
    if length_mode not in video_service.AUDIO_LENGTH_MODES:
        return error_response("Mode durasi audio tidak valid.", 400)

    audio_upload = request.files.get("audio_file") if mode == "replace" else None
    if mode == "replace" and (not audio_upload or not audio_upload.filename):
        return error_response("Pilih file audio pengganti terlebih dahulu.", 400)

    job_id, upload_dir, output_dir = new_job_dirs()
    try:
        audio_path = None
        if mode == "replace" and audio_upload is not None:
            audio_entries = save_uploaded_files(
                [audio_upload], upload_dir / "audio",
                video_service.AUDIO_SUPPORTED_INPUT,
                validator=video_service.is_audio_file,
            )
            if not audio_entries or audio_entries[0]["path"] is None:
                reason = audio_entries[0]["error"] if audio_entries else "File audio tidak valid."
                return error_response(reason, 400, "invalid_audio")
            audio_path = audio_entries[0]["path"]

        entries = save_uploaded_files(
            files, upload_dir / "video", video_service.SUPPORTED_INPUT,
            validator=video_service.is_video_file,
        )
        valid_entries = [e for e in entries if e["path"] is not None]
        processed = video_service.edit_audio_track_many(
            valid_entries, output_dir, ffmpeg, mode,
            audio_path=audio_path, length_mode=length_mode,
            timeout=cfg["VIDEO_TIMEOUT_SECONDS"], max_workers=cfg["VIDEO_WORKERS"],
        )
    finally:
        shutil.rmtree(upload_dir, ignore_errors=True)

    results = merge_results(entries, processed)
    return build_job_response(job_id, results, output_dir, show_savings=False)