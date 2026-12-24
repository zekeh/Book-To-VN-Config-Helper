"""Generate Book-to-VN furigana mappings from Japanese passage text."""

from __future__ import annotations

from collections import Counter, defaultdict
from functools import lru_cache
import threading
import unicodedata
from typing import Any, Iterable


_TAGGER = None
_TAGGER_LOCK = threading.RLock()


def is_kanji(char: str) -> bool:
    """Return whether a character is a CJK ideograph or iteration mark."""
    code = ord(char)
    return (
        0x3400 <= code <= 0x4DBF
        or 0x4E00 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
        or char == "々"
    )


def kata_to_hira(text: str) -> str:
    """Convert full-width katakana in a reading to hiragana."""
    return "".join(
        chr(ord(char) - 0x60) if 0x30A1 <= ord(char) <= 0x30F6 else char
        for char in text
    )


def _fixed_reading_char(char: str) -> str:
    """Normalize one non-kanji surface character for alignment with its reading."""
    return kata_to_hira(unicodedata.normalize("NFKC", char))


def _surface_units(surface: str) -> tuple[tuple[str, str], ...]:
    """Group contiguous kanji while keeping every other character as an anchor."""
    units: list[tuple[str, str]] = []
    for char in surface:
        if is_kanji(char):
            if units and units[-1][0] == "kanji":
                units[-1] = ("kanji", units[-1][1] + char)
            else:
                units.append(("kanji", char))
        else:
            units.append(("fixed", _fixed_reading_char(char)))
    return tuple(units)


def split_reading(surface: str, reading: str) -> list[tuple[str, str]]:
    """Align a token's reading and return readings for its contiguous kanji runs."""
    reading = kata_to_hira(reading.strip())
    if not surface or not reading or not any(is_kanji(char) for char in surface):
        return []
    units = _surface_units(surface)

    @lru_cache(maxsize=None)
    def align(unit_index: int, reading_index: int) -> tuple[tuple[str | None, str], ...] | None:
        """Find the earliest exact alignment of kanji runs and fixed kana anchors."""
        if unit_index == len(units):
            return () if reading_index == len(reading) else None
        kind, text = units[unit_index]
        if kind == "fixed":
            if reading_index < len(reading) and reading[reading_index] == text:
                tail = align(unit_index + 1, reading_index + 1)
                if tail is not None:
                    return ((None, text),) + tail
            return None

        remaining_units = len(units) - unit_index - 1
        maximum = len(reading) - reading_index - remaining_units
        for length in range(1, maximum + 1):
            tail = align(unit_index + 1, reading_index + length)
            if tail is not None:
                return ((text, reading[reading_index:reading_index + length]),) + tail
        return None

    aligned = align(0, 0)
    if aligned is None:
        return [(surface, reading)]
    return [
        (base, part)
        for base, part in aligned
        if base is not None and base.strip() and part.strip()
    ]


def _tagger():
    """Create the shared fugashi tagger lazily, preferring the packaged IPAdic dictionary."""
    global _TAGGER
    with _TAGGER_LOCK:
        if _TAGGER is not None:
            return _TAGGER
        try:
            import fugashi
        except ImportError as exc:
            raise RuntimeError(
                "Furigana generation requires fugashi. Install runtime dependencies with: "
                "python -m pip install -r requirements.txt"
            ) from exc
        try:
            try:
                import ipadic

                _TAGGER = fugashi.GenericTagger(ipadic.MECAB_ARGS)
            except ImportError:
                try:
                    import unidic_lite

                    _TAGGER = fugashi.Tagger(f"-d {unidic_lite.DICDIR}")
                except ImportError:
                    _TAGGER = fugashi.Tagger()
        except Exception as exc:
            raise RuntimeError(
                "Could not initialize a MeCab dictionary. Install runtime dependencies with: "
                "python -m pip install -r requirements.txt"
            ) from exc
        return _TAGGER


def _word_reading(word: Any) -> str:
    """Extract a surface reading from UniDic or ipadic-style fugashi features."""
    feature = word.feature
    reading = getattr(feature, "kana", None) or getattr(feature, "pron", None) or ""
    if not reading:
        try:
            reading = feature[7]
        except (IndexError, KeyError, TypeError):
            reading = ""
    reading = str(reading).strip()
    return "" if reading == "*" else reading


def _pair_spans(surface: str, pairs: list[tuple[str, str]]) -> list[tuple[int, int, str, str]]:
    """Locate generated base/reading pairs within their source token."""
    spans: list[tuple[int, int, str, str]] = []
    cursor = 0
    for base, reading in pairs:
        start = surface.find(base, cursor)
        if start < 0:
            start = cursor
        end = start + len(base)
        spans.append((start, end, base, reading))
        cursor = end
    return spans


