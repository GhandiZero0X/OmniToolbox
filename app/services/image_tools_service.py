"""
Layanan alat tambahan Image Suite OmniToolbox:
  1. Batch Resize & Crop Preset (pixels, percent, aspect ratio, Indonesian Pas Foto 300 DPI)
  2. EXIF & Metadata Inspector / Stripper
  3. Image Watermark Adder (text with font fallback chain & logo overlay, 9-grid + tile)
  4. Favicon & App Icon Generator (multi-res ICO, PNGs, site.webmanifest, HTML snippet, ZIP)
"""
import io
import json
import logging
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

import pillow_heif
from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps
from PIL.ExifTags import GPSTAGS, IFD, TAGS

from . import image_service

pillow_heif.register_heif_opener()

logger = logging.getLogger("omnitoolbox.image_tools")

MAX_INPUT_MP = 50.0
MAX_INPUT_PIXELS = int(MAX_INPUT_MP * 1_000_000)
MIN_DIM = 16
MAX_DIM = 8000

RESIZE_MODES = {"pixels", "percent", "preset"}
RESIZE_FIT_MODES = {"cover", "contain", "stretch"}
RESIZE_OUTPUT_FORMATS = {"keep", "jpg", "png", "webp"}

# Preset dimensi (label, width, height, kategori)
RESIZE_PRESETS = {
    "1:1": ("1:1 Square (1080×1080)", 1080, 1080),
    "4:5": ("4:5 IG Portrait (1080×1350)", 1080, 1350),
    "16:9": ("16:9 Widescreen (1920×1080)", 1920, 1080),
    "9:16": ("9:16 Story / Reels (1080×1920)", 1080, 1920),
    "pas_2x3": ("Pas Foto 2×3 cm · 300 DPI (236×354)", 236, 354),
    "pas_3x4": ("Pas Foto 3×4 cm · 300 DPI (354×472)", 354, 472),
    "pas_4x6": ("Pas Foto 4×6 cm · 300 DPI (472×709)", 472, 709),
}

WATERMARK_MODES = {"text", "logo"}
WATERMARK_POSITIONS = {
    "top-left", "top-center", "top-right",
    "middle-left", "center", "middle-right",
    "bottom-left", "bottom-center", "bottom-right",
    "tile",
}
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\calibrib.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]

FAVICON_SIZES = [16, 32, 48]
FAVICON_FIT_MODES = {"cover", "contain"}
FAVICON_BG_MODES = {"transparent", "color"}


def sanitize_hex_color(raw: str, default: str = "#ffffff") -> str:
    val = (raw or "").strip()
    return val.lower() if _HEX_COLOR_RE.fullmatch(val) else default


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    safe = sanitize_hex_color(hex_color, "#ffffff")
    return ImageColor.getrgb(safe)


def _check_pixel_cap(img: Image.Image) -> None:
    w, h = img.size
    if w * h > MAX_INPUT_PIXELS:
        raise ValueError(f"Resolusi gambar melebihi batas {int(MAX_INPUT_MP)} megapiksel.")


def _load_font(size_px: int) -> ImageFont.ImageFont:
    px = max(8, min(400, int(size_px)))
    for candidate in _FONT_CANDIDATES:
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size=px)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=px)
    except TypeError:
        return ImageFont.load_default()


def _resolve_output_choice(source_format: str | None, choice: str) -> tuple[str, str]:
    """Return (Pillow format name, extension)."""
    ext_map = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "HEIF": ".heic"}
    choice_map = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP"}
    if choice in choice_map:
        fmt = choice_map[choice]
        return fmt, ext_map[fmt]
    if source_format in ext_map:
        return source_format, ext_map[source_format]
    return "JPEG", ".jpg"


# =========================================================
# 1. BATCH RESIZE & CROP PRESET
# =========================================================

