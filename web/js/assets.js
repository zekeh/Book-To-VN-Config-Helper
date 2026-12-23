/* Asset scanning, selection controls, thumbnails, and font registration. */

/** Merge new unique asset records, then refresh asset controls and the grid. */
function mergeAssets(records) {
  const seen = new Map(state.assets.map((asset) => [normalizeKey(asset.path), asset]));
  for (const asset of records || []) {
    if (asset && asset.path && !seen.has(normalizeKey(asset.path))) {
      seen.set(normalizeKey(asset.path), asset);
      state.assets.push(asset);
    }
  }
  state.assets.sort((a, b) => `${a.kind}:${a.name}`.localeCompare(`${b.kind}:${b.name}`));
  populateAssetControls();
  renderAssets();
}

/** Return scanned assets of the requested media kind. */
function assetsForKind(kind) {
  return state.assets.filter((asset) => asset.kind === kind);
}

/** Clear or select a media value, adding a missing option when necessary. */
function setSelectValue(select, value) {
  if (!value) {
    select.value = "";
    return;
  }
  ensureSelectValue(select, value);
}

/** Add an unscanned path as a temporary option and select it. */
function ensureSelectValue(select, value) {
  if (!value) return;
  const exists = [...select.options].some((option) => option.value === value);
  if (!exists) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = `${value} (not currently scanned)`;
    select.appendChild(option);
  }
  select.value = value;
}

/** Rebuild a grouped media select while preserving its previous value. */
function fillSelect(select, assets, blankLabel) {
  const previous = select.value;
  select.innerHTML = "";
  const blank = document.createElement("option");
  blank.value = "";
  blank.textContent = blankLabel;
  select.appendChild(blank);
  let groupName = "";
  let group = null;
  for (const asset of assets) {
    const key = `${asset.kind}:${asset.source}`;
    if (key !== groupName) {
      group = document.createElement("optgroup");
      group.label = asset.source === "epub" ? "EPUB assets" : "Asset folders";
      select.appendChild(group);
      groupName = key;
    }
    const option = document.createElement("option");
    option.value = asset.path;
    option.textContent = asset.name;
    option.title = asset.path;
    (group || select).appendChild(option);
  }
  ensureSelectValue(select, previous);
}

/** Populate every media selector and update the scanned asset count. */
function populateAssetControls() {
  const images = assetsForKind("image");
  const audio = assetsForKind("audio");
  const fonts = assetsForKind("font");
  for (const field of IMAGE_FIELDS) fillSelect($(field), images, "None");
  for (const field of AUDIO_FIELDS) fillSelect($(field), audio, "None");
  fillSelect($("font"), fonts, "Book font");
  document.querySelectorAll(".font-select").forEach((select) => fillSelect(select, fonts, "Reader setting"));
  $("assetCount").textContent = String(state.assets.length);
}

/** Register a custom asset font once and return its generated family name. */
function fontFamilyFor(path) {
  if (!path) return "";
  if (state.fontFaces.has(path)) return state.fontFaces.get(path);
  const family = `asset-font-${state.fontFaces.size + 1}`;
  const style = document.createElement("style");
  style.textContent = `@font-face{font-family:"${family}";src:url("${mediaUrl(path)}");font-display:swap}`;
  document.head.appendChild(style);
  state.fontFaces.set(path, family);
  return family;
}

/** Render filtered asset cards with thumbnails and assign actions. */
function renderAssets() {
  const grid = $("assetGrid");
  const filter = $("assetFilter").value.trim().toLowerCase();
  const kindFilter = $("assetKindFilter").value;
  grid.innerHTML = "";
  const fragment = document.createDocumentFragment();
  for (const asset of state.assets) {
    if (kindFilter && asset.kind !== kindFilter) continue;
    if (filter && !`${asset.name} ${asset.path}`.toLowerCase().includes(filter)) continue;
    const card = document.createElement("div");
    card.className = "asset-card";
    const thumb = document.createElement("div");
    thumb.className = "asset-thumb";
    if (asset.kind === "image") {
      const img = document.createElement("img");
      img.src = mediaUrl(asset.path);
      img.alt = asset.name;
      thumb.appendChild(img);
    } else if (asset.kind === "font") {
      thumb.textContent = "Aa";
      const family = fontFamilyFor(asset.path);
      thumb.style.fontFamily = `"${family}"`;
    } else if (asset.kind === "audio") {
      thumb.textContent = "AUDIO";
    } else thumb.textContent = asset.extension.toUpperCase();
    const name = document.createElement("div");
    name.className = "asset-name";
    name.textContent = asset.name;
    name.title = asset.path;
    const actions = document.createElement("div");
    actions.className = "asset-actions";
    /** Create an asset action button that assigns the asset to a target field. */
    const use = (label, target) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.onclick = () => {
        ensureSelectValue($(target), asset.path);
        updatePreview();
      };
      actions.appendChild(button);
    };
    if (asset.kind === "image") {
      use("BG", "background");
      use("Portrait", "portrait");
      use("Art", "image");
    } else if (asset.kind === "audio") {
      use("Music", "music");
      use("Voice", "voice");
    } else if (asset.kind === "font") {
      use("Font", "font");
    }
    card.append(thumb, name, actions);
    fragment.appendChild(card);
  }
  grid.appendChild(fragment);
  $("assetCount").textContent = String(state.assets.length);
}

/** Scan configured asset paths, merge results, and report scan errors. */
async function scanAssets(showMessage = true) {
  const result = await api("/api/scan", { paths: $("assetPaths").value });
  mergeAssets(result.assets);
  if (result.errors?.length) setStatus(result.errors.join(" "), true);
  else if (showMessage) setStatus(`Scanned ${result.assets.length} assets.`);
}
