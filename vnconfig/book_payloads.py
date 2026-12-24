"""Build browser payloads from EPUB and SRT books."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from .artwork import align_epub_art_to_srt
from .assets import extract_epub_media
from .epub_parser import read_epub
from .srt_parser import read_srt

AllowMedia = Callable[[list[str]], None]


def epub_payload(path: str, allow_media: AllowMedia | None = None) -> dict:
    """Parse an EPUB, extract its media, and build the editor JSON payload."""
    book = read_epub(path)
    extracted = extract_epub_media(path)
    if allow_media:
        allow_media([item["path"] for item in extracted["assets"]])
    zip_map = extracted["zip_map"]
    image_pages: dict[str, list[dict]] = {}
    for anchor, images in book.image_pages.items():
        # Anchors point at the following zero-based passage. Expose the nearest
        # visible one-based line; end-of-book art clamps to the final passage.
        line = min(anchor + 1, max(1, len(book.passages)))
        image_pages.setdefault(str(line), []).extend(
            {"zip_path": image, "path": zip_map.get(image, ""), "name": Path(image).name}
            for image in images
        )
    return {
        "type": "epub",
        "path": str(Path(path).expanduser().resolve()),
        "title": book.title or Path(path).stem,
        "passage_count": len(book.passages),
        "passages": [
            {
                "line": index + 1,
                "text": text,
                "ruby": book.ruby_pages.get(index, []),
                "embedded_images": image_pages.get(str(index + 1), []),
            }
            for index, text in enumerate(book.passages)
        ],
        "chapter_starts": [index + 1 for index in book.chapter_starts],
        "chapter_titles": book.chapter_titles,
        "chapter_end": book.chapter_end or len(book.passages),
        "image_pages": image_pages,
        "embedded_assets": extracted["assets"],
        "warnings": book.warnings + extracted["errors"],
    }


def srt_payload(path: str, art_epub_path: str = "", allow_media: AllowMedia | None = None) -> dict:
    """Parse an SRT and optional art EPUB into the editor JSON payload."""
    book = read_srt(path)
    result = {
        "type": "srt",
        "path": str(Path(path).expanduser().resolve()),
        "title": book.title,
        "passage_count": len(book.passages),
        "passages": [
            {
                "line": index + 1,
                "text": passage,
                "start_ms": book.cues[index].start_ms,
                "end_ms": book.cues[index].end_ms,
                "embedded_images": [],
            }
            for index, passage in enumerate(book.passages)
        ],
        "chapter_starts": [],
        "chapter_titles": [],
        "chapter_end": len(book.passages),
        "image_pages": {},
        "embedded_assets": [],
        "art_assets": [],
        "art_alignment": {},
        "warnings": [],
    }
    if art_epub_path:
        epub = read_epub(art_epub_path)
        extracted = extract_epub_media(art_epub_path)
        if allow_media:
            allow_media([item["path"] for item in extracted["assets"]])
        zip_map = extracted["zip_map"]
        alignment_zip = align_epub_art_to_srt(epub, book)
        alignment: dict[str, list[dict]] = {}
        for line, images in alignment_zip.items():
            alignment[str(line)] = [
                {"zip_path": image, "path": zip_map.get(image, ""), "name": Path(image).name}
                for image in images
            ]
        result["art_assets"] = extracted["assets"]
        result["art_alignment"] = alignment
        result["art_epub"] = epub_payload(art_epub_path, allow_media) | {"passages": []}
    return result
