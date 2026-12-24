/* Application entry point: opening books, file browsing, color synchronization, and event wiring. */

/** Open a book, reset editor state, populate the workspace, and scan assets. */
async function openBook() {
  setStatus("Opening book…");
  const payload = await api("/api/open", {
    book_path: $("bookPath").value,
    art_epub_path: $("artEpubPath").value,
  });
  state.book = payload;
  state.passages = payload.passages;
  state.assets = [];
  state.patches = {};
  state.currentLine = 1;
  state.artSelections = {};
  state.artPreview = null;
  closeArtworkMatcher();
  mergeAssets([...(payload.embedded_assets || []), ...(payload.art_assets || [])]);
  $("bookTitle").textContent = payload.title;
  $("bookMeta").textContent = `${payload.type.toUpperCase()} • ${payload.passage_count} passages`;
  $("outputPath").value = `samples/${payload.title.replace(/[<>:"/\\|?*]+/g, "-").slice(0, 60) || "book"}-config.json`;
  $("workspace").classList.remove("hidden");
  renderLineList();
  showLine(1);
  updateArtworkButton();
  try {
    await scanAssets(false);
  } catch (error) {
    console.warn(error);
  }
  const openWarnings = payload.warnings || [];
  const configPath = $("configPath").value.trim();
  if (!configPath) {
    const warnings = openWarnings.length ? ` Warnings: ${openWarnings.join("; ")}` : "";
    setStatus(`Opened ${payload.passage_count} passages.${warnings}`);
    return;
  }
  try {
    const imported = await importConfigFromFile(configPath, false);
    const warnings = [...openWarnings, ...(imported.warnings || [])];
    const warningText = warnings.length ? ` Warnings: ${warnings.join("; ")}` : "";
    setStatus(`Opened ${payload.passage_count} passages. Imported configuration. Review inherited/ranged lines before exporting.${warningText}`, warnings.length > 0);
  } catch (error) {
    setStatus(`Opened ${payload.passage_count} passages, but config import failed: ${error.message}`, true);
  }
}

/** Open the native file picker and write the chosen path into an input. */
async function browse(targetInput, kind = "") {
  const result = await api("/api/pick_file", { kind });
  if (result.path) $(targetInput).value = result.path;
}

