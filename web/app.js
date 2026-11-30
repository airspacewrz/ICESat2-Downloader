"use strict";

const byId = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const text = (id, value) => { byId(id).textContent = value; };
const show = (id, visible) => { byId(id).hidden = !visible; };
const on = (id, event, handler) => byId(id).addEventListener(event, handler);
const coords = ["bboxW", "bboxS", "bboxE", "bboxN"];
const selected = new Set();
let groups = {}, regions = [], category = "", result, filter = {}, visibleLimit = 600;
let sortKey = "", sortDirection = 1;
let queue = [], orders = [], pendingOrder, land = [], extent = [-180, -90, 180, 90];
let otaStatus, refreshTimer;
const queueSelected = new Set();

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function button(label, handler) {
  const node = element("button", label, "btn btn-sm");
  node.type = "button";
  node.onclick = () => perform(handler, node);
  return node;
}

function error(message) {
  document.querySelector(".error-banner-msg").textContent = message;
  show("errorBanner", true);
}

async function perform(handler, control) {
  show("errorBanner", false);
  if (control) control.disabled = true;
  try { await handler(); }
  catch (failure) { error(failure.message); }
  finally { if (control) control.disabled = false; }
}

async function api(path, payload) {
  const response = await fetch("/api/" + path, payload === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)
  });
  const data = await response.json();
  if (!response.ok) throw Object.assign(new Error(data.error || data.message || response.statusText), {data});
  return data;
}

const products = () => Object.values(groups).flat();
const product = () => products().find(item => item.short_name === byId("collectionSelect").value);
const volume = mb => mb >= 1024 ? (mb / 1024).toFixed(2) + " GB" : (mb || 0).toFixed(1) + " MB";
const bbox = () => coords.every(id => byId(id).value !== "") ? coords.map(id => Number(byId(id).value)) : [];
const formatDate = value => value ? value.slice(0, 8).replace(/^(....)(..)(..)$/, "$1-$2-$3") : "—";
const cycleLabel = value => value ? String(value).padStart(3, "0") : "—";

function setBBox(values) {
  coords.forEach((id, index) => { byId(id).value = values[index] ?? ""; });
  text("bboxDeg", values.length ? values.join(" / ") : "全球");
}

function chooseProduct() {
  const item = product();
  if (!item) return;
  byId("versionSelect").replaceChildren(...item.versions.map(version => new Option(version, version)));
  text("collectionName", item.name_cn || item.title);
  text("collectionBadges", [item.level, item.fmt, item.supports_harmony_subset ? "Harmony" : ""].filter(Boolean).join(" · "));
  show("trackFilterGroup", item.geometry_mode === "along_track");
  const today = new Date().toISOString().slice(0, 10);
  byId("endDate").value = item.ongoing ? today : item.time_end?.slice(0, 10) || today;
  const start = new Date(byId("endDate").value);
  start.setUTCDate(start.getUTCDate() - 30);
  byId("startDate").value = new Date(Math.max(+new Date(item.time_start?.slice(0, 10) || 0), +start)).toISOString().slice(0, 10);
}

function fillProducts(preferred) {
  const items = category ? groups[category] : products();
  byId("collectionSelect").replaceChildren(...items.map(item => new Option(item.short_name + " · " + item.name_cn, item.short_name)));
  if (items.some(item => item.short_name === preferred)) byId("collectionSelect").value = preferred;
  chooseProduct();
}

async function loadCatalog(refresh = false) {
  const previous = product()?.short_name || "ATL06";
  const response = refresh ? await api("catalog/refresh", {}) : await api("catalog");
  groups = response.groups;
  const root = byId("categoryFilter");
  root.replaceChildren(...["", ...Object.keys(groups)].map(name => button(name || "全部", () => {
    category = name;
    fillProducts(previous);
    for (const child of root.children) child.setAttribute("aria-pressed", String(child.textContent === (category || "全部")));
  })));
  for (const child of root.children) child.setAttribute("aria-pressed", String(child.textContent === (category || "全部")));
  fillProducts(previous);
  text("mCollections", response.summary.total + " 项产品");
  renderCatalog();
}

