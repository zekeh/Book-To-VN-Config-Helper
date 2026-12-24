"""EPUB reader compatible with Book-to-VN's passage splitting rules.

The parser intentionally mirrors scripts/epub.gd and scripts/epub_text.gd from
Book-to-VN. Passage numbers exposed by this module are one-based in the UI, but
stored zero-based internally exactly as Book-to-VN does.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import posixpath
import re
import urllib.parse
from xml.etree import ElementTree as ET
from xml.parsers import expat
from zipfile import ZipFile


BLOCKS = {
    "p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6",
    "blockquote", "section", "article", "hr", "tr", "figure", "pre",
}
BACK_MATTER = {"あとがき", "後書き", "afterword", "奥付", "colophon"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
FONT_EXTENSIONS = {".ttf", ".otf", ".ttc", ".woff", ".woff2"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".ogg"}

RUBY_OPEN = "\ue000"
RUBY_MID = "\ue001"
RUBY_CLOSE = "\ue002"
RUBY_CONTINUE = "\ue003"
JA_CHUNK = 72
JA_SENTENCE = 70
EN_CHUNK = 220
EN_SENTENCE = 218
EN_MIN_CUT = 80
GAIJI_ALT_MAX = 8

SPACE_RE = re.compile(r"\s+")
CONTENTS_RE = re.compile(r"^(?:table of contents|contents|目[\s　]*次|もくじ)$", re.I)
NUMBERED_RE = re.compile(
    r"^(?:(?:第[\s　]*)?[0-9０-９一二三四五六七八九十百千〇零]+[\s　]*章"
    r"|chapter\s+[0-9ivxlcdm]+\b)", re.I
)
STORY_SECTION_RE = re.compile(r"^(?:序章|終章|interlude\b|prologue\b|epilogue\b)", re.I)


def local_name(name: str) -> str:
    """Return an XML name without a namespace or prefix."""
    if "}" in name:
        name = name.rsplit("}", 1)[1]
    return name.rsplit(":", 1)[-1].lower()


def norm_zip_path(path: str) -> str:
    """Normalize separators and dot segments in an EPUB archive path."""
    path = posixpath.normpath(path.replace("\\", "/"))
    return path[2:] if path.startswith("./") else path


def resolve_zip_path(base_file: str, href: str) -> str:
    """Resolve a percent-decoded href relative to its containing EPUB file."""
    href = urllib.parse.unquote(href.split("#", 1)[0])
    return norm_zip_path(posixpath.join(posixpath.dirname(base_file), href))


def split_text(text: str) -> list[str]:
    """Split long prose exactly following Book-to-VN's size limits."""
    chunks: list[str] = []
    if "。" in text:
        while len(text) > JA_CHUNK:
            end = text.rfind("。", 0, JA_SENTENCE + 1) + 1
            if end == 0:
                end = JA_SENTENCE + 1
            if end < len(text) and text[end] == "」":
                end += 1
            chunks.append(text[:end])
            text = text[end:].strip()
    while len(text) > EN_CHUNK:
        cut = text.rfind(". ", 0, EN_SENTENCE + 1) + 1
        if cut < EN_MIN_CUT:
            cut = text.rfind(" ", 0, EN_CHUNK + 1)
        if cut < 1:
            cut = EN_CHUNK
        chunks.append(text[:cut])
        text = text[cut:].strip()
    if text:
        chunks.append(text)
    return chunks


def ruby_segment(base: str, reading: str, joined: bool) -> str:
    """Encode one ruby base text and reading using private-use delimiter markers."""
    if not base:
        return ""
    if not reading:
        return base
    return RUBY_OPEN + base + RUBY_MID + (RUBY_CONTINUE if joined else "") + reading + RUBY_CLOSE