/** Convert a color field value into the six-digit format required by color pickers. */
function hexForPicker(value) {
  const match = String(value || "").match(/^#([0-9a-fA-F]{6})/);
  return match ? `#${match[1]}` : "#ffffff";
}

/** Synchronize one color picker from its text input. */
function syncColorInput(textInput, picker) {
  picker.value = hexForPicker(textInput.value);
}

/** Synchronize every book-level and line-level color picker pair. */
function syncAllColorInputs() {
  document.querySelectorAll("[data-color-for]").forEach((picker) => {
    syncColorInput(document.querySelector(`[data-book="${picker.dataset.colorFor}"]`), picker);
  });
  document.querySelectorAll("[data-line-color-for]").forEach((picker) => {
    syncColorInput($(picker.dataset.lineColorFor), picker);
  });
}

/** Attach all UI event handlers and keyboard shortcuts. */
function wireEvents() {
  $("openBook").onclick = () => openBook().catch((error) => setStatus(error.message, true));
  $("scanAssets").onclick = () => scanAssets().catch((error) => setStatus(error.message, true));
  $("browseBook").onclick = () => browse("bookPath", "book").catch(() => {});
  $("browseArt").onclick = () => browse("artEpubPath", "epub").catch(() => {});
  $("browseConfig").onclick = () => browse("configPath", "config").catch(() => {});
  $("prevLine").onclick = () => showLine(state.currentLine - 1);
  $("nextLine").onclick = () => showLine(state.currentLine + 1);
  $("jumpButton").onclick = () => showLine(Number.parseInt($("jumpLine").value, 10) || 1);
  $("jumpLine").onkeydown = (event) => {
    if (event.key === "Enter") showLine(Number.parseInt($("jumpLine").value, 10) || 1);
  };
  $("lineFilter").oninput = renderLineList;
  $("saveLine").onclick = () => {
    try { saveCurrentLine(); } catch (error) { setStatus(error.message, true); }
  };
  $("chapterLabel").onclick = useCurrentChapterRange;
  $("useChapterRange").onclick = useCurrentChapterRange;
  $("mergeRange").onclick = () => {
    try { applyToRange("merge"); } catch (error) { setStatus(error.message, true); }
  };
  $("replaceRange").onclick = () => {
    try { applyToRange("replace"); } catch (error) { setStatus(error.message, true); }
  };
  $("clearLine").onclick = () => {
    delete state.patches[state.currentLine];
    setLineForm({});
    renderLineList();
    refreshArtworkMatcher();
    setStatus(`Cleared line ${state.currentLine}.`);
  };
  $("generateFurigana").onclick = () => generateBookFurigana().catch((error) => setStatus(error.message, true));
  $("matchArtwork").onclick = openArtworkMatcher;
  $("closeArtwork").onclick = closeArtworkMatcher;
  $("closeArtworkBottom").onclick = closeArtworkMatcher;
  $("selectAllArtwork").onclick = selectRecommendedArtwork;
  $("selectNoArtwork").onclick = selectNoArtwork;
  $("applyArtwork").onclick = applySelectedArtwork;
  $("assetFilter").oninput = renderAssets;
  $("assetKindFilter").onchange = renderAssets;
  $("validateConfig").onclick = () => validateCurrent().catch((error) => {
    $("validationOutput").textContent = error.message;
    $("validationOutput").classList.add("error");
  });
  $("exportConfig").onclick = () => exportCurrent().catch((error) => {
    $("validationOutput").textContent = error.message;
    $("validationOutput").classList.add("error");
  });
  $("importConfig").onclick = async () => {
    try {
      const picked = await api("/api/pick_file", { kind: "config" });
      if (picked.path) {
        $("configPath").value = picked.path;
        await importConfigFromFile(picked.path);
      }
    } catch (error) {
      setStatus(error.message, true);
    }
  };
  for (const field of [...MEDIA_FIELDS, ...COLOR_FIELDS, ...NUMBER_FIELDS]) {
    if (!$(field)) continue;
    $(field).addEventListener("input", field === "image" ? () => {
      state.artPreview = null;
      updatePreview();
    } : updatePreview);
  }
  $("speaker").addEventListener("input", updatePreview);
  $("bookFurigana").addEventListener("input", updatePreview);
  $("lineFurigana").addEventListener("input", updatePreview);
  document.querySelectorAll("[data-book]").forEach((input) => input.addEventListener("input", updatePreview));
  document.querySelectorAll("[data-color-for]").forEach((picker) => {
    picker.addEventListener("input", () => {
      const target = document.querySelector(`[data-book="${picker.dataset.colorFor}"]`);
      const alpha = target.value.length === 9 ? target.value.slice(7) : "";
      target.value = picker.value + alpha;
      updatePreview();
    });
  });
  document.querySelectorAll("[data-line-color-for]").forEach((picker) => {
    picker.addEventListener("input", () => {
      const target = $(picker.dataset.lineColorFor);
      const alpha = target.value.length === 9 ? target.value.slice(7) : "";
      target.value = picker.value + alpha;
      updatePreview();
    });
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !$("artworkModal").classList.contains("hidden")) {
      closeArtworkMatcher();
      return;
    }
    if (!state.passages.length || ["INPUT", "TEXTAREA", "SELECT", "BUTTON"].includes(document.activeElement?.tagName)) return;
    if (event.key === "ArrowRight") showLine(state.currentLine + 1);
    else if (event.key === "ArrowLeft") showLine(state.currentLine - 1);
    else if (event.key.toLowerCase() === "s" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      saveCurrentLine();
    }
  });
}

wireEvents();
syncAllColorInputs();
