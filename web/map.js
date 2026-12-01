"use strict";

const mapSources = {
  osm: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png", 19,
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'],
  esri: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", 19,
    "Esri, Maxar, Earthstar Geographics, and the GIS User Community"],
  "nasa-bluemarble": ["https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_ShadedRelief_Bathymetry/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg", 8,
    '<a href="https://www.earthdata.nasa.gov/data/tools/gibs">NASA EOSDIS GIBS</a> · Blue Marble'],
};
const geographicBounds = [[-90, -180], [90, 180]];
const mercatorLimit = 85.05112878;
const offlineCredit = "Natural Earth · 10m/50m";
let coverageMap, baseLayer, areaLayer, observations, mapBounds, baseData;
let baseFailed = false, tileFailed = false, mapStatus = "尚未检索";
const isWorldBBox = area => area.join() === "-180,-90,180,90";

function updateMapStatus() {
  const layer = byId("plateBaseSelect").value;
  const online = Object.hasOwn(mapSources, layer);
  const area = bbox();
  let status = mapStatus;
  if (baseFailed && layer !== "none") status += " · 离线底图加载失败";
  if (tileFailed) status += " · 在线瓦片部分不可用";
  if (online && validMapBBox(area) && !isWorldBBox(area) && Math.max(-area[1], area[3]) > mercatorLimit) {
    status += " · 极高纬不可见，可切换离线底图";
  }
  text("plateMeta", status);
}

function updateMapPosition() {
  const {lat, lng} = coverageMap.getCenter();
  const projection = coverageMap.options.crs === L.CRS.EPSG4326 ? "经纬度" : "Web Mercator";
  text("plateCenter", `${lng.toFixed(2)}°, ${lat.toFixed(2)}° · ${projection}`);
}

function offlineLayer() {
  if (!baseData) return;
  const root = byId("plate");
  const palette = getComputedStyle(root);
  const color = name => palette.getPropertyValue("--map-" + name).trim();
  const styles = {
    land: {fillColor: color("land"), fillOpacity: 1, color: color("coast"), weight: 0.7},
    lakes: {fillColor: color("sea"), fillOpacity: 1, stroke: false},
    borders: {color: color("border"), opacity: 0.7, weight: 0.7},
    rivers: {color: color("river"), opacity: 0.5, weight: 0.7},
  };
  const renderer = L.canvas({pane: "offlineBase"});
  for (const name of ["land", "lakes", "borders", "rivers"]) {
    L.geoJSON(baseData[name], {renderer, interactive: false, style: styles[name]}).addTo(baseLayer);
  }
  coverageMap.attributionControl.addAttribution(offlineCredit);
}

function buildMap() {
  const id = byId("plateBaseSelect").value;
  const source = Object.hasOwn(mapSources, id) ? mapSources[id] : null;
  const previous = coverageMap?.getBounds();
  coverageMap?.remove();
  mapBounds = source ? [[-mercatorLimit, -180], [mercatorLimit, 180]] : geographicBounds;
  tileFailed = false;
  coverageMap = L.map("plate", {
    crs: source ? L.CRS.EPSG3857 : L.CRS.EPSG4326, minZoom: 0, maxZoom: source ? 19 : 12,
    boxZoom: false, zoomSnap: 0.25,
  });
  coverageMap.attributionControl.setPrefix(false);
  coverageMap.createPane("offlineBase").style.zIndex = 190;
  coverageMap.createPane("researchArea").style.zIndex = 390;
  baseLayer = L.layerGroup().addTo(coverageMap);
  areaLayer = L.layerGroup().addTo(coverageMap);
  observations = L.layerGroup().addTo(coverageMap);
  if (id !== "none") offlineLayer();
  if (source) {
    const [url, maxNativeZoom, attribution] = source;
    L.tileLayer(url, {maxNativeZoom, attribution, noWrap: true, referrerPolicy: "strict-origin-when-cross-origin"})
      .on("tileerror", () => { tileFailed = true; updateMapStatus(); })
      .addTo(coverageMap);
  }
  L.control.scale({imperial: false}).addTo(coverageMap);
  coverageMap.on("moveend", () => {
    // Constrain the center so the world view can still pan when both edges are visible.
    const center = coverageMap.getCenter();
    const [[south, west], [north, east]] = mapBounds;
    const lat = Math.max(south, Math.min(north, center.lat));
    const lng = Math.max(west, Math.min(east, center.lng));
    if (lat !== center.lat || lng !== center.lng) {
      coverageMap.setView([lat, lng], coverageMap.getZoom(), {reset: true});
      return;
    }
    updateMapPosition();
  });
  const visible = previous ? L.latLngBounds(
    [Math.max(previous.getSouth(), mapBounds[0][0]), Math.max(previous.getWest(), -180)],
    [Math.min(previous.getNorth(), mapBounds[1][0]), Math.min(previous.getEast(), 180)]) : mapBounds;
  coverageMap.fitBounds(visible, {animate: false});
  coverageMap.setMinZoom(coverageMap.getBoundsZoom(mapBounds));
  setMapDrawing(false);
  renderMap();
}

