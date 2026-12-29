"""
Layanan Data Formatter & Converter + Image <-> Base64.

Keamanan:
  - YAML: hanya menggunakan yaml.safe_load (tidak pernah yaml.load).
  - XML: hanya menggunakan defusedxml.ElementTree.fromstring (anti XXE & Billion Laughs).
  - Base64 -> Image: batas ukuran ketat + validasi magic bytes is_image_file().
"""
import base64
import binascii
import csv
import io
import json
import re
from pathlib import Path
from xml.etree import ElementTree as StdET

import defusedxml.ElementTree as SafeET
import pillow_heif
import yaml
from defusedxml.common import DefusedXmlException
from PIL import Image

from ..utils.validators import is_image_file

pillow_heif.register_heif_opener()

MAX_TEXT_BYTES = 5 * 1024 * 1024        # 5 MB
MAX_BASE64_DECODED_BYTES = 20 * 1024 * 1024  # 20 MB

ALLOWED_DATA_EXTS = {".json", ".csv", ".yaml", ".yml", ".xml", ".txt"}
INPUT_FORMATS = {"auto", "json", "csv", "yaml", "xml"}
OUTPUT_FORMATS = {"json", "csv", "yaml", "xml"}
DATA_ACTIONS = {"beautify", "minify", "convert", "validate"}
INDENT_CHOICES = {"2": 2, "4": 4, "tab": "\t"}

_DATA_URI_RE = re.compile(r"^data:([a-zA-Z0-9.+/-]+);base64,(.+)$", re.S)
_XML_TAG_BAD_RE = re.compile(r"[^A-Za-z0-9_.-]+")

_MIME_BY_PILLOW = {
    "PNG": ("image/png", ".png"),
    "JPEG": ("image/jpeg", ".jpg"),
    "WEBP": ("image/webp", ".webp"),
    "BMP": ("image/bmp", ".bmp"),
    "GIF": ("image/gif", ".gif"),
    "HEIF": ("image/heic", ".heic"),
}