function renderCatalog() {
  const term = byId("catalogSearch").value.toLowerCase();
  const items = products().filter(item => (!byId("harmonyOnly").checked || item.supports_harmony_subset)
    && [item.short_name, item.name_cn, item.best_for].join(" ").toLowerCase().includes(term));
  text("catalogMeta", items.length + " 项产品");
  byId("catalogBody").replaceChildren(...items.map(item => {
    const row = element("tr");
    const name = element("td");
    name.append(button(item.short_name, () => {
      category = "";
      fillProducts(item.short_name);
      switchView("search");
    }));
    row.append(name, ...[item.name_cn, item.versions.join(" / "), item.level, item.coverage,
      item.supports_harmony_subset ? "整文件 / 裁剪" : "整文件", item.best_for].map(value => element("td", value)));
    return row;
  }));
}

function fillRegions(next = "") {
  byId("regionSelect").replaceChildren(new Option("自定义 / 全球", ""), ...regions.map(r => new Option(r.label, r.id)));
  byId("regionSelect").value = next;
  byId("regionSelect").dispatchEvent(new Event("change"));
}

function query() {
  const along = product()?.geometry_mode === "along_track";
  return {collection: byId("collectionSelect").value, version: byId("versionSelect").value,
    region_id: byId("regionSelect").value, bbox: bbox(), start: byId("startDate").value,
    end: byId("endDate").value, granule_pattern: byId("patternInput").value,
    rgt: along ? byId("rgtInput").value : "", cycle: along ? byId("cycleInput").value : "",
    segment: along ? byId("segmentInput").value : "", limit: Number(byId("limitInput").value)};
}

async function runSearch() {
  const request = query();
  if (!request.bbox.length && coords.some(id => byId(id).value !== "")) throw new Error("请填写四个边界坐标");
  result = await api("search", request);
  selected.clear();
  filter = {};
  visibleLimit = 600;
  text("qCollection", result.collection + " / " + result.resolved_version);
  text("qBbox", request.bbox.length ? request.bbox.join(" / ") : "全球");
  text("qTime", result.query.start + " 至 " + result.query.end);
  text("hitsMeta", result.scope_note);
  text("mHitsFoot", result.total_matched + " 个文件");
  text("mVolumeFoot", volume(result.total_size_mb));
  text("mCyclesFoot", result.cycles.length + " 个周期");
  show("hitsCard", true);
  show("dualActions", result.supports_harmony);
  show("queueSelected", !result.supports_harmony);
  show("harmonyHint", result.supports_harmony);
  text("harmonyHintText", result.harmony_note);
  renderMatrix();
  renderResults();
  fitMap();
}

function setFilter(next) {
  filter = JSON.stringify(filter) === JSON.stringify(next) ? {} : next;
  visibleLimit = 600;
  renderMatrix();
  renderResults();
  renderMap();
}

function renderMatrix() {
  if (!result) return;
  const along = result.geometry_mode === "along_track";
  const head = byId("matrixHead"), body = byId("matrixBody");
  show("matrixEmpty", false);
  head.closest("table").hidden = false;
  byId("matrixAx").colSpan = Math.max(1, along ? result.axis_cycles.length : 1);
  text("matrixAx", along ? "91 天周期" : "分片");
  head.replaceChildren(element("th", along ? "RGT" : "区域 / 时间"));
  body.replaceChildren();
  if (!along) {
    const tiles = new Map();
    for (const item of result.granules) {
      const key = [item.grid_region || item.product, item.span || formatDate(item.start)].filter(Boolean).join(" · ");
      item.tileLabel = key;
      tiles.set(key, (tiles.get(key) || 0) + 1);
    }
    for (const [key, count] of tiles) {
      const row = element("tr"), cell = element("td");
      cell.append(button(key + " (" + count + ")", () => setFilter({tileLabel: key})));
      row.append(cell);
      body.append(row);
    }
    text("matrixTitle", "区域与时间分片");
    text("matrixFilled", tiles.size);
    text("matrixMeta", "预览分片");
  } else {
    const matrixButton = (label, next) => {
      const node = button(label, () => setFilter(next));
      node.setAttribute("aria-pressed", String(JSON.stringify(filter) === JSON.stringify(next)));
      return node;
    };
    for (const cycle of result.axis_cycles) {
      const cell = element("th");
      cell.append(matrixButton(cycleLabel(cycle), {cycle}));
      head.append(cell);
    }
    for (const rgt of result.axis_rgts) {
      const row = element("tr"), label = element("th");
      label.append(matrixButton(rgt, {rgt}));
      row.append(label);
      for (const cycle of result.axis_cycles) {
        const cell = element("td");
        const count = result.matrix[rgt]?.[cycle];
        if (count) cell.append(matrixButton(count, {rgt, cycle}));
        row.append(cell);
      }
      body.append(row);
    }
    text("matrixTitle", "覆盖矩阵");
    text("matrixFilled", Object.values(result.matrix).reduce((count, row) => count + Object.keys(row).length, 0));
    text("matrixMeta", "RGT × 91 天周期");
  }
  show("matrixScope", true);
  text("matrixScope", result.scope_note);
  show("matrixClear", Object.keys(filter).length > 0);
  byId("cycleList").replaceChildren(...result.cycles.map(cycle => {
    const li = element("li");
    li.append(button(cycleLabel(cycle) + " · " + result.cycle_totals[cycle] + " 个文件", () => setFilter({cycle})));
    return li;
  }));
  renderPhase();
}