@dataclass
class ResizeOptions:
    mode: str = "pixels"
    width: int | None = None
    height: int | None = None
    keep_aspect: bool = True
    percent: int = 50
    preset: str = "1:1"
    fit: str = "cover"
    bg_color: str = "#ffffff"
    output_format: str = "keep"
    quality: int = 90


def _compute_target_size(src_w: int, src_h: int, opts: ResizeOptions) -> tuple[int, int]:
    if opts.mode == "percent":
        pct = max(10, min(200, int(opts.percent)))
        tw = max(MIN_DIM, min(MAX_DIM, round(src_w * pct / 100)))
        th = max(MIN_DIM, min(MAX_DIM, round(src_h * pct / 100)))
        return tw, th

    if opts.mode == "preset":
        _, pw, ph = RESIZE_PRESETS.get(opts.preset, RESIZE_PRESETS["1:1"])
        return pw, ph

    # mode == "pixels"
    w = max(MIN_DIM, min(MAX_DIM, int(opts.width))) if opts.width else None
    h = max(MIN_DIM, min(MAX_DIM, int(opts.height))) if opts.height else None

    if w is None and h is None:
        return min(src_w, MAX_DIM), min(src_h, MAX_DIM)

    if opts.keep_aspect:
        if w is not None and h is None:
            th = max(MIN_DIM, min(MAX_DIM, round(src_h * (w / src_w))))
            return w, th
        if h is not None and w is None:
            tw = max(MIN_DIM, min(MAX_DIM, round(src_w * (h / src_h))))
            return tw, h
        # Both given with keep_aspect=True: fit inside box if stretch not requested
        if opts.fit == "stretch":
            return w, h
        return w, h

    return w or src_w, h or src_h


def _apply_resize(img: Image.Image, target_w: int, target_h: int, opts: ResizeOptions) -> Image.Image:
    if opts.mode == "percent" or opts.fit == "stretch" or (opts.mode == "pixels" and opts.keep_aspect and not (opts.width and opts.height)):
        return img.resize((target_w, target_h), Image.Resampling.LANCZOS)

    if opts.fit == "contain":
        has_alpha = image_service.has_alpha(img)
        if opts.output_format == "png" and has_alpha:
            canvas = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
            fg = img.convert("RGBA")
        else:
            bg = _hex_to_rgb(opts.bg_color)
            canvas = Image.new("RGB", (target_w, target_h), bg)
            fg = img.convert("RGBA") if has_alpha else img.convert("RGB")
        fg.thumbnail((target_w, target_h), Image.Resampling.LANCZOS)
        offset = ((target_w - fg.width) // 2, (target_h - fg.height) // 2)
        if fg.mode == "RGBA":
            canvas.paste(fg, offset, mask=fg.getchannel("A"))
        else:
            canvas.paste(fg, offset)
        return canvas

    # Default: cover (center-crop)
    return ImageOps.fit(
        img,
        (target_w, target_h),
        method=Image.Resampling.LANCZOS,
        centering=(0.5, 0.5),
    )


def resize_image(path, output_dir, original_name: str, opts: ResizeOptions) -> dict:
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}

    try:
        original_size = path.stat().st_size
        with Image.open(path) as source:
            source_format = source.format
            icc_profile = source.info.get("icc_profile")
            _check_pixel_cap(source)
            img = ImageOps.exif_transpose(source)
            img.load()

        src_w, src_h = img.size
        target_w, target_h = _compute_target_size(src_w, src_h, opts)
        resized = _apply_resize(img, target_w, target_h, opts)

        target_format, ext = _resolve_output_choice(source_format, opts.output_format)
        out_name = f"{path.stem}_{target_w}x{target_h}{ext}"
        out_path = output_dir / out_name

        prepared = image_service.prepare_image(resized, target_format)
        eff_quality = 100 if target_format == "PNG" else image_service.clamp_quality(opts.quality, 90)
        image_service.save_image(prepared, out_path, target_format, eff_quality, icc_profile)

        thumb_name = image_service.save_thumbnail(prepared.copy(), output_dir, path.stem)
        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": f"{target_w}×{target_h}",
            "info": f"{src_w}×{src_h} → {target_w}×{target_h} · {ext.lstrip('.').upper()}",
            "thumb": thumb_name,
        })
    except ValueError as exc:
        result["error"] = str(exc)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gagal resize gambar '%s': %s", original_name, exc)
        result["error"] = "Gagal mengubah ukuran gambar."

    return result


