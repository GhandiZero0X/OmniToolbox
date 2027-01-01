"""
Upscale foto dengan Real-ESRGAN ncnn Vulkan (program eksternal, butuh GPU berdukungan Vulkan).

Alur per gambar:
  1. Baca dengan Pillow: putar sesuai EXIF, dukung HEIC/BMP, ratakan mode warna.
  2. Simpan sebagai PNG sementara (lossless) lalu jalankan realesrgan-ncnn-vulkan.
  3. Baca hasilnya, simpan ke format pilihan (JPG/PNG/WebP) dengan ICC profile asli.

Catatan penting: program ini SELALU keluar dengan kode 0 walaupun gagal
(model salah, gambar rusak, dll), jadi keberhasilan dicek dari file hasilnya.
"""
import functools
import logging
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from . import image_service

logger = logging.getLogger("omnitoolbox.upscale")

SUPPORTED_INPUT = image_service.SUPPORTED_INPUT | {".bmp"}
SCALES = (2, 3, 4)
OUTPUT_FORMATS = {"jpg", "png", "webp"}
DEFAULT_MODEL = "realesrgan-x4plus"

# nama model -> (label, daftar nama file model yang harus ada di folder models/)
KNOWN_MODELS = {
    "realesrgan-x4plus": (
        "Foto umum (x4plus)", ["realesrgan-x4plus"]),
    "realesrgan-x4plus-anime": (
        "Ilustrasi / anime / manga (x4plus-anime)", ["realesrgan-x4plus-anime"]),
    "realesr-animevideov3": (
        "Anime ringan & cepat (animevideov3)",
        ["realesr-animevideov3-x2", "realesr-animevideov3-x3", "realesr-animevideov3-x4"]),
}

_FORMAT_BY_CHOICE = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP"}
_EXT_BY_CHOICE = {"jpg": ".jpg", "png": ".png", "webp": ".webp"}
WEBP_MAX_SIDE = 16383  # batas format WebP


def _format_pixels(count: float) -> str:
    """Tampilkan jumlah piksel yang mudah dibaca: megapiksel bila besar, piksel bila kecil."""
    if count >= 100_000:
        return f"{count / 1e6:.1f} MP"
    return f"{int(count):,} px".replace(",", ".")


class UpscaleError(Exception):
    """Kesalahan yang pesannya aman ditampilkan ke pengguna."""


@dataclass(frozen=True)
class Runner:
    exe: Path
    tile: int = 128
    gpu_id: str = ""
    timeout: int = 900
    gpu_name: str = ""

    @property
    def models_dir(self) -> Path:
        return self.exe.parent / "models"


@dataclass(frozen=True)
class UpscaleOptions:
    model: str = DEFAULT_MODEL
    scale: int = 4
    output_format: str = "jpg"
    quality: int = 95


# =========================================================
# Deteksi & pemilihan GPU Vulkan
# =========================================================

_GPU_LINE_RE = re.compile(r"^\s*\[(\d+)\s+([^\]]+)\]")
_VULKANINFO_GPU_RE = re.compile(r"^GPU(\d+):\s*$")
_PROBE_MODEL_CANDIDATES = (
    ("realesr-animevideov3-x2", 2),
    ("realesr-animevideov3-x3", 3),
    ("realesr-animevideov3-x4", 4),
    ("realesrgan-x4plus-anime", 4),
    ("realesrgan-x4plus", 4),
)
_DISCRETE_GPU_TOKENS = (
    "nvidia",
    "geforce",
    "rtx",
    "gtx",
    "quadro",
    "tesla",
    "titan",
    "radeon rx",
    "radeon(tm) rx",
    "radeon pro",
    "firepro",
    "intel(r) arc",
    "arc(tm)",
)
_INTEGRATED_GPU_TOKENS = (
    "intel",
    "uhd",
    "iris",
    "hd graphics",
    "radeon(tm) graphics",
    "radeon graphics",
    "vega",
    "apple m",
)
_SOFTWARE_GPU_TOKENS = (
    "microsoft basic render driver",
    "llvmpipe",
    "swiftshader",
    "softpipe",
    "lavapipe",
)


