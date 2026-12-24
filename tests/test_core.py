from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import app as editor_app
import vnconfig.book_payloads as book_payloads
from vnconfig.artwork import align_epub_art_to_srt
from vnconfig.config_import import load_config_import
from vnconfig.config_model import compress_line_patches, validate_config, write_config
from vnconfig.epub_parser import EpubBook, read_epub
from vnconfig.furigana import build_configuration_maps, generate_configuration_furigana, split_reading
from vnconfig.srt_parser import SrtBook, SrtCue, read_srt


ROOT = Path(__file__).resolve().parents[1]
BOOKS = ROOT / "assets" / "books"
ASSETS = ROOT / "assets"


class ParserTests(unittest.TestCase):
    def test_alice_passage_numbers_match_book_to_vn_documentation(self) -> None:
        """Verify Alice EPUB passage splitting and chapter numbering match documented behavior."""
        book = read_epub(str(BOOKS / "alice-in-wonderland.epub"))
        self.assertEqual(len(book.passages), 1392)
        self.assertEqual(book.chapter_starts[0], 28)  # zero-based: displayed as line 29
        self.assertIn("CHAPTER I", book.chapter_titles[0])
        self.assertEqual(book.chapter_starts[1], 103)  # displayed as line 104
        self.assertIn("rabbit-hole", book.passages[37].lower())

    def test_image_only_chapter_title_navigation_applies_to_following_text(self) -> None:
        """Verify EPUB navigation targeting an image-only title page labels the following text."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "image-title.epub"
            with zipfile.ZipFile(path, "w") as epub:
                epub.writestr("META-INF/container.xml", """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>""")
                epub.writestr("OEBPS/content.opf", """<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Test</dc:title></metadata><manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="title" href="title.xhtml" media-type="application/xhtml+xml"/><item id="text" href="text.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="title"/><itemref idref="text"/></spine></package>""")
                epub.writestr("OEBPS/nav.xhtml", """<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body><nav epub:type="toc"><ol><li><a href="title.xhtml">第一章　開始</a></li></ol></nav></body></html>""")
                epub.writestr("OEBPS/title.xhtml", """<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body><h1><img src="title.jpg" alt=""/></h1></body></html>""")
                epub.writestr("OEBPS/text.xhtml", """<?xml version="1.0"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body><p>Chapter text.</p></body></html>""")
                epub.writestr("OEBPS/title.jpg", b"fake image")
            book = read_epub(str(path))
        self.assertEqual(book.passages, ["Chapter text."])
        self.assertEqual(book.chapter_starts, [0])
        self.assertEqual(book.chapter_titles, ["第一章 開始"])
        self.assertEqual(book.chapter_end, 1)
        self.assertEqual(book.image_pages[0], ["OEBPS/title.jpg"])

    def test_srt_and_epub_art_alignment(self) -> None:
        """Verify EPUB illustrations align to the expected subtitle cues."""
        srt = read_srt(str(BOOKS / "gongitsune.srt"))
        epub = read_epub(str(BOOKS / "gongitsune.epub"))
        self.assertEqual(len(srt.passages), 277)
        aligned = align_epub_art_to_srt(epub, srt)
        self.assertIn(13, aligned)
        self.assertIn(24, aligned)
        self.assertIn(260, aligned)
        self.assertEqual(aligned[13], ["EPUB/Content/01.jpg"])

    def test_epub_image_positions_target_the_following_passage(self) -> None:
        """Verify EPUB image anchors point at the following passage."""
        book = read_epub(str(BOOKS / "gongitsune.epub"))
        self.assertEqual(book.image_pages[2], ["EPUB/Content/00.jpg"])
        self.assertEqual(book.image_pages[6], ["EPUB/Content/01.jpg"])
        self.assertEqual(book.image_pages[128], ["EPUB/Content/09.jpg"])

    def test_repeated_anchor_text_aligns_in_reading_order(self) -> None:
        """Verify repeated anchor phrases are matched sequentially in reading order."""
        phrase = "The fox ran through the forest again and again"
        epub = EpubBook(
            path="art.epub",
            passages=[f"{phrase} first.", f"{phrase} second."],
            image_pages={0: ["first.png"], 1: ["second.png"]},
        )
        passages = ["intro", f"{phrase} first.", "middle", f"{phrase} second."]
        srt = SrtBook(
            path="book.srt",
            title="book",
            passages=passages,
            cues=[SrtCue(text=text, start_ms=0, end_ms=1) for text in passages],
        )
        aligned = align_epub_art_to_srt(epub, srt)
        self.assertEqual(aligned[2], ["first.png"])
        self.assertEqual(aligned[4], ["second.png"])

    def test_epub_payload_merges_images_clamped_to_the_same_line(self) -> None:
        """Verify multiple EPUB images clamped to one displayed line are all preserved."""
        book = EpubBook(
            path="dummy.epub",
            passages=["only passage"],
            image_pages={0: ["images/a.png"], 1: ["images/b.png"]},
        )
        extracted = {
            "assets": [],
            "zip_map": {"images/a.png": "/tmp/a.png", "images/b.png": "/tmp/b.png"},
            "errors": [],
        }
        with patch.object(book_payloads, "read_epub", return_value=book), patch.object(
            book_payloads, "extract_epub_media", return_value=extracted
        ):
            payload = book_payloads.epub_payload("dummy.epub")
        self.assertEqual(
            [image["zip_path"] for image in payload["image_pages"]["1"]],
            ["images/a.png", "images/b.png"],
        )