def resize_images(entries, output_dir, opts: ResizeOptions, max_workers: int = 4) -> list:
    results = [None] * len(entries)
    if not entries:
        return results
    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
        futs = {
            executor.submit(resize_image, e["path"], output_dir, e["original_name"], opts): i
            for i, e in enumerate(entries)
        }
        for fut in as_completed(futs):
            results[futs[fut]] = fut.result()
    return results


# =========================================================
# 2. EXIF & METADATA INSPECTOR / STRIPPER
# =========================================================

def _safe_str(val, max_len: int = 120) -> str:
    if val is None:
        return ""
    if isinstance(val, bytes):
        text = val.decode("utf-8", errors="replace")
    else:
        text = str(val)
    text = "".join(ch if (ch >= " " or ch == "\t") else " " for ch in text).strip()
    return text[:max_len]


def _rational_to_float(val) -> float | None:
    try:
        if isinstance(val, tuple) and len(val) == 2:
            denom = float(val[1])
            return None if denom == 0 else float(val[0]) / denom
        return float(val)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _dms_to_decimal(dms, ref: str) -> float | None:
    if not dms or len(dms) != 3:
        return None
    d = _rational_to_float(dms[0])
    m = _rational_to_float(dms[1])
    s = _rational_to_float(dms[2])
    if d is None or m is None or s is None:
        return None
    dec = d + (m / 60.0) + (s / 3600.0)
    if str(ref).upper() in ("S", "W"):
        dec = -dec
    return round(dec, 6)


def inspect_exif(path, original_name: str) -> dict:
    """Ekstrak metadata EXIF/GPS yang aman dibaca manusia tanpa blob biner."""
    path = Path(path)
    info = {
        "name": original_name,
        "status": "success",
        "format": "",
        "dimensions": "",
        "size_bytes": path.stat().st_size if path.exists() else 0,
        "make": "",
        "model": "",
        "lens": "",
        "exposure": "",
        "f_number": "",
        "iso": "",
        "focal_length": "",
        "capture_date": "",
        "software": "",
        "gps_present": False,
        "gps_lat": None,
        "gps_lon": None,
        "has_icc": False,
        "has_xmp_or_iptc": False,
        "tag_count": 0,
    }

    try:
        with Image.open(path) as img:
            _check_pixel_cap(img)
            info["format"] = _safe_str(img.format or path.suffix.lstrip(".").upper(), 20)
            info["dimensions"] = f"{img.width}×{img.height}"
            info["has_icc"] = bool(img.info.get("icc_profile"))
            info["has_xmp_or_iptc"] = bool(
                img.info.get("xmp")
                or img.info.get("XML:com.adobe.xmp")
                or img.info.get("photoshop")
                or img.info.get("comment")
            )

            exif = img.getexif()
            named: dict[str, object] = {}
            tag_count = len(exif)

            for tag_id, value in exif.items():
                named[TAGS.get(tag_id, str(tag_id))] = value

            # Sub-IFD: Exif (lens, ISO, exposure, focal length, DateTimeOriginal)
            try:
                sub = exif.get_ifd(IFD.Exif)
                if sub:
                    tag_count += len(sub)
                    for tag_id, value in sub.items():
                        named[TAGS.get(tag_id, str(tag_id))] = value
            except Exception:  # noqa: BLE001
                pass

            # Sub-IFD: GPSInfo
            gps_raw = {}
            try:
                gps_ifd = exif.get_ifd(IFD.GPSInfo)
                if gps_ifd:
                    tag_count += len(gps_ifd)
                    for tag_id, value in gps_ifd.items():
                        gps_raw[GPSTAGS.get(tag_id, str(tag_id))] = value
            except Exception:  # noqa: BLE001
                pass

            info["tag_count"] = tag_count
            info["make"] = _safe_str(named.get("Make"))
            info["model"] = _safe_str(named.get("Model"))
            info["lens"] = _safe_str(named.get("LensModel"))
            info["software"] = _safe_str(named.get("Software"))
            info["capture_date"] = _safe_str(named.get("DateTimeOriginal") or named.get("DateTime"))

            exp = _rational_to_float(named.get("ExposureTime"))
            if exp is not None and exp > 0:
                info["exposure"] = f"1/{round(1 / exp)}s" if exp < 1 else f"{exp:.2f}s"

            fnum = _rational_to_float(named.get("FNumber"))
            if fnum is not None and fnum > 0:
                info["f_number"] = f"f/{fnum:.1f}"

            iso_val = named.get("ISOSpeedRatings") or named.get("PhotographicSensitivity")
            if iso_val is not None:
                info["iso"] = _safe_str(iso_val, 16)

            focal = _rational_to_float(named.get("FocalLength"))
            if focal is not None and focal > 0:
                info["focal_length"] = f"{focal:.1f} mm"

            lat = _dms_to_decimal(gps_raw.get("GPSLatitude"), gps_raw.get("GPSLatitudeRef", "N"))
            lon = _dms_to_decimal(gps_raw.get("GPSLongitude"), gps_raw.get("GPSLongitudeRef", "E"))
            if lat is not None and lon is not None:
                info["gps_present"] = True
                info["gps_lat"] = lat
                info["gps_lon"] = lon
            elif gps_raw:
                info["gps_present"] = True
    except ValueError as exc:
        info["status"] = "failed"
        info["error"] = str(exc)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gagal membaca EXIF '%s': %s", original_name, exc)
        info["status"] = "failed"
        info["error"] = "Gagal membaca metadata gambar."

    return info