function renderPhase() {
  const ring = byId("phaseRing");
  ring.replaceChildren();
  for (const phase of new Set(filtered().filter(item => item.cycle).map(item => item.phase))) {
    const a = phase * Math.PI * 2 / 91 - Math.PI / 2;
    const dot = svg("circle", {cx: 60 + 46 * Math.cos(a), cy: 60 + 46 * Math.sin(a), r: 2.7, fill: "var(--accent)"});
    ring.append(dot);
  }
  text("mPhaseFoot", result.cycles.length ? "按观测日期估算周期内相位" : "暂无沿轨周期");
}

const filtered = () => (result?.granules || []).filter(item =>
  Object.entries(filter).every(([key, value]) => item[key] === value));

function toggle(item) {
  if (!item.url && !result.supports_harmony) return;
  if (selected.has(item.granule_ur)) selected.delete(item.granule_ur);
  else selected.add(item.granule_ur);
  renderResults();
  renderMap();
}

function renderResults() {
  const items = filtered();
  if (sortKey) {
    items.sort((a, b) => sortDirection * (sortKey === "start"
      ? a.start.localeCompare(b.start) : (a[sortKey] || 0) - (b[sortKey] || 0)));
  }
  const selectable = items.filter(item => item.url || result?.supports_harmony);
  show("resultsEmpty", !items.length);
  text("resultsEmptyText", result ? "当前预览没有匹配文件" : "还没有检索结果");
  text("resultsMeta", items.length + " 条 · 已选 " + selected.size);
  show("resultsFilter", Object.keys(filter).length > 0);
  text("filterNote", Object.values(filter).join(" / "));
  show("resultsMore", items.length > visibleLimit);
  text("resultsMoreNote", Math.min(items.length, visibleLimit) + " / " + items.length);
  byId("checkAll").checked = selectable.length > 0 && selectable.every(item => selected.has(item.granule_ur));
  const hasDirect = result?.granules.some(item => item.url && selected.has(item.granule_ur));
  byId("directDownload").disabled = byId("queueSelected").disabled = !hasDirect;
  byId("resultsBody").replaceChildren(...items.slice(0, visibleLimit).map(item => {
    const row = element("tr"), check = element("td");
    const input = element("input");
    input.type = "checkbox";
    input.disabled = !item.url && !result.supports_harmony;
    input.checked = selected.has(item.granule_ur);
    input.setAttribute("aria-label", "选择 " + item.title);
    input.onchange = () => toggle(item);
    check.append(input);
    row.append(check, ...[item.title, item.rgt || "—", item.segment || item.grid_region || "—",
      formatDate(item.start), cycleLabel(item.cycle), volume(item.size_mb),
      item.url ? "HTTPS" : "无直链"].map(value => element("td", value)));
    return row;
  }));
}