class DataError(Exception):
    def __init__(self, message: str, status_code: int = 400, code: str = "invalid_data"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def detect_format(raw_text: str, filename_hint: str = "") -> str:
    ext = Path(filename_hint).suffix.lower() if filename_hint else ""
    if ext == ".json":
        return "json"
    if ext in (".yaml", ".yml"):
        return "yaml"
    if ext == ".xml":
        return "xml"
    if ext == ".csv":
        return "csv"

    stripped = raw_text.lstrip()
    if not stripped:
        return "json"
    if stripped.startswith(("{", "[")):
        return "json"
    if stripped.startswith("<"):
        return "xml"
    first_line = stripped.splitlines()[0]
    if "," in first_line and "\n" in stripped and not first_line.strip().startswith(("-", "#")) and ":" not in first_line:
        return "csv"
    return "yaml"


def _xml_element_to_obj(elem):
    children = list(elem)
    text = (elem.text or "").strip()
    if not children and not elem.attrib:
        return text

    result = {}
    for k, v in elem.attrib.items():
        result[f"@{k}"] = v

    if children:
        grouped: dict[str, list] = {}
        for child in children:
            grouped.setdefault(child.tag, []).append(_xml_element_to_obj(child))
        for tag, vals in grouped.items():
            result[tag] = vals[0] if len(vals) == 1 else vals

    if text:
        result["#text"] = text
    return result


def parse_data(raw_text: str, fmt: str):
    if fmt == "json":
        try:
            return json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise DataError(f"JSON syntax error at line {exc.lineno}, column {exc.colno}: {exc.msg}", 400, "syntax_error")

    if fmt == "yaml":
        try:
            return yaml.safe_load(raw_text)
        except yaml.YAMLError as exc:
            mark = getattr(exc, "problem_mark", None)
            if mark is not None:
                raise DataError(
                    f"YAML syntax error at line {mark.line + 1}, column {mark.column + 1}.",
                    400,
                    "syntax_error",
                )
            raise DataError("YAML syntax error: unable to parse input.", 400, "syntax_error")

    if fmt == "xml":
        try:
            root = SafeET.fromstring(raw_text)
            return {root.tag: _xml_element_to_obj(root)}
        except DefusedXmlException:
            raise DataError(
                "Unsafe XML rejected (DTD, external entities, or entity expansion is not allowed).",
                400,
                "unsafe_xml",
            )
        except StdET.ParseError as exc:
            pos = getattr(exc, "position", None)
            if pos:
                raise DataError(f"XML syntax error at line {pos[0]}, column {pos[1]}.", 400, "syntax_error")
            raise DataError("XML syntax error: unable to parse input.", 400, "syntax_error")

    if fmt == "csv":
        try:
            reader = csv.DictReader(io.StringIO(raw_text))
            if not reader.fieldnames:
                raise DataError("CSV input requires a header row.", 400, "syntax_error")
            return [dict(row) for row in reader]
        except csv.Error as exc:
            raise DataError(f"CSV parsing error: {exc}", 400, "syntax_error")

    raise DataError("Unsupported input format.", 400, "invalid_format")


def _flatten_dict(obj: dict, prefix: str = "") -> dict:
    flat = {}
    for key, val in obj.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(val, dict):
            if val:
                flat.update(_flatten_dict(val, full_key))
            else:
                flat[full_key] = ""
        elif isinstance(val, list):
            if all(not isinstance(item, (dict, list)) for item in val):
                flat[full_key] = "; ".join("" if item is None else str(item) for item in val)
            else:
                flat[full_key] = json.dumps(val, ensure_ascii=False)
        elif val is None:
            flat[full_key] = ""
        else:
            flat[full_key] = val
    return flat


def _to_csv_string(data) -> str:
    rows_src = None
    if isinstance(data, list):
        if not data:
            return ""
        if all(isinstance(item, dict) for item in data):
            rows_src = data
    elif isinstance(data, dict):
        # Support XML wrapper dicts like {"root": {"item": [...]}}
        if len(data) == 1:
            sole_val = next(iter(data.values()))
            if isinstance(sole_val, list) and sole_val and all(isinstance(i, dict) for i in sole_val):
                rows_src = sole_val
            elif isinstance(sole_val, dict) and len(sole_val) == 1:
                inner = next(iter(sole_val.values()))
                if isinstance(inner, list) and inner and all(isinstance(i, dict) for i in inner):
                    rows_src = inner
        if rows_src is None:
            rows_src = [data]

    if rows_src is None:
        raise DataError(
            "Input structure is not tabular. CSV conversion requires an object or a list of objects.",
            400,
            "non_tabular",
        )

    flat_rows = [_flatten_dict(r) for r in rows_src]
    fieldnames = []
    seen = set()
    for r in flat_rows:
        for k in r.keys():
            if k not in seen:
                seen.add(k)
                fieldnames.append(k)

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(flat_rows)
    return buf.getvalue()


def _safe_xml_tag(raw: str, fallback: str = "item") -> str:
    cleaned = _XML_TAG_BAD_RE.sub("_", str(raw or "").strip()).strip("_.-")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"{fallback}_{cleaned}" if cleaned else fallback
    return cleaned[:64]


def _append_xml(parent: StdET.Element, value) -> None:
    if isinstance(value, dict):
        text_val = None
        for k, v in value.items():
            if k == "#text":
                text_val = "" if v is None else str(v)
            elif str(k).startswith("@"):
                attr_name = _safe_xml_tag(str(k)[1:], "attr")
                parent.set(attr_name, "" if v is None else str(v))
            elif isinstance(v, list):
                tag = _safe_xml_tag(k)
                for item in v:
                    child = StdET.SubElement(parent, tag)
                    _append_xml(child, item)
            else:
                child = StdET.SubElement(parent, _safe_xml_tag(k))
                _append_xml(child, v)
        if text_val is not None:
            parent.text = text_val
    elif isinstance(value, list):
        for item in value:
            child = StdET.SubElement(parent, "item")
            _append_xml(child, item)
    elif value is not None:
        parent.text = str(value)


def _to_xml_string(data, indent_val, minify: bool = False) -> str:
    if isinstance(data, dict) and len(data) == 1:
        root_key, root_val = next(iter(data.items()))
        root = StdET.Element(_safe_xml_tag(root_key, "root"))
        _append_xml(root, root_val)
    else:
        root = StdET.Element("root")
        _append_xml(root, data)

    if not minify:
        space = "\t" if indent_val == "\t" else " " * int(indent_val)
        StdET.indent(root, space=space)

    return '<?xml version="1.0" encoding="UTF-8"?>\n' + StdET.tostring(root, encoding="unicode")


def serialize_data(data, fmt: str, indent_choice: str = "2", minify: bool = False) -> str:
    indent_val = INDENT_CHOICES.get(str(indent_choice), 2)

    if fmt == "json":
        if minify:
            return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        return json.dumps(data, ensure_ascii=False, indent=indent_val)

    if fmt == "yaml":
        return yaml.safe_dump(
            data,
            allow_unicode=True,
            sort_keys=False,
            indent=4 if indent_val == 4 else 2,
            default_flow_style=bool(minify),
        )

    if fmt == "csv":
        return _to_csv_string(data)

    if fmt == "xml":
        return _to_xml_string(data, indent_val, minify=minify)

    raise DataError("Unsupported output format.", 400, "invalid_format")


def process_structured_data(
    raw_text: str,
    input_format: str = "auto",
    output_format: str = "json",
    action: str = "beautify",
    indent: str = "2",
    filename_hint: str = "",
) -> dict:
    if raw_text is None:
        raw_text = ""
    raw_bytes = raw_text.encode("utf-8")
    if not raw_text.strip():
        raise DataError("Input data is empty.", 400, "empty_input")
    if len(raw_bytes) > MAX_TEXT_BYTES:
        raise DataError("Input exceeds the 5 MB text limit.", 400, "payload_too_large")

    in_fmt = (input_format or "auto").lower()
    if in_fmt not in INPUT_FORMATS:
        raise DataError("Invalid input format.", 400, "invalid_format")
    if in_fmt == "auto":
        in_fmt = detect_format(raw_text, filename_hint)

    out_fmt = (output_format or in_fmt).lower()
    if out_fmt not in OUTPUT_FORMATS:
        raise DataError("Invalid output format.", 400, "invalid_format")

    act = (action or "beautify").lower()
    if act not in DATA_ACTIONS:
        raise DataError("Invalid action.", 400, "invalid_action")

    parsed = parse_data(raw_text, in_fmt)

    if act == "validate":
        summary = f"Valid {in_fmt.upper()}"
        if isinstance(parsed, list):
            summary += f" ({len(parsed)} item{'s' if len(parsed) != 1 else ''})"
        elif isinstance(parsed, dict):
            summary += f" ({len(parsed)} top-level key{'s' if len(parsed) != 1 else ''})"
        output_text = serialize_data(parsed, in_fmt, indent_choice=indent, minify=False)
        target_fmt = in_fmt
    elif act == "minify":
        target_fmt = in_fmt
        output_text = serialize_data(parsed, target_fmt, indent_choice=indent, minify=True)
        summary = f"Minified {target_fmt.upper()}"
    elif act == "beautify":
        target_fmt = in_fmt
        output_text = serialize_data(parsed, target_fmt, indent_choice=indent, minify=False)
        summary = f"Beautified {target_fmt.upper()}"
    else:
        target_fmt = out_fmt
        output_text = serialize_data(parsed, target_fmt, indent_choice=indent, minify=False)
        summary = f"Converted {in_fmt.upper()} → {target_fmt.upper()}"

    out_bytes = len(output_text.encode("utf-8"))
    out_lines = len(output_text.splitlines()) if output_text else 0
    return {
        "status": "ok",
        "detected_format": in_fmt,
        "output_format": target_fmt,
        "summary": summary,
        "output": output_text,
        "stats": {
            "chars": len(output_text),
            "lines": out_lines,
            "bytes": out_bytes,
            "input_bytes": len(raw_bytes),
        },
    }


def image_to_base64(path, original_name: str) -> dict:
    path = Path(path)
    raw = path.read_bytes()
    with Image.open(path) as img:
        fmt = (img.format or "PNG").upper()
        width, height = img.size

    mime, _ext = _MIME_BY_PILLOW.get(fmt, ("image/png", ".png"))
    b64 = base64.b64encode(raw).decode("ascii")
    data_uri = f"data:{mime};base64,{b64}"

    return {
        "status": "ok",
        "direction": "encode",
        "name": original_name,
        "mime": mime,
        "dimensions": f"{width}×{height}",
        "bytes": len(raw),
        "base64_length": len(b64),
        "base64": b64,
        "data_uri": data_uri,
        "html_img": f'<img src="{data_uri}" alt="{original_name}">',
        "css_bg": f'background-image: url("{data_uri}");',
    }


def base64_to_image(raw_input: str, output_dir: Path) -> dict:
    cleaned = (raw_input or "").strip()
    if not cleaned:
        raise DataError("Paste a Base64 string or Data URI first.", 400, "empty_input")

    m = _DATA_URI_RE.match(cleaned)
    b64_payload = m.group(2) if m else cleaned
    b64_compact = re.sub(r"\s+", "", b64_payload)

    # Approximate decoded size before allocating memory
    if (len(b64_compact) * 3) // 4 > MAX_BASE64_DECODED_BYTES:
        raise DataError("Decoded image exceeds the 20 MB limit.", 400, "payload_too_large")

    try:
        decoded = base64.b64decode(b64_compact, validate=True)
    except (binascii.Error, ValueError):
        raise DataError("Invalid Base64 encoding.", 400, "invalid_base64")

    if not decoded or len(decoded) > MAX_BASE64_DECODED_BYTES:
        raise DataError("Decoded payload is empty or exceeds 20 MB.", 400, "invalid_base64")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = output_dir / "_decode_tmp.bin"
    tmp_path.write_bytes(decoded)

    if not is_image_file(tmp_path):
        tmp_path.unlink(missing_ok=True)
        raise DataError("Decoded data is not a valid image file.", 400, "invalid_image")

    with Image.open(tmp_path) as img:
        fmt = (img.format or "PNG").upper()
        width, height = img.size

    mime, ext = _MIME_BY_PILLOW.get(fmt, ("image/png", ".png"))
    out_name = f"decoded_image{ext}"
    out_path = output_dir / out_name
    tmp_path.replace(out_path)

    return {
        "output": out_name,
        "mime": mime,
        "width": width,
        "height": height,
        "dimensions": f"{width}×{height}",
        "bytes": out_path.stat().st_size,
    }