def encode_ruby(events: list[dict[str, str]]) -> str:
    """Convert ruby parser events into marker-encoded ruby text."""
    result = ""
    base = ""
    reading = ""
    reading_done = False
    for event in events:
        typ = event["type"]
        if typ == "ignore":
            continue
        if typ == "reading":
            reading += event["text"]
            reading_done = True
            continue
        if reading_done:
            result += ruby_segment(base, reading, result.endswith(RUBY_CLOSE))
            base = ""
            reading = ""
            reading_done = False
        base += event["text"]
    return result + ruby_segment(base, reading, result.endswith(RUBY_CLOSE))


def extract_ruby(raw: str) -> dict:
    """Decode marker-encoded ruby text into plain text and reading spans."""
    text = ""
    spans = []
    pos = 0
    while pos < len(raw):
        open_at = raw.find(RUBY_OPEN, pos)
        if open_at < 0:
            text += raw[pos:]
            break
        mid = raw.find(RUBY_MID, open_at + 1)
        close = raw.find(RUBY_CLOSE, mid + 1) if mid >= 0 else -1
        if close < 0:
            text += raw[pos:open_at] + raw[open_at + 1:]
            break
        text += raw[pos:open_at]
        base = raw[open_at + 1:mid]
        reading = raw[mid + 1:close]
        start = len(text)
        text += base
        if base and reading:
            spans.append({
                "start": start,
                "end": start + len(base),
                "reading": reading.removeprefix(RUBY_CONTINUE),
                "joined": reading.startswith(RUBY_CONTINUE),
            })
        pos = close + 1
    return {"text": text, "spans": spans}


def spans_in(spans: list[dict], start: int, end: int) -> list[dict]:
    """Return ruby spans inside a passage slice, rebased to that slice."""
    visible = []
    for span in spans:
        if span["start"] >= start and span["end"] <= end:
            visible.append({
                "start": span["start"] - start,
                "end": span["end"] - start,
                "reading": span["reading"],
                "joined": span["joined"] and span["start"] > start,
            })
    return visible


@dataclass
class EpubBook:
    path: str
    title: str = ""
    passages: list[str] = field(default_factory=list)
    chapter_starts: list[int] = field(default_factory=list)  # zero-based
    chapter_titles: list[str] = field(default_factory=list)
    chapter_end: int = 0  # zero-based exclusive story end; numerically the last one-based line
    image_pages: dict[int, list[str]] = field(default_factory=dict)  # zero-based anchor -> zip paths
    ruby_pages: dict[int, list[dict]] = field(default_factory=dict)
    media_files: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def passage_count(self) -> int:
        """Return the number of parsed zero-based passages."""
        return len(self.passages)