function selectAll() {
  const items = filtered().filter(item => item.url || result?.supports_harmony);
  const clear = items.every(item => selected.has(item.granule_ur));
  for (const item of items) {
    if (clear) selected.delete(item.granule_ur);
    else selected.add(item.granule_ur);
  }
  renderResults();
  renderMap();
}

async function enqueue() {
  const granules = result.granules.filter(item => item.url && selected.has(item.granule_ur));
  const size = volume(granules.reduce((total, item) => total + item.size_mb, 0));
  if (!confirm(`下载 ${granules.length} 个原始整文件（目录估算 ${size}）？研究区不会裁剪文件内容。`)) return;
  await api("download", {granules, collection: result.collection});
  await refreshDownloads();
  drawer("files");
}

async function placeOrder(payload) {
  try {
    await api("orders", payload);
    show("previewModal", false);
    await refreshDownloads();
    drawer("orders");
  } catch (failure) {
    if (failure.data?.code !== "preview_required") throw failure;
    pendingOrder = payload;
    byId("previewTrial").disabled = Boolean(payload.cycle || payload.granule_urs?.length) || !result?.cycles.length;
    text("previewBody", "命中 " + failure.data.granule_count + " 条，超过 " + failure.data.threshold + " 条预览阈值。");
    show("previewModal", true);
  }
}

function switchView(view) {
  for (const node of all("section.view")) node.hidden = node.dataset.view !== view;
  for (const node of all(".view-tab")) {
    node.classList.toggle("is-active", node.dataset.view === view);
    node.setAttribute("aria-selected", String(node.dataset.view === view));
  }
}

function drawer(view) {
  byId("drawer").classList.add("is-open");
  byId("drawer").setAttribute("aria-hidden", "false");
  for (const node of all("[data-pane]")) node.hidden = node.dataset.pane !== view;
  for (const node of all("[data-drawer-view]")) node.setAttribute("aria-selected", String(node.dataset.drawerView === view));
}

async function refreshDownloads() {
  const [files, jobs] = await Promise.all([api("queue"), api("orders")]);
  queue = files.tasks;
  orders = jobs.orders;
  const valid = new Set(queue.map(task => task.id));
  for (const id of queueSelected) if (!valid.has(id)) queueSelected.delete(id);
  text("queueBadge", queue.length);
  show("queueBadge", queue.length > 0);
  text("queueMeta", queue.length + " 项任务 · " + volume(files.done_mb));
  text("ordersCount", orders.length);
  show("queueEmpty", queue.length === 0);
  byId("queueCheckAll").checked = queue.length > 0 && queue.every(task => queueSelected.has(task.id));
  byId("queueCheckAll").indeterminate = queueSelected.size > 0 && queueSelected.size < queue.length;
  text("clearQueue", queueSelected.size ? "删除所选" : "清空队列");
  byId("queueBody").replaceChildren(...queue.map(task => {
    const row = element("tr"), check = element("td"), actions = element("td");
    const input = element("input");
    input.type = "checkbox";
    input.checked = queueSelected.has(task.id);
    input.setAttribute("aria-label", "选择 " + task.title);
    input.onchange = () => {
      if (input.checked) queueSelected.add(task.id); else queueSelected.delete(task.id);
      text("clearQueue", queueSelected.size ? "删除所选" : "清空队列");
      byId("queueCheckAll").checked = queueSelected.size === queue.length;
      byId("queueCheckAll").indeterminate = queueSelected.size > 0 && queueSelected.size < queue.length;
    };
    check.append(input);
    const action = ["queued", "running"].includes(task.status) ? ["pause", "暂停"]
      : task.status === "paused" ? ["resume", "继续"]
      : ["error", "cancelled"].includes(task.status) ? ["retry", "重试"] : null;
    if (action) actions.append(button(action[1], () => queueAction(action[0], {id: task.id})));
    if (task.path) actions.append(button("定位", () => api("queue/reveal", {id: task.id})));
    actions.append(button("删除", () => queueAction("delete", {id: task.id})));
    row.append(check, ...[task.title, task.message, volume(task.size_mb), Math.round(task.progress * 100) + "%"].map(value => element("td", value)), actions);
    return row;
  }));
  byId("drawerBody").replaceChildren(...(queue.length ? queue.map(task =>
    element("p", task.title + " · " + task.message)) : [element("p", "暂无直连文件任务")]));
  byId("ordersBody").replaceChildren(...(orders.length ? orders.map(order => {
    const row = element("section", null, "field-group");
    row.append(element("strong", order.collection + " / " + order.version + " · " + order.stage),
      element("p", order.downloaded + " / " + (order.ready || order.granule_count) + " 个文件 · " + order.message),
      element("p", order.order_id || order.id, "mono"));
    const actions = order.status === "previewing" ? [["resume", "继续"], ["cancel", "取消"]]
      : ["running", "submitting"].includes(order.status) ? [["cancel", "取消"]]
      : order.status === "failed" ? [["retry", "重试"], ["delete", "删除记录"]]
      : [["delete", "删除记录"]];
    for (const [action, label] of actions) row.append(button(label, async () => {
      await api("orders/" + action, {id: order.id});
      await refreshDownloads();
    }));
    return row;
  }) : [element("p", "暂无云端裁剪订单")]));
}

