/* Shared editor state, constants, API helpers, and small utilities. */

/** Return the DOM element with the given id. */
const $ = (id) => document.getElementById(id);

const state = {
  book: null,
  passages: [],
  assets: [],
  patches: {},
  currentLine: 1,
  fontFaces: new Map(),
  artSelections: {},
  artPreview: null,
};

const MEDIA_FIELDS = ["portrait", "image", "background", "music", "voice", "font"];
const IMAGE_FIELDS = ["portrait", "image", "background"];
const AUDIO_FIELDS = ["music", "voice"];
const COLOR_FIELDS = ["text_color", "textbox_color", "speaker_color", "chapter_color", "outline_color"];
const NUMBER_FIELDS = ["font_size", "outline_size", "voice_volume"];
const ALL_STYLE_FIELDS = [...MEDIA_FIELDS, ...COLOR_FIELDS, ...NUMBER_FIELDS];

/** Update the status message and toggle error styling. */
function setStatus(message, isError = false) {
  const element = $("status");
  element.textContent = message;
  element.classList.toggle("error", isError);
}

/** POST JSON to a local API route and throw response errors. */
async function api(route, payload = {}) {
  const response = await fetch(route, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `${route} failed with HTTP ${response.status}`);
  return data;
}

/** Encode an approved local file path as a media endpoint URL. */
function mediaUrl(path) {
  return `/api/file?path=${encodeURIComponent(path)}`;
}

/** Normalize path separators and case for reliable comparisons. */
function normalizeKey(path) {
  return String(path || "").replace(/\//g, "\\").toLowerCase();
}

/** Return whether two media paths refer to the same local file. */
function mediaPathsEqual(first, second) {
  return Boolean(first && second) && normalizeKey(first) === normalizeKey(second);
}

/** Parse newline-separated furigana text=reading pairs into an object. */
function parseFurigana(text) {
  const result = {};
  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line) continue;
    const separator = line.includes("=") ? "=" : line.includes("\t") ? "\t" : "";
    if (!separator) throw new Error(`Furigana line needs text=reading: ${line}`);
    const [base, reading] = line.split(separator, 2).map((part) => part.trim());
    if (!base || !reading) throw new Error(`Furigana line needs text=reading: ${line}`);
    result[base] = reading;
  }
  return result;
}

/** Serialize a furigana mapping into newline-separated text=reading pairs. */
function furiganaText(map) {
  return Object.entries(map || {}).map(([base, reading]) => `${base}=${reading}`).join("\n");
}

/** Parse an optional integer, treating blank input as unset. */
function parseInteger(value) {
  if (value === "" || value === null || value === undefined) return undefined;
  const number = Number.parseInt(value, 10);
  return Number.isFinite(number) ? number : undefined;
}

/** Deep-copy a JSON-serializable configuration patch. */
function copyPatch(patch) {
  return JSON.parse(JSON.stringify(patch || {}));
}

/** Serialize a patch with sorted top-level keys for stable comparisons. */
function stableStringify(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return JSON.stringify(value);
  return JSON.stringify(Object.fromEntries(Object.keys(value).sort().map((key) => [key, value[key]])));
}

/** Compare two patches independent of top-level property order. */
function samePatch(a, b) {
  return stableStringify(a) === stableStringify(b);
}

/** Parse and validate a one-based inclusive line number or range. */
function parseRange(value, fallback) {
  const text = String(value || "").trim() || String(fallback);
  const match = text.match(/^(\d+)(?:\s*-\s*(\d+))?$/);
  if (!match) throw new Error(`Invalid range '${value}'. Use examples like 12 or 12-18.`);
  const first = Number.parseInt(match[1], 10);
  const last = Number.parseInt(match[2] || match[1], 10);
  if (first < 1 || last < first || last > state.passages.length) {
    throw new Error(`Range must be ascending and within 1-${state.passages.length}.`);
  }
  return [first, last];
}