def strip_exif(path, output_dir, original_name: str, quality: int = 95) -> dict:
    """Hapus seluruh EXIF, GPS, IPTC, XMP, dan komentar dengan menjaga orientasi visual."""
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}

    try:
        original_size = path.stat().st_size
        with Image.open(path) as source:
            source_format = source.format
            _check_pixel_cap(source)
            oriented = ImageOps.exif_transpose(source)
            oriented.load()

        # Rekonstruksi piksel bersih tanpa metadata dict / exif / icc / xmp / comment
        clean_mode = "RGBA" if image_service.has_alpha(oriented) else "RGB"
        converted = oriented.convert(clean_mode)
        clean = Image.frombytes(converted.mode, converted.size, converted.tobytes())

        target_format, ext = _resolve_output_choice(source_format, "keep")
        out_name = f"{path.stem}_clean{ext}"
        out_path = output_dir / out_name

        prepared = image_service.prepare_image(clean, target_format)
        q = image_service.clamp_quality(quality, 95)
        if target_format == "JPEG":
            prepared.save(out_path, "JPEG", quality=q, optimize=True, progressive=True, exif=b"")
        elif target_format == "PNG":
            prepared.save(out_path, "PNG", optimize=True, compress_level=9)
        elif target_format == "WEBP":
            prepared.save(out_path, "WEBP", quality=q, method=6)
        elif target_format == "HEIF":
            prepared.save(out_path, "HEIF", quality=q)

        new_size = out_path.stat().st_size
        saved_pct = round(max((1 - new_size / original_size) * 100, 0.0), 1) if original_size else 0
        thumb_name = image_service.save_thumbnail(prepared.copy(), output_dir, path.stem)
        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": new_size,
            "saved_percent": saved_pct,
            "kept_original": False,
            "badge": "CLEAN",
            "info": f"{clean.width}×{clean.height} · metadata stripped",
            "thumb": thumb_name,
        })
    except ValueError as exc:
        result["error"] = str(exc)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gagal menghapus EXIF '%s': %s", original_name, exc)
        result["error"] = "Gagal membersihkan metadata gambar."

    return result