async function queueAction(action, payload) {
  await api("queue/" + action, payload);
  await refreshDownloads();
}

function svg(tag, attributes) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) el.setAttribute(key, value);
  return el;
}

function fitMap() {
  const boxes = (result?.granules || []).map(item => item.bbox).filter(box => box.length === 4);
  const bounds = bbox().length ? bbox() : boxes.length ? [
    Math.min(...boxes.map(b => b[0])), Math.min(...boxes.map(b => b[1])),
    Math.max(...boxes.map(b => b[2])), Math.max(...boxes.map(b => b[3]))
  ] : [-180, -90, 180, 90];
  const [w, s, e, n] = bounds;
  const dx = Math.max(0.25, (e - w) * .15), dy = Math.max(0.25, (n - s) * .15);
  extent = e > w ? [Math.max(-180, w - dx), Math.max(-90, s - dy), Math.min(180, e + dx), Math.min(90, n + dy)]
    : [-180, -90, 180, 90];
  renderMap();
}

function renderMap() {
  const root = byId("plate"), [w, s, e, n] = extent;
  const project = ([x, y]) => [(x - w) / (e - w) * 800, (n - y) / (n - s) * 200];
  const points = values => values.map(project).map(pt => pt.join(",")).join(" ");
  root.replaceChildren();
  if (byId("plateBaseSelect").value !== "none") {
    const path = land.map(ring => "M" + points(ring).replaceAll(" ", " L") + "Z").join("");
    if (path) root.append(svg("path", {d: path, fill: "var(--line, #334452)", "fill-opacity": ".65", "pointer-events": "none"}));
  }
  const area = bbox();
  if (area.length && area[0] < area[2]) {
    const [x, y] = project([area[0], area[3]]);
    const [x2, y2] = project([area[2], area[1]]);
    root.append(svg("rect", {x, y, width: x2 - x, height: y2 - y, fill: "transparent", stroke: "var(--accent)", "stroke-dasharray": "5 3", "pointer-events": "none"}));
  }
  for (const item of filtered().slice(0, 600)) {
    const color = selected.has(item.granule_ur) ? "#F0A93B" : "#34D399";
    const box = item.bbox;
    const fallback = box.length === 4 ? [[[box[0], box[1]], [box[2], box[1]], [box[2], box[3]], [box[0], box[3]], [box[0], box[1]]]] : [];
    for (const line of item.geometry?.length ? item.geometry : fallback) {
      const shape = svg("polyline", {points: points(line), fill: "none", stroke: color, "stroke-width": 1.4});
      shape.style.cursor = item.url ? "pointer" : "default";
      shape.append(svg("title", {}));
      shape.firstChild.textContent = item.title;
      shape.onclick = () => { if (byId("plateDraw").getAttribute("aria-pressed") !== "true") toggle(item); };
      root.append(shape);
    }
  }
  show("plateEmpty", false);
  text("plateCenter", ((w + e) / 2).toFixed(2) + "°, " + ((s + n) / 2).toFixed(2) + "°");
  text("plateProj", "等距经纬");
  text("plateMeta", "框选工具可设定检索范围 · 覆盖图最多绘制 600 条");
}

