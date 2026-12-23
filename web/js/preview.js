/* Visual-novel preview rendering. */

/** Return the current unsaved line form values used by the visual preview. */
function currentVisualPatch() {
  // The form is initialized from the saved patch when a line is selected, so
  // it is the exact working style. Using it directly also makes unsaved
  // clearing visible immediately in the preview.
  return collectLinePatch();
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
  $("previewText").textContent = passage?.text || "";
}