function validMapBBox(area) {
  return area?.length === 4 && area.every(Number.isFinite) &&
    area[0] >= -180 && area[0] <= 180 && area[2] >= -180 && area[2] <= 180 &&
    area[0] !== area[2] && area[1] >= -90 && area[3] <= 90 && area[1] < area[3];
}

function fitMap() {
  const area = bbox();
  renderMap();
  if (!validMapBBox(area) || isWorldBBox(area)) return coverageMap.fitBounds(mapBounds, {animate: false});
  const [west, south, east, north] = area;
  if (coverageMap.options.crs === L.CRS.EPSG3857 && Math.max(-south, north) > mercatorLimit) {
    byId("plateBaseSelect").value = "vector";
    buildMap();
  }
  const bounds = west < east ? [[south, west], [north, east]] : mapBounds;
  coverageMap.fitBounds(bounds, {padding: [24, 24], maxZoom: 13, animate: false});
}

function boxRings([west, south, east, north]) {
  const boxes = west < east ? [[west, east]] : [[west, 180], [-180, east]];
  return boxes.map(([w, e]) => [[w, south], [e, south], [e, north], [w, north]]);
}

function drawObservation(points, kind, item) {
  // Unwrap CMR coordinates so a dateline crossing does not draw across the whole world.
  let west = Infinity, east = -Infinity, previous;
  const path = points.map(([lon, lat]) => {
    if (kind !== "box" && previous !== undefined) lon += 360 * Math.round((previous - lon) / 360);
    previous = lon;
    west = Math.min(west, lon);
    east = Math.max(east, lon);
    return [lat, lon];
  });
  const label = element("div");
  const kindLabel = {line: "CMR 轨迹线", polygon: "CMR 覆盖足迹", box: "CMR 外接框"};
  label.append(element("strong", [kindLabel[kind],
    item.rgt && "RGT " + item.rgt, item.cycle && "周期 " + cycleLabel(item.cycle),
    item.segment && "分段 " + item.segment, item.start && formatDate(item.start)].filter(Boolean).join(" · ")),
  element("div", item.title));
  const picked = selected.has(item.granule_ur);
  const selectable = Boolean(item.url || result.supports_harmony);
  const firstShift = Math.ceil((-180 - east) / 360);
  const lastShift = Math.floor((180 - west) / 360);
  for (let shift = firstShift; shift <= lastShift; shift++) {
    const points = path.map(([lat, lon]) => [lat, lon + shift * 360]);
    const shape = kind === "line" ? L.polyline(points) : L.polygon(points);
    Object.assign(shape.options, {className: `map-observation map-${kind}${picked ? " is-picked" : ""}`,
      bubblingMouseEvents: false, smoothFactor: 0.35});
    shape.bindTooltip(() => label.cloneNode(true), {direction: "top", sticky: true}).addTo(observations);
    if (selectable) shape.on("click", () => { if (!isMapDrawing()) toggle(item); });
    shape.on("mouseover", () => shape.bringToFront());
  }
}

