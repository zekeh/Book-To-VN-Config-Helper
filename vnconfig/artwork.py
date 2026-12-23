"""Heuristics for placing EPUB illustrations in an aligned SRT."""

from __future__ import annotations

import re

from .epub_parser import EpubBook
from .srt_parser import SrtBook


def normalize_text(text: str) -> str:
    """Remove whitespace so equivalent EPUB and subtitle text can be compared."""
    return re.sub(r"\s+", "", text)


def cue_positions(passages: list[str]) -> tuple[str, list[tuple[int, int, int]]]:
    """Return normalized concatenated text and (start, end, zero-based cue)."""
    full = ""
    positions: list[tuple[int, int, int]] = []
    for index, passage in enumerate(passages):
        start = len(full)
        full += normalize_text(passage)
        positions.append((start, len(full), index))
    return full, positions


def cue_at(positions: list[tuple[int, int, int]], offset: int) -> int | None:
    """Return the zero-based cue index containing a normalized transcript offset."""
    for start, end, index in positions:
        if start <= offset < end:
            return index
    return None


def align_epub_art_to_srt(epub: EpubBook, srt: SrtBook) -> dict[int, list[str]]:
    """Map SRT one-based cue numbers to EPUB zip image paths.

    SubPlz normally creates sentence-level cues from the same EPUB text. We use
    the text following each EPUB illustration as an anchor and search for that
    normalized phrase in the concatenated subtitle transcript. Front-cover art
    that has no reliable following text is assigned to the first cue.
    """
    full, positions = cue_positions(srt.passages)
    result: dict[int, list[str]] = {}
    search_from = 0
    for anchor, images in sorted(epub.image_pages.items()):
        cue_index: int | None = None
        if anchor < len(epub.passages):
            anchor_text = "".join(normalize_text(part) for part in epub.passages[anchor:anchor + 2])
            for length in (90, 60, 40, 25, 12):
                needle = anchor_text[:length]
                if len(needle) < length:
                    continue
                found = full.find(needle, search_from)
                if found >= 0:
                    cue_index = cue_at(positions, found)
                    search_from = max(search_from, found + 1)
                    break
        if cue_index is None and anchor <= 2:
            cue_index = 0
        if cue_index is not None:
            result.setdefault(cue_index + 1, []).extend(images)
    return result
