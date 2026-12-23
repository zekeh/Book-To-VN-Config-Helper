/* EPUB artwork review dialog, preview, application, removal, and per-line suggestions. */

/** Create a small artwork status badge with optional styling and tooltip. */
function artworkStatusBadge(text, className = "", title = "") {
  const badge = document.createElement("span");
  badge.className = `artwork-status ${className}`.trim();
  badge.textContent = text;
  if (title) badge.title = title;
  return badge;
}

/** Temporarily preview an unapplied artwork candidate on its target line. */
function previewArtworkMatch(candidate) {
  if (!candidate.path) return;
  const preview = { line: candidate.line, path: candidate.path, name: candidate.name };
  showLine(candidate.line);
  state.artPreview = preview;
  updatePreview();
  $("preview").scrollIntoView({ block: "nearest" });
  setStatus(`Previewing unapplied EPUB image '${candidate.name}' on line ${candidate.line}.`);
}

/** Render selectable artwork match cards with thumbnails, statuses, and actions. */
function renderArtworkMatches() {
  prepareArtworkSelections();
  const candidates = artworkCandidates();
  const list = $("artworkMatches");
  list.innerHTML = "";
  if (!candidates.length) {
    const empty = document.createElement("p");
    empty.textContent = "No EPUB image positions were found for this book.";
    list.appendChild(empty);
    updateArtworkSummary(candidates);
    return;
  }
  const fragment = document.createDocumentFragment();
  for (const candidate of candidates) {
    const card = document.createElement("article");
    card.className = "artwork-match";
    card.classList.toggle("applied", candidate.applied);
    card.classList.toggle("conflict", candidate.conflict);

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.className = "artwork-check";
    checkbox.dataset.artId = candidate.id;
    checkbox.dataset.line = String(candidate.line);
    checkbox.checked = Boolean(state.artSelections[candidate.id]);
    checkbox.disabled = !candidate.path || candidate.applied;
    checkbox.title = candidate.applied ? "Already applied; use Remove to undo it" : "Include this placement";
    checkbox.onchange = () => {
      state.artSelections[candidate.id] = checkbox.checked;
      if (checkbox.checked) {
        for (const other of candidates) {
          if (other.line !== candidate.line || other.id === candidate.id) continue;
          state.artSelections[other.id] = false;
        }
        list.querySelectorAll(".artwork-check").forEach((box) => {
          if (box.dataset.line === String(candidate.line) && box.dataset.artId !== candidate.id) box.checked = false;
        });
      }
      updateArtworkSummary(candidates);
    };

    const thumb = document.createElement("button");
    thumb.type = "button";
    thumb.className = "artwork-thumb";
    thumb.title = "Preview this placement";
    if (candidate.path) {
      const img = document.createElement("img");
      img.src = mediaUrl(candidate.path);
      img.alt = candidate.name;
      thumb.appendChild(img);
      thumb.onclick = () => previewArtworkMatch(candidate);
    } else {
      thumb.textContent = "No file";
      thumb.disabled = true;
    }

    const info = document.createElement("div");
    info.className = "artwork-info";
    const title = document.createElement("div");
    title.className = "artwork-title";
    const line = document.createElement("span");
    line.className = "artwork-line";
    line.textContent = `Line ${candidate.line}`;
    const name = document.createElement("span");
    name.className = "artwork-name";
    name.textContent = candidate.name;
    name.title = candidate.zip_path || candidate.path;
    title.append(line, name);
    if (candidate.applied) title.appendChild(artworkStatusBadge("Applied", "applied"));
    else if (candidate.conflict) {
      title.appendChild(artworkStatusBadge("Replaces current", "conflict", `Current image: ${candidate.currentImage}`));
    } else title.appendChild(artworkStatusBadge("New placement"));
    if (candidate.sameLineCount > 1) {
      title.appendChild(artworkStatusBadge(`${candidate.sameLineCount} at this line`, "conflict", "Only one illustration can be applied to a line; checking one unchecks the others."));
    }
    if (candidate.repeated) {
      title.appendChild(artworkStatusBadge(`Repeated ×${candidate.repeatCount}`, "conflict", "This image appears repeatedly and may be decorative, so it is not selected by default."));
    }
    if (!candidate.path) title.appendChild(artworkStatusBadge("File missing", "conflict"));
    const passage = document.createElement("div");
    passage.className = "artwork-passage";
    passage.textContent = `Inserts before: ${state.passages[candidate.line - 1]?.text || ""}`;
    passage.title = passage.textContent;
    info.append(title, passage);

    const buttons = document.createElement("div");
    buttons.className = "artwork-buttons";
    const preview = document.createElement("button");
    preview.type = "button";
    preview.textContent = "Preview";
    preview.disabled = !candidate.path;
    preview.onclick = () => previewArtworkMatch(candidate);
    buttons.appendChild(preview);
    if (candidate.applied) {
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "danger";
      remove.textContent = "Remove";
      remove.onclick = () => removeImageAtLine(candidate.line, candidate.path, candidate.name);
      buttons.appendChild(remove);
    }

    card.append(checkbox, thumb, info, buttons);
    fragment.appendChild(card);
  }
  list.appendChild(fragment);
  updateArtworkSummary(candidates);
}

