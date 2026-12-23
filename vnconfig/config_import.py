"""Read and normalize previously exported configuration files."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from typing import Any, Iterator

from .assets import asset_record
from .config_model import is_media_field, looks_like_local_path


def read_config(path: str) -> dict[str, Any]:
    """Read a configuration JSON object from disk."""
    config_path = Path(path).expanduser().resolve()
    try:
        value = json.loads(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"Missing config file: {config_path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid config JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError("Config JSON must contain an object")
    return value


def _style_objects(config: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Yield the book-level object and every line-level style object."""
    yield config
    entries = config.get("lines", [])
    if isinstance(entries, list):
        for block in entries:
            if isinstance(block, dict):
                yield block
    elif isinstance(entries, dict):
        for entry in entries.values():
            if isinstance(entry, dict):
                yield entry


def load_config_import(path: str) -> dict[str, Any]:
    """Load a config and resolve relative media paths beside that config file."""
    config_path = Path(path).expanduser().resolve()
    result = deepcopy(read_config(str(config_path)))
    base = config_path.parent
    media_paths: list[str] = []
    seen_media: set[str] = set()
    warnings: list[str] = []

    def resolve_media(value: str) -> str:
        """Resolve one media value relative to the imported config when possible."""
        if not value.strip() or value.startswith(("res://", "user://")):
            return value
        source = Path(value).expanduser()
        candidate = source if looks_like_local_path(value) else (base / source).resolve()
        if candidate.is_file():
            resolved = str(candidate.resolve())
            if resolved not in seen_media:
                seen_media.add(resolved)
                media_paths.append(resolved)
            return resolved
        missing = candidate if not looks_like_local_path(value) else source
        warnings.append(f"Missing imported media file: {missing}")
        return value

    for style in _style_objects(result):
        for field in list(style):
            if is_media_field(field) and isinstance(style[field], str):
                style[field] = resolve_media(style[field])

    unique_warnings = sorted(set(warnings))
    return {
        "config": result,
        "assets": [asset_record(path, source="folder") for path in media_paths],
        "media_paths": media_paths,
        "warnings": unique_warnings,
    }
