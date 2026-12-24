/* Configuration assembly, import, validation, and export behavior. */

/** Collect nonempty book-level style values from the form. */
function collectBookStyle() {
  const style = {};
  document.querySelectorAll("[data-book]").forEach((input) => {
    const field = input.dataset.book;
    let value = input.value;
    if (!String(value).trim()) return;
    if (NUMBER_FIELDS.includes(field)) value = parseInteger(value);
    if (value !== undefined) style[field] = value;
  });
  return style;
}

/** Populate book-level style inputs from a configuration style object. */
function setBookStyle(style = {}) {
  document.querySelectorAll("[data-book]").forEach((input) => {
    const field = input.dataset.book;
    const value = style[field] ?? "";
    if (input.tagName === "SELECT") setSelectValue(input, value);
    else input.value = value;
  });
  syncAllColorInputs();
}

/** Compress identical consecutive line patches into ordered range blocks. */
function compressPatches() {
  const numeric = Object.keys(state.patches).map(Number).sort((a, b) => a - b);
  const blocks = [];
  let index = 0;
  while (index < numeric.length) {
    const start = numeric[index];
    const patch = state.patches[start];
    let end = start;
    while (index + 1 < numeric.length && numeric[index + 1] === end + 1 && samePatch(state.patches[numeric[index + 1]], patch)) {
      index += 1;
      end = numeric[index];
    }
    blocks.push({ line: start === end ? start : `${start}-${end}`, ...copyPatch(patch) });
    index += 1;
  }
  return blocks;
}

/** Build the complete exportable configuration from current form state. */
function buildConfig() {
  const config = collectBookStyle();
  const furigana = parseFurigana($("bookFurigana").value);
  if (Object.keys(furigana).length) config.furigana = furigana;
  config.lines = compressPatches();
  return config;
}

/** Expand an imported line number or range within the current passage count. */
function expandRangeKey(key, target) {
  const match = String(key).match(/^\s*(\d+)\s*(?:-\s*(\d+)\s*)?$/);
  if (!match) throw new Error(`Invalid imported line range '${key}'`);
  const first = Number.parseInt(match[1], 10);
  const last = Number.parseInt(match[2] || match[1], 10);
  const lines = [];
  for (let line = first; line <= Math.min(last, state.passages.length); line += 1) lines.push(line);
  return lines;
}

/** Parse imported line blocks into per-line patches before changing editor state. */
function parseImportedLinePatches(entries) {
  const patches = {};
  const blocks = Array.isArray(entries)
    ? entries.map((block) => {
      const copy = { ...block };
      const key = copy.line;
      delete copy.line;
      return [key, copy];
    })
    : Object.entries(entries || {});
  for (const [key, patch] of blocks) {
    if (!patch || typeof patch !== "object") continue;
    for (const line of expandRangeKey(key)) {
      patches[line] = { ...(patches[line] || {}), ...copyPatch(patch) };
    }
  }
  return patches;
}

/** Import book styles, furigana, and ranged line patches into the editor. */
function importConfigData(config) {
  if (!config || typeof config !== "object") throw new Error("Config JSON must contain an object");
  const patches = parseImportedLinePatches(config.lines || []);
  const style = {};
  for (const field of [...ALL_STYLE_FIELDS]) if (config[field] !== undefined) style[field] = config[field];
  state.patches = patches;
  setBookStyle(style);
  $("bookFurigana").value = furiganaText(config.furigana);
  renderLineList();
  showLine(state.currentLine);
  refreshArtworkMatcher();
  setStatus("Imported configuration. Review inherited/ranged lines before exporting.");
}

/** Load a previously exported config through the backend and apply it to the editor. */
async function importConfigFromFile(path, showMessage = true) {
  setStatus("Importing configuration…");
  const result = await api("/api/import_config", {
    path,
    passage_count: state.passages.length,
  });
  mergeAssets(result.assets || []);
  importConfigData(result.config);
  const warnings = result.warnings?.length ? ` Warnings: ${result.warnings.join("; ")}` : "";
  if (showMessage) {
    setStatus(`Imported configuration. Review inherited/ranged lines before exporting.${warnings}`, Boolean(result.warnings?.length));
  }
  return result;
}

/** Return existing line-level furigana overrides keyed by one-based line number. */
function lineFuriganaOverrides() {
  const overrides = {};
  for (const [line, patch] of Object.entries(state.patches)) {
    if (patch.furigana && Object.keys(patch.furigana).length) overrides[line] = patch.furigana;
  }
  return overrides;
}

/** Generate furigana for the whole book and merge it into editable configuration state. */
async function generateBookFurigana() {
  if (!state.passages.length) return;
  setStatus("Generating furigana…");
  const existing = parseFurigana($("bookFurigana").value);
  const result = await api("/api/generate_furigana", {
    passages: state.passages.map((passage) => passage.text),
    book_overrides: existing,
    line_overrides: lineFuriganaOverrides(),
  });

  $("bookFurigana").value = furiganaText({ ...(result.furigana || {}), ...existing });
  for (const [line, generated] of Object.entries(result.lines || {})) {
    const patch = { ...(state.patches[line] || {}) };
    patch.furigana = { ...generated, ...(patch.furigana || {}) };
    state.patches[line] = patch;
  }
  renderLineList();
  setLineForm(state.patches[state.currentLine] || {});

  const stats = result.stats || {};
  const linePart = stats.line_entries
    ? ` and ${stats.line_entries} line-specific entries on ${stats.lines_with_entries} lines`
    : "";
  const ambiguousPart = stats.ambiguous_terms
    ? ` ${stats.ambiguous_terms} ambiguous terms use their context-specific readings per line.`
    : "";
  const unresolvedPart = stats.unresolved_tokens
    ? ` ${stats.unresolved_tokens} tokens need manual readings.`
    : "";
  setStatus(
    `Generated ${stats.book_entries || 0} book-wide furigana entries${linePart}. Existing entries were kept.${ambiguousPart}${unresolvedPart}`,
    Boolean(stats.unresolved_tokens),
  );
}

/** Validate the current configuration and display any compatibility problems. */
async function validateCurrent() {
  const output = $("validationOutput");
  output.classList.remove("error");
  const result = await api("/api/validate", {
    config: buildConfig(),
    passage_count: state.passages.length,
  });
  output.textContent = result.problems.length ? result.problems.join("\n") : "Configuration is valid for Book-to-VN.";
  output.classList.toggle("error", result.problems.length > 0);
}

/** Export the current configuration and display the output location. */
async function exportCurrent() {
  const output = $("validationOutput");
  output.classList.remove("error");
  output.textContent = "Exporting…";
  const result = await api("/api/export", {
    config: buildConfig(),
    passage_count: state.passages.length,
    output_path: $("outputPath").value,
    copy_media: $("copyMedia").checked,
  });
  output.textContent = `Exported:\n${result.output_path}\n\nMedia was copied beside the JSON where needed.`;
  setStatus(`Exported ${result.output_path}`);
}
