/* Line editing forms, ranges, navigation, and passage-list rendering. */

/** Collect nonempty line-level form values into a configuration patch. */
function collectLinePatch(lenient = false) {
  const patch = {};
  const speaker = $("speaker").value;
  if (speaker.trim()) patch.speaker = speaker;
  for (const field of MEDIA_FIELDS) {
    const value = $(field).value.trim();
    if (value) patch[field] = value;
  }
  for (const field of COLOR_FIELDS) {
    const value = $(field).value.trim();
    if (value) patch[field] = value;
  }
  for (const field of NUMBER_FIELDS) {
    const value = parseInteger($(field).value);
    if (value !== undefined) patch[field] = value;
  }
  try {
    const furigana = parseFurigana($("lineFurigana").value);
    if (Object.keys(furigana).length) patch.furigana = furigana;
  } catch (error) {
    if (!lenient) throw error;
  }
  return patch;
}

/** Populate the line editor form from a patch and refresh dependent UI. */
function setLineForm(patch = {}) {
  $("speaker").value = patch.speaker || "";
  for (const field of MEDIA_FIELDS) setSelectValue($(field), patch[field] || "");
  for (const field of COLOR_FIELDS) $(field).value = patch[field] || "";
  for (const field of NUMBER_FIELDS) $(field).value = patch[field] ?? "";
  $("lineFurigana").value = furiganaText(patch.furigana);
  syncAllColorInputs();
  updatePreview();
}

/** Save or clear the current line patch and refresh dependent displays. */
function saveCurrentLine() {
  const patch = collectLinePatch();
  if (Object.keys(patch).length) state.patches[state.currentLine] = patch;
  else delete state.patches[state.currentLine];
  renderLineList();
  refreshArtworkMatcher();
  setStatus(`Saved line ${state.currentLine}.`);
}

/** Merge or replace the current patch across an inclusive line range. */
function applyToRange(mode) {
  const [first, last] = parseRange($("rangeInput").value, state.currentLine);
  const incoming = collectLinePatch();
  for (let line = first; line <= last; line += 1) {
    if (mode === "replace") {
      if (Object.keys(incoming).length) state.patches[line] = copyPatch(incoming);
      else delete state.patches[line];
    } else {
      state.patches[line] = { ...(state.patches[line] || {}), ...copyPatch(incoming) };
      if (!Object.keys(state.patches[line]).length) delete state.patches[line];
    }
  }
  renderLineList();
  refreshArtworkMatcher();
  setStatus(`${mode === "replace" ? "Replaced" : "Merged into"} lines ${first}-${last}.`);
}

/** Return the latest chapter title at or before a line. */
function chapterForLine(line) {
  if (!state.book || !state.book.chapter_starts.length) return "";
  let result = "";
  state.book.chapter_starts.forEach((start, index) => {
    if (start <= line) result = state.book.chapter_titles[index] || `Chapter ${index + 1}`;
  });
  return result;
}

/** Select a line and update the form, passage list, chapter, and preview. */
function showLine(line, keepForm = false) {
  if (!state.passages.length) return;
  state.artPreview = null;
  state.currentLine = Math.min(Math.max(1, line), state.passages.length);
  const passage = state.passages[state.currentLine - 1];
  $("currentLineLabel").textContent = `${state.currentLine} / ${state.passages.length}`;
  $("chapterLabel").textContent = chapterForLine(state.currentLine);
  $("passageText").textContent = passage.text;
  $("jumpLine").value = state.currentLine;
  $("rangeInput").placeholder = `${state.currentLine}-${Math.min(state.passages.length, state.currentLine + 8)}`;
  renderArtSuggestion();
  if (!keepForm) setLineForm(state.patches[state.currentLine] || {});
  document.querySelectorAll(".line-row.active").forEach((row) => row.classList.remove("active"));
  const active = document.querySelector(`.line-row[data-line="${state.currentLine}"]`);
  if (active) {
    active.classList.add("active");
    active.scrollIntoView({ block: "nearest" });
  }
  updatePreview();
}

/** Return compact letters summarizing which patch fields are configured. */
function badgeForPatch(patch) {
  if (!patch) return "";
  const badges = [];
  if (patch.background) badges.push("B");
  if (patch.portrait) badges.push("P");
  if (patch.image) badges.push("I");
  if (patch.music) badges.push("M");
  if (patch.voice) badges.push("V");
  if (patch.speaker) badges.push("S");
  if (patch.furigana) badges.push("F");
  return badges.join("");
}

/** Render the filtered passage list with chapter, active, and configured states. */
function renderLineList() {
  const list = $("lineList");
  const filter = $("lineFilter").value.trim().toLowerCase();
  list.innerHTML = "";
  const fragment = document.createDocumentFragment();
  const chapterStarts = new Set(state.book?.chapter_starts || []);
  for (const passage of state.passages) {
    if (filter && !passage.text.toLowerCase().includes(filter)) continue;
    const row = document.createElement("div");
    row.className = "line-row";
    row.dataset.line = passage.line;
    if (state.patches[passage.line]) row.classList.add("configured");
    if (chapterStarts.has(passage.line)) row.classList.add("chapter");
    if (passage.line === state.currentLine) row.classList.add("active");
    const number = document.createElement("span");
    number.className = "line-number";
    number.textContent = passage.line;
    const text = document.createElement("span");
    text.className = "line-text";
    text.textContent = passage.text.replace(/\n/g, " ");
    text.title = passage.text;
    const badges = document.createElement("span");
    badges.className = "line-badges";
    badges.textContent = badgeForPatch(state.patches[passage.line]);
    row.append(number, text, badges);
    row.onclick = () => showLine(passage.line);
    fragment.appendChild(row);
  }
  list.appendChild(fragment);
}