def _subprocess_window_kwargs() -> dict:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def classify_gpu_tier(name: str, device_type: str = "") -> int:
    """
    Skor prioritas GPU Vulkan:
      3 = GPU diskrit (NVIDIA GeForce/RTX/GTX/Quadro, Radeon RX, Intel Arc)
      2 = GPU perangkat keras lain (tidak dikenal)
      1 = GPU terintegrasi (Intel UHD/Iris, AMD Radeon(TM) Graphics)
      0 = Renderer perangkat lunak (Microsoft Basic Render Driver, llvmpipe)
    """
    low = (name or "").lower()
    dt = (device_type or "").upper()

    if any(tok in low for tok in _SOFTWARE_GPU_TOKENS) or "CPU" in dt or "VIRTUAL" in dt:
        return 0
    if "DISCRETE" in dt:
        return 3
    if any(tok in low for tok in _DISCRETE_GPU_TOKENS) or re.search(r"\bradeon\b.*\brx\b", low):
        return 3
    if "INTEGRATED" in dt:
        return 1
    if any(tok in low for tok in _INTEGRATED_GPU_TOKENS):
        return 1
    return 2


def is_discrete_gpu(name: str, device_type: str = "") -> bool:
    return classify_gpu_tier(name, device_type) >= 3


def parse_vulkan_gpus(output: str) -> list[dict]:
    """Parse daftar `[<id> <device_name>]` dari stderr/stdout realesrgan-ncnn-vulkan."""
    if not output:
        return []
    devices: list[dict] = []
    seen_ids: set[str] = set()
    for line in output.replace("\r", "\n").splitlines():
        match = _GPU_LINE_RE.match(line)
        if not match:
            continue
        gpu_id = match.group(1).strip()
        name = match.group(2).strip()
        if not name or gpu_id in seen_ids:
            continue
        seen_ids.add(gpu_id)
        devices.append({
            "id": gpu_id,
            "name": name,
            "discrete": is_discrete_gpu(name),
        })
    return devices


def parse_vulkaninfo_summary(output: str) -> list[dict]:
    """Parse blok `GPU<id>:` dari `vulkaninfo --summary` sebagai cadangan."""
    if not output:
        return []
    devices: list[dict] = []
    current_id: str | None = None
    current_name = ""
    current_type = ""

    def _flush() -> None:
        if current_id is not None and current_name:
            devices.append({
                "id": current_id,
                "name": current_name,
                "discrete": is_discrete_gpu(current_name, current_type),
            })

    for raw_line in output.replace("\r", "\n").splitlines():
        stripped = raw_line.strip()
        gpu_match = _VULKANINFO_GPU_RE.match(stripped)
        if gpu_match:
            _flush()
            current_id = gpu_match.group(1)
            current_name = ""
            current_type = ""
            continue
        if current_id is None:
            continue
        if stripped.startswith("deviceName") and "=" in stripped:
            current_name = stripped.split("=", 1)[1].strip()
        elif stripped.startswith("deviceType") and "=" in stripped:
            current_type = stripped.split("=", 1)[1].strip()
    _flush()
    return devices


def select_best_gpu(gpus: list[dict]) -> "dict | None":
    """Pilih GPU terbaik (prioritas utama: discrete GPU, lalu iGPU, hindari software driver)."""
    if not gpus:
        return None
    return max(
        gpus,
        key=lambda g: (
            3 if g.get("discrete") else classify_gpu_tier(g.get("name", "")),
            -int(g["id"]) if str(g.get("id", "")).isdigit() else 0,
        ),
    )


def _pick_probe_model(models_dir: Path) -> "tuple[str, int] | None":
    if not models_dir.is_dir():
        return None
    for model_name, scale in _PROBE_MODEL_CANDIDATES:
        if (models_dir / f"{model_name}.param").is_file() and (models_dir / f"{model_name}.bin").is_file():
            return model_name, scale
    for param in sorted(models_dir.glob("*.param")):
        if (models_dir / f"{param.stem}.bin").is_file():
            stem_low = param.stem.lower()
            scale = 2 if "x2" in stem_low else (3 if "x3" in stem_low else 4)
            return param.stem, scale
    return None