function renderMap() {
  if (!coverageMap) return;
  observations.clearLayers();
  areaLayer.clearLayers();
  const area = bbox();
  const region = regions.find(item => item.id === byId("regionSelect").value);
  if (validMapBBox(area) && !isWorldBBox(area)) {
    const rings = region?.polygon?.length ? [region.polygon] : boxRings(area);
    for (const ring of rings) {
      L.polygon(ring.map(([x, y]) => [y, x]), {
        className: "map-study-area", pane: "researchArea", interactive: false,
      }).addTo(areaLayer);
    }
  }
  let drawn = 0;
  const items = filtered();
  const unpicked = [], picked = [];
  for (const item of items) (selected.has(item.granule_ur) ? picked : unpicked).push(item);
  for (const item of [...unpicked, ...picked]) {
    if (item.geometry?.length) {
      item.geometry.forEach((points, index) => {
        const closed = points.length > 2 && points[0].join() === points.at(-1).join();
        drawObservation(points, item.geometry_types?.[index] ?? (closed ? "polygon" : "line"), item);
      });
    } else if (validMapBBox(item.bbox)) {
      for (const ring of boxRings(item.bbox)) drawObservation(ring, "box", item);
    } else continue;
    drawn++;
  }
  mapStatus = result ? `地图 ${drawn} / 当前预览 ${items.length} 个文件` : "尚未检索";
  if (result?.truncated) mapStatus += ` · 全部命中 ${result.total_matched} 个`;
  updateMapStatus();
}

const isMapDrawing = () => byId("plateDraw").getAttribute("aria-pressed") === "true";

function setMapDrawing(active) {
  byId("plateDraw").setAttribute("aria-pressed", String(active));
  byId("plateWrap").classList.toggle("is-draw", active);
  if (active) {
    coverageMap.dragging.disable();
    coverageMap.touchZoom.disable();
  } else {
    coverageMap.dragging.enable();
    if (coverageMap.options.touchZoom) coverageMap.touchZoom.enable();
  }
}

function wireMap() {
  buildMap();
  const root = byId("plate");
  let start, rectangle, pointer;
  const position = event => coverageMap.mouseEventToLatLng(event);
  const cancel = () => {
    rectangle?.remove();
    start = rectangle = pointer = null;
  };
  on("plateDraw", "click", () => { cancel(); setMapDrawing(!isMapDrawing()); });
  on("plateFit", "click", fitMap);
  on("plateWorld", "click", () => coverageMap.fitBounds(mapBounds, {animate: false}));
  on("plateBaseSelect", "change", () => { cancel(); buildMap(); });
  root.addEventListener("keydown", event => {
    if (event.key === "Escape" && isMapDrawing()) { cancel(); setMapDrawing(false); }
  });
  root.addEventListener("pointerdown", event => {
    if (!isMapDrawing() || pointer != null || event.button !== 0 || event.target.closest(".leaflet-control")) return;
    start = position(event);
    pointer = event.pointerId;
    root.setPointerCapture(pointer);
    rectangle = L.rectangle([start, start], {className: "map-draw-area", interactive: false}).addTo(coverageMap);
  });
  root.addEventListener("pointermove", event => {
    if (event.pointerId === pointer) rectangle.setBounds([start, position(event)]);
  });
  root.addEventListener("pointerup", event => {
    if (event.pointerId !== pointer) return;
    const end = position(event);
    const distance = coverageMap.latLngToContainerPoint(start).distanceTo(coverageMap.latLngToContainerPoint(end));
    const range = L.latLngBounds(start, end);
    cancel();
    if (distance < 6) return;
    const area = [Math.max(-180, range.getWest()), Math.max(-90, range.getSouth()),
      Math.min(180, range.getEast()), Math.min(90, range.getNorth())].map(value => Number(value.toFixed(4)));
    if (!validMapBBox(area)) return;
    byId("regionSelect").value = "";
    byId("regionDelete").disabled = true;
    setBBox(area);
    setMapDrawing(false);
    renderMap();
  });
  root.addEventListener("lostpointercapture", event => {
    if (event.pointerId === pointer) cancel();
  });
  new ResizeObserver(() => {
    if (root.clientWidth) coverageMap.invalidateSize({pan: false});
  }).observe(root);
  new MutationObserver(() => {
    if (!baseData || byId("plateBaseSelect").value === "none") return;
    baseLayer.clearLayers();
    coverageMap.attributionControl.removeAttribution(offlineCredit);
    offlineLayer();
  }).observe(document.documentElement, {attributeFilter: ["data-mode"]});
  fetch("/static/geo/basemap.json").then(response => {
    if (!response.ok) throw new Error("Natural Earth");
    return response.json();
  }).then(data => {
    baseData = data;
    if (byId("plateBaseSelect").value !== "none") offlineLayer();
  }).catch(() => { baseFailed = true; updateMapStatus(); });
}