def _merge_contiguous_spans(
    spans: list[tuple[int, int, str, str]],
) -> list[tuple[int, int, str, str]]:
    """Join adjacent all-kanji spans split only by a tokenizer boundary."""
    merged: list[tuple[int, int, str, str]] = []
    for start, end, base, reading in spans:
        if (
            merged
            and merged[-1][1] == start
            and all(is_kanji(char) for char in merged[-1][2])
            and all(is_kanji(char) for char in base)
        ):
            previous_start, _, previous_base, previous_reading = merged[-1]
            merged[-1] = (previous_start, end, previous_base + base, previous_reading + reading)
        else:
            merged.append((start, end, base, reading))
    return merged


def annotate_text_spans(text: str) -> tuple[list[tuple[int, int, str, str]], int]:
    """Return positioned furigana spans for text plus the number of skipped tokens."""
    tagger = _tagger()
    spans: list[tuple[int, int, str, str]] = []
    failures = 0
    cursor = 0
    with _TAGGER_LOCK:
        for word in tagger(text):
            surface = word.surface
            if not surface:
                continue
            token_start = text.find(surface, cursor)
            if token_start < 0:
                token_start = cursor
            token_end = token_start + len(surface)
            cursor = token_end
            if not any(is_kanji(char) for char in surface):
                continue
            reading = _word_reading(word)
            token_pairs = split_reading(surface, reading) if reading else []
            if token_pairs:
                spans.extend(
                    (token_start + start, token_start + end, base, pair_reading)
                    for start, end, base, pair_reading in _pair_spans(surface, token_pairs)
                )
            else:
                failures += 1
    return _merge_contiguous_spans(spans), failures


def annotate_text(text: str) -> tuple[list[tuple[str, str]], int]:
    """Return generated base/reading pairs for text plus the number of skipped tokens."""
    spans, failures = annotate_text_spans(text)
    return [(base, reading) for _, _, base, reading in spans], failures


def _clean_map(value: Any) -> dict[str, str]:
    """Keep valid nonempty text/reading pairs from an override mapping."""
    if not isinstance(value, dict):
        return {}
    return {
        str(base): str(reading)
        for base, reading in value.items()
        if isinstance(base, str)
        and base.strip()
        and isinstance(reading, str)
        and reading.strip()
    }


def _best_reading(counts: Counter[str]) -> str:
    """Choose the most frequent reading, breaking ties in first-observed order."""
    return counts.most_common(1)[0][0]


def build_configuration_maps(
    passage_annotations: Iterable[Iterable[tuple[str, str]]],
    book_overrides: dict[str, str] | None = None,
    line_overrides: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Build compact book-wide mappings plus line mappings for ambiguous readings."""
    book_overrides = book_overrides or {}
    line_overrides = {
        str(line): _clean_map(mapping)
        for line, mapping in (line_overrides or {}).items()
    }
    order: dict[str, int] = {}
    global_counts: dict[str, Counter[str]] = defaultdict(Counter)
    per_line: list[dict[str, Counter[str]]] = []
    annotation_count = 0

    for pairs in passage_annotations:
        line_counts: dict[str, Counter[str]] = defaultdict(Counter)
        for base, reading in pairs:
            if base in book_overrides:
                continue
            if base not in order:
                order[base] = len(order)
            global_counts[base][reading] += 1
            line_counts[base][reading] += 1
            annotation_count += 1
        per_line.append(line_counts)

    book: dict[str, str] = {}
    lines: dict[str, dict[str, str]] = {}
    conflicts: list[dict[str, Any]] = []
    ambiguous_count = 0
    for base in sorted(global_counts, key=order.__getitem__):
        readings = global_counts[base]
        best = _best_reading(readings)
        if len(readings) == 1:
            book[base] = best
            continue
        ambiguous_count += 1
        if len(conflicts) < 25:
            conflicts.append({
                "base": base,
                "readings": [
                    {"reading": reading, "count": count}
                    for reading, count in readings.most_common()
                ],
            })
        for index, line_counts in enumerate(per_line, 1):
            if base not in line_counts or base in line_overrides.get(str(index), {}):
                continue
            lines.setdefault(str(index), {})[base] = _best_reading(line_counts[base])

    return {
        "furigana": book,
        "lines": lines,
        "conflicts": conflicts,
        "stats": {
            "annotations": annotation_count,
            "unique_terms": len(global_counts),
            "book_entries": len(book),
            "line_entries": sum(len(entries) for entries in lines.values()),
            "lines_with_entries": len(lines),
            "ambiguous_terms": ambiguous_count,
        },
    }


def generate_configuration_furigana(
    passages: list[str],
    book_overrides: dict[str, str] | None = None,
    line_overrides: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Generate Book-to-VN furigana configuration entries for every passage."""
    annotations: list[list[tuple[str, str]]] = []
    failures = 0
    for passage in passages:
        pairs, failed = annotate_text(passage)
        annotations.append(pairs)
        failures += failed
    result = build_configuration_maps(annotations, book_overrides, line_overrides)
    result["stats"]["unresolved_tokens"] = failures
    return result
