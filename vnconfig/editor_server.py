"""Local HTTP server and API handlers for the visual configuration editor."""

from __future__ import annotations

import json
import mimetypes
import os
from pathlib import Path
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .assets import MEDIA_TYPES, extract_epub_media, scan_asset_paths
from .book_payloads import epub_payload, srt_payload
from .config_import import load_config_import
from .config_model import validate_config, write_config
from .file_picker import pick_file
from .furigana import generate_configuration_furigana


def norm_file_key(path: str | Path) -> str:
    """Normalize a local path for consistent case-insensitive file permission checks."""
    return os.path.normcase(str(Path(path).expanduser().resolve()))


class EditorState:
    """Track local media files that the browser is allowed to load."""

    def __init__(self) -> None:
        """Initialize the thread-safe registry of local files the browser may load."""
        self.allowed_files: set[str] = set()
        self.lock = threading.Lock()

    def allow(self, paths: list[str]) -> None:
        """Register local paths as approved media files, ignoring paths that cannot resolve."""
        with self.lock:
            for path in paths:
                try:
                    self.allowed_files.add(norm_file_key(path))
                except OSError:
                    pass

    def allowed(self, path: str) -> bool:
        """Return whether a local path has been registered as approved media."""
        try:
            key = norm_file_key(path)
        except OSError:
            return False
        with self.lock:
            return key in self.allowed_files


STATE = EditorState()