class EpubParser:
    def __init__(self, path: str):
        """Initialize parser state for reading one EPUB file."""
        self.path = path
        self.book = EpubBook(path=path)
        self.zip: ZipFile | None = None
        self.anchors: dict[str, int] = {}
        self.links: dict[int, bool] = {}
        self.toc_blocks: dict[int, int] = {}
        self.contents_starts: list[int] = []
        self.contents_ends: list[int] = []
        self.chapter_end = 0

    def read(self) -> EpubBook:
        """Parse the EPUB package, navigation, chapters, media, text, and images."""
        with ZipFile(self.path) as archive:
            self.zip = archive
            package = self._package_path()
            if not package:
                raise ValueError("No OPF package found in EPUB")
            spine = self._reading_order(package)
            toc = self._toc_entries()
            self._collect_titles(spine, toc)
            self.book.media_files = [
                name for name in archive.namelist()
                if posixpath.splitext(name)[1].lower() in IMAGE_EXTENSIONS | FONT_EXTENSIONS | AUDIO_EXTENSIONS
            ]
        if not self.book.passages:
            raise ValueError("No readable passages found in EPUB")
        return self.book

    def _read_file(self, path: str) -> bytes:
        """Read one member from the currently open EPUB archive."""
        assert self.zip is not None
        return self.zip.read(path)

    def _package_path(self) -> str:
        """Locate the OPF package document declared by the EPUB container."""
        try:
            root = ET.fromstring(self._read_file("META-INF/container.xml"))
        except Exception:
            return ""
        for element in root.iter():
            if local_name(element.tag) == "rootfile":
                return norm_zip_path(element.attrib.get("full-path", ""))
        return ""

    def _reading_order(self, package: str) -> list[str]:
        """Read OPF metadata and return spine files in reading order."""
        root = ET.fromstring(self._read_file(package))
        manifest: dict[str, str] = {}
        itemrefs: list[str] = []
        nav_path = ""
        ncx_path = ""
        base = posixpath.dirname(package)
        for element in root.iter():
            tag = local_name(element.tag)
            if tag == "title" and not self.book.title:
                self.book.title = "".join(element.itertext()).strip()
            elif tag == "item":
                item_id = element.attrib.get("id", "")
                href = urllib.parse.unquote(element.attrib.get("href", "").split("#", 1)[0])
                manifest[item_id] = norm_zip_path(posixpath.join(base, href))
                properties = element.attrib.get("properties", "").split()
                if "nav" in properties:
                    nav_path = manifest[item_id]
                if element.attrib.get("media-type") == "application/x-dtbncx+xml":
                    ncx_path = manifest[item_id]
            elif tag == "itemref":
                itemrefs.append(element.attrib.get("idref", ""))
        self.nav_path = nav_path
        self.ncx_path = ncx_path
        return [manifest[item] for item in itemrefs if item in manifest]

    def _toc_entries(self) -> dict[str, dict[str, str]]:
        """Extract navigation labels keyed by EPUB file and fragment."""
        source = self.ncx_path if not self.nav_path else self.nav_path
        if not source:
            return {}
        try:
            root = ET.fromstring(self._read_file(source))
        except Exception as exc:
            self.book.warnings.append(f"Could not parse navigation document: {exc}")
            return {}
        entries: dict[str, dict[str, str]] = {}
        if self.nav_path:
            navs = []
            for element in root.iter():
                if local_name(element.tag) != "nav":
                    continue
                type_value = ""
                for key, value in element.attrib.items():
                    if local_name(key) == "type":
                        type_value = value
                if "toc" in type_value.split():
                    navs.append(element)
                    break
            for nav in navs:
                for anchor in nav.iter():
                    if local_name(anchor.tag) != "a" or "href" not in anchor.attrib:
                        continue
                    label = SPACE_RE.sub(" ", "".join(anchor.itertext())).strip()
                    self._toc_link(entries, source, anchor.attrib["href"], label)
        else:
            for navpoint in root.iter():
                if local_name(navpoint.tag) != "navpoint":
                    continue
                label = ""
                href = ""
                for child in navpoint.iter():
                    tag = local_name(child.tag)
                    if tag == "text" and not label:
                        label = (child.text or "").strip()
                    elif tag == "content" and not href:
                        href = child.attrib.get("src", "")
                if href:
                    self._toc_link(entries, source, href, SPACE_RE.sub(" ", label).strip())
        return entries

    @staticmethod
    def _toc_link(entries: dict[str, dict[str, str]], source: str, href: str, label: str) -> None:
        """Normalize and store one navigation link label."""
        file_part = urllib.parse.unquote(href.split("#", 1)[0])
        path = source if not file_part else resolve_zip_path(source, file_part)
        fragment = urllib.parse.unquote(href.split("#", 1)[1] if "#" in href else "")
        entries.setdefault(path, {})[fragment] = label

    def _collect_titles(self, spine: list[str], toc: dict[str, dict[str, str]]) -> None:
        """Parse spine chapters and infer visible chapter starts and titles."""
        sections: dict[int, str] = {}
        named: dict[int, str] = {}
        targets: dict[int, str] = {}
        for chapter in spine:
            start = len(self.book.passages)
            try:
                self._read_chapter(chapter)
            except Exception as exc:
                self.book.warnings.append(f"Could not parse {chapter}: {exc}")
                continue
            self._anchor_targets(chapter, toc, start, targets)
            if len(self.book.passages) > start:
                self._process_chapter(start, targets, sections, named)
                targets.clear()
        titles: dict[int, str]
        if any(NUMBERED_RE.search(label) for label in named.values()):
            titles = {
                index: label for index, label in named.items()
                if NUMBERED_RE.search(label) or STORY_SECTION_RE.search(label)
            }
        else:
            titles = named if named else sections
            self.chapter_end = len(self.book.passages)
        self.book.chapter_starts = sorted(titles)
        self.book.chapter_titles = [titles[index] for index in self.book.chapter_starts]
        self.book.chapter_end = self.chapter_end

    def _process_chapter(self, start: int, targets: dict[int, str], sections: dict[int, str], named: dict[int, str]) -> None:
        """Record a chapter start after skipping table-of-contents passages."""
        self._find_contents(start, targets)
        visible = start
        while self._hidden(visible) and visible < len(self.book.passages):
            pos = self._bsearch_insert(self.contents_starts, visible)
            if pos == 0:
                break
            visible = self.contents_ends[pos - 1]
        if visible >= len(self.book.passages):
            return
        sections[visible] = f"Chapter {len(sections) + 1}"
        if self._record_targets(targets, named):
            self.chapter_end = len(self.book.passages)
        elif self.chapter_end == start and self.chapter_end > 0:
            heading = self.book.passages[start].strip().lower()
            if not targets and heading not in BACK_MATTER:
                self.chapter_end = len(self.book.passages)

    @staticmethod
    def _bsearch_insert(values: list[int], needle: int) -> int:
        """Return the insertion index for a needle in a sorted integer list."""
        lo, hi = 0, len(values)
        while lo < hi:
            mid = (lo + hi) // 2
            if values[mid] < needle:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def _record_targets(self, targets: dict[int, str], named: dict[int, str]) -> bool:
        """Copy valid navigation targets into named chapters and report story headings."""
        story = False
        for index, label in targets.items():
            if CONTENTS_RE.search(label) or self._hidden(index):
                continue
            named[index] = label
            if NUMBERED_RE.search(label) or STORY_SECTION_RE.search(label):
                story = True
        return story

    def _anchor_targets(self, chapter: str, toc: dict[str, dict[str, str]], start: int, targets: dict[int, str]) -> None:
        """Map navigation fragments in one chapter to their passage indexes."""
        for fragment, label in toc.get(chapter, {}).items():
            index = self.anchors.get(fragment, start)
            if index < len(self.book.passages) or (start == len(self.book.passages) and index in self.book.image_pages):
                targets[index] = label

    def _hidden(self, index: int) -> bool:
        """Return whether a passage lies inside a detected table-of-contents block."""
        pos = self._bsearch_insert(self.contents_starts, index)
        return pos > 0 and index < self.contents_ends[pos - 1]

    def _find_contents(self, start: int, targets: dict[int, str]) -> None:
        """Detect and record contiguous table-of-contents passage blocks."""
        index = start
        while index < len(self.book.passages):
            if index in self.toc_blocks:
                self.contents_starts.append(index)
                self.contents_ends.append(self.toc_blocks[index])
                index = self.toc_blocks[index]
                continue
            heading = self.book.passages[index].strip()
            listed = index in targets and CONTENTS_RE.search(targets[index]) is not None
            if not listed and not CONTENTS_RE.search(heading):
                index += 1
                continue
            end = self._contents_end(index, targets)
            if end > index + 1 or listed:
                self.contents_starts.append(index)
                self.contents_ends.append(end)
            index = end

    def _contents_end(self, index: int, targets: dict[int, str]) -> int:
        """Find the first passage after a table-of-contents link run."""
        end = index + 1
        while end < len(self.book.passages) and end not in targets:
            if end not in self.links and not NUMBERED_RE.search(self.book.passages[end]):
                break
            end += 1
        return end

    # ---- XHTML event parser -------------------------------------------------

    def _read_chapter(self, path: str) -> None:
        """Event-parse one XHTML chapter into passages, ruby, anchors, links, and images."""
        self.anchors = {}
        self.links = {}
        self.toc_blocks = {}
        data = self._read_file(path)
        parser = expat.ParserCreate()
        state = {
            "body": False,
            "skip": "",
            "text": "",
            "ruby_depth": 0,
            "ruby_role": "base",
            "ruby_events": [],
            "toc_start": -1,
            "toc_depth": 0,
        }

        def start_element(name: str, attrs: dict[str, str]) -> None:
            """Handle an opening XML tag inside the chapter body."""
            tag = local_name(name)
            if tag == "body":
                state["body"] = True
            if not state["body"]:
                return
            if self._ruby_tag(tag, True, path, attrs, state):
                return
            self._chapter_element(tag, path, attrs, state, empty=False)

        def end_element(name: str) -> None:
            """Handle a closing XML tag inside the chapter body."""
            tag = local_name(name)
            old_body = state["body"]
            if tag == "body":
                state["body"] = False
            if not old_body:
                return
            if self._ruby_tag(tag, False, path, {}, state):
                return
            self._chapter_element_end(tag, state)

        def char_data(data_part: str) -> None:
            """Collect ordinary text or ruby event text from character data."""
            if not state["body"] or state["skip"]:
                return
            if state["ruby_depth"] == 0:
                state["text"] += data_part
            elif data_part.strip():
                state["ruby_events"].append({"type": state["ruby_role"], "text": data_part.strip()})

        parser.StartElementHandler = start_element
        parser.EndElementHandler = end_element
        parser.CharacterDataHandler = char_data
        parser.Parse(data, True)
        self._add_text(state["text"])

    def _ruby_tag(self, tag: str, opening: bool, path: str, attrs: dict[str, str], state: dict) -> bool:
        """Track ruby element state and encode completed ruby annotations."""
        if tag == "ruby":
            if opening:
                state["ruby_depth"] += 1
                if state["ruby_depth"] == 1:
                    state["ruby_events"] = []
                    state["ruby_role"] = "base"
            else:
                state["ruby_depth"] = max(0, state["ruby_depth"] - 1)
                if state["ruby_depth"] == 0:
                    state["text"] += encode_ruby(state["ruby_events"])
            return True
        if state["ruby_depth"] == 0:
            return False
        if opening:
            if tag == "rt":
                state["ruby_role"] = "reading"
            elif tag == "rp":
                state["ruby_role"] = "ignore"
            elif tag == "rb":
                state["ruby_role"] = "base"
            elif tag in {"img", "image"}:
                source = self._img_src(attrs, tag)
                image_path = resolve_zip_path(path, source)
                state["ruby_events"].append({
                    "type": "base",
                    "text": self._gaiji_char(image_path, source, attrs.get("alt", "")),
                })
        elif tag in {"rb", "rt", "rp"}:
            state["ruby_role"] = "base"
        return True

    def _chapter_element(self, tag: str, path: str, attrs: dict[str, str], state: dict, empty: bool) -> None:
        """Process an opening chapter element as structure, image, anchor, or skipped content."""
        # expat emits an end event for empty tags; treating every opening tag as
        # nonempty is safe because the duplicated close merely flushes empty text.
        self._toc_enter(attrs, state)
        self._anchor(tag, attrs, state)
        if (tag == "img" and not state["skip"]) or (tag == "image" and state["skip"] == "svg"):
            self._chapter_image(tag, path, attrs, state)
        elif state["skip"]:
            pass
        elif tag in {"style", "script", "svg"}:
            state["skip"] = tag
        elif tag in BLOCKS:
            self._add_text(state["text"])
            state["text"] = ""

    def _toc_enter(self, attrs: dict[str, str], state: dict) -> None:
        """Detect entry into an EPUB navigation table-of-contents region."""
        if state["toc_depth"] > 0:
            state["toc_depth"] += 1
            return
        type_value = ""
        role = ""
        for key, value in attrs.items():
            if local_name(key) == "type":
                type_value = value
            elif local_name(key) == "role":
                role = value
        if "toc" in type_value.split() or role == "doc-toc":
            state["toc_start"] = len(self.book.passages)
            state["toc_depth"] = 1

    def _anchor(self, tag: str, attrs: dict[str, str], state: dict) -> None:
        """Record element IDs and hyperlink positions for chapter navigation."""
        element_id = attrs.get("id", "")
        if element_id:
            self.anchors[element_id] = len(self.book.passages) + (
                1 if tag in BLOCKS and state["text"].strip() else 0
            )
        if tag == "a" and "href" in attrs:
            self.links[len(self.book.passages)] = True

    def _chapter_element_end(self, tag: str, state: dict) -> None:
        """Process closing block, skipped-content, and table-of-contents elements."""
        if state["skip"]:
            if tag == state["skip"]:
                state["skip"] = ""
        elif tag in BLOCKS:
            self._add_text(state["text"])
            state["text"] = ""
        if state["toc_depth"] > 0:
            state["toc_depth"] -= 1
            if state["toc_depth"] == 0 and len(self.book.passages) > state["toc_start"]:
                self.toc_blocks[state["toc_start"]] = len(self.book.passages)

    def _img_src(self, attrs: dict[str, str], tag: str) -> str:
        """Extract a namespace-aware image source attribute from HTML or SVG image tags."""
        wanted = "href" if tag == "image" else "src"
        source = ""
        for key, value in attrs.items():
            if local_name(key) == wanted:
                source = value
                break
        if not source:
            source = attrs.get("href", "")
        return urllib.parse.unquote(source.split("#", 1)[0])

    def _chapter_image(self, tag: str, path: str, attrs: dict[str, str], state: dict) -> None:
        """Record either inline gaiji text or an EPUB illustration anchored before the next passage."""
        source = self._img_src(attrs, tag)
        image_path = resolve_zip_path(path, source)
        if tag == "img" and state["text"].strip():
            state["text"] += self._gaiji_char(image_path, source, attrs.get("alt", ""))
            return
        extension = posixpath.splitext(source)[1].lower()
        assert self.zip is not None
        if extension in IMAGE_EXTENSIONS and image_path in self.zip.namelist():
            index = len(self.book.passages)
            self.book.image_pages.setdefault(index, []).append(image_path)

    def _gaiji_char(self, zip_path: str, source: str, alt: str) -> str:
        """Represent an inline image as short alt text or the standard placeholder character."""
        # Book-to-VN additionally supports a user-editable gaiji.json hash map.
        # The config helper does not need it for presentation; short alt text is
        # exact, and unknown inline images use the same visible placeholder.
        return alt if alt and len(alt) <= GAIJI_ALT_MAX else "〓"

    def _add_text(self, raw: str) -> None:
        """Normalize raw chapter text, split it into passages, and retain ruby positions."""
        normalized = SPACE_RE.sub(" ", raw.replace("&nbsp;", " ")).strip()
        parsed = extract_ruby(normalized)
        text: str = parsed["text"]
        cursor = 0
        for chunk in split_text(text):
            offset = text.find(chunk, cursor)
            if offset < 0:
                offset = cursor
            cursor = offset + len(chunk)
            index = len(self.book.passages)
            self.book.passages.append(chunk)
            visible = spans_in(parsed["spans"], offset, offset + len(chunk))
            if visible:
                self.book.ruby_pages[index] = visible


def read_epub(path: str) -> EpubBook:
    """Parse an EPUB file and return its Book-to-VN-compatible book model."""
    return EpubParser(path).read()
