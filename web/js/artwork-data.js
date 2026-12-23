/* EPUB artwork candidate discovery, selection state, and summary updates. */

/** Merge and deduplicate EPUB artwork associated with a line. */
function artForLine(line) {
  if (!state.book) return [];
  const direct = state.book.image_pages?.[String(line)] || [];
  const aligned = state.book.art_alignment?.[String(line)] || [];
  const passage = state.passages[line - 1];
  const embedded = passage?.embedded_images || [];
  const merged = [...direct, ...aligned, ...embedded];
  const unique = new Map();
  for (const art of merged) if (art.path || art.zip_path) unique.set(art.path || art.zip_path, art);
  return [...unique.values()];
}

/** Collect EPUB artwork candidates and annotate selection, repetition, and conflicts. */
function artworkCandidates() {
  if (!state.book || !state.passages.length) return [];
  const candidates = [];
  const seen = new Set();
  /** Add deduplicated image entries from one line-to-images mapping. */
  const addEntries = (mapping, source) => {
    for (const [lineKey, images] of Object.entries(mapping || {})) {
      const line = Number.parseInt(lineKey, 10);
      if (!Number.isFinite(line) || line < 1 || line > state.passages.length) continue;
      for (const item of images || []) {
        const path = item.path || "";
        const zipPath = item.zip_path || "";
        const fallbackName = (zipPath || path).split(/[\\/]/).pop();
        const name = item.name || fallbackName || "EPUB image";
        const id = `${line}:${zipPath || path || name}`;
        if (seen.has(id)) continue;
        seen.add(id);
        candidates.push({ id, line, path, zip_path: zipPath, name, source, order: candidates.length });
      }
    }
  };
  addEntries(state.book.image_pages, "EPUB position");
  addEntries(state.book.art_alignment, "Aligned EPUB position");
  candidates.sort((a, b) => a.line - b.line || a.order - b.order);
  const lineCounts = new Map();
  const imageCounts = new Map();
  for (const candidate of candidates) {
    lineCounts.set(candidate.line, (lineCounts.get(candidate.line) || 0) + 1);
    const imageKey = candidate.zip_path || candidate.path || candidate.name;
    imageCounts.set(imageKey, (imageCounts.get(imageKey) || 0) + 1);
  }
  for (const candidate of candidates) {
    const currentImage = state.patches[candidate.line]?.image || "";
    const imageKey = candidate.zip_path || candidate.path || candidate.name;
    candidate.sameLineCount = lineCounts.get(candidate.line) || 1;
    candidate.repeatCount = imageCounts.get(imageKey) || 1;
    candidate.repeated = candidate.repeatCount > 2;
    candidate.currentImage = currentImage;
    candidate.applied = mediaPathsEqual(currentImage, candidate.path);
    candidate.conflict = Boolean(currentImage && !candidate.applied);
  }
  return candidates;
}

/** Initialize default artwork selections while preserving existing user choices. */
function prepareArtworkSelections() {
  const seenLines = new Set();
  for (const candidate of artworkCandidates()) {
    const firstAtLine = !seenLines.has(candidate.line);
    seenLines.add(candidate.line);
    if (!(candidate.id in state.artSelections)) {
      state.artSelections[candidate.id] = Boolean(
        firstAtLine && candidate.path && !candidate.applied && !candidate.conflict && !candidate.repeated
      );
    }
  }
}

/** Return checked artwork candidates that can still be applied. */
function selectedArtworkCandidates() {
  return artworkCandidates().filter((candidate) => (
    state.artSelections[candidate.id] && candidate.path && !candidate.applied
  ));
}

/** Update selection counts and enable or disable the apply action. */
function updateArtworkSummary(candidates = artworkCandidates()) {
  const selected = selectedArtworkCandidates();
  const lines = new Set(selected.map((candidate) => candidate.line));
  $("artworkSummary").textContent = `${selected.length} selected on ${lines.size} lines • ${candidates.length} matched`;
  $("applyArtwork").disabled = selected.length === 0;
}

/** Update the artwork matcher button label, count, and disabled state. */
function updateArtworkButton() {
  const button = $("matchArtwork");
  if (!button) return;
  const count = artworkCandidates().length;
  button.disabled = count === 0;
  button.textContent = count ? `Match EPUB images (${count})` : "Match EPUB images";
}

/** Refresh the artwork button and visible matcher list after patch changes. */
function refreshArtworkMatcher() {
  updateArtworkButton();
  if (!$("artworkModal")?.classList.contains("hidden")) renderArtworkMatches();
}
