"""
Layanan Bulk File Renamer yang aman (Windows/Linux):
  - Prefix / suffix (sebelum ekstensi)
  - Find & replace dengan dukungan regex (dibatasi panjang & anti catastrophic backtracking)
  - Case transform: keep, lower, upper, title, snake, kebab
  - Penomoran urut zero-padded (prefix/suffix + separator)
  - Mode ekstensi: keep, lower, upper
  - Sanitasi ketat anti path traversal, karakter ilegal Windows, dan resolusi duplikat deterministik.
"""
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

CASE_MODES = {"keep", "lower", "upper", "title", "snake", "kebab"}
NUMBERING_MODES = {"none", "prefix", "suffix"}
EXTENSION_MODES = {"keep", "lower", "upper"}
SEPARATORS = {"_", "-", " "}

MAX_REGEX_LEN = 200
MAX_FILENAME_LEN = 120

_ILLEGAL_WIN_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_NESTED_QUANTIFIER_RE = re.compile(
    r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)\s*[+*?]|\((?:[^()\\]|\\.)*\|\s*(?:[^()\\]|\\.)*\)\s*[+*]|\(\?[^)]*\)\s*[+*]"
)
_DUPLICATE_QUANTIFIER_RE = re.compile(r"[+*]{2,}|\{[0-9,]+\}\s*[+*]|\(\.\+\)\{[2-9]")
_WORD_SPLIT_RE = re.compile(r"[^A-Za-z0-9]+")