def strip_exif_many(entries, output_dir, quality: int = 95, max_workers: int = 4) -> list:
    results = [None] * len(entries)
    if not entries:
        return results
    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
        futs = {
            executor.submit(strip_exif, e["path"], output_dir, e["original_name"], quality): i
            for i, e in enumerate(entries)
        }
        for fut in as_completed(futs):
            results[futs[fut]] = fut.result()
    return results


# =========================================================
# 3. IMAGE WATERMARK ADDER (TEXT / LOGO)
# =========================================================

@dataclass
class WatermarkAddOptions:
    mode: str = "text"
    text: str = "© OmniToolbox"
    font_scale: int = 100       # 25..250%
    text_color: str = "#ffffff"
    opacity: int = 60           # 5..100%
    position: str = "bottom-right"
    margin: int = 24            # 0..200 px
    logo_path: Path | None = None
    logo_scale: int = 20        # 5..60% of target image width
    output_format: str = "keep"
    quality: int = 92


def _compute_anchor(img_w: int, img_h: int, stamp_w: int, stamp_h: int, position: str, margin: int) -> tuple[int, int]:
    m = max(0, min(200, int(margin)))
    if position == "top-left":
        return m, m
    if position == "top-center":
        return (img_w - stamp_w) // 2, m
    if position == "top-right":
        return img_w - stamp_w - m, m
    if position == "middle-left":
        return m, (img_h - stamp_h) // 2
    if position == "center":
        return (img_w - stamp_w) // 2, (img_h - stamp_h) // 2
    if position == "middle-right":
        return img_w - stamp_w - m, (img_h - stamp_h) // 2
    if position == "bottom-left":
        return m, img_h - stamp_h - m
    if position == "bottom-center":
        return (img_w - stamp_w) // 2, img_h - stamp_h - m
    return img_w - stamp_w - m, img_h - stamp_h - m


