"""Asset scanning and EPUB media extraction helpers."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import posixpath
import shutil
from zipfile import ZipFile

from .epub_parser import AUDIO_EXTENSIONS, FONT_EXTENSIONS, IMAGE_EXTENSIONS


IMAGE_TYPES = tuple(sorted(IMAGE_EXTENSIONS))
AUDIO_TYPES = tuple(sorted(AUDIO_EXTENSIONS))
FONT_TYPES = tuple(sorted(FONT_EXTENSIONS))
MEDIA_TYPES = tuple(sorted(IMAGE_EXTENSIONS | AUDIO_EXTENSIONS | FONT_EXTENSIONS))


def cache_root() -> Path:
    """Create and return the user-level cache directory for extracted media."""
    root = Path.home() / ".book-to-vn-config-helper"
    (root / "extracted").mkdir(parents=True, exist_ok=True)
    return root


def media_kind(path: str | Path) -> str:
    """Classify a file path as image, audio, font, or other from its extension."""
    ext = Path(str(path)).suffix.lower()
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext in AUDIO_EXTENSIONS:
        return "audio"
    if ext in FONT_EXTENSIONS:
        return "font"
    return "other"


def asset_record(path: str | Path, source: str = "folder") -> dict:
    """Build a metadata record describing one local media asset."""
    p = Path(path)
    try:
        size = p.stat().st_size
    except OSError:
        size = 0
    return {
        "path": str(p.resolve()),
        "name": p.name,
        "kind": media_kind(p),
        "extension": p.suffix.lower().lstrip("."),
        "size": size,
        "source": source,
    }


def scan_asset_paths(paths: list[str], max_files: int = 2000) -> dict:
    """Scan files and folders supplied by the local user."""
    assets: list[dict] = []
    errors: list[str] = []
    seen: set[str] = set()
    for raw in paths:
        raw = (raw or "").strip().strip('"')
        if not raw:
            continue
        root = Path(raw).expanduser()
        if not root.exists():
            errors.append(f"Missing asset path: {raw}")
            continue
        candidates = [root] if root.is_file() else (p for p in root.rglob("*") if p.is_file())
        for candidate in candidates:
            if len(assets) >= max_files:
                errors.append(f"Stopped after {max_files} assets; scan a narrower folder.")
                break
            if candidate.suffix.lower() not in MEDIA_TYPES:
                continue
            key = str(candidate.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            assets.append(asset_record(candidate))
    assets.sort(key=lambda item: (item["kind"], item["name"].lower(), item["path"].lower()))
    return {"assets": assets, "errors": errors}


def epub_cache_dir(epub_path: str) -> Path:
    """Return a stable extraction directory keyed by EPUB path, size, and timestamp."""
    p = Path(epub_path).expanduser().resolve()
    stat = p.stat()
    digest = hashlib.sha256(f"{p}|{stat.st_size}|{stat.st_mtime_ns}".encode()).hexdigest()[:16]
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in p.stem)[:60]
    folder = cache_root() / "extracted" / f"{safe}-{digest}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def extract_epub_media(epub_path: str) -> dict:
    """Extract images, fonts and audio from an EPUB into a stable cache folder."""
    folder = epub_cache_dir(epub_path)
    records: list[dict] = []
    zip_map: dict[str, str] = {}
    errors: list[str] = []
    with ZipFile(epub_path) as archive:
        for name in archive.namelist():
            ext = posixpath.splitext(name)[1].lower()
            if ext not in MEDIA_TYPES or name.endswith("/"):
                continue
            basename = posixpath.basename(name) or "asset"
            safe = "".join(ch if ch.isalnum() or ch in "._- " else "_" for ch in basename)
            target = folder / safe
            if target.exists() and target.name != safe:
                target = folder / safe
            if target.exists() and target.read_bytes() != archive.read(name):
                stem, suffix = target.stem, target.suffix
                digest = hashlib.sha256(name.encode()).hexdigest()[:8]
                target = folder / f"{stem}-{digest}{suffix}"
            if not target.exists():
                target.write_bytes(archive.read(name))
            zip_map[name] = str(target.resolve())
            records.append(asset_record(target, source="epub"))
    records.sort(key=lambda item: (item["kind"], item["name"].lower()))
    return {"assets": records, "zip_map": zip_map, "folder": str(folder), "errors": errors}


def safe_export_name(source_path: str, used: set[str]) -> str:
    """Sanitize an asset filename and make it unique within one export."""
    name = Path(source_path).name.replace("\\", "_").replace("/", "_")
    name = "".join(ch if ch not in '<>:"|?*' else "_" for ch in name).strip() or "asset"
    stem, suffix = os.path.splitext(name)
    candidate = name
    if candidate.lower() in used:
        digest = hashlib.sha256(str(source_path).encode("utf-8", "ignore")).hexdigest()[:8]
        candidate = f"{stem}-{digest}{suffix}"
    counter = 2
    base = candidate
    while candidate.lower() in used:
        stem, suffix = os.path.splitext(base)
        candidate = f"{stem}-{counter}{suffix}"
        counter += 1
    used.add(candidate.lower())
    return candidate


def copy_asset(source_path: str, export_root: Path, field: str, used: set[str]) -> str:
    """Copy one local asset below the exported JSON and return its JSON path."""
    source = Path(source_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"Missing {field} asset: {source_path}")
    folder = export_root / field
    folder.mkdir(parents=True, exist_ok=True)
    filename = safe_export_name(str(source), used)
    target = folder / filename
    if not target.exists() or target.stat().st_size != source.stat().st_size:
        shutil.copy2(source, target)
    return f"{export_root.name}/{field}/{filename}".replace("\\", "/")