function wireMap() {
  const root = byId("plate");
  let start, box;
  const point = event => {
    const p = new DOMPoint(event.clientX, event.clientY).matrixTransform(root.getScreenCTM().inverse());
    return [Math.max(0, Math.min(800, p.x)), Math.max(0, Math.min(200, p.y))];
  };
  on("plateDraw", "click", () => {
    const control = byId("plateDraw");
    control.setAttribute("aria-pressed", String(control.getAttribute("aria-pressed") !== "true"));
  });
  on("plateFit", "click", fitMap);
  on("plateWorld", "click", () => { extent = [-180, -90, 180, 90]; renderMap(); });
  root.onpointerdown = event => {
    if (byId("plateDraw").getAttribute("aria-pressed") !== "true") return;
    start = point(event);
    root.setPointerCapture(event.pointerId);
    box = svg("rect", {fill: "#34D39933", stroke: "#34D399"});
    root.append(box);
  };
  root.onpointermove = event => {
    if (!start) return;
    const [x, y] = point(event);
    for (const [key, value] of Object.entries({x: Math.min(x, start[0]), y: Math.min(y, start[1]),
      width: Math.abs(x - start[0]), height: Math.abs(y - start[1])})) box.setAttribute(key, value);
  };
  root.onpointerup = event => {
    if (!start) return;
    const [x, y] = point(event), [w, s, e, n] = extent;
    const [sx, sy] = start;
    start = null;
    box.remove();
    if (Math.abs(sx - x) < 3 || Math.abs(sy - y) < 3) return;
    const lon = px => Number((w + px / 800 * (e - w)).toFixed(4));
    const lat = py => Number((n - py / 200 * (n - s)).toFixed(4));
    byId("regionSelect").value = "";
    byId("regionDelete").disabled = true;
    setBBox([lon(Math.min(sx, x)), lat(Math.max(sy, y)), lon(Math.max(sx, x)), lat(Math.min(sy, y))]);
    renderMap();
  };
  root.onpointercancel = () => { start = null; box?.remove(); };
  const base = byId("plateBaseSelect");
  base.replaceChildren(new Option("Natural Earth 离线底图", "vector"), new Option("仅显示数据", "none"));
  base.onchange = renderMap;
  fetch("/static/geo/basemap.json").then(response => response.json()).then(data => {
    land = data.land.features.flatMap(feature => feature.geometry.type === "Polygon"
      ? feature.geometry.coordinates : feature.geometry.coordinates.flat());
    renderMap();
  }).catch(() => renderMap());
}

function authState(data) {
  text("authText", data.auth?.ok ? "Earthdata 已连接" : "Earthdata 登录");
  text("envAuth", data.auth?.message || "");
  if (!data.auth?.ok && !byId("loginPop").hidden) {
    text("loginErr", data.auth?.message || "无法登录");
    show("loginErr", true);
  }
}

function renderOta(status) {
  otaStatus = status;
  show("otaWrap", status.enabled);
  text("otaChipVer", "v" + status.version);
  text("otaPopSub", status.phase);
  show("otaChipTag", status.update_available);
  show("otaReleaseBox", Boolean(status.latest_release));
  show("otaAlert", Boolean(status.last_error || status.last_result?.message));
  text("otaAlertMsg", status.last_error || status.last_result?.message || "");
  show("otaAckBtn", Boolean(status.last_result));
  if (status.latest_release) {
    text("otaRelVer", status.latest_release.version);
    text("otaRelNotes", status.latest_release.notes || "");
  }
  show("otaApplyBtn", status.ready_to_install);
  show("otaProgWrap", status.phase === "downloading");
  text("otaProgTxt", status.progress.percent + "%");
  byId("otaProgFill").style.width = status.progress.percent + "%";
  byId("otaBackupList").replaceChildren(...status.backups.map(backup => button(
    "回滚 " + (backup.version || backup.id), async () => {
      if (confirm("确认恢复此版本并重启？")) await otaAction("rollback", {backup_id: backup.id});
    })));
}

async function otaAction(action, payload) {
  await api("ota/" + action, payload);
  renderOta(await api("ota/status"));
}