class Handler(BaseHTTPRequestHandler):
    """Handle static editor files, approved media, and JSON API routes."""

    server_version = "BookToVNConfigHelper/1.0"

    def log_message(self, fmt: str, *args: object) -> None:
        """Write an HTTP access log entry with a timestamp."""
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def send_bytes(self, data: bytes, status: int = 200, content_type: str = "application/json; charset=utf-8") -> None:
        """Send raw response bytes with content, length, and no-cache headers."""
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, data: object, status: int = 200) -> None:
        """Serialize an object as JSON and send it as the HTTP response."""
        self.send_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"), status)

    def read_json(self) -> dict:
        """Read and validate a JSON object from the request body."""
        length = int(self.headers.get("Content-Length", "0"))
        try:
            value = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as exc:
            raise ValueError(f"Invalid JSON request: {exc}") from exc
        if not isinstance(value, dict):
            raise ValueError("JSON request must be an object")
        return value

    def do_GET(self) -> None:  # noqa: N802 - stdlib API
        """Serve editor static files or approved local media for GET requests."""
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/file":
            self.handle_media_file(parsed)
            return
        if parsed.path == "/":
            parsed = parsed._replace(path="/index.html")
        relative = urllib.parse.unquote(parsed.path).lstrip("/")
        web_root = self.server.web_root
        target = (web_root / relative).resolve()
        if not target.is_relative_to(web_root) or not target.is_file():
            self.send_json({"error": "Not found"}, 404)
            return
        content_type = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        self.send_bytes(target.read_bytes(), 200, content_type)

    def handle_media_file(self, parsed: urllib.parse.ParseResult) -> None:
        """Serve a previously registered local media file after validating its type."""
        query = urllib.parse.parse_qs(parsed.query)
        path = query.get("path", [""])[0]
        if not path or not STATE.allowed(path):
            self.send_json({"error": "File has not been registered as an asset"}, 403)
            return
        target = Path(path).expanduser().resolve()
        if target.suffix.lower() not in MEDIA_TYPES or not target.is_file():
            self.send_json({"error": "Unsupported or missing media file"}, 404)
            return
        content_type = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        self.send_bytes(target.read_bytes(), 200, content_type)

    def do_POST(self) -> None:  # noqa: N802 - stdlib API
        """Dispatch JSON API requests and convert handler failures into HTTP errors."""
        try:
            data = self.read_json()
            route = urllib.parse.urlparse(self.path).path
            handlers = {
                "/api/open": self.api_open,
                "/api/scan": self.api_scan,
                "/api/extract_epub": self.api_extract_epub,
                "/api/validate": self.api_validate,
                "/api/export": self.api_export,
                "/api/pick_file": self.api_pick_file,
                "/api/import_config": self.api_import_config,
                "/api/generate_furigana": self.api_generate_furigana,
            }
            if route not in handlers:
                self.send_json({"error": "Unknown API route"}, 404)
                return
            handlers[route](data)
        except Exception as exc:
            self.send_json({"error": str(exc)}, 400)

    def api_open(self, data: dict) -> None:
        """Open the selected EPUB or SRT and return its parsed editor payload."""
        path = str(data.get("book_path", "")).strip().strip('"')
        if not path:
            raise ValueError("Choose an EPUB or SRT file first.")
        suffix = Path(path).suffix.lower()
        if suffix == ".epub":
            payload = epub_payload(path, STATE.allow)
        elif suffix == ".srt":
            payload = srt_payload(path, str(data.get("art_epub_path", "")).strip().strip('"'), STATE.allow)
        else:
            raise ValueError("Book path must be an .epub or .srt file.")
        self.send_json(payload)

    def api_scan(self, data: dict) -> None:
        """Scan user-supplied asset paths and register the discovered media files."""
        paths = data.get("paths", [])
        if isinstance(paths, str):
            paths = [part.strip() for part in paths.split(";")]
        if not isinstance(paths, list):
            raise ValueError("paths must be a list or semicolon-separated string")
        result = scan_asset_paths([str(path) for path in paths])
        STATE.allow([item["path"] for item in result["assets"]])
        self.send_json(result)

    def api_extract_epub(self, data: dict) -> None:
        """Extract media from an EPUB and register the extracted files."""
        path = str(data.get("path", "")).strip().strip('"')
        if not path:
            raise ValueError("Missing EPUB path")
        result = extract_epub_media(path)
        STATE.allow([item["path"] for item in result["assets"]])
        self.send_json(result)

    def api_validate(self, data: dict) -> None:
        """Validate a configuration payload against the current passage count."""
        config = data.get("config")
        count = int(data.get("passage_count", 0))
        if not isinstance(config, dict):
            raise ValueError("config must be an object")
        self.send_json({"problems": validate_config(config, count)})

    def api_generate_furigana(self, data: dict) -> None:
        """Generate compact book-wide and context-specific furigana mappings."""
        passages = data.get("passages")
        if not isinstance(passages, list) or any(not isinstance(passage, str) for passage in passages):
            raise ValueError("passages must be a list of strings")
        book_overrides = data.get("book_overrides", {})
        line_overrides = data.get("line_overrides", {})
        if not isinstance(book_overrides, dict):
            raise ValueError("book_overrides must be an object")
        if not isinstance(line_overrides, dict):
            raise ValueError("line_overrides must be an object")
        self.send_json(generate_configuration_furigana(passages, book_overrides, line_overrides))

    def api_import_config(self, data: dict) -> None:
        """Load a previously exported config and register its existing media files."""
        path = str(data.get("path", "")).strip().strip('"')
        if not path:
            raise ValueError("Missing config path")
        result = load_config_import(path)
        passage_count = int(data.get("passage_count", 0) or 0)
        if passage_count:
            validation_warnings = validate_config(result["config"], passage_count)
            result["warnings"] = list(dict.fromkeys([
                *result["warnings"],
                *(f"Config validation: {problem}" for problem in validation_warnings),
            ]))
        STATE.allow(result["media_paths"])
        self.send_json(result)

    def api_export(self, data: dict) -> None:
        """Validate and write a configuration JSON, optionally copying local media."""
        config = data.get("config")
        if not isinstance(config, dict):
            raise ValueError("config must be an object")
        output = str(data.get("output_path", "")).strip().strip('"')
        if not output:
            raise ValueError("Choose an output JSON path")
        count = int(data.get("passage_count", 0))
        portable = write_config(config, output, count, bool(data.get("copy_media", True)))
        self.send_json({
            "ok": True,
            "output_path": str(Path(output).expanduser().resolve()),
            "config": portable,
        })

    def api_pick_file(self, data: dict) -> None:
        """Open the native file picker and return the selected path."""
        self.send_json({"path": pick_file(str(data.get("kind", "")))})


class BookServer(ThreadingHTTPServer):
    """Threaded HTTP server carrying the editor static-file root."""

    allow_reuse_address = False
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], handler_class: type[Handler], web_root: str | Path) -> None:
        """Initialize the HTTP server with the directory used for static files."""
        self.web_root = Path(web_root).resolve()
        super().__init__(server_address, handler_class)


def create_server(host: str, port: int, web_root: str | Path) -> BookServer:
    """Create the HTTP server, falling back to an ephemeral port when needed."""
    try:
        return BookServer((host, port), Handler, web_root)
    except OSError:
        if port == 0:
            raise
        server = BookServer((host, 0), Handler, web_root)
        print(f"Port {port} is unavailable; using port {server.server_address[1]} instead.")
        return server