def _probe_realesrgan_gpus(exe: Path) -> list[dict]:
    models_dir = exe.parent / "models"
    probe_model = _pick_probe_model(models_dir)
    if not exe.is_file() or probe_model is None:
        return []
    model_name, scale = probe_model
    try:
        with tempfile.TemporaryDirectory(prefix="omni_vk_") as tmpdir:
            tmp = Path(tmpdir)
            probe_in = tmp / "probe.png"
            probe_out = tmp / "out.png"
            Image.new("RGB", (8, 8), (0, 0, 0)).save(probe_in, "PNG")
            completed = subprocess.run(
                [
                    str(exe),
                    "-i", str(probe_in),
                    "-o", str(probe_out),
                    "-n", model_name,
                    "-s", str(scale),
                    "-m", str(models_dir),
                    "-f", "png",
                ],
                capture_output=True,
                text=True,
                timeout=15,
                cwd=str(exe.parent),
                **_subprocess_window_kwargs(),
            )
        return parse_vulkan_gpus(f"{completed.stderr or ''}\n{completed.stdout or ''}")
    except (subprocess.SubprocessError, OSError):
        return []


def _probe_vulkaninfo_gpus() -> list[dict]:
    vulkaninfo_bin = shutil.which("vulkaninfo")
    if not vulkaninfo_bin:
        return []
    try:
        completed = subprocess.run(
            [vulkaninfo_bin, "--summary"],
            capture_output=True,
            text=True,
            timeout=10,
            **_subprocess_window_kwargs(),
        )
        return parse_vulkaninfo_summary(f"{completed.stdout or ''}\n{completed.stderr or ''}")
    except (subprocess.SubprocessError, OSError):
        return []


@functools.lru_cache(maxsize=8)
def _detect_vulkan_gpus_cached(exe_key: str) -> tuple[dict, ...]:
    if exe_key:
        gpus = _probe_realesrgan_gpus(Path(exe_key))
        if gpus:
            return tuple(gpus)
    gpus = _probe_vulkaninfo_gpus()
    return tuple(gpus)


def detect_vulkan_gpus(exe_path: "Path | str | None") -> list[dict]:
    """Deteksi daftar perangkat GPU Vulkan yang tersedia (di-cache per path executable)."""
    exe_key = str(Path(exe_path)) if exe_path else ""
    return [dict(g) for g in _detect_vulkan_gpus_cached(exe_key)]


detect_vulkan_gpus.cache_clear = _detect_vulkan_gpus_cached.cache_clear


# =========================================================
# Mencari program & model
# =========================================================

def _exe_name() -> str:
    return "realesrgan-ncnn-vulkan.exe" if os.name == "nt" else "realesrgan-ncnn-vulkan"


def _search_dir(folder: Path):
    direct = folder / _exe_name()
    if direct.is_file():
        return direct
    for found in sorted(folder.rglob(_exe_name())):
        if found.is_file():
            return found
    return None


def find_executable(configured: str, base_dir) -> "Path | None":
    base_dir = Path(base_dir)
    if configured:
        path = Path(configured)
        if not path.is_absolute():
            path = base_dir / path
        if path.is_file():
            return path
        if path.is_dir():
            found = _search_dir(path)
            if found:
                return found

    tools_dir = base_dir / "tools" / "realesrgan-ncnn-vulkan"
    if tools_dir.is_dir():
        found = _search_dir(tools_dir)
        if found:
            return found

    on_path = shutil.which("realesrgan-ncnn-vulkan")
    return Path(on_path) if on_path else None


def get_runner(config) -> "Runner | None":
    exe = find_executable(config.get("REALESRGAN_PATH", ""), config["BASE_DIR"])
    if exe is None:
        return None

    raw_gpu = str(config.get("UPSCALE_GPU_ID", "") or "").strip()
    gpus = detect_vulkan_gpus(exe)
    if not raw_gpu or raw_gpu.lower() == "auto":
        best = select_best_gpu(gpus)
        if best is not None:
            gpu_id = str(best["id"])
            gpu_name = best["name"]
            logger.info("Upscale Vulkan GPU auto-selected: [%s] %s", gpu_id, gpu_name)
        else:
            gpu_id = ""
            gpu_name = ""
    else:
        gpu_id = raw_gpu
        matched = next((g for g in gpus if str(g["id"]) == raw_gpu), None)
        gpu_name = matched["name"] if matched else ""
        logger.info("Upscale Vulkan GPU configured: [%s] %s", gpu_id, gpu_name or "explicit")

    return Runner(
        exe=exe,
        tile=int(config.get("UPSCALE_TILE_SIZE", 128)),
        gpu_id=gpu_id,
        timeout=int(config.get("UPSCALE_TIMEOUT_SECONDS", 900)),
        gpu_name=gpu_name,
    )


