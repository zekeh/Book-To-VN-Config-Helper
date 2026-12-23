"""SRT parsing compatible with Book-to-VN cue numbering."""

from __future__ import annotations

from dataclasses import dataclass, field
from html import unescape
from pathlib import Path
import re


TIMING_RE = re.compile(
    r"^(\d+):([0-5]\d):([0-5]\d)[,.](\d{1,3})\s*-->\s*"
    r"(\d+):([0-5]\d):([0-5]\d)[,.](\d{1,3})(?:\s.*)?$"
)
TAG_RE = re.compile(r"</?(?:b|i|u|font)(?:\s[^>]*)?>", re.I)


@dataclass
class SrtCue:
    text: str
    start_ms: int
    end_ms: int


@dataclass
class SrtBook:
    path: str
    title: str
    passages: list[str] = field(default_factory=list)
    cues: list[SrtCue] = field(default_factory=list)

    @property
    def passage_count(self) -> int:
        """Return the number of valid subtitle passages."""
        return len(self.passages)


def milliseconds(parts: tuple[str, ...], offset: int) -> int:
    """Convert SRT hour, minute, second, and fraction fields to milliseconds."""
    seconds = int(parts[offset]) * 3600 + int(parts[offset + 1]) * 60 + int(parts[offset + 2])
    fraction = parts[offset + 3].ljust(3, "0")
    return seconds * 1000 + int(fraction)


def read_srt(path: str) -> SrtBook:
    """Parse UTF-8 SRT cues into cleaned passages and millisecond timings."""
    raw = Path(path).read_bytes()
    # Book-to-VN expects UTF-8. utf-8-sig additionally accepts a harmless BOM.
    source = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    lines = source.split("\n")
    book = SrtBook(path=path, title=Path(path).stem)
    i = 0
    while i < len(lines):
        cue_match = TIMING_RE.match(lines[i].strip())
        i += 1
        if not cue_match:
            continue
        parts = cue_match.groups()
        start = milliseconds(parts, 0)
        end = milliseconds(parts, 4)
        body: list[str] = []
        while i < len(lines) and lines[i].strip():
            body.append(lines[i].strip())
            i += 1
        text = unescape(TAG_RE.sub("", "\n".join(body))).strip()
        if not text or end <= start:
            continue
        book.passages.append(text)
        book.cues.append(SrtCue(text=text, start_ms=start, end_ms=end))
    if not book.passages:
        raise ValueError("No valid subtitle cues found in SRT")
    return book
