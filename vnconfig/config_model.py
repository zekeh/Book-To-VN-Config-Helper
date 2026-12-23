"""Validation and export preparation for Book-to-VN JSON configurations."""

from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import re
from typing import Any

from .assets import AUDIO_TYPES, FONT_TYPES, IMAGE_TYPES, copy_asset


COLOR_FIELDS = {"text_color", "font_color", "textbox_color", "speaker_color", "chapter_color", "outline_color"}
STYLE_FIELDS = COLOR_FIELDS | {"font", "font_size", "outline_size", "voice_volume"}
BLOCK_FIELDS = {"speaker", "portrait", "image", "background", "music", "voice"}
TOP_LEVEL_FIELDS = STYLE_FIELDS | {"furigana", "lines"}
LINE_FIELDS = STYLE_FIELDS | BLOCK_FIELDS | {"furigana"}
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?$")
RANGE_RE = re.compile(r"^\s*(\d+)\s*(?:-\s*(\d+)\s*)?$")


def is_media_field(field: str) -> bool:
    """Return whether a configuration field references a media file."""
    return field in {"font", "portrait", "image", "background", "music", "voice"}


def expected_extensions(field: str) -> tuple[str, ...]:
    """Return the supported file extensions for a media field."""
    if field in {"music", "voice"}:
        return AUDIO_TYPES
    if field == "font":
        return FONT_TYPES
    return IMAGE_TYPES


def looks_like_local_path(value: str) -> bool:
    """Distinguish local filesystem paths from engine resource paths."""
    if value.startswith(("res://", "user://")):
        return False
    return os.path.isabs(value) or bool(re.match(r"^[A-Za-z]:[\\/]", value)) or value.startswith("\\\\")


def validate_range(key: Any, passage_count: int) -> tuple[int, int] | None:
    """Parse a one-based inclusive line number or range and validate its bounds."""
    match = RANGE_RE.match(str(key))
    if not match:
        return None
    first = int(match.group(1))
    last = int(match.group(2) or first)
    if first < 1 or last < first or last > passage_count:
        return None
    return first, last


def validate_config(config: dict[str, Any], passage_count: int) -> list[str]:
    """Return Book-to-VN compatibility problems."""
    problems: list[str] = []
    if not isinstance(config, dict):
        return ["Configuration must be a JSON object."]

    def validate_style(data: dict[str, Any], where: str, allowed: set[str]) -> None:
        """Validate known fields, value types, and numeric ranges in one style object."""
        for field, value in data.items():
            if field in {"lines", "line"} and where == "Book":
                continue
            if field == "furigana":
                if not isinstance(value, dict) or any(
                    not isinstance(k, str) or not k.strip() or not isinstance(v, str) or not v.strip()
                    for k, v in value.items()
                ):
                    problems.append(f"{where}: furigana must be an object of nonempty text/reading pairs.")
                continue
            if field not in allowed:
                if where != "Book" or field not in {"lines"}:
                    problems.append(f"{where}: unknown field '{field}'.")
                continue
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
            if field in COLOR_FIELDS:
                if not isinstance(value, str) or not COLOR_RE.match(value):
                    problems.append(f"{where}: {field} must be #RRGGBB or #RRGGBBAA.")
            elif field == "font_size":
                if not isinstance(value, int) or not 14 <= value <= 48:
                    problems.append(f"{where}: font_size must be an integer from 14 to 48.")
            elif field == "outline_size":
                if not isinstance(value, int) or not 0 <= value <= 12:
                    problems.append(f"{where}: outline_size must be an integer from 0 to 12.")
            elif field == "voice_volume":
                if not isinstance(value, int) or not 0 <= value <= 100:
                    problems.append(f"{where}: voice_volume must be an integer from 0 to 100.")
            elif field == "font":
                if not isinstance(value, str) or Path(value).suffix.lower() not in FONT_TYPES:
                    problems.append(f"{where}: font must be a supported font filename.")

    validate_style(config, "Book", TOP_LEVEL_FIELDS)
    entries = config.get("lines", {})
    if not isinstance(entries, (dict, list)):
        problems.append('"lines" must be an object or an array of blocks.')
        return problems

    blocks: list[tuple[Any, Any]] = []
    if isinstance(entries, dict):
        blocks = list(entries.items())
    else:
        for position, block in enumerate(entries, 1):
            if not isinstance(block, dict) or "line" not in block:
                problems.append(f'Line block {position}: every block needs a "line" number or range.')
                continue
            copy = dict(block)
            key = copy.pop("line")
            blocks.append((key, copy))

    for key, entry in blocks:
        bounds = validate_range(key, passage_count)
        if bounds is None:
            problems.append(
                f"Invalid line or range '{key}'. Use ascending numbers from 1 to {passage_count}."
            )
            continue
        if not isinstance(entry, dict):
            problems.append(f"Line {key}: entry must be an object.")
            continue
        validate_style(entry, f"Line {key}", LINE_FIELDS)
        for field, value in entry.items():
            if field not in BLOCK_FIELDS or field == "speaker":
                continue
            if not isinstance(value, str):
                problems.append(f"Line {key}: {field} must be a string.")
                continue
            if value.strip() and Path(value).suffix.lower() not in expected_extensions(field):
                problems.append(f"Line {key}: unsupported {field} type for '{value}'.")
    return problems


def _copy_media_in_style(style: dict[str, Any], assets_root: Path, used: set[str], copy_media: bool) -> None:
    """Copy local media referenced by a style object and rewrite its paths."""
    for field in list(style):
        if not is_media_field(field) or not isinstance(style[field], str):
            continue
        value = style[field]
        if not value.strip() or not copy_media or not looks_like_local_path(value):
            continue
        style[field] = copy_asset(value, assets_root, field, used)


def prepare_export_config(config: dict[str, Any], output_file: str, passage_count: int, copy_media: bool = True) -> dict[str, Any]:
    """Validate, copy local assets beside the JSON, and return portable JSON data."""
    problems = validate_config(config, passage_count)
    if problems:
        raise ValueError("\n".join(problems))
    result = deepcopy(config)
    output = Path(output_file).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    assets_root = output.parent / f"{output.stem}_assets"
    used: set[str] = set()
    _copy_media_in_style(result, assets_root, used, copy_media)

    entries = result.get("lines", {})
    if isinstance(entries, list):
        for block in entries:
            if isinstance(block, dict):
                _copy_media_in_style(block, assets_root, used, copy_media)
    elif isinstance(entries, dict):
        for entry in entries.values():
            if isinstance(entry, dict):
                _copy_media_in_style(entry, assets_root, used, copy_media)
    return result


def write_config(config: dict[str, Any], output_file: str, passage_count: int, copy_media: bool = True) -> dict[str, Any]:
    """Prepare a portable configuration and write it as formatted JSON."""
    portable = prepare_export_config(config, output_file, passage_count, copy_media)
    path = Path(output_file).expanduser().resolve()
    path.write_text(json.dumps(portable, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return portable


def compress_line_patches(patches: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    """Turn one-based per-line patches into compact ordered inclusive ranges."""
    blocks: list[dict[str, Any]] = []
    line = 1
    if not patches:
        return blocks
    maximum = max(patches)
    while line <= maximum:
        patch = patches.get(line)
        if not patch:
            line += 1
            continue
        start = line
        end = line
        while end + 1 in patches and patches[end + 1] == patch:
            end += 1
        block = {"line": start if start == end else f"{start}-{end}"}
        block.update(patch)
        blocks.append(block)
        line = end + 1
    return blocks