class FuriganaTests(unittest.TestCase):
    def test_split_reading_aligns_okurigana(self) -> None:
        """Verify generated readings exclude trailing and internal okurigana."""
        self.assertEqual(split_reading("澱ん", "ヨドン"), [("澱", "よど")])
        self.assertEqual(split_reading("出会っ", "デアッ"), [("出会", "であ")])
        self.assertEqual(split_reading("駆け抜け", "カケヌケ"), [("駆", "か"), ("抜", "ぬ")])
        self.assertEqual(split_reading("街角", "マチカド"), [("街角", "まちかど")])
        self.assertEqual(split_reading("五、六", "ゴロク"), [("五、六", "ごろく")])

    def test_generation_builds_book_wide_pairs(self) -> None:
        """Verify MeCab-generated passages become config text/reading pairs."""
        result = generate_configuration_furigana([
            "澱んだ街角で僕らは出会った。",
            "お茶にお煎餅、よく合いますね",
        ])
        self.assertEqual(result["furigana"]["街角"], "まちかど")
        self.assertEqual(result["furigana"]["出会"], "であ")
        self.assertEqual(result["furigana"]["煎餅"], "せんべい")
        self.assertEqual(result["furigana"]["合"], "あ")
        self.assertEqual(result["stats"]["unresolved_tokens"], 0)

    def test_generation_merges_contiguous_kanji_across_token_boundaries(self) -> None:
        """Verify tokenizer boundaries do not fragment compounds such as 人食い遊園地."""
        result = generate_configuration_furigana(["「人食い遊園地、ってのがあるんだけどさ」"])
        self.assertEqual(result["furigana"]["人食"], "ひとぐ")
        self.assertEqual(result["furigana"]["遊園地"], "ゆうえんち")
        self.assertNotIn("人", result["furigana"])
        self.assertNotIn("食", result["furigana"])

    def test_generation_includes_chokugo(self) -> None:
        """Verify the regression passage generates 直後 as a book-wide reading."""
        result = generate_configuration_furigana(["直後、ぎょっとした。"])
        self.assertEqual(result["furigana"], {"直後": "ちょくご"})
        self.assertEqual(result["lines"], {})

    def test_conflicting_readings_are_line_specific(self) -> None:
        """Verify ambiguous terms stay out of the book-wide map and use line entries."""
        result = build_configuration_maps([
            [("猫", "ねこ"), ("生", "い")],
            [("生", "は")],
        ])
        self.assertEqual(result["furigana"], {"猫": "ねこ"})
        self.assertEqual(result["lines"], {"1": {"生": "い"}, "2": {"生": "は"}})
        self.assertEqual(result["stats"]["ambiguous_terms"], 1)

    def test_manual_book_override_is_not_generated(self) -> None:
        """Verify an existing book-wide reading always wins over generated readings."""
        result = build_configuration_maps(
            [[("猫", "ねこ")]],
            book_overrides={"猫": "ねこ"},
        )
        self.assertEqual(result["furigana"], {})
        self.assertEqual(result["stats"]["annotations"], 0)


