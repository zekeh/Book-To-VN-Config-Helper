/* Visual-novel preview rendering. */

/** Parse furigana for display, ignoring incomplete pairs while the user types. */
function safeParseFurigana(text) {
  try {
    return parseFurigana(text);
  } catch (error) {
    return {};
  }
}

/** Return positioned furigana spans using Book-to-VN's longest-key, gap-filling rules. */
function configuredFuriganaSpans(text, bookMap, lineMap, embedded = []) {
  const spans = (embedded || []).map((span) => ({
    start: Number(span.start),
    end: Number(span.end),
    reading: String(span.reading || ""),
    source: "embedded",
  })).filter((span) => (
    Number.isInteger(span.start)
    && Number.isInteger(span.end)
    && span.start >= 0
    && span.end > span.start
    && span.end <= text.length
    && span.reading
  ));
  const merged = { ...(bookMap || {}), ...(lineMap || {}) };
  const keys = Object.keys(merged).filter(Boolean).sort((a, b) => b.length - a.length);
  for (const key of keys) {
    let position = 0;
    while (position <= text.length) {
      const found = text.indexOf(key, position);
      if (found < 0) break;
      const end = found + key.length;
      position = end;
      if (spans.some((span) => found < span.end && end > span.start)) continue;
      spans.push({
        start: found,
        end,
        reading: merged[key],
        source: lineMap && lineMap[key] === merged[key] ? "line" : "book",
      });
    }
  }
  return spans.sort((a, b) => a.start - b.start);
}

/** Render plain text with non-overlapping furigana spans as HTML ruby elements. */
function renderRubyText(element, text, spans) {
  element.textContent = "";
  let cursor = 0;
  for (const span of spans) {
    if (span.start < cursor) continue;
    if (span.start > cursor) element.append(text.slice(cursor, span.start));
    const ruby = document.createElement("ruby");
    ruby.append(text.slice(span.start, span.end));
    const reading = document.createElement("rt");
    reading.textContent = span.reading;
    ruby.append(reading);
    element.append(ruby);
    cursor = span.end;
  }
  if (cursor < text.length) element.append(text.slice(cursor));
}

/** Show which book-wide, line-specific, and embedded readings apply to this passage. */
function renderApplicableFurigana(text, spans) {
  const output = $("inheritedFurigana");
  if (!output) return;
  const labels = { book: "Book-wide", line: "Line-specific", embedded: "EPUB" };
  const parts = [];
  for (const source of ["book", "line", "embedded"]) {
    const entries = [...new Set(
      spans.filter((span) => span.source === source)
        .map((span) => `${text.slice(span.start, span.end)}=${span.reading}`),
    )];
    if (entries.length) parts.push(`${labels[source]}: ${entries.join("; ")}`);
  }
  output.classList.toggle("hidden", parts.length === 0);
  output.textContent = parts.length ? `Furigana applied here — ${parts.join(" • ")}` : "";
}

/** Render the selected passage's embedded and configured furigana. */
function renderCurrentFurigana(passage) {
  if (!passage) return;
  const bookMap = safeParseFurigana($("bookFurigana").value);
  const lineMap = safeParseFurigana($("lineFurigana").value);
  const spans = configuredFuriganaSpans(passage.text, bookMap, lineMap, passage.ruby || []);
  renderRubyText($("passageText"), passage.text, spans);
  renderRubyText($("previewText"), passage.text, spans);
  renderApplicableFurigana(passage.text, spans);
}

/** Return the current unsaved line form values used by the visual preview. */
function currentVisualPatch() {
  // The form is initialized from the saved patch when a line is selected, so
  // it is the exact working style. Using it directly also makes unsaved
  // clearing visible immediately in the preview. Incomplete furigana pairs are
  // ignored while typing but remain validation errors when saved.
  return collectLinePatch(true);
}

/** Render the visual-novel preview from book, line, media, and temporary art state. */
function updatePreview() {
  if (!state.passages.length) return;
  const bookStyle = collectBookStyle();
  const patch = currentVisualPatch();
  const visual = { ...bookStyle, ...patch };
  const passage = state.passages[state.currentLine - 1];

  const bg = $("previewBg");
  if (visual.background) {
    bg.style.backgroundImage = `url("${mediaUrl(visual.background)}")`;
    bg.style.backgroundColor = "transparent";
  } else {
    bg.style.backgroundImage = "";
    bg.style.backgroundColor = "#4d4d4d";
  }

  const portrait = $("previewPortrait");
  if (visual.portrait) {
    portrait.src = mediaUrl(visual.portrait);
    portrait.classList.remove("hidden");
  } else portrait.classList.add("hidden");

  const image = $("previewImage");
  const temporaryArt = state.artPreview?.line === state.currentLine ? state.artPreview : null;
  const imagePath = temporaryArt?.path || visual.image;
  if (imagePath) {
    image.src = mediaUrl(imagePath);
    image.classList.remove("hidden");
  } else image.classList.add("hidden");
  const artNote = $("previewArtNote");
  artNote.classList.toggle("hidden", !temporaryArt);
  if (temporaryArt) artNote.textContent = `Unapplied EPUB image: ${temporaryArt.name}`;

  const textbox = $("previewTextbox");
  textbox.style.background = visual.textbox_color || "#18243BEF";
  textbox.style.color = visual.text_color || "#FFF3D9";
  textbox.style.fontSize = `${visual.font_size || 20}px`;
  textbox.style.textShadow = visual.outline_size
    ? `0 0 ${visual.outline_size}px ${visual.outline_color || "#000"}`
    : "";
  textbox.style.fontFamily = visual.font ? `"${fontFamilyFor(visual.font)}", serif` : "serif";
  $("previewSpeaker").textContent = visual.speaker || state.book?.title || "";
  $("previewSpeaker").style.color = visual.speaker_color || visual.text_color || "#FFD076";
  renderCurrentFurigana(passage);
}