function wireOta() {
  const fields = ["otaSourceMode", "otaGithubRepo", "otaManifestUrl", "otaAutoCheck", "otaAllowPre"];
  function sourceRows() {
    show("otaRepoRow", byId(fields[0]).value === "github");
    show("otaUrlRow", byId(fields[0]).value === "manifest");
  }
  on(fields[0], "change", sourceRows);
  on("otaChip", "click", () => {
    const opening = byId("otaPop").hidden;
    show("otaPop", opening);
    byId("otaChip").setAttribute("aria-expanded", String(opening));
    if (!opening || !otaStatus) return;
    const cfg = otaStatus.config;
    byId(fields[0]).value = cfg.source_mode;
    byId(fields[1]).value = cfg.github_repo;
    byId(fields[2]).value = cfg.manifest_url;
    byId(fields[3]).checked = cfg.auto_check;
    byId(fields[4]).checked = cfg.allow_prerelease;
    sourceRows();
  });
  on("otaSaveCfgBtn", "click", () => perform(() => otaAction("config", {
    source_mode: byId(fields[0]).value, github_repo: byId(fields[1]).value,
    manifest_url: byId(fields[2]).value, auto_check: byId(fields[3]).checked, allow_prerelease: byId(fields[4]).checked
  })));
  for (const [id, action] of [["otaCheckBtn", "check"], ["otaPrepareBtn", "prepare"], ["otaAckBtn", "ack"]]) {
    on(id, "click", () => perform(() => otaAction(action, action === "prepare" ? {async: true} : {}), byId(id)));
  }
  on("otaApplyBtn", "click", () => {
    if (confirm("确认安装更新并重启？")) perform(() => otaAction("apply", {}));
  });
}

