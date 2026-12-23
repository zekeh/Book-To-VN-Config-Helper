# Project notes

- Run the app with `python app.py` (use `--no-browser` for a headless/manual browser workflow).
- Run automated tests with `python -m unittest discover -s tests -v`.
- Check frontend JavaScript syntax with `node --check web/app.js`.
- Build the standalone executable with `python build_exe.py`; install build dependencies first with `python -m pip install -r requirements-build.txt` if needed. The executable is written to `dist/BookToVNConfigHelper.exe` on Windows. Use `python build_exe.py --windowed` for a build without a console window.