def available_models(runner: "Runner | None") -> list:
    """Daftar (nama, label) model yang file-nya benar-benar ada di folder models/."""
    if runner is None:
        return []
    models = []
    for name, (label, files) in KNOWN_MODELS.items():
        if all((runner.models_dir / f"{f}.param").is_file()
               and (runner.models_dir / f"{f}.bin").is_file() for f in files):
            models.append((name, label))
    return models


SETUP_HINT = (
    "Real-ESRGAN belum terpasang. Jalankan `python setup_realesrgan.py` di folder project, "
    "atau atur REALESRGAN_PATH di file .env."
)


# =========================================================
# Menjalankan Real-ESRGAN
# =========================================================

def run_realesrgan(
    runner: Runner,
    input_path: Path,
    output_path: Path,
    model: str,
    scale: int,
    output_format: str = "png",
) -> None:
    """Jalankan program untuk satu gambar. Melempar UpscaleError bila gagal."""
    output_path.unlink(missing_ok=True)  # buang sisa hasil lama
    fmt = output_format if output_format in OUTPUT_FORMATS else "png"

    cmd = [
        str(runner.exe),
        "-i", str(input_path),
        "-o", str(output_path),
        "-n", model,
        "-s", str(scale),
        "-t", str(runner.tile),
        "-m", str(runner.models_dir),   # absolut, jadi tidak tergantung folder kerja
        "-f", fmt,
    ]
    if runner.gpu_id:
        cmd += ["-g", runner.gpu_id]
        logger.info("Running Real-ESRGAN on GPU [%s] %s", runner.gpu_id, runner.gpu_name or "configured")

    try:
        completed = subprocess.run(
            cmd, capture_output=True, text=True, timeout=runner.timeout,
            cwd=str(runner.exe.parent), **_subprocess_window_kwargs(),
        )
    except subprocess.TimeoutExpired:
        output_path.unlink(missing_ok=True)
        raise UpscaleError(f"Proses melebihi batas waktu {runner.timeout} detik.")
    except OSError as exc:
        raise UpscaleError(f"Real-ESRGAN tidak bisa dijalankan: {exc}")

    # Kode exit tidak bisa dipercaya: periksa file hasilnya
    if completed.returncode != 0 or not output_path.exists() or output_path.stat().st_size == 0:
        output_path.unlink(missing_ok=True)
        raise UpscaleError(_explain_failure(completed))


def _explain_failure(completed) -> str:
    text = f"{completed.stderr or ''}\n{completed.stdout or ''}".replace("\r", "\n")
    detail = ""
    for line in reversed([ln.strip() for ln in text.split("\n") if ln.strip()]):
        low = line.lower()
        if any(word in low for word in ("fail", "error", "invalid", "cannot", "not found")):
            detail = line[:160]
            break
    message = "Real-ESRGAN gagal memproses gambar. Pastikan driver GPU (Vulkan) terpasang dan VRAM cukup."
    return f"{message} ({detail})" if detail else message


def _save_upscaled_output(upscaled: Image.Image, out_path: Path, target_format: str,
                          quality: int, icc_profile) -> None:
    prepared = image_service.prepare_image(upscaled, target_format)
    if target_format == "PNG":
        # Hindari PNG optimize=True / compress_level=9 yang sangat lambat di CPU pada output 4x besar.
        icc = {"icc_profile": icc_profile} if icc_profile else {}
        prepared.save(out_path, "PNG", compress_level=1, **icc)
    else:
        image_service.save_image(prepared, out_path, target_format, quality, icc_profile)


# =========================================================
# Proses satu gambar
# =========================================================