/** Prepare and open the EPUB artwork review dialog. */
function openArtworkMatcher() {
  if (!artworkCandidates().length) {
    setStatus("No EPUB image positions were found for this book.", true);
    return;
  }
  prepareArtworkSelections();
  renderArtworkMatches();
  $("artworkModal").classList.remove("hidden");
  $("artworkMatches").scrollTop = 0;
}

/** Close the EPUB artwork review dialog. */
function closeArtworkMatcher() {
  $("artworkModal").classList.add("hidden");
}

/** Select the recommended nonconflicting, nonrepeated image for each line. */
function selectRecommendedArtwork() {
  state.artSelections = {};
  const usedLines = new Set();
  for (const candidate of artworkCandidates()) {
    const usable = candidate.path && !candidate.applied && !candidate.conflict && !candidate.repeated && !usedLines.has(candidate.line);
    state.artSelections[candidate.id] = usable;
    if (usable) usedLines.add(candidate.line);
  }
  renderArtworkMatches();
}

/** Clear every artwork selection. */
function selectNoArtwork() {
  for (const candidate of artworkCandidates()) state.artSelections[candidate.id] = false;
  renderArtworkMatches();
}

/** Apply at most one selected EPUB image to each target line. */
function applySelectedArtwork() {
  const selected = selectedArtworkCandidates();
  if (!selected.length) {
    setStatus("Select at least one EPUB image placement first.", true);
    return;
  }
  const byLine = new Map();
  for (const candidate of selected) byLine.set(candidate.line, candidate);
  let changed = 0;
  let replaced = 0;
  for (const candidate of byLine.values()) {
    const patch = copyPatch(state.patches[candidate.line] || {});
    if (patch.image && !mediaPathsEqual(patch.image, candidate.path)) replaced += 1;
    if (!mediaPathsEqual(patch.image, candidate.path)) {
      patch.image = candidate.path;
      state.patches[candidate.line] = patch;
      changed += 1;
    }
    state.artSelections[candidate.id] = false;
  }
  state.artPreview = null;
  renderLineList();
  showLine(state.currentLine);
  refreshArtworkMatcher();
  const replacementText = replaced ? ` (${replaced} replaced an existing illustration)` : "";
  setStatus(`Applied ${changed} EPUB image placement${changed === 1 ? "" : "s"}${replacementText}. Use Remove in this list to undo any unwanted placement.`);
}

/** Remove a matching applied image from a line and clean up empty patches. */
function removeImageAtLine(line, path, name = "EPUB image") {
  const patch = copyPatch(state.patches[line] || {});
  if (!mediaPathsEqual(patch.image, path)) {
    setStatus(`${name} is not applied to line ${line}.`, true);
    return false;
  }
  delete patch.image;
  if (Object.keys(patch).length) state.patches[line] = patch;
  else delete state.patches[line];
  if (state.artPreview?.line === line && mediaPathsEqual(state.artPreview.path, path)) state.artPreview = null;
  for (const candidate of artworkCandidates()) {
    if (candidate.line === line && mediaPathsEqual(candidate.path, path)) state.artSelections[candidate.id] = false;
  }
  renderLineList();
  if (state.currentLine === line) showLine(line);
  refreshArtworkMatcher();
  setStatus(`Removed '${name}' from line ${line}.`);
  return true;
}

/** Render EPUB art suggestions and remove actions for the current line. */
function renderArtSuggestion() {
  const art = artForLine(state.currentLine);
  const box = $("artSuggestion");
  box.innerHTML = "";
  box.classList.toggle("hidden", !art.length);
  if (!art.length) return;
  const label = document.createElement("div");
  label.textContent = "EPUB art aligned to this line:";
  box.appendChild(label);
  const row = document.createElement("div");
  row.className = "row wrap";
  for (const item of art) {
    const line = state.currentLine;
    const applied = item.path && mediaPathsEqual(state.patches[line]?.image, item.path);
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = applied ? `Using ${item.name}` : `Use ${item.name}`;
    if (item.path) {
      const img = document.createElement("img");
      img.src = mediaUrl(item.path);
      img.alt = item.name;
      img.style.maxHeight = "42px";
      img.style.maxWidth = "70px";
      button.prepend(img);
    }
    button.onclick = () => {
      ensureSelectValue($("image"), item.path);
      updatePreview();
    };
    row.appendChild(button);
    if (applied) {
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "danger";
      remove.textContent = `Remove ${item.name}`;
      remove.onclick = () => removeImageAtLine(line, item.path, item.name);
      row.appendChild(remove);
    }
  }
  box.appendChild(row);
}
