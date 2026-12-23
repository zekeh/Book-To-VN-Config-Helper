"""Native file-picker integration used by the local editor."""

from __future__ import annotations


def pick_file(kind: str = "") -> str:
    """Open a native file picker when available (desktop convenience)."""
    try:
        import tkinter as tk
        from tkinter import filedialog

        if kind == "config":
            title = "Choose a config JSON file"
            filetypes = [("JSON", "*.json"), ("All files", "*.*")]
        elif kind == "book":
            title = "Choose an EPUB or SRT book"
            filetypes = [("Books", "*.epub *.srt"), ("EPUB", "*.epub"), ("SRT", "*.srt"), ("All files", "*.*")]
        elif kind == "epub":
            title = "Choose an EPUB file"
            filetypes = [("EPUB", "*.epub"), ("All files", "*.*")]
        else:
            title = "Choose an EPUB, SRT, JSON, or media asset"
            filetypes = [
                ("Books and configs", "*.epub *.srt *.json"),
                ("EPUB", "*.epub"),
                ("SRT", "*.srt"),
                ("JSON", "*.json"),
                ("All files", "*.*"),
            ]

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        filename = filedialog.askopenfilename(title=title, filetypes=filetypes)
        root.destroy()
        return filename or ""
    except Exception:
        return ""