def _render_stamp_image(base_w: int, base_h: int, opts: WatermarkAddOptions) -> Image.Image:
    alpha = round(max(5, min(100, int(opts.opacity))) * 255 / 100)

    if opts.mode == "logo" and opts.logo_path and Path(opts.logo_path).is_file():
        with Image.open(opts.logo_path) as logo_src:
            logo = ImageOps.exif_transpose(logo_src).convert("RGBA")
        scale_pct = max(5, min(60, int(opts.logo_scale))) / 100.0
        target_w = max(16, round(base_w * scale_pct))
        ratio = target_w / max(1, logo.width)
        target_h = max(16, round(logo.height * ratio))
        logo = logo.resize((target_w, target_h), Image.Resampling.LANCZOS)
        a_chan = logo.getchannel("A").point(lambda v: (v * alpha) // 255)
        logo.putalpha(a_chan)
        return logo

    # Text watermark
    text = (opts.text or "").strip()[:120] or "© OmniToolbox"
    base_font_px = max(14, round(min(base_w, base_h) * 0.045 * (max(25, min(250, int(opts.font_scale))) / 100.0)))
    font = _load_font(base_font_px)

    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    bbox = probe.textbbox((0, 0), text, font=font)
    tw = max(1, bbox[2] - bbox[0])
    th = max(1, bbox[3] - bbox[1])
    pad = max(4, base_font_px // 5)

    stamp = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(stamp)
    r, g, b = _hex_to_rgb(opts.text_color)
    # Subtle contrasting shadow for legibility on bright/busy photos
    shadow_alpha = max(0, round(alpha * 0.45))
    draw.text((pad - bbox[0] + 1, pad - bbox[1] + 1), text, font=font, fill=(0, 0, 0, shadow_alpha))
    draw.text((pad - bbox[0], pad - bbox[1]), text, font=font, fill=(r, g, b, alpha))
    return stamp


def _composite_watermark(base: Image.Image, opts: WatermarkAddOptions) -> Image.Image:
    rgba = base.convert("RGBA")
    overlay = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
    stamp = _render_stamp_image(rgba.width, rgba.height, opts)

    if opts.position == "tile":
        rotated = stamp.rotate(30, expand=True, resample=Image.Resampling.BICUBIC)
        step_x = max(rotated.width + max(24, rgba.width // 14), 80)
        step_y = max(rotated.height + max(24, rgba.height // 10), 80)
        for y in range(-rotated.height, rgba.height + rotated.height, step_y):
            for x in range(-rotated.width, rgba.width + rotated.width, step_x):
                overlay.alpha_composite(rotated, (x, y))
    else:
        pos_x, pos_y = _compute_anchor(rgba.width, rgba.height, stamp.width, stamp.height, opts.position, opts.margin)
        overlay.alpha_composite(stamp, (pos_x, pos_y))

    return Image.alpha_composite(rgba, overlay)


def apply_watermark(path, output_dir, original_name: str, opts: WatermarkAddOptions) -> dict:
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}

    try:
        original_size = path.stat().st_size
        with Image.open(path) as source:
            source_format = source.format
            icc_profile = source.info.get("icc_profile")
            _check_pixel_cap(source)
            img = ImageOps.exif_transpose(source)
            img.load()

        had_alpha = image_service.has_alpha(img)
        composited = _composite_watermark(img, opts)

        target_format, ext = _resolve_output_choice(source_format, opts.output_format)
        out_name = f"{path.stem}_watermarked{ext}"
        out_path = output_dir / out_name

        if target_format == "JPEG":
            prepared = image_service.prepare_image(composited, "JPEG")
        elif had_alpha or target_format in ("PNG", "WEBP"):
            prepared = composited
        else:
            prepared = composited.convert("RGB")

        eff_quality = 100 if target_format == "PNG" else image_service.clamp_quality(opts.quality, 92)
        image_service.save_image(prepared, out_path, target_format, eff_quality, icc_profile)

        thumb_name = image_service.save_thumbnail(prepared.copy(), output_dir, path.stem)
        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": "TEXT" if opts.mode == "text" else "LOGO",
            "info": f"{opts.position} · {opts.opacity}%",
            "thumb": thumb_name,
        })
    except ValueError as exc:
        result["error"] = str(exc)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gagal menambahkan watermark '%s': %s", original_name, exc)
        result["error"] = "Gagal menambahkan watermark."

    return result


def apply_watermarks(entries, output_dir, opts: WatermarkAddOptions, max_workers: int = 4) -> list:
    results = [None] * len(entries)
    if not entries:
        return results
    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
        futs = {
            executor.submit(apply_watermark, e["path"], output_dir, e["original_name"], opts): i
            for i, e in enumerate(entries)
        }
        for fut in as_completed(futs):
            results[futs[fut]] = fut.result()
    return results


# =========================================================
# 4. FAVICON & APP ICON GENERATOR
# =========================================================

def _square_icon(img: Image.Image, size: int, fit_mode: str, bg_mode: str, bg_color: str) -> Image.Image:
    if fit_mode == "contain":
        if bg_mode == "transparent":
            canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        else:
            r, g, b = _hex_to_rgb(bg_color)
            canvas = Image.new("RGBA", (size, size), (r, g, b, 255))
        fg = img.convert("RGBA")
        fg.thumbnail((size, size), Image.Resampling.LANCZOS)
        canvas.alpha_composite(fg, ((size - fg.width) // 2, (size - fg.height) // 2))
        return canvas

    # cover: center square crop
    cropped = ImageOps.fit(img.convert("RGBA"), (size, size), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
    if bg_mode == "color":
        r, g, b = _hex_to_rgb(bg_color)
        canvas = Image.new("RGBA", (size, size), (r, g, b, 255))
        canvas.alpha_composite(cropped)
        return canvas
    return cropped


def generate_favicon_pack(
    path,
    output_dir,
    original_name: str,
    fit_mode: str = "cover",
    bg_mode: str = "transparent",
    bg_color: str = "#ffffff",
    app_name: str = "OmniToolbox App",
    theme_color: str = "#2563eb",
) -> dict:
    """Bangun paket lengkap favicon & web manifest dalam satu arsip ZIP."""
    path, output_dir = Path(path), Path(output_dir)
    result = {"name": original_name, "status": "failed", "error": None}

    safe_fit = fit_mode if fit_mode in FAVICON_FIT_MODES else "cover"
    safe_bg = bg_mode if bg_mode in FAVICON_BG_MODES else "transparent"
    safe_bg_color = sanitize_hex_color(bg_color, "#ffffff")
    safe_theme = sanitize_hex_color(theme_color, "#2563eb")
    safe_name = _safe_str(app_name, 60) or "Web App"

    manifest = {
        "name": safe_name,
        "short_name": safe_name[:24],
        "icons": [
            {"src": "/android-chrome-192x192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/android-chrome-512x512.png", "sizes": "512x512", "type": "image/png"},
        ],
        "theme_color": safe_theme,
        "background_color": safe_bg_color if safe_bg == "color" else "#ffffff",
        "display": "standalone",
    }

    snippet = "\n".join([
        '<link rel="icon" href="/favicon.ico" sizes="any">',
        '<link rel="icon" type="image/png" sizes="16x16" href="/favicon-16x16.png">',
        '<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png">',
        '<link rel="icon" type="image/png" sizes="48x48" href="/favicon-48x48.png">',
        '<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">',
        '<link rel="manifest" href="/site.webmanifest">',
        f'<meta name="theme-color" content="{safe_theme}">',
    ])

    try:
        original_size = path.stat().st_size
        with Image.open(path) as source:
            _check_pixel_cap(source)
            src = ImageOps.exif_transpose(source)
            src.load()

        base_512 = _square_icon(src, 512, safe_fit, safe_bg, safe_bg_color)
        icon_192 = base_512.resize((192, 192), Image.Resampling.LANCZOS)
        icon_180 = base_512.resize((180, 180), Image.Resampling.LANCZOS)
        icon_48 = base_512.resize((48, 48), Image.Resampling.LANCZOS)
        icon_32 = base_512.resize((32, 32), Image.Resampling.LANCZOS)
        icon_16 = base_512.resize((16, 16), Image.Resampling.LANCZOS)

        out_name = f"{path.stem}_favicon_pack.zip"
        out_path = output_dir / out_name

        def _png_bytes(im: Image.Image) -> bytes:
            b = io.BytesIO()
            im.save(b, format="PNG", optimize=True)
            return b.getvalue()

        ico_buf = io.BytesIO()
        base_512.save(ico_buf, format="ICO", sizes=[(16, 16), (32, 32), (48, 48)])

        with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("favicon.ico", ico_buf.getvalue())
            zf.writestr("favicon-16x16.png", _png_bytes(icon_16))
            zf.writestr("favicon-32x32.png", _png_bytes(icon_32))
            zf.writestr("favicon-48x48.png", _png_bytes(icon_48))
            zf.writestr("apple-touch-icon.png", _png_bytes(icon_180))
            zf.writestr("android-chrome-192x192.png", _png_bytes(icon_192))
            zf.writestr("android-chrome-512x512.png", _png_bytes(base_512))
            zf.writestr("site.webmanifest", json.dumps(manifest, indent=2))
            zf.writestr("favicon-snippet.html", snippet + "\n")

        result.update({
            "status": "success",
            "output": out_name,
            "original_size": original_size,
            "new_size": out_path.stat().st_size,
            "saved_percent": 0,
            "kept_original": False,
            "badge": "9 FILES",
            "info": "ICO + 5 PNG + manifest + HTML",
            "snippet": snippet,
        })
    except ValueError as exc:
        result["error"] = str(exc)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gagal membuat favicon pack '%s': %s", original_name, exc)
        result["error"] = "Gagal membuat paket favicon."

    return result