class RenameError(Exception):
    def __init__(self, message: str, status_code: int = 400, code: str = "invalid_rule"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


@dataclass
class RenameOptions:
    prefix: str = ""
    suffix: str = ""
    find_text: str = ""
    replace_text: str = ""
    use_regex: bool = False
    case_sensitive: bool = False
    case_mode: str = "keep"
    numbering: str = "none"
    start_num: int = 1
    pad_width: int = 3
    separator: str = "_"
    extension_mode: str = "keep"
    preserve_folders: bool = False


def compile_safe_regex(pattern: str, case_sensitive: bool) -> re.Pattern:
    if len(pattern) > MAX_REGEX_LEN:
        raise RenameError(f"Regex pattern exceeds {MAX_REGEX_LEN} characters.", 400, "invalid_regex")
    if _NESTED_QUANTIFIER_RE.search(pattern) or _DUPLICATE_QUANTIFIER_RE.search(pattern):
        raise RenameError(
            "Unsafe regex pattern rejected (nested or repeated quantifiers can stall matching).",
            400,
            "unsafe_regex",
        )
    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        return re.compile(pattern, flags)
    except re.error as exc:
        raise RenameError(f"Invalid regular expression: {exc}", 400, "invalid_regex")


def _apply_case(stem: str, mode: str) -> str:
    if mode == "lower":
        return stem.lower()
    if mode == "upper":
        return stem.upper()
    if mode == "title":
        return stem.title()
    if mode == "snake":
        words = [w.lower() for w in _WORD_SPLIT_RE.split(stem) if w]
        return "_".join(words) or stem.lower()
    if mode == "kebab":
        words = [w.lower() for w in _WORD_SPLIT_RE.split(stem) if w]
        return "-".join(words) or stem.lower()
    return stem


def _sanitize_component(raw: str, fallback: str = "file") -> str:
    text = (raw or "").replace("\\", "_").replace("/", "_")
    text = _ILLEGAL_WIN_RE.sub("_", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    if not text or text in (".", ".."):
        return fallback
    return text


def _safe_folder_parts(rel_filename: str) -> list[str]:
    norm = (rel_filename or "").replace("\\", "/").lstrip("/")
    raw_parts = PurePosixPath(norm).parts
    if len(raw_parts) <= 1:
        return []
    safe_dirs = []
    for part in raw_parts[:-1]:
        if part in ("", ".", "..") or (len(part) == 2 and part[1] == ":" and part[0].isalpha()):
            continue
        cleaned = _sanitize_component(part, "")
        if cleaned:
            safe_dirs.append(cleaned[:60])
    return safe_dirs


def _extract_basename(rel_filename: str) -> str:
    norm = (rel_filename or "").replace("\\", "/")
    parts = [p for p in PurePosixPath(norm).parts if p not in ("", ".", "..")]
    return parts[-1] if parts else "file"


def _apply_filename_limit(stem: str, ext: str, max_len: int = MAX_FILENAME_LEN) -> tuple[str, str]:
    safe_ext = ext[:20]
    max_stem = max(8, max_len - len(safe_ext))
    safe_stem = (stem or "file").strip(" .")
    if not safe_stem:
        safe_stem = "file"
    return safe_stem[:max_stem].rstrip(" .") or "file", safe_ext


def _dedupe_arcname(rel_dir: list[str], stem: str, ext: str, used_keys: set[str]) -> str:
    candidate_stem = stem
    counter = 1
    while True:
        filename = f"{candidate_stem}{ext}"
        arc_parts = [*rel_dir, filename]
        arc_str = "/".join(arc_parts)
        key = arc_str.lower()
        if key not in used_keys:
            used_keys.add(key)
            return arc_str
        suffix = f" ({counter})"
        max_stem = max(4, MAX_FILENAME_LEN - len(ext) - len(suffix))
        candidate_stem = f"{stem[:max_stem]}{suffix}"
        counter += 1


def build_renamed_names(original_names: list[str], opts: RenameOptions) -> list[dict]:
    compiled_re = None
    if opts.find_text and opts.use_regex:
        compiled_re = compile_safe_regex(opts.find_text, opts.case_sensitive)

    case_mode = opts.case_mode if opts.case_mode in CASE_MODES else "keep"
    num_mode = opts.numbering if opts.numbering in NUMBERING_MODES else "none"
    ext_mode = opts.extension_mode if opts.extension_mode in EXTENSION_MODES else "keep"
    sep = opts.separator if opts.separator in SEPARATORS else "_"
    pad = max(1, min(5, int(opts.pad_width)))
    start_num = max(0, min(999999, int(opts.start_num)))
    prefix = opts.prefix or ""
    suffix = opts.suffix or ""

    used_keys: set[str] = set()
    plan: list[dict] = []

    for idx, orig in enumerate(original_names):
        rel_dir = _safe_folder_parts(orig) if opts.preserve_folders else []
        base = _extract_basename(orig)
        p = Path(base)
        stem = p.stem if p.suffix else p.name
        ext = p.suffix

        if opts.find_text:
            if compiled_re is not None:
                stem = compiled_re.sub(opts.replace_text or "", stem)
            elif opts.case_sensitive:
                stem = stem.replace(opts.find_text, opts.replace_text or "")
            else:
                stem = re.sub(re.escape(opts.find_text), lambda _m: opts.replace_text or "", stem, flags=re.IGNORECASE)

        stem = _apply_case(stem, case_mode)
        stem = f"{prefix}{stem}{suffix}"

        if num_mode != "none":
            seq = str(start_num + idx).zfill(pad)
            if num_mode == "prefix":
                stem = f"{seq}{sep}{stem}" if stem else seq
            else:
                stem = f"{stem}{sep}{seq}" if stem else seq

        stem = _sanitize_component(stem, fallback="file")

        if ext_mode == "lower":
            ext = ext.lower()
        elif ext_mode == "upper":
            ext = ext.upper()
        if ext:
            ext = "." + _sanitize_component(ext.lstrip("."), fallback="")
            if ext == ".":
                ext = ""

        stem, ext = _apply_filename_limit(stem, ext)
        final_arc = _dedupe_arcname(rel_dir, stem, ext, used_keys)
        final_name = final_arc.split("/")[-1]
        deduped = final_name != f"{stem}{ext}"

        plan.append({
            "original_name": orig,
            "new_name": final_arc,
            "changed": orig.replace("\\", "/") != final_arc,
            "deduped": deduped,
        })

    return plan


def bulk_rename_to_zip(files, output_zip: Path, work_dir: Path, opts: RenameOptions) -> dict:
    """Simpan file upload sementara, terapkan aturan rename aman, lalu kemas ke ZIP."""
    output_zip = Path(output_zip)
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    original_names = [f.filename or f"file_{i}" for i, f in enumerate(files)]
    plan = build_renamed_names(original_names, opts)

    total_original = 0
    count = 0
    try:
        with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            for idx, (storage, item) in enumerate(zip(files, plan)):
                tmp = work_dir / f"item_{idx:05d}"
                try:
                    storage.save(tmp)
                    sz = tmp.stat().st_size
                    zf.write(tmp, arcname=item["new_name"])
                    item["size"] = sz
                    total_original += sz
                    count += 1
                finally:
                    tmp.unlink(missing_ok=True)

        if count == 0:
            output_zip.unlink(missing_ok=True)
            raise RenameError("No files could be renamed.", 400, "empty_upload")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    return {
        "count": count,
        "original_size": total_original,
        "new_size": output_zip.stat().st_size,
        "changes": plan,
    }