function wireControls() {
  const sortHeaders = all("#resultsTable th[data-sort]");
  for (const header of sortHeaders) {
    header.querySelector("button").onclick = () => {
      const key = header.dataset.sort;
      sortDirection = sortKey === key ? -sortDirection : 1;
      sortKey = key;
      for (const column of sortHeaders) {
        const active = column === header;
        column.setAttribute("aria-sort", active ? (sortDirection === 1 ? "ascending" : "descending") : "none");
        column.classList.toggle("is-sorted", active);
        column.classList.toggle("is-desc", active && sortDirection === -1);
      }
      renderResults();
    };
  }
  for (const [id, handler] of Object.entries({
    runSearch, queueSelected: enqueue, directDownload: enqueue,
    harmonyOrder: () => placeOrder(selected.size ? {...result.query, granule_urs: [...selected]}
      : {...result.query, ...filter}),
    refreshCatalog: () => loadCatalog(true),
    previewSkip: () => placeOrder({...pendingOrder, skip_preview: true}),
    previewTrial: () => {
      const cycle = result?.cycles[0];
      if (!cycle) throw new Error("当前预览没有可试跑的轨道周期");
      const first = result.granules.filter(granule => granule.cycle === cycle);
      const days = first.map(granule => formatDate(granule.start)).filter(day => day !== "—").sort();
      if (!days.length) throw new Error("当前周期缺少起始日期");
      return placeOrder({...pendingOrder, cycle: String(cycle), start: days[0], end: days[0]});
    },
    pauseQueue: () => queueAction("pause-all", queueSelected.size ? {ids: [...queueSelected]} : {}),
    resumeQueue: () => queueAction("resume-all", queueSelected.size ? {ids: [...queueSelected]} : {}),
    clearQueue: () => queueSelected.size ? queueAction("delete", {ids: [...queueSelected]})
      : confirm("清空整个任务队列？") ? queueAction("clear", {all: true}) : undefined,
    regionDelete: async () => { regions = (await api("regions/delete", {id: byId("regionSelect").value})).regions; fillRegions(); },
    loginGo: async () => {
      authState(await api("auth/login", {username: byId("loginUser").value,
        password: byId("loginPass").value, persist: byId("loginPersist").checked}));
      byId("loginPass").value = "";
      if (byId("authText").textContent === "Earthdata 已连接") show("loginPop", false);
    }
  })) on(id, "click", () => perform(handler, id === "queueSelected" || id === "directDownload" ? null : byId(id)));

  on("authChip", "click", () => show("loginPop", byId("loginPop").hidden));
  on("previewCancel", "click", () => show("previewModal", false));
  on("selectAll", "click", selectAll);
  on("checkAll", "change", selectAll);
  on("showAll", "click", () => setFilter({}));
  on("matrixClear", "click", () => setFilter({}));
  on("loadMoreResults", "click", () => { visibleLimit += 600; renderResults(); });
  on("errorBannerClose", "click", () => show("errorBanner", false));
  on("collectionSelect", "change", chooseProduct);
  on("catalogSearch", "input", renderCatalog);
  on("harmonyOnly", "change", renderCatalog);
  on("goSearch", "click", () => switchView("search"));
  on("closeDrawer", "click", () => {
    byId("drawer").classList.remove("is-open");
    byId("drawer").setAttribute("aria-hidden", "true");
  });
  for (const node of all("[data-drawer-view]")) node.onclick = () => drawer(node.dataset.drawerView);
  for (const tab of all(".view-tab")) tab.onclick = () => switchView(tab.dataset.view);
  const ordersButton = button("下载面板", () => drawer("orders"));
  byId("queueBadge").closest("button").after(ordersButton);
  on("queueCheckAll", "change", () => {
    queueSelected.clear();
    if (byId("queueCheckAll").checked) for (const task of queue) queueSelected.add(task.id);
    perform(refreshDownloads);
  });
  on("regionUpload", "click", () => byId("regionFile").click());
  on("regionFile", "change", () => perform(async () => {
    const file = byId("regionFile").files[0];
    if (!file) return;
    const data = await api("regions/upload", {filename: file.name, content: await file.text()});
    regions = data.regions;
    fillRegions(data.region.id);
    byId("regionFile").value = "";
  }));
  on("regionSelect", "change", () => {
    const area = regions.find(item => item.id === byId("regionSelect").value);
    setBBox(area?.bbox || []);
    byId("regionDelete").disabled = !area || area.builtin;
    fitMap();
  });
  for (const id of coords) on(id, "input", () => {
    byId("regionSelect").value = "";
    byId("regionDelete").disabled = true;
    text("bboxDeg", bbox().join(" / ") || "—");
    renderMap();
  });
  on("resetFilters", "click", () => {
    chooseProduct();
    fillRegions();
    for (const id of ["rgtInput", "cycleInput", "segmentInput", "patternInput"]) byId(id).value = "";
    byId("limitInput").value = "2000";
  });
  show("patternWrap", false);
  for (const [kind, menu] of [["mode", "modeMenu"], ["theme", "themeMenu"]]) {
    on(kind + "Btn", "click", () => show(menu, byId(menu).hidden));
    for (const item of all("[data-" + kind + "-key]")) item.onclick = () => {
      const value = item.dataset[kind + "Key"];
      localStorage.setItem("icesat2-" + kind, value);
      const display = value === "system" ? (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark") : value;
      document.documentElement.setAttribute("data-" + kind, display);
      show(menu, false);
    };
  }
  wireMap();
  wireOta();
}

async function boot() {
  wireControls();
  const state = await api("state");
  regions = state.regions;
  fillRegions();
  text("envRoot", state.download_root);
  text("envDisk", state.disk_free_gb.toFixed(2) + " GB");
  text("envBackend", state.backends.earthaccess ? "Earthaccess" : "缺少 Earthaccess");
  text("envHarmony", state.harmony.available ? "Harmony 可用" : "缺少 Harmony");
  await Promise.all([loadCatalog(), refreshDownloads()]);
  api("auth").then(authState).catch(failure => text("authText", failure.message));
  if (state.ota_enabled) api("ota/status").then(renderOta).catch(failure => error(failure.message));
  const events = new EventSource("/api/events");
  const scheduleRefresh = () => {
    if (refreshTimer) return;
    refreshTimer = setTimeout(() => {
      refreshTimer = null;
      refreshDownloads().catch(failure => error(failure.message));
    }, 500);
  };
  events.onopen = scheduleRefresh;
  events.onmessage = event => {
    const data = JSON.parse(event.data);
    if (data.type === "ota") renderOta(data.status);
    else scheduleRefresh();
  };
}

boot().catch(failure => error(failure.message));