def upscale_image(path, output_dir, original_name: str, options: UpscaleOptions,
                  runner: Runner, work_dir, max_input_px: int, max_output_px: int) -> dict:
    """Upscale satu gambar. Tidak melempar error, hasilnya berupa dict."""
    path, output_dir, work_dir = Path(path), Path(output_dir), Path(work_dir)
    result = {"name": original_name, "status": "failed", "error": None}
    input_png: Path | None = None
    raw_out: Path | None = None

    try:
        work_dir.mkdir(parents=True, exist_ok=True)
        original_size = path.stat().st_size

        with Image.open(path) as source:
            width, height = source.size
            if width * height > max_input_px:
                raise UpscaleError(
                    f"Gambar terlalu besar ({_format_pixels(width * height)}). "
                    f"Maksimal {_format_pixels(max_input_px)} untuk upscale; perkecil dulu gambarnya."
                )
            icc_profile = source.info.get("icc_profile")
            img = ImageOps.exif_transpose(source)
            img.load()

        width, height = img.size
        scale = options.scale
        target = (width * scale, height * scale)
        if target[0] * target[1] > max_output_px:
            raise UpscaleError(
                f"Hasil akan terlalu besar ({_format_pixels(target[0] * target[1])}, "
                f"maksimal {_format_pixels(max_output_px)}). Pilih skala lebih kecil."
            )
        if options.output_format == "webp" and max(target) > WEBP_MAX_SIDE:
            raise UpscaleError(
                f"WebP maksimal {WEBP_MAX_SIDE}px per sisi (hasil {target[0]}x{target[1]}). "
                "Pilih JPG atau PNG."
            )

        # Normalisasi: RGB(A) tanpa mode aneh. Alpha dipisah karena Real-ESRGAN hanya memproses RGB.
        alpha = None
        if image_service.has_alpha(img):
            rgba = img.convert("RGBA")
            alpha = rgba.getchannel("A")
            rgb = rgba.convert("RGB")
        else:
            rgb = img.convert("RGB")

        input_png = work_dir / f"{path.stem}_in.png"
        rgb.save(input_png, "PNG", compress_level=1)
        del img, rgb

        target_format = _FORMAT_BY_CHOICE[options.output_format]
        out_name = f"{path.stem}_x{scale}{_EXT_BY_CHOICE[options.output_format]}"
        out_path = output_dir / out_name
        needs_reencode = (
            alpha is not None
            or bool(icc_profile)
            or (options.output_format in ("jpg", "webp") and options.quality != 95)
        )

        if not needs_reencode:
            run_realesrgan(
                runner, input_png, out_path, options.model, scale,
                output_format=options.output_format,
            )
            with Image.open(out_path) as upscaled_file:
                if upscaled_file.size != target:
                    upscaled_file.load()
                    upscaled = upscaled_file.convert("RGB").resize(target, Image.LANCZOS)
                    _save_upscaled_output(upscaled, out_path, target_format, options.quality, icc_profile)
                    thumb = image_service.save_thumbnail(upscaled, output_dir, path.stem)
                else:
                    if target_format == "JPEG":
                        upscaled_file.draft("RGB", (image_service.THUMB_SIZE, image_service.THUMB_SIZE))
                    thumb = image_service.save_thumbnail(upscaled_file, output_dir, path.stem)
        else:
            raw_out = work_dir / f"{path.stem}_out.png"
            run_realesrgan(runner, input_png, raw_out, options.model, scale, output_format="png")

            with Image.open(raw_out) as upscaled_file:
                upscaled_file.load()
                upscaled = upscaled_file.convert("RGB")

            if upscaled.size != target:   # pengaman bila program mengeluarkan ukuran lain
                upscaled = upscaled.resize(target, Image.LANCZOS)
            if alpha is not None:
                upscaled.putalpha(alpha.resize(target, Image.LANCZOS))

            _save_upscaled_output(upscaled, out_path, target_format, options.quality, icc_profile)
            thumb = image_service.save_thumbnail(upscaled, output_dir, path.stem)

        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": _EXT_BY_CHOICE[options.output_format].lstrip(".").upper(),
            "info": f"{width}\u00d7{height} \u2192 {target[0]}\u00d7{target[1]} px ({scale}x)",
            "thumb": thumb,
        })
    except UpscaleError as exc:
        result["error"] = str(exc)
    except MemoryError:
        result["error"] = "Memori tidak cukup untuk memproses gambar ini."
    except Exception as exc:  # noqa: BLE001 - satu file gagal tidak boleh menghentikan yang lain
        result["error"] = image_service._friendly_error(exc)
    finally:
        if input_png is not None:
            input_png.unlink(missing_ok=True)
        if raw_out is not None:
            raw_out.unlink(missing_ok=True)

    return result