class ServerTests(unittest.TestCase):
    def test_server_falls_back_to_an_ephemeral_port_when_requested_port_is_busy(self) -> None:
        """Verify server startup chooses a free port when the requested port is occupied."""
        first = editor_app.create_server("127.0.0.1", 0)
        second = None
        try:
            occupied_port = first.server_address[1]
            with contextlib.redirect_stdout(io.StringIO()):
                second = editor_app.create_server("127.0.0.1", occupied_port)
            self.assertNotEqual(second.server_address[1], occupied_port)
        finally:
            first.server_close()
            if second is not None:
                second.server_close()


class ConfigTests(unittest.TestCase):
    def test_compresses_consecutive_identical_patches(self) -> None:
        """Verify identical consecutive line patches are compressed into inclusive ranges."""
        blocks = compress_line_patches({
            1: {"speaker": "A"},
            2: {"speaker": "A"},
            4: {"speaker": "B"},
        })
        self.assertEqual(blocks, [
            {"line": "1-2", "speaker": "A"},
            {"line": 4, "speaker": "B"},
        ])

    def test_validate_and_export_copies_media(self) -> None:
        """Verify export validation copies media beside the JSON and rewrites paths."""
        background = ASSETS / "backgrounds" / "day.png"
        portrait = ASSETS / "portraits" / "Icons_01.png"
        config = {
            "text_color": "#FFF3D9",
            "lines": [
                {"line": "1-2", "background": str(background), "speaker": "Tester"},
                {"line": 2, "portrait": str(portrait)},
            ],
        }
        self.assertEqual(validate_config(config, 2), [])
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "sample.json"
            portable = write_config(config, str(output), 2)
            self.assertTrue(output.is_file())
            first = portable["lines"][0]["background"]
            second = portable["lines"][1]["portrait"]
            self.assertEqual(first, "sample_assets/background/day.png")
            self.assertEqual(second, "sample_assets/portrait/Icons_01.png")
            self.assertTrue((output.parent / "sample_assets" / "background" / "day.png").is_file())
            self.assertTrue((output.parent / "sample_assets" / "portrait" / "Icons_01.png").is_file())
            json.loads(output.read_text(encoding="utf-8"))

    def test_invalid_range_is_reported(self) -> None:
        """Verify invalid descending or out-of-range line ranges produce validation errors."""
        problems = validate_config({"lines": [{"line": "3-2", "speaker": "Bad"}]}, 4)
        self.assertTrue(any("Invalid line or range" in problem for problem in problems))

    def test_import_resolves_media_relative_to_config(self) -> None:
        """Verify importing a portable config resolves and registers its relative media files."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            media = root / "sample_assets" / "background" / "day.png"
            media.parent.mkdir(parents=True)
            media.write_bytes((ASSETS / "backgrounds" / "day.png").read_bytes())
            config_path = root / "sample.json"
            config_path.write_text(json.dumps({
                "text_color": "#FFF3D9",
                "lines": [{"line": "1-2", "background": "sample_assets/background/day.png"}],
            }), encoding="utf-8")

            result = load_config_import(str(config_path))

            self.assertEqual(result["media_paths"], [str(media.resolve())])
            self.assertEqual(result["config"]["lines"][0]["background"], str(media.resolve()))
            self.assertEqual(result["assets"][0]["path"], str(media.resolve()))
            self.assertEqual(result["warnings"], [])

    def test_import_reports_missing_media_without_rewriting_it(self) -> None:
        """Verify missing imported media produces a warning and keeps the original value."""
        with tempfile.TemporaryDirectory() as temporary:
            config_path = Path(temporary) / "sample.json"
            config_path.write_text(json.dumps({
                "lines": [{"line": 1, "background": "missing/background.png"}],
            }), encoding="utf-8")

            result = load_config_import(str(config_path))

            self.assertEqual(result["config"]["lines"][0]["background"], "missing/background.png")
            self.assertEqual(result["media_paths"], [])
            self.assertTrue(any("Missing imported media file" in warning for warning in result["warnings"]))


if __name__ == "__main__":
    unittest.main()
