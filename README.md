# Project notes

- Install runtime dependencies with `python -m pip install -r requirements.txt`. They are required for furigana generation; the rest of the editor uses only the standard library.
- Run the app with `python app.py` (use `--no-browser` for a headless/manual browser workflow).
- Open a Japanese EPUB or SRT, expand **Book-wide defaults**, and choose **Generate furigana from book**. Unique readings are written as book-wide `furigana` pairs. When one surface has multiple contextual readings, the generated entries are written into per-line `furigana` configuration instead. Existing manual readings are preserved, and exporting writes all of them into the JSON format documented by Book-to-VN.
- To configure a whole EPUB chapter, select any line in it, click the chapter title (or **Use chapter range**), then choose **Merge into range** or **Replace range**. Chapter ranges follow Book-to-VN's detected story chapters and exclude back matter.
- Generation uses the maintained `fugashi` MeCab binding with IPAdic rather than the old `furigana` PyPI package, which does not declare its MeCab dependency and is difficult to bundle on Windows.
- Run automated tests with `python -m unittest discover -s tests -v`.
- Check frontend JavaScript syntax with `node --check web/app.js`.
- Build the standalone executable with `python build_exe.py`; install dependencies first with `python -m pip install -r requirements.txt -r requirements-build.txt` if needed. The executable is written to `dist/BookToVNConfigHelper.exe` on Windows. Use `python build_exe.py --windowed` for a build without a console window.
