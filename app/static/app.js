const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));

const state = {
  dash: null,
  el: null,
  precheck: null,
  critiqueDone: false,
  dataset: null,
  profile: null,
  columns: [],
  dtypes: {},
  run: null,
  busy: false,
  // 数据集列表：多选模式 / 搜索词 / 展开操作的那一行 / 已勾选 / 分组展开状态
  dsQuery: "",
  dsOpen: "",
  dsShowAll: {},
  dsTrashOpen: false,
  dsTrashItems: [],
  vars: null,      // 后端算好的变量方案（Y / 普通 X / 时间变量 / 被吸收）
  xPicked: null,   // 学生手动勾过的解释变量；null 表示沿用推荐值
  // 撤销栈：每次改设定前留一份表单快照。change 事件里 DOM 已是新值，
  // 所以平时维护一份 snap，push 的是「上一次的快照」，不是现场读到的值。
  history: [],
  snap: null,
  undoing: false,
  dossierPid: "",
  projectId: "",   // 当前研究项目
  pendingReturn: "",  // 从数据页点「新建项目」时，建完回到数据页
  home: null,      // 项目主页数据（七阶段状态由服务端算）
};

const VIEW_META = {
  dashboard: ["概览", "一眼看清：有哪些数据、跑过什么、写到哪一步。"],
  project: ["项目", "七个阶段：每步做了什么决定、还差什么、下一步去哪。"],
  tutor: ["AI 助手", "问什么答什么，不再反问。数字仍然来自真实计算。"],
  practice: ["练习", "四个维度分开算：概念、数学、应用、判断。答错才说明真的没懂。"],
  data: ["数据", "原始文件不改，所有处理都进运行日志。"],
  model: ["计量", "先看适用条件，再看显著性。诊断比系数重要。"],
  paper: ["论文", "设计先行，数字可溯源。写不出来的地方，就是还没想清楚的地方。"],
  profile: ["档案", "掌握度按知识点算，不按聊天次数算。"],
};

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = j.detail || JSON.stringify(j);
    } catch (e) {
      detail = await res.text();
    }
    // 后端可能返回结构化 detail（例如预检查阻断），把它挂在 error 上供调用方判断
    const msg = typeof detail === "string" ? detail : detail.summary?.headline || detail.error || "请求失败";
    throw Object.assign(new Error(msg), { detail });
  }
  return res.json();
}

function toast(msg, ms = 2600) {
  let el = $(".toast");
  if (!el) {
    el = document.createElement("div");
    el.className = "toast";
    document.body.appendChild(el);
  }
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove("show"), ms);
}

/* ---------------- markdown ---------------- */
function escapeHtml(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function inline(s) {
  return s
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*]+)\*/g, "$1<em>$2</em>")
    .replace(/\$([^$]+)\$/g, '<code>$1</code>');
}

function renderTable(rows) {
  if (!rows.length) return "";
  const head = rows[0];
  const body = rows.slice(1);
  const th = head.map((c) => `<th>${inline(c)}</th>`).join("");
  const tr = body.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("");
  return `<table class="md-table"><thead><tr>${th}</tr></thead><tbody>${tr}</tbody></table>`;
}

function md(text) {
  const lines = escapeHtml(text || "").split("\n");
  const out = [];
  let ul = false, ol = false, bq = false;
  let tbl = null;
  const flushTable = () => { if (tbl) { out.push(renderTable(tbl)); tbl = null; } };
  const closeLists = () => {
    if (ul) { out.push("</ul>"); ul = false; }
    if (ol) { out.push("</ol>"); ol = false; }
  };
  const closeBq = () => { if (bq) { out.push("</blockquote>"); bq = false; } };

  for (const raw of lines) {
    const line = raw.replace(/\s+$/, "");
    let m;
    if (!line.trim().startsWith("|")) flushTable();
    if (!line.trim()) { closeLists(); closeBq(); continue; }
    if (line.trim().startsWith("|")) {
      closeLists(); closeBq();
      const cells = line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
      if (cells.every((c) => c === "" || /^:?-{2,}:?$/.test(c))) continue;
      if (!tbl) tbl = [];
      tbl.push(cells);
      continue;
    }
    if ((m = line.match(/^#{2,4}\s+(.*)$/))) { closeLists(); closeBq(); out.push(`<h3>${inline(m[1])}</h3>`); continue; }
    if ((m = line.match(/^\$\$(.+)\$\$$/))) { closeLists(); closeBq(); out.push(`<div class="code-block">${m[1]}</div>`); continue; }
    if ((m = line.match(/^&gt;\s?(.*)$/))) {
      closeLists();
      if (!bq) { out.push("<blockquote>"); bq = true; }
      if (m[1].trim()) out.push(`<p>${inline(m[1])}</p>`);
      continue;
    }
    closeBq();
    if ((m = line.match(/^[-*]\s+(.*)$/))) {
      if (ol) { out.push("</ol>"); ol = false; }
      if (!ul) { out.push("<ul>"); ul = true; }
      out.push(`<li>${inline(m[1])}</li>`);
      continue;
    }
    if ((m = line.match(/^\d+\.\s+(.*)$/))) {
      if (ul) { out.push("</ul>"); ul = false; }
      if (!ol) { out.push("<ol>"); ol = true; }
      out.push(`<li>${inline(m[1])}</li>`);
      continue;
    }
    closeLists();
    out.push(`<p>${inline(line)}</p>`);
  }
  flushTable();
  closeLists();
  closeBq();
  return out.join("\n");
}

/* ---------------- nav：滑动高亮块 + 徽标 ---------------- */
const VIEW_BADGE = { data: "datasets", model: "runs", paper: "papers", profile: "mis", practice: "due" };

function navBtn(view) {
  return document.querySelector(`.nav-item[data-view="${view}"]`);
}

/** 高亮块滑到目标项：位置与高度都跟随，带回弹曲线 */
function moveGlide(btn, animate = true) {
  const glide = $("#navGlide"), nav = $("#mainNav");
  if (!glide || !nav || !btn) return;
  const nr = nav.getBoundingClientRect();
  const br = btn.getBoundingClientRect();
  if (!br.height) return;
  if (!animate) glide.style.transition = "none";
  glide.style.transform = `translateY(${Math.round(br.top - nr.top)}px)`;
  glide.style.height = `${Math.round(br.height)}px`;
  if (!animate) requestAnimationFrame(() => { glide.style.transition = ""; });
}

function currentView() {
  return document.querySelector(".nav-item.active")?.dataset.view || "";
}

function go(view) {
  const btn = navBtn(view);
  if (!btn) return;
  if (location.hash !== "#" + view) history.replaceState(null, "", "#" + view);
  $$(".nav-item").forEach((b) => {
    const on = b === btn;
    b.classList.toggle("active", on);
    if (on) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  $$(".view").forEach((v) => v.classList.toggle("hidden", v.id !== `view-${view}`));
  const [t, sub] = VIEW_META[view] || [view, ""];
  $("#viewTitle").textContent = t;
  $("#viewSub").textContent = sub;
  moveGlide(btn);
  markRead(view);
  if (view === "dashboard") loadDashboard();
  if (view === "project") loadProjectHome();
  if (view === "profile") loadLearning();
  if (view === "practice") { loadPractice(); loadBank(); }
  if (view === "paper") { renderPaperSelects(); loadProjectOptions(); loadDossier(); }
  if (view === "data") enterDataPage();
  renderNextStep();
  if (view === "model") {
    schedulePrecheck();
    renderEffPanel();
  }
}

/** 进入页面后徽标缩小消失、呼吸点熄灭 */
function markRead(view) {
  const key = VIEW_BADGE[view];
  if (!key) return;
  const badge = document.querySelector(`.nav-badge[data-badge="${key}"]`);
  if (badge) badge.classList.add("gone");
  const dot = document.querySelector(`.nav-dot[data-dot="${view}"]`);
  if (dot) dot.hidden = true;
  try { localStorage.setItem(`read:${key}`, badge ? badge.dataset.value || "0" : "0"); } catch (e) { /* 忽略 */ }
}

/** 数字变化时上下滚动切换 */
function setBadge(el, value) {
  if (!el) return;
  const prev = el.dataset.value === undefined ? null : Number(el.dataset.value);
  el.dataset.value = String(value);
  if (value <= 0) { el.classList.add("empty"); return; }
  el.classList.remove("empty");
  if (prev !== null && prev !== value) {
    el.innerHTML = `<span class="roll-up">${prev}</span><span class="roll-in">${value}</span>`;
    setTimeout(() => { el.textContent = String(value); }, 330);
  } else {
    el.textContent = String(value);
  }
  const view = el.closest(".nav-item")?.dataset.view;
  if (view !== document.querySelector(".nav-item.active")?.dataset.view) el.classList.remove("gone");
}

function applyBadges(d) {
  const pairs = [
    ["datasets", d.datasets.count],
    ["runs", d.runs.count],
    ["papers", d.papers.count],
    ["mis", d.learning.mis_hits],
    ["projects", (d.projects && d.projects.active) || 0],
    ["due", d.learning.due || 0],
  ];
  pairs.forEach(([key, val]) => setBadge(document.querySelector(`.nav-badge[data-badge="${key}"]`), val));

  // 有更新 → 呼吸点
  const dots = [
    ["paper", "papers", d.papers.count],
    ["profile", "mis", d.learning.mis_hits],
  ];
  dots.forEach(([view, key, val]) => {
    const dot = document.querySelector(`.nav-dot[data-dot="${view}"]`);
    if (!dot) return;
    let seen = 0;
    try { seen = Number(localStorage.getItem(`read:${key}`) || 0); } catch (e) { /* 忽略 */ }
    dot.hidden = !(val > seen);
  });
}

$$(".nav-item").forEach((btn) => btn.addEventListener("click", () => go(btn.dataset.view)));
window.addEventListener("resize", () => {
  const active = document.querySelector(".nav-item.active");
  if (active) moveGlide(active, false);
});
window.addEventListener("hashchange", () => {
  const v = location.hash.replace("#", "");
  if (v && VIEW_META[v] && v !== currentView()) go(v);
});

/* ---------------- init ---------------- */
async function init() {
  // 支持 ?project=<id> 直接进某个项目：分享链接、从项目页跳转都靠它
  const qp = new URLSearchParams(location.search).get("project");
  if (qp) state.projectId = qp;
  try {
    const h = await api("/api/health");
    const pill = $("#llmPill");
    if (h.llm.configured) {
      pill.textContent = `模型已接入 · ${h.llm.model}`;
      pill.classList.add("on");
    } else {
      pill.textContent = "离线模式 · 知识节点 + 模板";
      pill.title = h.llm.hint;
    }
  } catch (e) {
    $("#llmPill").textContent = "服务未就绪";
  }
  await loadDashboard();
  await refreshDatasets();
  loadMisCatalog();
  const initial = location.hash.replace("#", "");
  go(VIEW_META[initial] ? initial : "dashboard");
}

/* ---------------- datasets ---------------- */
async function refreshDatasets() {
  try {
    const list = await api("/api/datasets");
    // 分析对象以项目为准：项目定了主分析数据就用它，没有项目才退回第一份
    const primary = (state.home && state.home.dataset && state.home.dataset.id) || "";
    const target = primary || (list.length ? list[0].dataset_id : "");
    if (target && state.dataset !== target) {
      try {
        await useDataset(target);
      } catch (e) {
        toast(`数据集载入失败：${e.message}`, 6000);
      }
    }
  } catch (e) { /* 忽略 */ }
}

async function useDataset(id) {
  if (!state.undoing && state.dataset && state.dataset !== id && state.snap) {
    state.history.push({ ...state.snap, label: "切换数据集" });
    if (state.history.length > 20) state.history.shift();
  }
  const profile = await api(`/api/datasets/${id}/profile`);
  state.dataset = id;
  state.profile = profile;
  state.vars = null;
  state.xPicked = null;
  state.el = null;
  $("#datasetName").textContent = `${profile.filename} · ${profile.n_rows} 行`;
  renderProfile(profile);
  await loadPreview(id);
  await loadColumns();
  loadDataAudit(id);
  loadEligibility(id);
  loadDescribe();
}

async function loadPreview(id) {
  const p = await api(`/api/datasets/${id}/preview?rows=30`);
  state.columns = p.columns;
  state.dtypes = p.dtypes;
  $("#previewHint").textContent = `共 ${p.total} 行，显示前 ${p.rows.length} 行`;
  const head = p.columns.map((c) => `<th>${c}<div class="hint">${p.dtypes[c]}</div></th>`).join("");
  const body = p.rows
    .map((r) => `<tr>${r.map((v) => `<td>${v === null ? '<span class="muted">·</span>' : v}</td>`).join("")}</tr>`)
    .join("");
  $("#previewTable").innerHTML = `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

function renderProfile(p) {
  $("#profileEmpty").classList.add("hidden");
  const body = $("#profileBody");
  body.classList.remove("hidden");

  const numeric = p.columns.filter((c) => c.is_numeric);
  const panel = p.panel;
  const panelBadge = panel
    ? `<span class="badge ok">识别为面板</span> ${panel.entity_col} × ${panel.time_col}，${panel.n_entities} 个个体 / ${panel.n_periods} 期`
    : `<span class="badge warn">未识别为面板</span> 按横截面处理`;

  let html = `
    <dl class="kv">
      <dt>文件</dt><dd>${p.filename}</dd>
      <dt>规模</dt><dd>${p.n_rows} 行 × ${p.n_cols} 列（数值列 ${numeric.length} 个）</dd>
      <dt>结构</dt><dd>${panelBadge}</dd>
      <dt>重复行</dt><dd>${p.duplicate_rows} 行</dd>
    </dl>`;

  const warns = [...(p.warnings || [])];
  if (panel && panel.notes) warns.push(...panel.notes);
  if (warns.length) {
    html += `<ul class="warn-list">${warns.map((w) => `<li>${w}</li>`).join("")}</ul>`;
  } else {
    html += `<ul class="warn-list"><li class="ok">结构检查没有发现明显问题。但「没有报警」不等于「数据没问题」——变量定义还得你自己确认。</li></ul>`;
  }
  body.innerHTML = html;
}

/* ---------------- columns / model config ---------------- */
/** 数据页只回答一个问题：现在该做什么。其余功能都是它的下一层。 */
function renderDataTask() {
  // 只在数据页时重建：其他页面切换数据集不该触发整页重绘
  if (currentView() !== "data") return;
  renderDataPage();
}

async function loadColumns() {
  if (!state.profile) return;
  // 变量方案统一由后端算：Y 候选 / 普通解释变量 / 时间变量 / 会被 FE 吸收的变量。
  // 前端不再自己从 dtype 猜，否则「year 出现在因变量候选里」这类问题会在每个页面各修一遍。
  try {
    state.vars = await api(`/api/datasets/${state.dataset}/variables`);
  } catch (e) {
    state.vars = null;
  }
  const vars = state.vars;
  const rec = (vars && vars.recommended) || {};

  const ys = vars ? vars.y : state.profile.columns.filter((c) => c.is_numeric && c.nunique > 1).map((c) => c.name);
  const ySel = $("#ySelect");
  ySel.innerHTML = ys.map((n) => `<option value="${n}">${n}</option>`).join("");
  ySel.value = rec.y || state.profile.suggested_y || ys[0] || "";

  const all = state.profile.columns.map((c) => c.name);
  for (const sel of ["#entitySelect", "#timeSelect", "#clusterSelect"]) {
    $(sel).innerHTML = all.map((c) => `<option value="${c}">${c}</option>`).join("");
  }
  const panel = state.profile.panel;
  if (panel) {
    $("#entitySelect").value = panel.entity_col;
    $("#timeSelect").value = panel.time_col;
  }
  // 默认配置直接给推荐值：面板就是固定效应 + 企业聚类，被吸收的变量不进模型
  $("#modelSelect").value = rec.model || (panel ? "panel_fe" : "ols");
  $("#seSelect").value = rec.se || (panel ? "cluster" : "robust");
  if (rec.cluster) $("#clusterSelect").value = rec.cluster;

  renderXList();
  syncModelUI();
  renderPaperSelects();
  renderDataTask();
  syncSnap();
  refreshHome();
}

function renderXList() {
  const box = $("#xList");
  if (!box) return;
  const y = $("#ySelect").value;
  const vars = state.vars;
  const cols = state.profile?.columns || [];
  const dtypeOf = (n) => (cols.find((c) => c.name === n) || {}).dtype || "";

  const numeric = (vars ? vars.x_numeric : cols.filter((c) => c.is_numeric && c.nunique > 1).map((c) => c.name)).filter(
    (n) => n !== y
  );
  const timeVars = (vars?.x_time || []).filter((n) => n !== y);
  const absorbed = new Set(vars?.absorbed || []);
  // 学生手动勾过就以他为准；没动过才用推荐值
  const picked = state.xPicked || new Set((vars?.recommended?.x || []).filter((n) => !absorbed.has(n)));

  const row = (n, note) =>
    `<label class="col-item"><input type="checkbox" value="${n}" ${picked.has(n) ? "checked" : ""}/>
      <span class="col-name">${n}</span>
      <span class="dtype">${dtypeOf(n)}</span>
      ${note ? `<span class="col-note">${note}</span>` : ""}</label>`;

  if (!numeric.length && !timeVars.length) {
    box.innerHTML = `<div class="empty" style="padding:14px 6px">没有可用的数值变量</div>`;
    return;
  }
  let html = numeric.map((n) => row(n, absorbed.has(n) ? "运行后不会产生可识别系数" : "")).join("");
  if (timeVars.length) {
    html += `<div class="col-group">时间变量 · 不建议直接作为解释变量</div>`;
    html += timeVars.map((n) => row(n, "是线性趋势，不是时间固定效应")).join("");
  }
  box.innerHTML = html;
}

$("#xList").addEventListener("change", () => {
  pushHistory("改变量选择");
  state.xPicked = new Set($$("#xList input:checked").map((i) => i.value));
});

function captureForm() {
  const val = (sel) => ($(sel) ? $(sel).value : "");
  return {
    dataset: state.dataset,
    y: val("#ySelect"),
    x: typeof selectedX === "function" ? selectedX() : [],
    model: val("#modelSelect"),
    se: val("#seSelect"),
    cluster: val("#clusterSelect"),
    entity: val("#entitySelect"),
    time: val("#timeSelect"),
    te: $("#timeEffects") ? $("#timeEffects").checked : false,
  };
}

function syncSnap() {
  if (state.dataset) state.snap = captureForm();
}

/** 改设定前调用：把「上一版」压栈，再把当前版记为新的上一版。 */
function pushHistory(label) {
  if (state.undoing || !state.dataset || !state.snap) {
    syncSnap();
    return;
  }
  const now = captureForm();
  if (JSON.stringify(state.snap) !== JSON.stringify(now)) {
    state.history.push({ ...state.snap, label });
    if (state.history.length > 20) state.history.shift();
    renderNextStep();
  }
  state.snap = now;
}

/** 撤销一步：数据集、变量、模型、标准误一起回退。 */
async function undo() {
  const prev = state.history.pop();
  if (!prev) return;
  state.undoing = true;
  try {
    if (prev.dataset && prev.dataset !== state.dataset) await useDataset(prev.dataset);
    if ($("#ySelect") && prev.y) $("#ySelect").value = prev.y;
    state.xPicked = new Set(prev.x || []);
    renderXList();
    if (prev.model) $("#modelSelect").value = prev.model;
    if (prev.se) $("#seSelect").value = prev.se;
    if (prev.entity) $("#entitySelect").value = prev.entity;
    if (prev.time) $("#timeSelect").value = prev.time;
    if (prev.cluster) $("#clusterSelect").value = prev.cluster;
    if ($("#timeEffects")) $("#timeEffects").checked = !!prev.te;
    syncModelUI();
    schedulePrecheck();
    syncSnap();
    toast(`已撤销：${prev.label}`, 2800);
  } finally {
    state.undoing = false;
    renderNextStep();
  }
}

function selectedX() {
  return $$("#xList input:checked").map((i) => i.value);
}

function syncModelUI() {
  const isPanel = $("#modelSelect").value.startsWith("panel");
  $("#panelRow").classList.toggle("hidden", !isPanel);
  $("#timeEffectsWrap").classList.toggle("hidden", $("#modelSelect").value !== "panel_fe");
  $("#clusterRow").classList.toggle("hidden", $("#seSelect").value !== "cluster");
  const hint = $("#modelHint");
  if (hint) hint.innerHTML = modelHintFor($("#modelSelect").value);
}

$("#ySelect").addEventListener("change", () => { pushHistory("改被解释变量"); renderXList(); schedulePrecheck(); });
$("#modelSelect").addEventListener("change", () => { pushHistory("改模型"); syncModelUI(); schedulePrecheck(); });
$("#seSelect").addEventListener("change", () => { pushHistory("改标准误"); syncModelUI(); schedulePrecheck(); });
// 这三项原来改了不会重查预检查，顺手补上
for (const sel of ["#entitySelect", "#timeSelect", "#clusterSelect", "#timeEffects"]) {
  const el = $(sel);
  if (el) el.addEventListener("change", () => { pushHistory("改面板设定"); schedulePrecheck(); });
}

/* ---------------- upload ---------------- */
const dz = $("#dropzone");
dz.addEventListener("click", () => $("#fileInput").click());
["dragover", "dragenter"].forEach((ev) =>
  dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("drag"); })
);
["dragleave", "drop"].forEach((ev) =>
  dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("drag"); })
);
dz.addEventListener("drop", (e) => {
  const f = e.dataTransfer.files[0];
  if (f) uploadDataset(f);
});
$("#fileInput").addEventListener("change", (e) => {
  const f = e.target.files[0];
  if (f) uploadDataset(f);
});

async function uploadDataset(file) {
  const fd = new FormData();
  fd.append("file", file);
  if (state.projectId) fd.append("project_id", state.projectId);
  const label = dz.querySelector(".dz-title");
  if (label) label.textContent = "读取中…";
  try {
    const out = await api("/api/datasets", { method: "POST", body: fd });
    await useDataset(out.dataset_id);
    if (state.projectId) await refreshHome();
    toast(`已载入 ${out.filename}`);
    go("data");
    await renderDataPage();
  } catch (e) {
    toast(`上传失败：${e.message}`, 4000);
  } finally {
    if (label) label.textContent = "也可以把文件拖到这里（CSV / Excel / Stata）";
  }
}

$("#loadSampleBtn").addEventListener("click", async () => {
  try {
    const p = await api("/api/datasets/sample?name=firm_panel", { method: "POST" });
    if (state.projectId) {
      await api(`/api/projects/${state.projectId}/datasets`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ dataset_id: p.dataset_id }),
      });
      await refreshHome();
    }
    await useDataset(p.dataset_id);
    toast("已载入示例面板数据（60 家公司 × 8 年）");
    go("data");
  } catch (e) {
    toast(`载入失败：${e.message}`, 4000);
  }
});

/* ---------------- plan ---------------- */
$("#planBtn").addEventListener("click", async () => {
  if (!state.dataset) return toast("先上传数据");
  const x = selectedX();
  if (!x.length) return toast("至少选一个解释变量");
  try {
    const plan = await api("/api/analysis/plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dataset_id: state.dataset, y: $("#ySelect").value, x }),
    });
    renderPlan(plan);
  } catch (e) {
    toast(`推荐失败：${e.message}`, 4000);
  }
});

function renderPlan(plan) {
  const box = $("#planBox");
  box.classList.remove("hidden");
  const item = (p, kind) => `
    <div class="plan-item">
      <h4>${p.label} <span class="tag">${kind}</span></h4>
      <p>${p.why}</p>
      <p class="tag">先检查：${p.check_first}</p>
    </div>`;
  let html = plan.recommended.map((p) => item(p, "推荐")).join("");
  html += plan.alternatives.map((p) => item(p, "备选")).join("");
  if (plan.cautions?.length) {
    html += `<div class="plan-item"><h4>需要注意</h4>${plan.cautions.map((c) => `<p>· ${c}</p>`).join("")}</div>`;
  }
  if (plan.questions_for_user?.length) {
    html += `<div class="plan-item"><h4>需要你先回答</h4>${plan.questions_for_user.map((c) => `<p>· ${c}</p>`).join("")}</div>`;
  }
  box.innerHTML = html;
}

/* ---------------- run ---------------- */
function currentSpec() {
  const x = selectedX();
  const model = $("#modelSelect").value;
  const spec = {
    model,
    y: $("#ySelect").value,
    x,
    se: $("#seSelect").value,
    drop_na: true,
  };
  if (model.startsWith("panel")) {
    spec.entity = $("#entitySelect").value;
    spec.time = $("#timeSelect").value;
    spec.entity_effects = model === "panel_fe";
    spec.time_effects = model === "panel_fe" && $("#timeEffects").checked;
  }
  if (spec.se === "cluster") spec.cluster = $("#clusterSelect").value;
  return spec;
}

$("#rbPlanBtn").addEventListener("click", async () => {
  if (!state.dataset) return toast("先上传数据");
  if (!selectedX().length) return toast("至少选一个解释变量");
  const box = $("#rbPlanBox");
  box.classList.remove("hidden");
  box.innerHTML = `<div class="typing">正在按当前设定生成检验计划…</div>`;
  try {
    const plan = await api("/api/analysis/robustness-plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dataset_id: state.dataset, spec: currentSpec() }),
    });
    box.innerHTML = renderRbPlan(plan);
    const qb = $("#rbQuizBtn");
    if (qb) qb.addEventListener("click", () => loadRobustQuiz(box));
  } catch (e) {
    box.innerHTML = `<div class="empty">生成失败：${escapeHtml(e.message)}</div>`;
  }
});

/** 稳健性教学题：先判断威胁，再选处理方式，选完真跑给他看。 */
async function loadRobustQuiz(box) {
  box.innerHTML = `<div class="typing">正在按当前设定出题…</div>`;
  try {
    const q = await api("/api/analysis/robustness-quiz", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dataset_id: state.dataset, spec: currentSpec() }),
    });
    if (!q.ok) {
      box.innerHTML = `<div class="empty">${escapeHtml(q.reason || "出不了题")}</div>`;
      return;
    }
    box.innerHTML = renderQuiz(q);
    $$("#rbPlanBox .quiz-opt").forEach((el) =>
      el.addEventListener("click", () => answerQuiz(Number(el.dataset.idx), box))
    );
  } catch (e) {
    box.innerHTML = `<div class="empty">出题失败：${escapeHtml(e.message)}</div>`;
  }
}

function renderQuiz(q) {
  return `<div class="plan-item quiz">
    <h4>先判断：当前最该处理哪类威胁 <span class="hint">${escapeHtml(q.threat)}</span></h4>
    <p class="quiz-q">${escapeHtml(q.question)}</p>
    <div class="quiz-opts">
      ${q.options
        .map(
          (o, i) =>
            `<button class="quiz-opt" data-idx="${i}"><span class="qo-idx">${String.fromCharCode(65 + i)}</span>${escapeHtml(
              o.text
            )}</button>`
        )
        .join("")}
    </div>
    <p class="hint">对应这一类的检验：${q.cases.map((c) => escapeHtml(c.name)).join("、")}</p>
  </div>`;
}

async function answerQuiz(choice, box) {
  box.querySelectorAll(".quiz-opt").forEach((b) => (b.disabled = true));
  try {
    const r = await api("/api/analysis/robustness-answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dataset_id: state.dataset,
        spec: currentSpec(),
        choice,
        project_id: state.projectId || activeProjectId(),
      }),
    });
    box.innerHTML = renderQuizResult(r);
    refreshHome();
  } catch (e) {
    box.innerHTML = `<div class="empty">提交失败：${escapeHtml(e.message)}</div>`;
  }
}

function renderQuizResult(r) {
  const opts = (r.options || [])
    .map((o) => {
      const mine = o.index === r.choice.index;
      const mark = o.correct ? "✓" : "✗";
      return `<div class="qo-result ${o.correct ? "right" : "wrong"} ${mine ? "mine" : ""}">
        <span class="qo-mark">${mark}</span>
        <div><b>${escapeHtml(o.text)}</b>${mine ? `<span class="qo-mine">你的选择</span>` : ""}
        <div class="qo-why">${escapeHtml(o.why)}</div></div>
      </div>`;
    })
    .join("");

  const rows = (r.run && r.run.results) || [];
  const runBlock = rows.length
    ? `<div class="table-scroll" style="margin-top:10px"><table>
        <thead><tr><th>检验</th><th class="num">系数</th><th class="num">p</th><th>判定</th></tr></thead>
        <tbody>${rows
          .map(
            (x) =>
              `<tr><td>${escapeHtml(x.name)}</td><td class="num">${x.coef ?? "—"}</td><td class="num">${
                x.p ?? "—"
              }</td><td>${escapeHtml(x.verdict)}</td></tr>`
          )
          .join("")}</tbody></table></div>`
    : "";

  return `<div class="plan-item quiz">
    <h4>${r.correct ? "判断正确" : "判断有偏差"} <span class="hint">当前威胁：${escapeHtml(r.threat)}</span></h4>
    <p class="pc-plain">${escapeHtml(r.explain)}</p>
    <div class="qo-list">${opts}</div>
    ${
      rows.length
        ? `<p class="hint" style="margin-top:12px">按你的选择实际跑了这几条（基准系数 ${r.run.base_coef}）：</p>${runBlock}`
        : ""
    }
    <p class="hint" style="margin-top:8px">判定标准是核心系数方向是否与基准一致；方向反转说明结论对设定敏感。</p>
  </div>`;
}

/** 稳健性计划：讲清「为什么跑这条」，而不是「跑几次」。 */
function renderRbPlan(p) {
  const rows = (p.cases || [])
    .map(
      (c) => `<tr>
        <td class="muted">${escapeHtml(c.threat)}</td>
        <td>${escapeHtml(c.name)}${c.purpose !== "robustness" ? `<span class="col-note">对照</span>` : ""}</td>
        <td class="muted">${escapeHtml(c.rationale)}</td>
      </tr>`
    )
    .join("");
  const skipped = (p.skipped || []).map((s) => `<li>${escapeHtml(s.name)}：${escapeHtml(s.reason)}</li>`).join("");
  return `<div class="plan-item">
    <h4>稳健性检验计划 <span class="hint">共 ${p.n_estimates} 次估计${
      p.n_illustration ? `，其中 ${p.n_illustration} 项是对照` : ""
    }</span></h4>
    <div class="table-scroll"><table>
      <thead><tr><th>威胁类型</th><th>检验</th><th>能排除什么</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    ${skipped ? `<p class="hint" style="margin-top:8px">当前数据做不了：</p><ul class="elig-advice">${skipped}</ul>` : ""}
    <div class="actions" style="margin-top:10px">
      <button class="btn primary small" id="rbQuizBtn">我该先处理哪个威胁？</button>
    </div>
    <p class="hint" style="margin-top:8px">判定标准是核心系数方向是否与基准一致；方向反转会被判为结论不稳定。</p>
  </div>`;
}

$("#cmpBtn").addEventListener("click", async () => {
  if (!state.dataset) return toast("先上传数据");
  if (!selectedX().length) return toast("至少选一个解释变量");
  const box = $("#cmpBox");
  box.classList.remove("hidden");
  box.innerHTML = `<div class="typing">正在跑几个可行设定做对比…</div>`;
  try {
    const r = await api("/api/analysis/compare", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dataset_id: state.dataset, spec: currentSpec() }),
    });
    box.innerHTML = renderCompare(r);
  } catch (e) {
    if (e.detail && e.detail.error === "precheck_blocked") {
      renderPrecheck({ items: e.detail.items, summary: e.detail.summary });
      box.innerHTML = `<div class="empty">预检查有阻断项，先修好基准设定再对比。</div>`;
    } else {
      box.innerHTML = `<div class="empty">对比失败：${escapeHtml(e.message)}</div>`;
    }
  }
});

/** 只摆差额，不写「推荐」。选哪个是研究设计的一部分。 */
function renderCompare(r) {
  const rows = (r.rows || [])
    .map((x) =>
      x.ok
        ? `<tr>
            <td>${escapeHtml(x.label)}</td>
            <td class="num">${x.coef.toFixed(4)}</td>
            <td class="num">${x.se.toFixed(4)}</td>
            <td class="num">${x.p.toFixed(4)}${x.significant ? "" : `<span class="col-note">不显著</span>`}</td>
            <td class="num">${x.nobs}</td>
            <td class="num">${x.delta_pct == null ? "—" : (x.delta_pct > 0 ? "+" : "") + x.delta_pct.toFixed(1) + "%"}</td>
          </tr>`
        : `<tr><td>${escapeHtml(x.label)}</td><td colspan="5" class="muted">${escapeHtml(x.error || "估计失败")}</td></tr>`
    )
    .join("");

  // 系数只是结果的一半：每个设定成立的前提、以及它自己报了哪些告警，都要摆出来
  const premises = (r.rows || [])
    .filter((x) => x.ok)
    .map(
      (x) => `<div class="cmp-premise">
        <div class="cp-head">${escapeHtml(x.label)}</div>
        <div class="cp-body">前提：${escapeHtml(x.premise || "—")}</div>
        ${
          x.diagnostics && x.diagnostics.length
            ? `<div class="cp-diag">该设定下的告警：${x.diagnostics.map((d) => escapeHtml(d)).join("、")}</div>`
            : `<div class="cp-diag ok">该设定下没有告警</div>`
        }
      </div>`
    )
    .join("");

  return `<div class="plan-item">
    <h4>模型对比 <span class="hint">核心变量 ${escapeHtml(r.core || "")}</span></h4>
    <div class="table-scroll"><table>
      <thead><tr><th>设定</th><th class="num">系数</th><th class="num">标准误</th><th class="num">p</th><th class="num">N</th><th class="num">与基准差</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    ${r.reading ? `<p class="pc-plain" style="margin-top:10px">${escapeHtml(r.reading)}</p>` : ""}
    ${r.caution ? `<p class="pc-warn">${escapeHtml(r.caution)}</p>` : ""}
    <div class="cmp-premises">${premises}</div>
    <p class="hint">这张表不替你选模型。不同设定回答的是不同问题——系数变了，先问「这个设定更可信吗」，而不是「哪个更显著」。</p>
  </div>`;
}

$("#runBtn").addEventListener("click", async () => {
  if (!state.dataset) return toast("先上传数据");
  if (!selectedX().length) return toast("至少选一个解释变量");
  const spec = currentSpec();

  const btn = $("#runBtn");
  btn.disabled = true;
  btn.textContent = "检查中…";
  const pc = await runPrecheck(spec);
  renderPrecheck(pc);
  if (pc && pc.summary.blocked) {
    btn.disabled = false;
    btn.textContent = "运行估计";
    toast("预检查发现阻断项，先修正再估计", 4200);
    return;
  }
  btn.textContent = "估计中…";
  try {
    const rec = await api("/api/analysis/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dataset_id: state.dataset, spec, project_id: state.projectId || activeProjectId() }),
    });
    if (rec.status !== "ok") {
      $("#resultEmpty").classList.add("hidden");
      $("#resultBody").classList.remove("hidden");
      $("#resultBody").innerHTML = renderDiagnosis(rec);
      toast("估计失败，看结果区的修复路径", 4000);
      return;
    }
    state.run = rec;
    state.critiqueDone = false;
    renderResult(rec);
    renderNextStep();
    refreshHome();
  } catch (e) {
    // 后端预检查阻断：把同一条规则的结果原样展示，而不是只弹一句错误
    if (e.detail && e.detail.error === "precheck_blocked") {
      renderPrecheck({ items: e.detail.items, summary: e.detail.summary });
      toast("后端拒绝运行：" + e.detail.summary.headline, 5200);
    } else {
      toast(`运行失败：${e.message}`, 5000);
    }
  } finally {
    btn.disabled = false;
    btn.textContent = "运行估计";
  }
});

function renderResult(rec) {
  const r = rec.result;
  $("#resultEmpty").classList.add("hidden");
  const body = $("#resultBody");
  body.classList.remove("hidden");
  $("#runMeta").textContent = `${rec.run_id} · ${rec.duration_ms} ms`;

  const r2 = r.model === "panel_fe" && r.r2_within != null ? r.r2_within : r.r2;
  const r2label = r.model === "panel_fe" && r.r2_within != null ? "组内 R²" : "R²";

  const meta = `
    <div class="meta-grid">
      <div class="meta-box"><div class="k">观测数 N</div><div class="v">${r.nobs}</div></div>
      <div class="meta-box"><div class="k">${r2label}</div><div class="v">${r2 == null ? "—" : r2.toFixed(3)}</div></div>
      <div class="meta-box"><div class="k">${r.n_entities ? "个体 / 时期" : "参数个数"}</div><div class="v">${r.n_entities ? `${r.n_entities} / ${r.n_periods}` : r.params.length}</div></div>
      <div class="meta-box"><div class="k">标准误</div><div class="v" style="font-size:12px">${r.meta?.se || "—"}</div></div>
    </div>`;

  const rows = r.params
    .map(
      (p) => `<tr>
        <td class="coef-name">${p.name}</td>
        <td class="num">${p.coef.toFixed(4)}<span class="star">${p.stars || ""}</span></td>
        <td class="num">${p.se.toFixed(4)}</td>
        <td class="num">${p.tstat.toFixed(2)}</td>
        <td class="num">${p.pvalue.toFixed(4)}</td>
        <td class="num">[${p.ci_low.toFixed(3)}, ${p.ci_high.toFixed(3)}]</td>
      </tr>`
    )
    .join("");

  const table = `
    <div class="table-scroll"><table>
      <thead><tr><th>变量</th><th class="num">系数</th><th class="num">标准误</th><th class="num">t</th><th class="num">p</th><th class="num">95% CI</th></tr></thead>
      <tbody>${rows}</tbody>
    </table></div>
    <p class="hint" style="margin-top:8px">${r.estimator_label} ｜ ${r.formula} ｜ *** p&lt;0.01, ** p&lt;0.05, * p&lt;0.1</p>`;

  const diags = (r.diagnostics || [])
    .filter((d) => d.verdict !== "ok")
    .map(
      (d) =>
        `<div class="diag ${d.verdict}"><b>${d.label}</b>：${d.message}${
          d.fix ? `<div class="diag-fix">怎么做：${escapeHtml(d.fix)}</div>` : ""
        }</div>`
    )
    .join("");
  const diagBlock = diags
    ? `<div class="diag-list">${diags}</div>`
    : `<div class="diag-list"><div class="diag ok">诊断项全部通过。但「没有报警」不等于模型设定正确。</div></div>`;

  const warns = (r.warnings || []).length
    ? `<div class="diag-list">${r.warnings.map((w) => `<div class="diag">${w}</div>`).join("")}</div>`
    : "";

  body.innerHTML = `${meta}${table}${diagBlock}${warns}
    <div class="critique" id="critiqueCard">
      <div class="critique-head">先写下你的判断，再让助教评价</div>
      <textarea id="crView" rows="3" placeholder="核心系数意味着什么？用你自己的话，不要抄表格。"></textarea>
      <div class="critique-row">
        <select id="crKind" class="mini-select">
          <option value="相关">这是相关关系</option>
          <option value="因果">这是因果关系</option>
        </select>
        <input id="crDiag" class="input" placeholder="你认为哪个诊断最值得担心？" />
        <button class="btn primary" id="crSubmit">提交我的判断</button>
      </div>
      <p class="hint">提交后助教会逐条评价：对的地方、不准确的地方、漏掉的。直接看讲解记不住。</p>
    </div>
    <div class="result-actions">
      <button class="btn ghost" id="codeBtn">查看可复现代码</button>
      <button class="btn ghost" id="againBtn">再跑一个对照模型</button>
    </div>
    <div id="codeBox"></div>`;

  $("#crSubmit").addEventListener("click", () => submitCritique(rec));
  $("#codeBtn").addEventListener("click", async () => {
    const out = await api(`/api/analysis/${rec.run_id}/code`);
    $("#codeBox").innerHTML = `<div class="code-block">${escapeHtml(out.code)}</div>`;
  });
  $("#againBtn").addEventListener("click", () => {
    const sel = $("#modelSelect");
    sel.value = sel.value === "panel_fe" ? "panel_pooled" : "panel_fe";
    syncModelUI();
    toast("已切换到对照模型，再点一次运行估计");
  });
}

/* ---------------- 延伸分析：机制 / 异质性 / 识别 ---------------- */
// 基准模型不动，另跑一次。三类的参数名不同，但共用同一个接口（kind 分派），
// 所以前端只需要一个表单容器 + 一个结果渲染器。
const EFF = { tab: "mechanism", identMode: "did", prefill: null, out: null };

function effNumeric() {
  const cols = state.profile?.columns || [];
  return cols.filter((c) => c.is_numeric && c.nunique > 1).map((c) => c.name);
}

function effAll() {
  return (state.profile?.columns || []).map((c) => c.name);
}

/** 生成下拉选项。picked 不在候选里时默认选第一个——
 *  否则 select.value 会变成空串（selectedIndex = -1），表单看着正常、提交却是空值。 */
function effOpts(names, picked) {
  const hit = picked && names.includes(picked);
  return names
    .map(
      (n, i) =>
        `<option value="${escapeHtml(n)}" ${(hit ? n === picked : i === 0) ? "selected" : ""}>${escapeHtml(n)}</option>`
    )
    .join("");
}

/** 候选列要排掉的东西：y、已在模型里的 x、个体/时间键。
 *  时间键当机制变量或分组变量都没有意义，学生却很容易顺手选到。 */
function effSkip(extra) {
  const s = new Set([$("#ySelect").value, ...(extra || [])]);
  const e = $("#entitySelect") ? $("#entitySelect").value : "";
  const t = $("#timeSelect") ? $("#timeSelect").value : "";
  if (e) s.add(e);
  if (t) s.add(t);
  return s;
}

/** 处理组 / 时期变量：两分类的排前面，其余标注「非两分类」。
 *  学生很容易把杠杆率这种连续变量选成处理组，后端会报错，不如提前说清楚。 */
function effOptsBinary(names, picked) {
  const info = state.profile?.columns || [];
  const isBin = (n) => {
    const c = info.find((x) => x.name === n);
    return !!c && (c.nunique === 2 || (c.min === 0 && c.max === 1));
  };
  const ordered = [...names.filter(isBin), ...names.filter((n) => !isBin(n))];
  const hit = picked && ordered.includes(picked);
  return ordered
    .map(
      (n, i) =>
        `<option value="${escapeHtml(n)}" ${(hit ? n === picked : i === 0) ? "selected" : ""}>${escapeHtml(n)}${
          isBin(n) ? "" : "（非两分类）"
        }</option>`
    )
    .join("");
}

function effPicked(sel) {
  return $$(`${sel} input:checked`).map((i) => i.value);
}

/** 固定效应下会被吸收的列：这些列不能当机制变量，也不能当工具变量
 *  （系数估不出来）。横截面模型没有这个问题，所以按当前模型判断。 */
function effAbsorbed() {
  if ($("#modelSelect").value !== "panel_fe") return new Set();
  return new Set(state.vars?.absorbed || []);
}

function effBox(names, checked) {
  const set = new Set(checked || []);
  return names
    .map(
      (n) => `<label class="col-item"><input type="checkbox" value="${escapeHtml(n)}" ${
        set.has(n) ? "checked" : ""
      }/><span class="col-name">${escapeHtml(n)}</span></label>`
    )
    .join("");
}

function effTabSet(tab) {
  EFF.tab = tab;
  $$("#effTabs .eff-tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  renderEffPanel();
}

$("#effTabs").addEventListener("click", (e) => {
  const b = e.target.closest(".eff-tab");
  if (b) effTabSet(b.dataset.tab);
});

function renderEffPanel() {
  const box = $("#effBody");
  if (!box) return;
  const y = $("#ySelect").value;
  const x = selectedX();
  if (!state.dataset || !y || !x.length) {
    box.innerHTML = `<div class="empty">先在左边设好 y 与 x，再来做延伸分析。</div>`;
    return;
  }
  const num = effNumeric();
  const all = effAll();
  const core = x[0];
  const pre = EFF.prefill || {};
  const preParams = pre.params || {};
  let form = "";

  if (EFF.tab === "mechanism") {
    // 机制变量必须组内有变异（否则被固定效应吸收），也不能就是 y 或已在模型里
    const skip = effSkip(x);
    effAbsorbed().forEach((n) => skip.add(n));
    const cand = num.filter((n) => !skip.has(n));
    form = cand.length
      ? `<div class="eff-row">
          <span class="eff-label">机制变量 m</span>
          <select id="effM" class="mini-select">${effOpts(cand, preParams.m)}</select>
          <button class="btn primary small" id="effRunBtn">跑三步法</button>
        </div>
        <p class="hint">三步：${escapeHtml(y)} 对 ${escapeHtml(core)}（c）、机制变量对 ${escapeHtml(
          core
        )}（a）、${escapeHtml(y)} 对 ${escapeHtml(core)} 与机制变量（b、c′）。只说明「与中介机制不矛盾」，不是证明。</p>`
      : `<div class="empty">没有可用作机制变量的数值列。</div>`;
  } else if (EFF.tab === "hetero") {
    // 分组变量可以是模型外的任意维度（含时不变的行业、所有制），只要不是键
    const skip = effSkip(x);
    const cand = all.filter((n) => !skip.has(n));
    form = cand.length
      ? `<div class="eff-row">
          <span class="eff-label">分组变量</span>
          <select id="effBy" class="mini-select">${effOpts(cand, preParams.by)}</select>
          <span class="eff-label">做法</span>
          <select id="effMode" class="mini-select">
            <option value="subsample">分组各跑一次（并检验差异）</option>
            <option value="interaction">与 ${escapeHtml(core)} 交乘</option>
          </select>
          <button class="btn primary small" id="effRunBtn">运行</button>
        </div>
        <p class="hint">分组变量应当是模型外的维度。分类变量按取值分组，数值变量按中位数切两半。</p>`
      : `<div class="empty">没有可用作分组变量的列。</div>`;
  } else {
    form = `<div class="eff-row">
        <span class="eff-label">方法</span>
        <select id="effIdent" class="mini-select">
          <option value="did" ${EFF.identMode === "did" ? "selected" : ""}>双重差分 DiD</option>
          <option value="event" ${EFF.identMode === "event" ? "selected" : ""}>事件研究（逐期）</option>
          <option value="rd" ${EFF.identMode === "rd" ? "selected" : ""}>断点回归 RD</option>
          <option value="iv" ${EFF.identMode === "iv" ? "selected" : ""}>工具变量 2SLS</option>
        </select>
      </div>
      <div id="effIdentBody"></div>`;
  }

  box.innerHTML = form + `<div id="effOut"></div>`;
  if (EFF.tab === "ident") renderIdentBody();
  const run = $("#effRunBtn");
  if (run) run.addEventListener("click", runEffect);
  const mode = $("#effIdent");
  if (mode)
    mode.addEventListener("change", () => {
      EFF.identMode = mode.value;
      renderIdentBody();
    });
}

function renderIdentBody() {
  const box = $("#effIdentBody");
  if (!box) return;
  const x = selectedX();
  const skip = effSkip(x);
  const all = effAll().filter((n) => !skip.has(n));
  const pre = EFF.prefill || {};
  const preParams = pre.params || {};

  if (EFF.identMode === "did") {
    box.innerHTML = `<div class="eff-row">
        <span class="eff-label">处理组</span>
        <select id="effTreat" class="mini-select">${effOptsBinary(all, preParams.treat)}</select>
        <span class="eff-label">政策前后</span>
        <select id="effPost" class="mini-select">${effOptsBinary(all, preParams.post)}</select>
        <button class="btn primary small" id="effRunBtn">运行 DiD</button>
      </div>
      <p class="hint">两个变量都要能转成两组（0/1 或两分类）。四个格子都得有观测；平行趋势要用事件研究看，回归证明不了。</p>`;
  } else if (EFF.identMode === "event") {
    box.innerHTML = `<div class="eff-row">
        <span class="eff-label">处理组</span>
        <select id="effTreat" class="mini-select">${effOptsBinary(all, preParams.treat)}</select>
        <span class="eff-label">政策年份</span>
        <input id="effPolicyTime" class="eff-num" type="number" step="1" placeholder="如 2019" value="${preParams.policy_time || ""}" />
        <span class="eff-label">窗口</span>
        <select id="effWindow" class="mini-select">
          <option value="-3,3">前后 3 期</option>
          <option value="-4,4" selected>前后 4 期</option>
          <option value="-5,5">前后 5 期</option>
        </select>
        <button class="btn primary small" id="effRunBtn">运行事件研究</button>
      </div>
      <p class="hint">逐期放「处理组 × 相对期」，基期是政策前一期（系数固定为 0）。政策前各期都接近 0，才谈得上平行趋势；这是「没检出差异」，不是「证明了趋势相同」。</p>`;
  } else if (EFF.identMode === "rd") {
    const num = effNumeric().filter((n) => !skip.has(n));
    box.innerHTML = `<div class="eff-row">
        <span class="eff-label">驱动变量</span>
        <select id="effRunning" class="mini-select">${effOpts(num, preParams.running)}</select>
        <span class="eff-label">阈值</span>
        <input id="effCutoff" class="eff-num" type="number" step="any" placeholder="如 60" value="${preParams.cutoff ?? ""}" />
        <span class="eff-label">带宽</span>
        <input id="effBandwidth" class="eff-num" type="number" step="any" placeholder="留空自动" />
        <label class="check"><input type="checkbox" id="effOrder2" /> 加二次项</label>
        <button class="btn primary small" id="effRunBtn" ${num.length ? "" : "disabled"}>运行 RD</button>
      </div>
      <p class="hint">阈值两侧各拟合一条线，看断点处的跳跃。要求个体无法精确操纵驱动变量；结果会附带宽敏感性表，符号随带宽变就说明结论不稳。</p>`;
  } else {
    const blocked = effAbsorbed();
    const instr = effNumeric().filter((n) => !skip.has(n) && !blocked.has(n));
    box.innerHTML = `<div class="eff-row eff-col">
        <span class="eff-label">内生变量</span>
        <div class="col-list eff-list" id="effEndog">${effBox(x, [x[0]])}</div>
      </div>
      <div class="eff-row eff-col">
        <span class="eff-label">工具变量</span>
        ${
          instr.length
            ? `<div class="col-list eff-list" id="effIv">${effBox(instr, preParams.instruments || [])}</div>`
            : `<div class="empty" style="padding:10px 0">没有可用作工具变量的列：需要一个与内生变量相关、又不是键的数值列（固定效应下不随时间变化的列会被吸收）。</div>`
        }
      </div>
      <div class="eff-row"><button class="btn primary small" id="effRunBtn" ${instr.length ? "" : "disabled"}>运行 2SLS</button></div>
      <p class="hint">工具必须与内生变量相关、与误差无关；后一条只能论证不能检验。第一阶段 F 低于 10 视为弱工具。</p>`;
  }
  const run = $("#effRunBtn");
  if (run) run.addEventListener("click", runEffect);
}

async function runEffect() {
  const x = selectedX();
  if (!state.dataset) return toast("先选数据集");
  if (!x.length) return toast("先设好解释变量");
  let kind = "mediation";
  const body = {
    dataset_id: state.dataset,
    spec: currentSpec(),
    kind,
    project_id: state.projectId || null,
  };
  if (EFF.tab === "mechanism") {
    body.kind = "mediation";
    body.m = $("#effM").value;
  } else if (EFF.tab === "hetero") {
    body.kind = $("#effMode").value;
    body.by = $("#effBy").value;
  } else {
    body.kind = EFF.identMode;
    if (EFF.identMode === "did") {
      body.treat = $("#effTreat").value;
      body.post = $("#effPost").value;
    } else if (EFF.identMode === "event") {
      const pt = parseFloat($("#effPolicyTime").value);
      if (!Number.isFinite(pt)) return toast("填一下政策实施年份（如 2019）");
      const w = ($("#effWindow").value || "-4,4").split(",").map(Number);
      body.treat = $("#effTreat").value;
      body.policy_time = pt;
      body.window = w;
      body.base = -1;
    } else if (EFF.identMode === "rd") {
      const cut = parseFloat($("#effCutoff").value);
      if (!Number.isFinite(cut)) return toast("填一下阈值（断点位置）");
      const bw = parseFloat($("#effBandwidth").value);
      body.running = $("#effRunning").value;
      body.cutoff = cut;
      if (Number.isFinite(bw)) body.bandwidth = bw;
      body.order = $("#effOrder2").checked ? 2 : 1;
    } else {
      body.endog = effPicked("#effEndog");
      body.instruments = effPicked("#effIv");
    }
  }
  const out = $("#effOut");
  out.innerHTML = `<div class="typing">正在跑…</div>`;
  try {
    const res = await api("/api/analysis/effect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    EFF.out = res;
    out.innerHTML = renderEffect(res);
    const cb = $("#effCodeBtn");
    if (cb) cb.addEventListener("click", () => toggleCode(res.code, "#effCodeBox"));
  } catch (e) {
    out.innerHTML = `<div class="diag bad">${escapeHtml(e.message)}</div>`;
  }
}

/** 把内部列名翻成人话：_es_m4 → 第 -4 期。
 *  派生列名是代码里的叫法，学生看不懂，表格里要换掉。 */
function prettyName(n) {
  let m = /^_es_m(\d+)$/.exec(n);
  if (m) return `第 -${m[1]} 期`;
  m = /^_es_p(\d+)$/.exec(n);
  if (m) return `第 ${m[1]} 期`;
  const map = {
    _d: "断点（阈值处）",
    _r: "驱动变量（中心化）",
    _rd: "驱动变量 × 断点",
    _r2: "驱动变量²",
    _rd2: "驱动变量² × 断点",
    _treat: "处理组",
    _post: "政策后",
    treat_x_post: "政策效应（treat × post）",
    _hi: "高组",
    _x_hi: "核心变量 × 高组",
  };
  return map[n] || n;
}

/** 事件研究系数图：横轴相对期、纵轴系数与 95% CI，政策时点画一条竖线。
 *  纯 SVG，不引图表库——这个页面只有这一张图，为它加个依赖不值。 */
function eventChart(series) {
  const pts = (series || []).filter((s) => s.coef !== null && s.coef !== undefined);
  if (!pts.length) return "";
  const W = 660, H = 230, L = 56, R = 16, T = 16, B = 36;
  const rels = pts.map((p) => p.rel);
  const minX = Math.min(...rels), maxX = Math.max(...rels);
  const vals = pts.flatMap((p) => [p.lo ?? p.coef, p.hi ?? p.coef]).concat([0]);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (hi - lo < 1e-9) hi = lo + 1;
  const pad = (hi - lo) * 0.08;
  lo -= pad;
  hi += pad;
  const X = (r) => (maxX === minX ? L + (W - L - R) / 2 : L + ((r - minX) / (maxX - minX)) * (W - L - R));
  const Y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);

  const grid = [0, 0.5, 1]
    .map((t) => {
      const v = lo + (hi - lo) * t;
      return `<line x1="${L}" y1="${Y(v)}" x2="${W - R}" y2="${Y(v)}" stroke="#242d3a" stroke-width="1" />
        <text x="${L - 8}" y="${Y(v) + 4}" text-anchor="end" fill="#6f7a8c" font-size="10">${v.toFixed(2)}</text>`;
    })
    .join("");
  const zero = `<line x1="${L}" y1="${Y(0)}" x2="${W - R}" y2="${Y(0)}" stroke="#6f7a8c" stroke-width="1" stroke-dasharray="4 4" />`;
  const policy =
    minX <= 0 && maxX >= 0
      ? `<line x1="${X(0)}" y1="${T}" x2="${X(0)}" y2="${H - B}" stroke="#2c4a78" stroke-width="1" stroke-dasharray="3 3" />
         <text x="${X(0) + 4}" y="${T + 10}" fill="#6f7a8c" font-size="10">政策</text>`
      : "";
  const dots = pts
    .map((p) => {
      const cx = X(p.rel), cy = Y(p.coef);
      const sig = p.p !== null && p.p !== undefined && p.p < 0.05;
      const color = p.base ? "#a7b1c2" : sig ? "#6ea8fe" : "#6f7a8c";
      if (p.base) {
        return `<circle cx="${cx}" cy="${cy}" r="3.5" fill="none" stroke="${color}" stroke-width="1.5" />`;
      }
      return `<line x1="${cx}" y1="${Y(p.lo)}" x2="${cx}" y2="${Y(p.hi)}" stroke="${color}" stroke-width="1.5" opacity="0.75" />
        <line x1="${cx - 4}" y1="${Y(p.hi)}" x2="${cx + 4}" y2="${Y(p.hi)}" stroke="${color}" stroke-width="1.5" opacity="0.75" />
        <line x1="${cx - 4}" y1="${Y(p.lo)}" x2="${cx + 4}" y2="${Y(p.lo)}" stroke="${color}" stroke-width="1.5" opacity="0.75" />
        <circle cx="${cx}" cy="${cy}" r="3.5" fill="${color}" stroke="${color}" stroke-width="1.5" />`;
    })
    .join("");
  const ticks = pts
    .map(
      (p) =>
        `<text x="${X(p.rel)}" y="${H - B + 16}" text-anchor="middle" fill="#6f7a8c" font-size="10">${
          p.rel > 0 ? "+" + p.rel : p.rel
        }</text>`
    )
    .join("");
  return `<svg viewBox="0 0 ${W} ${H}" class="eff-chart" role="img" aria-label="事件研究系数图">
    ${grid}${zero}${policy}${dots}${ticks}
    <text x="${L}" y="${H - 6}" fill="#6f7a8c" font-size="10">相对政策年份（基期 = 0，空心点）</text>
    <text x="${W - R}" y="${T + 10}" text-anchor="end" fill="#6f7a8c" font-size="10">系数与 95% CI</text>
  </svg>`;
}

/** 断点回归的带宽敏感性表：符号随带宽变，就说明结论不稳 */
function rdSens(sens) {
  if (!sens || !sens.length) return "";
  const rows = sens
    .map(
      (s) => `<tr>
        <td class="num">${s.bandwidth}</td>
        <td class="num">${s.coef.toFixed(3)}<span class="star">${s.stars || ""}</span></td>
        <td class="num">${s.p < 0.001 ? "&lt;0.001" : s.p.toFixed(3)}</td>
        <td class="num">${s.n}</td>
      </tr>`
    )
    .join("");
  return `<div class="eff-step">
    <div class="eff-step-head">带宽敏感性<span class="hint">符号是否一致，比单看一个带宽更重要</span></div>
    <table class="eff-table"><thead><tr><th class="num">带宽</th><th class="num">跳跃</th><th class="num">p</th><th class="num">N</th></tr></thead>
    <tbody>${rows}</tbody></table>
  </div>`;
}

function renderEffect(out) {
  const facts = (out.facts || []).map((f) => `<li>${escapeHtml(f)}</li>`).join("");
  const cautions = (out.cautions || []).map((c) => `<li>${escapeHtml(c)}</li>`).join("");
  const steps = (out.steps || [])
    .filter((s) => s.result)
    .map((s) => {
      const r = s.result;
      const rows = r.params
        .filter((p) => p.name !== "const")
        .map(
          (p) => `<tr>
            <td class="coef-name">${escapeHtml(prettyName(p.name))}</td>
            <td class="num">${p.coef.toFixed(3)}<span class="star">${p.stars || ""}</span></td>
            <td class="num">${p.se.toFixed(3)}</td>
            <td class="num">${p.pvalue < 0.001 ? "&lt;0.001" : p.pvalue.toFixed(3)}</td>
          </tr>`
        )
        .join("");
      return `<div class="eff-step">
        <div class="eff-step-head">${escapeHtml(s.label)}<span class="hint">N=${r.nobs}</span></div>
        <table class="eff-table"><thead><tr><th>变量</th><th class="num">系数</th><th class="num">标准误</th><th class="num">p</th></tr></thead>
        <tbody>${rows}</tbody></table>
      </div>`;
    })
    .join("");
  const diags = (out.diagnostics || [])
    .map(
      (d) =>
        `<div class="diag ${d.verdict}"><b>${escapeHtml(d.label)}</b>：${escapeHtml(d.message)}${
          d.fix ? `<div class="diag-fix">怎么做：${escapeHtml(d.fix)}</div>` : ""
        }</div>`
    )
    .join("");
  // 某一组没估出来（样本太少 / 变量被吸收）不能静默丢掉，否则学生以为分组只有一组
  const skipped = (out.steps || [])
    .filter((s) => !s.result && s.note)
    .map((s) => `<div class="diag warn"><b>${escapeHtml(s.label)}</b>：${escapeHtml(s.note)}</div>`)
    .join("");
  return `<div class="eff-result">
    <div class="eff-title">${escapeHtml(out.title)}<span class="hint">${out.run_id || ""} · ${out.duration_ms || 0} ms</span></div>
    <ul class="eff-facts">${facts}</ul>
    ${out.kind === "event" ? eventChart(out.series) : ""}
    ${skipped}
    ${steps}
    ${out.kind === "rd" ? rdSens(out.sensitivity) : ""}
    ${diags ? `<div class="diag-list">${diags}</div>` : ""}
    <details class="eff-caution"><summary>这类分析的边界（点开）</summary><ul>${cautions}</ul></details>
    <div class="actions" style="margin-top:10px">
      <button class="btn ghost small" id="effCodeBtn">查看可复现代码</button>
    </div>
    <div id="effCodeBox"></div>
  </div>`;
}

function toggleCode(code, target) {
  const box = $(target);
  if (!box) return;
  box.innerHTML = box.innerHTML ? "" : `<div class="code-block">${escapeHtml(code || "")}</div>`;
}

/** 数据页「去跑这条」：先把变量填进计量页，再切到对应的 tab */
function goRunEffect(kind, params) {
  if (!DP.plan) return toast("先拆解研究问题");
  applyPlanVars(DP.plan, false);
  EFF.prefill = { kind, params: params || {} };
  EFF.tab = kind === "mediation" ? "mechanism" : kind === "iv" || kind === "did" ? "ident" : "hetero";
  EFF.identMode = kind === "iv" ? "iv" : "did";
  go("model");
  renderEffPanel();
  toast("已把变量填好，确认设定后点运行", 4200);
}

/** 把学生自己的解读送到助教那里做逐条评价 */
async function submitCritique(rec) {  const view = ($("#crView").value || "").trim();
  if (view.length < 8) return toast("先写两三句你自己的判断（至少 8 个字）");
  const critique = {
    view,
    kind: $("#crKind").value,
    diag: ($("#crDiag").value || "").trim(),
  };
  state.critiqueDone = true;
  go("tutor");
  addMessage(
    "user",
    `<p>我刚跑完 <b>${escapeHtml(rec.result.estimator_label)}</b>，我的解读是：</p>
     <p>${escapeHtml(critique.view)}</p>
     <p class="muted">我判断这是${escapeHtml(critique.kind)}关系；最担心的诊断：${escapeHtml(critique.diag || "说不上来")}</p>`
  );
  const typing = addMessage("assistant", `<div class="typing">助教正在逐条评价…</div>`);
  try {
    const pid = state.projectId || activeProjectId();
    const [res, judge] = await Promise.all([
      api("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: "", run_id: rec.run_id, critique, project_id: pid }),
      }),
      // 四个维度分开评：一个总分说不出「哪里弱」，也就没法补
      api("/api/analysis/judge", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ run_id: rec.run_id, text: view, project_id: pid }),
      }).catch(() => null),
    ]);
    typing.querySelector(".msg-body").innerHTML =
      (judge ? renderJudgement(judge) : "") +
      md(res.answer) +
      `<div class="tag-row"><span class="tag">针对你的判断</span></div>`;
    renderNextStep();
    refreshHome();
  } catch (e) {
    typing.querySelector(".msg-body").innerHTML = `<p>出错了：${escapeHtml(e.message)}</p>`;
  }
}

/** 判断力四维：每维一条，说清这一维在问什么、差在哪。 */
function renderJudgement(j) {
  const dims = (j.criteria || [])
    .map(
      (c) => `<div class="jd-row">
        <span class="jd-name">${escapeHtml(c.label)}</span>
        <span class="jd-bar"><i class="${c.score >= 1 ? "full" : c.score > 0 ? "half" : ""}" style="width:${Math.round(
        c.score * 100
      )}%"></i></span>
        <span class="jd-score">${Math.round(c.score * 100)}%</span>
      </div>`
    )
    .join("");
  return `<div class="judge">
    <div class="judge-head">
      <span>判断力评分</span>
      <span class="judge-total">${Math.round(j.overall * 100)} 分 · ${escapeHtml(j.level || "")}</span>
    </div>
    <div class="judge-dims">${dims}</div>
    ${j.main_issue ? `<div class="judge-issue">最该先改：${escapeHtml(j.main_issue)}</div>` : ""}
    ${j.hint ? `<div class="judge-hint">${escapeHtml(j.hint)}</div>` : ""}
  </div>`;
}

/* ---------------- chat ---------------- */
function addMessage(role, html) {
  const wrap = document.createElement("div");
  wrap.className = `msg ${role}`;
  wrap.innerHTML = `<div class="msg-body">${html}</div>`;
  $("#chatLog").appendChild(wrap);
  $("#chatLog").scrollTop = $("#chatLog").scrollHeight;
  return wrap;
}

async function send() {
  const input = $("#chatInput");
  const text = input.value.trim();
  if (!text || state.busy) return;
  state.busy = true;
  input.value = "";
  syncComposer();
  addMessage("user", `<p>${escapeHtml(text)}</p>`);
  const typing = addMessage("assistant", `<div class="typing">思考中…</div>`);

  try {
    const out = await api("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: text,
        dataset_id: state.dataset,
        run_id: $("#attachRun").checked && state.run ? state.run.run_id : null,
        level: $("#levelSelect").value || null,
      }),
    });
    let html = md(out.answer);
    if (out.probe) html += `<div class="probe"><b>检查一下</b>：${escapeHtml(out.probe)}</div>`;
    const tags = [];
    (out.misconceptions || []).forEach((m) => tags.push(`<span class="tag mis">误解 · ${m.title}</span>`));
    (out.citations || []).forEach((c) => tags.push(`<span class="tag src">来源 · ${c.filename}</span>`));
    (out.concepts || []).forEach((c) => tags.push(`<span class="tag">${c.name}</span>`));
    if (out.mode === "offline") tags.push(`<span class="tag">离线讲解</span>`);
    if (tags.length) html += `<div class="tag-row">${tags.join("")}</div>`;
    typing.querySelector(".msg-body").innerHTML = html;
  } catch (e) {
    typing.querySelector(".msg-body").innerHTML = `<p>出错了：${escapeHtml(e.message)}</p>`;
  } finally {
    state.busy = false;
    syncComposer();
    $("#chatLog").scrollTop = $("#chatLog").scrollHeight;
  }
}

function syncComposer() {
  const el = $("#chatInput");
  el.style.height = "auto";
  el.style.height = Math.max(76, Math.min(el.scrollHeight, 168)) + "px";
  $("#sendBtn").disabled = !el.value.trim() || state.busy;
}

$("#sendBtn").addEventListener("click", send);
$("#chatInput").addEventListener("input", syncComposer);
syncComposer();
$("#chatInput").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send();
  if (e.key === "Enter" && !e.shiftKey && !e.metaKey && !e.ctrlKey) {
    e.preventDefault();
    send();
  }
});

/* ---------------- learning ---------------- */
async function loadLearning() {
  try {
    const p = await api("/api/learning/profile");
    const m = $("#masteryBody");
    if (!p.topics.length) {
      m.innerHTML = `<div class="empty">还没有学习记录。去教学页问一个问题。</div>`;
    } else {
      const order = ["conceptual", "mathematical", "application", "judgment"];
      const short = { conceptual: "概念", mathematical: "数学", application: "应用", judgment: "判断" };
      m.innerHTML = p.topics
        .map((t) => {
          const pct = Math.round(t.mastery * 100);
          const dims = t.dimensions || {};
          const chips = order
            .map((d) => {
              const row = dims[d];
              const v = row ? Math.round(row.score * 100) : null;
              const cls = v == null ? "nd" : v < 45 ? "low" : "";
              return `<span class="dim-chip ${cls}">${short[d]} ${v == null ? "—" : v + "%"}</span>`;
            })
            .join("");
          return `<div class="bar-row">
            <div class="bar-label">${escapeHtml(t.name)}</div>
            <div class="bar-track"><div class="bar-fill ${t.mastery < 0.45 ? "low" : ""}" style="width:${pct}%"></div></div>
            <div class="bar-val">${pct}%</div>
          </div>
          <div class="dim-chips">${chips}</div>
          <div class="mastery-why">${escapeHtml((t.explain || {}).summary || "")}${
            t.explain && t.explain.next_review ? ` · 下次复习 ${String(t.explain.next_review).slice(0, 10)}` : ""
          }</div>`;
        })
        .join("");
    }
    const mb = $("#misBody");
    mb.innerHTML = p.misconceptions.length
      ? p.misconceptions
          .map(
            (x) => `<div class="bar-row"><div class="bar-label">${escapeHtml(x.title)}</div>
              <div class="bar-track"><div class="bar-fill low" style="width:${Math.min(100, x.hits * 25)}%"></div></div>
              <div class="bar-val">${x.hits}×</div></div>
              ${
                (x.evidence || []).length
                  ? `<div class="mastery-why">证据：${x.evidence
                      .map((e) => `${e.problem_id}（答「${escapeHtml(e.answer || "")}」）`)
                      .join("、")}</div>`
                  : ""
              }`
          )
          .join("")
      : `<div class="empty">还没有命中记录。</div>`;
  } catch (e) { /* 忽略 */ }
}

async function loadMisCatalog() {
  try {
    const list = await api("/api/misconceptions");
    $("#misCatalog").innerHTML = list
      .map(
        (m) => `<div class="mis-card"><div class="t">${m.title}</div><div class="b">学生相信：${m.belief}</div></div>`
      )
      .join("");
  } catch (e) { /* 忽略 */ }
}


/* ---------------- 论文流水线 ---------------- */
const pState = { design: null, paper: null };

function pNumeric() {
  if (!state.profile) return [];
  const panel = state.profile.panel || {};
  const skip = new Set([panel.entity_col, panel.time_col].filter(Boolean));
  return state.profile.columns.filter((c) => c.is_numeric && c.nunique > 1 && !skip.has(c.name));
}

function pChecks(container, list, checkedNames, prefix) {
  container.innerHTML = list
    .map(
      (c) => `<label class="col-item"><input type="checkbox" data-p="${prefix}" value="${c.name}" ${
        checkedNames.includes(c.name) ? "checked" : ""
      }/> ${c.name}<span class="dtype">${c.dtype}</span></label>`
    )
    .join("");
}

function renderPaperSelects() {
  const nums = pNumeric();
  if (!nums.length) return;
  const ySel = $("#pY");
  ySel.innerHTML = nums.map((c) => `<option value="${c.name}">${c.name}</option>`).join("");
  if (state.profile.suggested_y) ySel.value = state.profile.suggested_y;

  const rest = nums.filter((c) => c.name !== ySel.value);
  const sug = (state.profile.suggested_x || []).filter((n) => rest.some((c) => c.name === n));
  const xInit = sug.slice(0, 1);
  const ctrlInit = sug.slice(1, 3).filter((n) => !xInit.includes(n));
  pChecks($("#pXList"), rest, xInit, "x");
  pChecks($("#pCtrlList"), rest, ctrlInit, "ctrl");

  const all = state.profile.columns.map((c) => c.name);
  $("#pHetero").innerHTML = `<option value="">不分组</option>` + all.map((c) => `<option value="${c}">${c}</option>`).join("");
  syncPaperChecks();
}

/** 同一个变量不能既是核心解释变量又是控制变量 */
function syncPaperChecks() {
  const xs = new Set(pSelected("x"));
  $$('#pCtrlList input[data-p="ctrl"]').forEach((i) => {
    const dup = xs.has(i.value);
    i.disabled = dup;
    if (dup) i.checked = false;
    const row = i.closest(".col-item");
    if (row) row.style.opacity = dup ? ".4" : "1";
  });
}

function pSelected(prefix) {
  return Array.from(document.querySelectorAll(`input[data-p="${prefix}"]:checked`)).map((i) => i.value);
}

async function pPrefill() {
  if (!state.dataset) return toast("先加载数据");
  const y = $("#pY").value;
  const x = pSelected("x");
  if (!y || !x.length) return toast("至少选一个被解释变量和一个核心解释变量");
  try {
    const d = await api("/api/paper/design/prefill", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dataset_id: state.dataset,
        y,
        x,
        controls: pSelected("ctrl"),
        project_id: state.projectId || activeProjectId() || null,
      }),
    });
    pState.design = d;
    $("#pTitle").value = d.title || "";
    $("#pQuestion").value = d.question || "";
    $("#pGap").value = d.gap || "";
    $("#pHypo").value = d.hypothesis || "";
    $("#pSample").value = d.sample_desc || "";
    $("#pMech").value = d.mechanism || "";
    $("#pIdNote").value = d.identification_note || "";
    $("#pIdent").value = d.identification || "相关性";
    $("#pModel").value = state.profile && state.profile.panel ? "panel_fe" : "ols";
    renderSuggested(d);
    $("#pReadiness").classList.remove("hidden");
    const r = d.readiness || {};
    $("#pReadiness").innerHTML =
      `<div class="plan-head">设计完整度 ${Math.round((r.score || 0) * 100)}%</div>` +
      (r.missing && r.missing.length
        ? `<ul>${r.missing.map((m) => `<li><b>${m.label}</b>：${m.why}</li>`).join("")}</ul>`
        : `<p class="muted">字段齐全，可以运行。</p>`);
    toast("已生成设计草稿，请补上题目、研究问题与缺口");
  } catch (e) {
    toast("生成失败：" + e.message);
  }
}

/** 把系统自动补的控制变量显式标出来，并要求学生给出理由 */
function renderSuggested(d) {
  const wrap = $("#pSuggestWrap");
  const box = $("#pSuggest");
  if (!wrap || !box) return;
  const items = Object.entries(d.suggested || {});
  wrap.classList.toggle("hidden", !items.length);
  box.innerHTML = items
    .map(
      ([name, why]) => `<span class="suggest-chip">${escapeHtml(name)}<i>${escapeHtml(why)}</i></span>`
    )
    .join("");
  if (d.control_reason) $("#pCtrlReason").value = d.control_reason;
}

function buildDesign() {
  const base = pState.design || {};
  const y = $("#pY").value;
  const xs = pSelected("x");
  const ctrls = pSelected("ctrl");
  const labels = {};
  (base.variables || []).forEach((v) => (labels[v.name] = v));
  const mk = (name, role) => ({
    name,
    role,
    label: labels[name]?.label || name,
    measure: labels[name]?.measure || "",
    source: labels[name]?.source || "",
    expect_sign: labels[name]?.expect_sign || null,
  });
  const het = $("#pHetero").value;
  return {
    ...base,
    title: $("#pTitle").value.trim(),
    question: $("#pQuestion").value.trim(),
    gap: $("#pGap").value.trim(),
    hypothesis: $("#pHypo").value.trim(),
    hypothesis_sign: $("#pSign").value,
    identification: $("#pIdent").value,
    identification_note: $("#pIdNote").value.trim(),
    dataset_id: state.dataset,
    sample_desc: $("#pSample").value.trim(),
    data_source: base.data_source || (state.profile && state.profile.filename) || "",
    entity: (state.profile && state.profile.panel && state.profile.panel.entity_col) || base.entity || null,
    time: (state.profile && state.profile.panel && state.profile.panel.time_col) || base.time || null,
    cluster: (state.profile && state.profile.panel && state.profile.panel.entity_col) || base.cluster || null,
    mechanism: $("#pMech").value.trim(),
    heterogeneity: het ? [het] : [],
    variables: [mk(y, "y"), ...xs.map((v) => mk(v, "x")), ...ctrls.map((v) => mk(v, "control"))],
    suggested: base.suggested || {},
    control_reason: ($("#pCtrlReason") ? $("#pCtrlReason").value.trim() : ""),
    keywords: xs.slice(0, 1).concat([y]),
  };
}

function renderStages(stages) {
  const tag = { ok: "完成", warn: "提示", failed: "失败", pending: "待执行" };
  $("#pStages").innerHTML =
    `<div class="stage-list">` +
    stages
      .map(
        (s) => `<div class="stage-row ${s.status}">
          <div class="st">${tag[s.status] || s.status}</div>
          <div>
            <div class="st-title">${s.title}</div>
            <div class="st-detail">${s.detail || ""}</div>
            ${s.notes && s.notes.length ? `<div class="st-notes">${s.notes.join("；")}</div>` : ""}
          </div>
        </div>`
      )
      .join("") +
    `</div>`;
}

function renderAudit(rep) {
  const cls = rep.score >= 90 ? "good" : rep.score >= 70 ? "mid" : "bad";
  const issues = [];
  (rep.untraced || []).forEach((u) =>
    issues.push(`<div class="audit-issue">无法溯源 <code>${u.token}</code> — ${escapeHtml(u.context || "")}</div>`)
  );
  (rep.causal_flags || []).forEach((c) =>
    issues.push(`<div class="audit-issue">措辞越界 <code>${c.verb}</code> — ${escapeHtml(c.sentence || "")}</div>`)
  );
  $("#pAudit").classList.remove("hidden");
  $("#pAudit").innerHTML = `<div class="audit-card">
    <div class="audit-head">
      <div class="audit-score ${cls}">${rep.score}</div>
      <div>
        <div class="audit-sub">数字溯源率 ${(rep.coverage * 100).toFixed(1)}% · 越界措辞 ${(rep.causal_flags || []).length} 处</div>
        <div class="audit-sub">${rep.verdict}</div>
      </div>
    </div>
    ${issues.join("") || `<div class="audit-sub">没有发现问题。</div>`}
  </div>`;
}

async function pRun() {
  if (!state.dataset) return toast("先加载数据");
  if (!pSelected("x").length) return toast("至少选一个核心解释变量");
  const design = buildDesign();
  if (!design.question || !design.hypothesis) {
    return toast("研究问题与核心假设不能空 —— 这两句是全文的骨架");
  }
  if (design.identification === "因果" && !design.identification_note.trim()) {
    return toast("选了因果，必须写清识别策略与关键假设", 5200);
  }
  if (Object.keys(design.suggested || {}).length && !design.control_reason) {
    return toast("控制变量里有系统自动补的，先写清为什么控制它们", 5200);
  }
  const btn = $("#pRunBtn");
  const btnTop = $("#pRunBtnTop");
  [btn, btnTop].forEach((b) => {
    if (!b) return;
    b.disabled = true;
    b.textContent = "运行中…";
  });
  let projectId = $("#pProject") ? $("#pProject").value : "";
  if (projectId === "__new__") {
    try {
      const proj = await api("/api/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: design.title || "未命名研究",
          question: design.question || "",
          dataset_id: design.dataset_id,
        }),
      });
      projectId = proj.project_id;
    } catch (e) {
      projectId = "";
    }
  }
  $("#pStages").innerHTML = `<div class="empty">正在运行流水线…</div>`;
  try {
    const m = await api("/api/paper/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        design,
        model: $("#pModel").value,
        se: $("#pSe").value,
        run_robustness: true,
        run_heterogeneity: true,
        project_id: projectId || null,
      }),
    });
    pState.paper = m;
    renderStages(m.stages || []);
    $("#pMeta").textContent = `#${m.paper_id} · ${m.n_runs} 次估计`;
    if (m.error) {
      $("#pPaper").innerHTML = `<div class="empty">流水线中断：${escapeHtml(m.error)}</div>`;
      $("#pAudit").classList.add("hidden");
      return;
    }
    renderAudit(m.integrity || {});
    $("#pPaper").innerHTML = md(m.markdown || "");
    $("#pFiles").innerHTML =
      `<a class="btn ghost small" href="/api/papers/${m.paper_id}/docx">下载 Word</a> ` +
      `<a class="btn ghost small" href="/api/papers/${m.paper_id}/markdown">下载 Markdown</a>`;
    toast("初稿已生成");
  } catch (e) {
    const d = e.detail || {};
    const miss = d.missing || [];
    toast("运行失败：" + e.message);
    $("#pStages").innerHTML =
      `<div class="empty">${escapeHtml(e.message)}</div>` +
      (miss.length
        ? `<ul class="dv-notes">${miss
            .map((m) => `<li><b>${escapeHtml(m.label)}</b>：${escapeHtml(m.why || "")}</li>`)
            .join("")}</ul>`
        : "");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "运行论文流水线";
    }
    if (btnTop) {
      btnTop.disabled = false;
      btnTop.textContent = "运行流水线";
    }
  }
}

$("#pPrefillBtn").addEventListener("click", pPrefill);
$("#pRunBtn").addEventListener("click", pRun);
$("#pRunBtnTop").addEventListener("click", pRun);
$("#pY").addEventListener("change", renderPaperSelects);
$("#pXList").addEventListener("change", syncPaperChecks);



/* ================= 概览页 ================= */
function countUp(el) {
  const target = Number(el.textContent) || 0;
  if (target <= 0) return;
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (still || document.visibilityState !== "visible") {
    el.textContent = String(target);
    return;
  }
  const dur = 620, t0 = performance.now();
  el.textContent = "0";
  const tick = (now) => {
    const k = Math.min(1, (now - t0) / dur);
    el.textContent = String(Math.round(target * (1 - Math.pow(1 - k, 3))));
    if (k < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
  // 兜底：标签页被切走时 rAF 会暂停，数字不能停在中间值
  setTimeout(() => { el.textContent = String(target); }, dur + 120);
}

function renderKpis(d) {
  const p0 = d.papers.items[0];
  const cards = [
    {
      k: "数据集", v: d.datasets.count, go: "data",
      s: d.datasets.items[0] ? `最近：${d.datasets.items[0].filename}` : "还没有数据",
    },
    {
      k: "估计运行", v: d.runs.count, go: "model",
      s: `成功 ${d.runs.count - d.runs.failed} 次 · 失败 ${d.runs.failed} 次`,
    },
    {
      k: "论文初稿", v: d.papers.count, go: "paper", accent: true,
      s: p0
        ? `最新：${p0.stages_ok} 通过 / ${p0.stages_warn} 提示 / ${p0.stages_failed} 失败`
        : "还没有初稿",
    },
    {
      k: "误解命中", v: d.learning.mis_hits, go: "profile",
      s: d.learning.weak ? `${d.learning.weak} 个薄弱知识点` : "暂无薄弱项",
    },
  ];
  $("#kpiGrid").innerHTML = cards
    .map(
      (c) => `<div class="kpi ${c.accent ? "accent" : ""}" data-go="${c.go}">
        <div class="k">${c.k}</div>
        <div class="v">${c.v}</div>
        <div class="s">${escapeHtml(c.s)}</div>
      </div>`
    )
    .join("");
  $$("#kpiGrid .kpi").forEach((el) => {
    el.style.cursor = "pointer";
    el.addEventListener("click", () => go(el.dataset.go));
  });
  $$("#kpiGrid .v").forEach(countUp);
}

function ts(x) {
  return String(x || "").replace("T", " ").slice(0, 16);
}

function renderRecentRuns(d) {
  const rows = d.runs.items || [];
  const L = d.runs.latest;
  const S = d.runs.latest_success;
  $("#recentRunsHint").textContent = `共 ${d.runs.count} 次 · 失败 ${d.runs.failed} 次`;
  if (!rows.length) {
    $("#recentRuns").innerHTML = `<div class="empty">还没有运行记录。去「计量」页跑一次。</div>`;
    return;
  }
  const block = (title, sub, html) =>
    `<div class="status-block"><div class="status-title">${title}<span>${sub}</span></div>${html}</div>`;

  let html = "";
  if (L) {
    html += block(
      "最近一次运行",
      "不管成功失败",
      `<div class="run-row">
        <div><div class="rid">${escapeHtml(L.run_id)}</div>
        <div class="rmeta">${escapeHtml(ts(L.created_at))} · ${escapeHtml(L.dataset_id || "")}</div></div>
        <div class="rval ${L.status === "ok" ? "" : "neg"}">${L.status === "ok" ? "成功" : "失败"}</div>
      </div>`
    );
  }
  if (S) {
    html += block(
      "最近一次成功",
      "结果摘要来自这一次",
      `<div class="run-row">
        <div><div class="rid">${escapeHtml(S.run_id)}</div>
        <div class="rmeta">${escapeHtml(ts(S.created_at))} · ${escapeHtml(String(S.estimator).split("，")[0])} · N=${S.nobs}</div></div>
        <div class="rval">${escapeHtml(S.core_var)} = ${S.core_coef}</div>
      </div>`
    );
  } else {
    html += block("最近一次成功", "", `<div class="empty">还没有成功的运行。</div>`);
  }
  html += block(
    "历史运行",
    `${rows.length} 条`,
    rows
      .map(
        (r) => `<div class="run-row">
          <div><div class="rid">${escapeHtml(r.run_id)}</div>
          <div class="rmeta">${escapeHtml(ts(r.created_at))} · ${escapeHtml(r.dataset_id || "")}</div></div>
          <div class="rval ${r.status === "ok" ? "" : "neg"}">${r.status === "ok" ? "成功" : "失败"}</div>
        </div>`
      )
      .join("")
  );
  $("#recentRuns").innerHTML = html;
}

function renderRecentPapers(d) {
  const rows = d.papers.items || [];
  $("#paperHint").textContent = `共 ${d.papers.count} 篇`;
  if (!rows.length) {
    $("#recentPapers").innerHTML = `<div class="empty">还没有初稿。去「论文」页跑一遍流水线。</div>`;
    return;
  }
  $("#recentPapers").innerHTML = rows
    .map((p) => {
      const integ = p.coverage != null
        ? `溯源 ${(p.coverage * 100).toFixed(0)}%` + (p.causal_flags ? ` · 越界 ${p.causal_flags}` : "")
        : "无审计记录";
      const stage = `${p.stages_ok} 通过` +
        (p.stages_warn ? ` / ${p.stages_warn} 提示` : "") +
        (p.stages_failed ? ` / ${p.stages_failed} 失败` : "");
      return `<div class="run-row" data-paper="${escapeHtml(p.paper_id)}" style="cursor:pointer">
        <div>
          <div class="cl" style="font-size:12.5px;color:var(--text)">${escapeHtml(p.title || "（未命名）")}</div>
          <div class="rmeta">${escapeHtml(ts(p.created_at))} · ${p.n_runs} 次估计 · ${stage}</div>
          <div class="rmeta">${escapeHtml(integ)}</div>
        </div>
        <div class="rval">${p.score != null ? p.score : "—"}</div>
      </div>`;
    })
    .join("");
  $$("#recentPapers .run-row").forEach((el) =>
    el.addEventListener("click", () => window.open(`/api/papers/${el.dataset.paper}/docx`, "_blank"))
  );
}

/** 概览页首屏：只回答「现在继续做什么」，其余统计都退到下面。 */
function renderDashHero(d) {
  const box = $("#dashHero");
  if (!box) return;
  const items = (d.projects && d.projects.items) || [];
  const p = items.find((x) => !x.stage.complete) || items[0];
  const quick = [
    ["upload", "上传数据"],
    ["model", "跑回归"],
    ["paper", "写初稿"],
    ["tutor", "问概念"],
  ];
  const quickHtml = quick
    .map(([q, t]) => `<button class="btn ghost small" data-quick="${q}">${t}</button>`)
    .join("");

  if (!p) {
    box.innerHTML = `<div class="dh-main">
        <div class="dh-kicker">开始</div>
        <div class="dh-title">先定一个研究问题</div>
        <div class="dh-question">建项目后，数据、估计、诊断、初稿都会挂在它下面。</div>
      </div>
      <div class="dh-side">
        <button class="btn primary" data-new-project>＋ 新建项目</button>
        <div class="dh-quick">${quickHtml}</div>
      </div>`;
  } else {
    const st = p.stage || {};
    const pct = Math.round((st.progress || 0) * 100);
    const cta = st.complete
      ? "查看项目"
      : st.next_status === "pending"
        ? "去确认"
        : st.next_status === "recheck"
          ? "重新检查"
          : "继续";
    const nextText = st.complete
      ? "七步都走完了"
      : st.next_status === "pending"
        ? `等你确认「${st.next || "下一步"}」`
        : st.next_status === "recheck"
          ? `「${st.next || "下一步"}」需要重新检查`
          : `下一步：${st.next || "—"}`;
    box.innerHTML = `<div class="dh-main">
        <div class="dh-kicker">继续上次的工作</div>
        <div class="dh-title">${escapeHtml(p.title)}</div>
        <div class="dh-question">${escapeHtml(p.question || "研究问题还没写")}</div>
        <div class="dh-meta">
          <span class="dh-bar"><b style="width:${pct}%"></b></span>
          <span>${st.done_count || 0}/7 步</span>
          <span>${escapeHtml(nextText)}</span>
        </div>
      </div>
      <div class="dh-side">
        <button class="btn primary" data-go="${escapeHtml(st.next_view || "project")}">${cta} ›</button>
        <div class="dh-quick">${quickHtml}</div>
      </div>`;
  }

  box.querySelectorAll("[data-go]").forEach((el) =>
    el.addEventListener("click", () => go(el.dataset.go))
  );
  box.querySelectorAll("[data-quick]").forEach((el) =>
    el.addEventListener("click", () => {
      const q = el.dataset.quick;
      if (q === "upload") {
        go("data");
        $("#fileInput").click();
      } else {
        go(q);
      }
    })
  );
  const newBtn = box.querySelector("[data-new-project]");
  if (newBtn) {
    newBtn.addEventListener("click", async () => {
      go("project");
      await openProjectForm(true);
    });
  }
}

async function loadDashboard() {
  try {
    const d = await api("/api/dashboard");
    state.dash = d;
    renderDashHero(d);
    renderKpis(d);
    renderRecentRuns(d);
    renderRecentPapers(d);
    renderProjects(d.projects);
    renderTodos(d);
    applyBadges(d);
    if (!state.projectId) state.projectId = activeProjectId() || "";
    refreshHome();
  } catch (e) {
    $("#kpiGrid").innerHTML = `<div class="empty">概览加载失败：${escapeHtml(e.message)}</div>`;
  }
}

/* ---------------- 研究档案 ---------------- */
const DL_KIND = {
  dataset: "数据",
  design: "设计",
  run: "估计",
  run_failed: "失败",
  paper: "初稿",
  confirm: "确认",
  note: "理由",
  explain: "解读",
};

async function loadDossier(pid) {
  const body = $("#dossierBody");
  const sel = $("#dossierProj");
  if (!body) return;
  try {
    const list = await api("/api/projects");
    if (!list.length) {
      body.innerHTML = `<div class="empty">还没有研究项目。跑一次论文流水线会自动建一个。</div>`;
      if (sel) sel.innerHTML = "";
      return;
    }
    const id = pid || state.dossierPid || list[0].project_id;
    state.dossierPid = id;
    if (sel) {
      sel.innerHTML = list
        .map((p) => `<option value="${p.project_id}" ${p.project_id === id ? "selected" : ""}>${escapeHtml(p.title)}</option>`)
        .join("");
      sel.onchange = () => loadDossier(sel.value);
    }
    body.innerHTML = renderDossier(await api(`/api/projects/${id}/dossier`));
    const btn = $("#dlNoteBtn");
    if (btn)
      btn.addEventListener("click", async () => {
        const text = $("#dlNote").value.trim();
        if (!text) return toast("先写一句");
        await api(`/api/projects/${id}/note`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text }),
        });
        await loadDossier(id);
        toast("已记入档案", 2600);
      });
    body.querySelectorAll("[data-effrun]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        const box = $("#dlEffectBody");
        box.innerHTML = `<div class="empty">读取中…</div>`;
        try {
          const r = await api(`/api/analysis/${btn.dataset.effrun}`);
          box.innerHTML = r.effect
            ? renderEffect({ ...r.effect, run_id: r.run_id })
            : `<div class="empty">这次延伸分析没有可展开的结果。</div>`;
        } catch (e) {
          box.innerHTML = `<div class="empty">读取失败：${escapeHtml(e.message)}</div>`;
        }
      })
    );
  } catch (e) {
    body.innerHTML = `<div class="empty">读取失败：${escapeHtml(e.message)}</div>`;
  }
}

/** 档案要能回答一个问题：我为什么最后这么定。 */
function renderDossier(d) {
  const fin = d.final;
  const st = d.stage;
  const vc = d.variable_changes || {};
  const changes = [
    vc.added && vc.added.length ? `加入 ${vc.added.join("、")}` : "",
    vc.dropped && vc.dropped.length ? `去掉 ${vc.dropped.join("、")}` : "",
  ]
    .filter(Boolean)
    .join("；");

  // 延伸分析也进档案：点开能看当时的诊断，而不是只有一条标题
  const effects = (d.effects || [])
    .map(
      (e) => `<div class="dl-row explain">
        <span class="dl-time">延伸</span>
        <span class="dl-kind">结果</span>
        <div class="dl-body"><b>${escapeHtml(e.title || e.kind)}</b>
          <button class="btn small" data-effrun="${e.run_id}">查看结果</button>
        </div>
      </div>`
    )
    .join("");

  const finalHtml = fin
    ? `<div class="dl-final">
        <div class="dl-final-head">最终采用的设定</div>
        <div class="dl-final-body">
          y = <b>${escapeHtml(fin.y)}</b>；x = <b>${escapeHtml((fin.x || []).join(" + "))}</b>；
          ${escapeHtml(fin.label)}；N = ${fin.n}
          ${fin.core ? `；${escapeHtml(fin.core.name)} = <b>${fin.core.coef}</b>（p = ${fin.core.p}）` : ""}
        </div>
        ${changes ? `<div class="dl-final-note">变量变化：${escapeHtml(changes)}</div>` : ""}
        ${d.n_failed ? `<div class="dl-final-note warn">另有 ${d.n_failed} 次估计没有跑通，见下方时间线</div>` : ""}
      </div>`
    : `<div class="empty">还没有成功的估计。跑一次基准回归后，这里会显示最终设定。</div>`;

  const rows = (d.timeline || [])
    .map(
      (e) => `<div class="dl-row ${e.kind}">
        <span class="dl-time">${escapeHtml(String(e.at || "").slice(5, 16).replace("T", " "))}</span>
        <span class="dl-kind">${escapeHtml(DL_KIND[e.kind] || e.kind)}</span>
        <div class="dl-body"><b>${escapeHtml(e.title)}</b>${e.detail ? `<span>${escapeHtml(e.detail)}</span>` : ""}</div>
      </div>`
    )
    .join("");

  return `<div class="dl-head">
      <span>${escapeHtml(d.project.title)}</span>
      <span class="muted">${escapeHtml(d.dataset.name || "未选定数据")} · ${escapeHtml(st.next ? "下一步：" + st.next : "四阶段已完成")}</span>
    </div>
    ${finalHtml}
    ${effects ? `<div class="dl-final"><div class="dl-final-head">延伸分析（机制 / 异质性 / 识别）</div><div class="dl-timeline">${effects}</div><div id="dlEffectBody"></div></div>` : ""}
    <div class="dl-timeline">${rows || `<div class="empty">还没有记录。</div>`}</div>
    <div class="dl-note">
      <input id="dlNote" class="input" placeholder="记一句：为什么最后选了这个设定？" />
      <button class="btn primary small" id="dlNoteBtn">记下</button>
    </div>`;
}

/* ================= 数据页：四步一条线 ================= */
const DP = { plan: null };

/* ---------------- 描述统计 ---------------- */
// 老师要的「双样本 / 多样本对照」不是再算一遍均值，而是「这两组到底像不像」，
// 所以分组表每行都带检验；分布用箱线图 + 直方图看，SVG 手写，不引图表库。
async function loadDescribe() {
  const body = $("#dpDescBody");
  if (!body || !state.dataset) return;
  const sel = $("#dpDescGroup");
  const keep = sel.value;
  sel.innerHTML =
    `<option value="">不分组</option>` +
    (state.profile?.columns || [])
      .map(
        (c) =>
          `<option value="${escapeHtml(c.name)}" ${c.name === keep ? "selected" : ""}>按 ${escapeHtml(c.name)} 分组</option>`
      )
      .join("");
  body.innerHTML = `<div class="typing">正在算描述统计…</div>`;
  try {
    const d = await api(`/api/datasets/${state.dataset}/describe`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ group: sel.value || null, mode: "median" }),
    });
    renderDescribe(d);
  } catch (e) {
    body.innerHTML = `<div class="empty">算不出来：${escapeHtml(e.message)}</div>`;
  }
}

$("#dpDescBtn").addEventListener("click", loadDescribe);
$("#dpDescGroup").addEventListener("change", loadDescribe);

/** 点箱线图的某一行，右侧直方图跟着换——不然学生只能看到第一个变量 */
const DESC = { hists: {} };

function renderDescribe(d) {  const body = $("#dpDescBody");
  const overall = d.overall || [];
  if (!overall.length) {
    body.innerHTML = `<div class="empty">没有可统计的数值列。</div>`;
    return;
  }
  const cmp = d.compare;
  const cmpBlock =
    cmp && cmp.rows.length
      ? `<div class="ds-block">
          <div class="ds-head">分组比较<span>${escapeHtml(cmp.test)}；只说明组间是否有差异，不说明哪组更好</span></div>
          <div class="table-scroll"><table class="ds-table"><thead><tr>
            <th>变量</th>
            ${cmp.levels.map((l) => `<th class="num">${escapeHtml(l)}</th>`).join("")}
            <th class="num">差值</th><th class="num">p</th>
          </tr></thead><tbody>
          ${cmp.rows
            .map(
              (r) => `<tr>
                <td class="coef-name">${escapeHtml(r.name)}</td>
                ${r.cells
                  .map(
                    (c) =>
                      `<td class="num">${c.mean == null ? "—" : c.mean.toFixed(3)}<span class="ds-n">${c.n}</span></td>`
                  )
                  .join("")}
                <td class="num">${r.diff.toFixed(3)}</td>
                <td class="num">${r.p < 0.001 ? "&lt;0.001" : r.p.toFixed(3)}<span class="star">${r.stars}</span></td>
              </tr>`
            )
            .join("")}
          </tbody></table></div>
        </div>`
      : cmp
        ? `<div class="ds-block"><div class="ds-head">分组比较<span>${escapeHtml(cmp.test || "无法比较")}</span></div></div>`
        : "";

  const table = `<div class="ds-block">
      <div class="ds-head">变量概况<span>偏度绝对值大于 1 说明分布明显偏斜，建议缩尾后再回归</span></div>
      <div class="table-scroll"><table class="ds-table"><thead><tr>
        <th>变量</th><th class="num">N</th><th class="num">缺失</th><th class="num">均值</th>
        <th class="num">标准差</th><th class="num">中位数</th><th class="num">最小</th>
        <th class="num">最大</th><th class="num">偏度</th><th class="num">异常</th>
      </tr></thead><tbody>
      ${overall
        .map(
          (r) => `<tr>
            <td class="coef-name">${escapeHtml(r.name)}</td>
            <td class="num">${r.n}</td>
            <td class="num ${r.missing ? "warn" : ""}">${r.missing}</td>
            <td class="num">${r.mean.toFixed(3)}</td>
            <td class="num">${r.sd == null ? "—" : r.sd.toFixed(3)}</td>
            <td class="num">${r.p50.toFixed(3)}</td>
            <td class="num">${r.min.toFixed(3)}</td>
            <td class="num">${r.max.toFixed(3)}</td>
            <td class="num ${Math.abs(r.skew || 0) > 1 ? "warn" : ""}">${r.skew == null ? "—" : r.skew.toFixed(2)}</td>
            <td class="num">${r.outliers}</td>
          </tr>`
        )
        .join("")}
      </tbody></table></div>
    </div>`;

  body.innerHTML = `${cmpBlock}${table}
    <div class="ds-grid">
      <div class="ds-block"><div class="ds-head">分布（箱线）<span>每行按各自取值范围缩放，右侧标的是实际范围；点一行看它的直方图</span></div>
        ${svgBox(d.box)}</div>
      <div class="ds-block"><div class="ds-head">分布（直方）<span id="dsHistName">${escapeHtml(
        (d.hist || {}).name || ""
      )}</span></div>
        <div id="dsHistBox">${svgHist(d.hist)}</div></div>
    </div>`;
  DESC.hists = d.hists || {};
}

$("#dpDescBody").addEventListener("click", (e) => {
  const row = e.target.closest("[data-var]");
  if (!row) return;
  const name = row.dataset.var;
  const h = (DESC.hists || {})[name];
  if (!h) return;
  const box = $("#dsHistBox");
  const label = $("#dsHistName");
  if (box) box.innerHTML = svgHist(h);
  if (label) label.textContent = name;
  $$("#dpDescBody [data-var]").forEach((el) => el.classList.toggle("sel", el.dataset.var === name));
});

/** 横向箱线图：每行一个变量，须线 1.5 IQR。
 *  每行按各自取值范围缩放，所以右侧必须标出实际范围，否则会误以为长度可比。 */
function svgBox(list) {
  if (!list || !list.length) return `<div class="empty">没有可画的数据。</div>`;
  const rowH = 30, L = 92, R = 104, T = 8, B = 8;
  const W = 660, H = T + list.length * rowH + B;
  const plotW = W - L - R;
  const rows = list
    .map((b, i) => {
      const cy = T + i * rowH + rowH / 2;
      const span = b.raw_max - b.raw_min || 1;
      const X = (v) => L + ((v - b.raw_min) / span) * plotW;
      const h = 12;
      return `<g class="ds-box-row" data-var="${escapeHtml(b.name)}">
        <rect x="0" y="${cy - rowH / 2}" width="${W}" height="${rowH}" fill="transparent"/>
        <text x="${L - 8}" y="${cy + 4}" text-anchor="end" fill="#a7b1c2" font-size="10.5">${escapeHtml(b.name)}</text>
        <line x1="${X(b.min)}" y1="${cy}" x2="${X(b.max)}" y2="${cy}" stroke="#6f7a8c" stroke-width="1.2"/>
        <line x1="${X(b.min)}" y1="${cy - 4}" x2="${X(b.min)}" y2="${cy + 4}" stroke="#6f7a8c" stroke-width="1.2"/>
        <line x1="${X(b.max)}" y1="${cy - 4}" x2="${X(b.max)}" y2="${cy + 4}" stroke="#6f7a8c" stroke-width="1.2"/>
        <rect x="${X(b.q1)}" y="${cy - h / 2}" width="${Math.max(1, X(b.q3) - X(b.q1))}" height="${h}"
          fill="rgba(110,168,254,.18)" stroke="#6ea8fe" stroke-width="1.2"/>
        <line x1="${X(b.med)}" y1="${cy - h / 2}" x2="${X(b.med)}" y2="${cy + h / 2}" stroke="#6ea8fe" stroke-width="2"/>
        <text x="${W - R + 8}" y="${cy + 4}" fill="#6f7a8c" font-size="9.5">${b.raw_min}~${b.raw_max}</text>
      </g>`;
    })
    .join("");
  return `<svg viewBox="0 0 ${W} ${H}" class="ds-chart">${rows}</svg>`;
}

/** 直方图：柱高是频数，虚线标出均值与中位数——两者差得远就说明分布偏斜 */
function svgHist(h) {
  if (!h || !h.counts || !h.counts.length) return `<div class="empty">没有可画的数据。</div>`;
  const W = 660, H = 200, L = 34, R = 14, T = 16, B = 26;
  const n = h.counts.length;
  const maxC = Math.max(...h.counts) || 1;
  const bw = (W - L - R) / n;
  const bars = h.counts
    .map((c, i) => {
      const bh = (c / maxC) * (H - T - B);
      return `<rect x="${L + i * bw + 0.5}" y="${H - B - bh}" width="${Math.max(1, bw - 1)}" height="${bh}"
        fill="rgba(110,168,254,.45)" stroke="#6ea8fe" stroke-width="0.8"/>`;
    })
    .join("");
  const e = h.edges;
  const span = e[e.length - 1] - e[0] || 1;
  const X = (v) => L + ((v - e[0]) / span) * (W - L - R);
  const mark = (v, color, label) =>
    v == null
      ? ""
      : `<line x1="${X(v)}" y1="${T}" x2="${X(v)}" y2="${H - B}" stroke="${color}" stroke-width="1.2" stroke-dasharray="3 3"/>
         <text x="${X(v) + 3}" y="${T + 9}" fill="${color}" font-size="9.5">${label}</text>`;
  return `<svg viewBox="0 0 ${W} ${H}" class="ds-chart">
    ${bars}
    <line x1="${L}" y1="${H - B}" x2="${W - R}" y2="${H - B}" stroke="#242d3a"/>
    <text x="${L}" y="${H - 8}" fill="#6f7a8c" font-size="10">${e[0]}</text>
    <text x="${W - R}" y="${H - 8}" text-anchor="end" fill="#6f7a8c" font-size="10">${e[e.length - 1]}</text>
    ${mark(h.mean, "#6ea8fe", "均值")}${mark(h.median, "#f0b429", "中位")}
  </svg>`;
}


/* ---------------- 构造指标（派生列） ---------------- */
// 三类共用一套表单：四则运算、滚动统计、分组残差。
// 默认只预览，看清「少了几行、有没有用到未来信息」再保存。
const DERIVE = { meta: null, kind: "expr", report: null };

$("#dpDeriveBtn").addEventListener("click", () => {
  const box = $("#dpDeriveBox");
  if (!box.classList.contains("hidden")) {
    box.classList.add("hidden");
    return;
  }
  box.classList.remove("hidden");
  renderDerive();
});

async function renderDerive() {
  const box = $("#dpDeriveBox");
  if (!state.dataset) {
    box.innerHTML = `<div class="empty">先在左边选一份数据。</div>`;
    return;
  }
  if (!DERIVE.meta) {
    try {
      DERIVE.meta = await api("/api/derive/presets");
    } catch (e) {
      DERIVE.meta = { presets: [], kinds: ["expr"], funcs: ["mean"] };
    }
  }
  const cols = (state.profile?.columns || []).map((c) => c.name);
  const opts = (list, picked) =>
    list
      .map((n) => `<option value="${escapeHtml(n)}" ${n === picked ? "selected" : ""}>${escapeHtml(n)}</option>`)
      .join("");
  const presets = (DERIVE.meta.presets || [])
    .map(
      (p) => `<button class="dv-preset" data-preset="${escapeHtml(p.key)}">
        <b>${escapeHtml(p.title)}</b>
        <span>${escapeHtml(p.why)}</span>
        <em>需要：${escapeHtml(p.source_hint)}${p.controls_hint ? "；自变量如 " + escapeHtml(p.controls_hint.join("、")) : ""}</em>
      </button>`
    )
    .join("");

  box.innerHTML = `<div class="dv">
    <div class="dv-head">
      <span class="dv-title">构造指标</span>
      <select id="dvKind" class="mini-select">
        <option value="expr" ${DERIVE.kind === "expr" ? "selected" : ""}>四则运算</option>
        <option value="rolling" ${DERIVE.kind === "rolling" ? "selected" : ""}>滚动统计</option>
        <option value="residual" ${DERIVE.kind === "residual" ? "selected" : ""}>分组残差</option>
        <option value="clean" ${DERIVE.kind === "clean" ? "selected" : ""}>清洗为数值</option>
        <option value="dummy" ${DERIVE.kind === "dummy" ? "selected" : ""}>分类转哑变量</option>
      </select>
      <input id="dvName" class="eff-num" style="width:150px" placeholder="新列名（可空）" />
    </div>
    <div id="dvBody"></div>
    ${presets ? `<div class="dv-presets">${presets}</div>` : ""}
    <div class="dv-actions">
      <button class="btn ghost small" id="dvPreview">预览</button>
      <button class="btn primary small" id="dvSave" disabled>保存为新数据集</button>
    </div>
    <div id="dvOut"></div>
  </div>`;

  renderDeriveBody(cols, opts);
  $("#dvKind").addEventListener("change", (e) => {
    DERIVE.kind = e.target.value;
    DERIVE.report = null;
    // 换类型就清空列名：上一类的名字（比如 roa_per_lev）套到滚动统计上会误导
    $("#dvName").value = "";
    renderDeriveBody(cols, opts);
  });
  $("#dvPreview").addEventListener("click", () => runDerive(false));
  $("#dvSave").addEventListener("click", () => runDerive(true));
  box.querySelectorAll(".dv-preset").forEach((el) =>
    el.addEventListener("click", () => {
      const p = (DERIVE.meta.presets || []).find((x) => x.key === el.dataset.preset);
      if (!p) return;
      DERIVE.kind = p.kind;
      $("#dvKind").value = p.kind;
      renderDeriveBody(cols, opts);
      $("#dvOut").innerHTML = `<div class="dv-tip">
        <b>什么时候用：</b>${escapeHtml(p.when || p.why)}<br/>
        <b>需要：</b>${escapeHtml(p.source_hint)}${p.controls_hint ? "；自变量如 " + escapeHtml(p.controls_hint.join("、")) : ""}
        ${p.caution ? `<br/><b>注意：</b>${escapeHtml(p.caution)}` : ""}
      </div>`;
    })
  );
}

function renderDeriveBody(cols, opts) {
  const body = $("#dvBody");
  if (!body) return;
  const num = (state.profile?.columns || []).filter((c) => c.is_numeric).map((c) => c.name);
  if (DERIVE.kind === "expr") {
    body.innerHTML = `<input id="dvExpr" class="input" placeholder="例：invest / asset" />
      <div class="dv-hint">只支持列名、数字、+ − × ÷ 与括号，以及 abs / log / exp / sqrt / sign。不能写 Python 代码。</div>`;
  } else if (DERIVE.kind === "rolling") {
    const funcs = (DERIVE.meta?.funcs || ["mean"]).map((f) => `<option value="${f}">${f}</option>`).join("");
    body.innerHTML = `<div class="eff-row">
        <span class="eff-label">源列</span><select id="dvSource" class="mini-select">${opts(num)}</select>
        <span class="eff-label">窗口</span><input id="dvWindow" class="eff-num" type="number" value="3" />
        <span class="eff-label">滞后</span><input id="dvLag" class="eff-num" type="number" value="1" />
        <span class="eff-label">统计量</span><select id="dvFunc" class="mini-select">${funcs}</select>
      </div>
      <div class="eff-row">
        <span class="eff-label">个体</span><select id="dvEntity" class="mini-select">${opts(
          [""].concat(cols)
        )}</select>
        <span class="eff-label">时间</span><select id="dvTime" class="mini-select">${opts([""].concat(cols))}</select>
      </div>
      <div class="dv-hint">滞后 1 期才是「只用历史」；滞后 0 期会把当期算进去，做解释变量时就是前视偏差。</div>`;
  } else if (DERIVE.kind === "clean") {
    body.innerHTML = `<div class="eff-row"><span class="eff-label">源列</span>
        <select id="dvSource" class="mini-select">${opts(cols)}</select>
      </div>
      <div class="dv-hint">去掉 %、千分位逗号、空格，把「—」「NA」等占位符转为缺失。百分号只去掉，不除以 100。</div>`;
  } else if (DERIVE.kind === "dummy") {
    body.innerHTML = `<div class="eff-row">
        <span class="eff-label">分类列</span><select id="dvSource" class="mini-select">${opts(cols)}</select>
        <span class="eff-label">只生成</span><input id="dvLevel" class="eff-num" style="width:120px" placeholder="某一类（可空）" />
      </div>
      <div class="eff-row">
        <label class="check"><input type="checkbox" id="dvDropFirst" checked /> 用最高频类作参照组</label>
        <span class="eff-label">类别上限</span><input id="dvMaxLevels" class="eff-num" type="number" value="8" />
      </div>
      <div class="dv-hint">留空会为除参照组外的每个类别生成一列 0/1；原列缺失仍保留为缺失。</div>`;
  } else {
    body.innerHTML = `<div class="eff-row"><span class="eff-label">被解释列</span>
        <select id="dvSource" class="mini-select">${opts(num)}</select>
        <span class="eff-label">最少观测</span><input id="dvMinObs" class="eff-num" type="number" value="5" />
      </div>
      <div class="eff-row eff-col"><span class="eff-label">自变量（估「正常水平」）</span>
        <div class="col-list eff-list" id="dvControls">${num
          .map(
            (n) =>
              `<label class="col-item"><input type="checkbox" value="${escapeHtml(n)}"/><span class="col-name">${escapeHtml(n)}</span></label>`
          )
          .join("")}</div>
      </div>
      <div class="eff-row eff-col"><span class="eff-label">分组（年度 / 行业）</span>
        <div class="col-list eff-list" id="dvBy">${cols
          .map(
            (n) =>
              `<label class="col-item"><input type="checkbox" value="${escapeHtml(n)}"/><span class="col-name">${escapeHtml(n)}</span></label>`
          )
          .join("")}</div>
      </div>
      <div class="dv-hint">残差 = 实际值 − 按自变量估出的「正常值」。分年度分行业估，正常水平才可比。</div>`;
  }
}

function deriveBody() {
  const kind = DERIVE.kind;
  const spec = { kind, name: ($("#dvName").value || "").trim() };
  if (kind === "expr") {
    spec.expr = ($("#dvExpr").value || "").trim();
    if (!spec.expr) throw new Error("公式是空的");
  } else if (kind === "rolling") {
    spec.source = $("#dvSource").value;
    spec.window = Number($("#dvWindow").value) || 3;
    spec.lag = Number($("#dvLag").value) || 0;
    spec.func = $("#dvFunc").value;
    spec.entity = $("#dvEntity").value || null;
    spec.time = $("#dvTime").value || null;
  } else if (kind === "clean") {
    spec.source = $("#dvSource").value;
  } else if (kind === "dummy") {
    spec.source = $("#dvSource").value;
    spec.level = ($("#dvLevel").value || "").trim();
    spec.drop_first = $("#dvDropFirst").checked;
    spec.max_levels = Number($("#dvMaxLevels").value) || 8;
  } else {
    spec.source = $("#dvSource").value;
    spec.controls = effPicked("#dvControls");
    spec.by = effPicked("#dvBy");
    spec.min_obs = Number($("#dvMinObs").value) || 5;
    if (!spec.controls.length) throw new Error("残差法至少要选一个自变量");
  }
  return spec;
}

async function runDerive(save) {
  const out = $("#dvOut");
  let spec;
  try {
    spec = deriveBody();
  } catch (e) {
    return toast(e.message);
  }
  out.innerHTML = `<div class="typing">正在计算…</div>`;
  try {
    const res = await api(`/api/datasets/${state.dataset}/derive`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ spec, save: !!save }),
    });
    DERIVE.report = res.report;
    const r = res.report;
    const notes = (r.notes || []).map((n) => `<li>${escapeHtml(n)}</li>`).join("");
    out.innerHTML = `<div class="dv-report">
      <div class="dv-metrics">
        <span><b>${escapeHtml((r.names || [r.name]).join("、"))}</b></span>
        <span>有效 ${r.valid} / ${r.rows}</span>
        <span class="${r.missing ? "warn" : ""}">缺失 ${r.missing}（${((r.missing_rate || 0) * 100).toFixed(1)}%）</span>
      </div>
      ${notes ? `<ul class="dv-notes">${notes}</ul>` : ""}
      ${save ? `<div class="dv-ok">已生成新数据集，可以在上面「从已有数据中添加」里找到它。</div>` : ""}
    </div>`;
    if (save) {
      $("#dvSave").disabled = true;
      await refreshHome();
      renderProjectFiles();
      await renderGlobalPicker();
      toast("已生成派生数据集");
    } else {
      $("#dvSave").disabled = false;
    }
  } catch (e) {
    out.innerHTML = `<div class="diag bad">${escapeHtml(e.message)}</div>`;
  }
}


async function ensureHome() {
  if (!state.projectId) return null;
  if (state.home && state.home.project && state.home.project.project_id === state.projectId) return state.home;
  state.home = await api(`/api/projects/${state.projectId}/home`);
  return state.home;
}

function projectDatasets() {
  return (state.home && state.home.datasets) || [];
}

function projectDatasetIds() {
  return projectDatasets().filter((d) => !d.missing).map((d) => d.dataset_id);
}

async function enterDataPage() {
  await renderDataPage();
  const primary = state.home && state.home.dataset && state.home.dataset.id;
  // 项目的主分析数据才是要被分析的那份：进来先对齐，避免数据页说 A、计量页用 B
  if (primary && state.dataset !== primary) {
    try {
      await useDataset(primary);
    } catch (e) {
      toast(`主分析数据载入失败：${e.message}`, 5000);
    }
    await renderDataPage();
  }
}

async function renderDataPage() {
  const noProj = $("#dpNoProject");
  const main = $("#dpMain");
  if (!noProj || !main) return;
  if (!state.projectId) {
    noProj.classList.remove("hidden");
    main.classList.add("hidden");
    return;
  }
  noProj.classList.add("hidden");
  main.classList.remove("hidden");
  try {
    await ensureHome();
  } catch (e) {
    toast(`项目读取失败：${e.message}`, 4000);
  }
  await renderProjectSelector();
  renderProjectFiles();
  await renderGlobalPicker();
  renderQuestionChips();
  if (DP.plan) {
    renderStep3(DP.plan);
    renderStep4(DP.plan);
  }
  updateDataStepper();
  if (new URLSearchParams(location.search).get("plan")) setTimeout(runDataPlan, 500);
}

/* ---------------- 数据页步骤条 ---------------- */
const DP_STEP_IDS = ["dpStep1", "dpStep2", "dpStep3", "dpStep4"];

function setDataStep(id) {
  $$("#dpSteps .dp-step-btn").forEach((b) => b.classList.toggle("active", b.dataset.step === id));
}

function updateDataStepper() {
  const view = $("#view-data");
  if (!view || view.classList.contains("hidden")) return;
  const line = view.getBoundingClientRect().top + 120;
  let cur = "";
  for (const id of DP_STEP_IDS) {
    const el = document.getElementById(id);
    if (!el || el.classList.contains("hidden")) continue;
    if (el.getBoundingClientRect().top <= line) cur = id;
  }
  setDataStep(cur || "dpStep1");
}

$("#dpSteps").addEventListener("click", (e) => {
  const btn = e.target.closest("[data-step]");
  if (!btn) return;
  const el = document.getElementById(btn.dataset.step);
  if (!el || el.classList.contains("hidden")) return toast("先完成前面的步骤");
  el.scrollIntoView({ behavior: "smooth", block: "start" });
  setDataStep(btn.dataset.step);
});

$("#view-data").addEventListener(
  "scroll",
  () => {
    if (updateDataStepper._raf) return;
    updateDataStepper._raf = requestAnimationFrame(() => {
      updateDataStepper._raf = 0;
      updateDataStepper();
    });
  },
  { passive: true }
);

/* ---------------- 第 1 步：选项目 ---------------- */
async function renderProjectSelector() {
  const sel = $("#dpProject");
  const meta = $("#dpProjMeta");
  if (!sel) return;
  let list = [];
  try {
    list = await api("/api/projects");
  } catch (e) {
    list = [];
  }
  if (!list.length) {
    sel.innerHTML = `<option value="">还没有项目</option>`;
    sel.disabled = true;
    meta.textContent = "";
    return;
  }
  sel.disabled = false;
  sel.innerHTML = list
    .map(
      (p) =>
        `<option value="${p.project_id}" ${p.project_id === state.projectId ? "selected" : ""}>${escapeHtml(
          p.title
        )} · ${Math.round(p.stage.progress * 100)}%</option>`
    )
    .join("");

  const h = state.home;
  if (h) {
    const panel = state.dataset === h.dataset.id && state.profile ? state.profile.panel : null;
    meta.textContent = [
      panel ? `面板 ${panel.n_entities}×${panel.n_periods}` : "",
      `${(h.datasets || []).length} 份数据`,
      `已确认 ${h.stage.done_count}/7 步`,
    ]
      .filter(Boolean)
      .join(" · ");
  }
}

$("#dpProject").addEventListener("change", async (e) => {
  const id = e.target.value;
  if (!id || id === state.projectId) return;
  // 换项目 = 换上下文：问题、方案、数据全部跟着换，不能把上一个项目的结论留在这里
  state.projectId = id;
  state.home = null;
  DP.plan = null;
  $("#dpQuestion").value = "";
  $("#dpStep3").classList.add("hidden");
  $("#dpStep4").classList.add("hidden");
  setDataStep("dpStep1");
  $("#dpMergeBox").classList.add("hidden");
  await refreshHome();
  await enterDataPage();
  toast("已切换项目", 2400);
});

$("#dpProjNew").addEventListener("click", async () => {
  state.pendingReturn = "data";
  go("project");
  await openProjectForm(true);
});

/* ---------------- 第 1 步：项目数据 ---------------- */
function renderProjectFiles() {
  const ds = projectDatasets();
  $("#dpMergeBtn2").classList.toggle("hidden", ds.length < 2);
  // 构造指标只需要一份数据
  $("#dpDeriveBtn").classList.toggle("hidden", !ds.length);
  if (!ds.length) {
    $("#dpFiles").innerHTML = `<div class="empty">还没有数据。上传一份，或从已有数据里挑。</div>`;
    return;
  }
  $("#dpFiles").innerHTML = ds.map(dpFileRow).join("");
}

function dpFileRow(d) {
  const cls = d.missing ? "bad" : d.is_primary ? "primary" : "wait";
  return `<div class="dp-file ${d.is_primary ? "is-primary" : ""}">
    <span class="dpf-name" title="${escapeHtml(d.name)}">${escapeHtml(d.name)}</span>
    <span class="dpf-meta">${d.rows == null ? "—" : `${d.rows} × ${d.cols}`}</span>
    <span class="dpf-role ${cls}">${escapeHtml(d.role)}</span>
    <span class="dpf-act">
      ${d.is_primary ? "" : `<button class="dp-link" data-primary="${d.dataset_id}">设为主分析</button>`}
      <button class="dp-link danger" data-remove="${d.dataset_id}">移除</button>
    </span>
  </div>`;
}

$("#dpFiles").addEventListener("click", async (e) => {
  const primary = e.target.closest("[data-primary]");
  const remove = e.target.closest("[data-remove]");
  if (primary) {
    const id = primary.dataset.primary;
    await api(`/api/projects/${state.projectId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dataset_id: id }),
    });
    await useDataset(id);
    await refreshHome();
    await renderDataPage();
    toast("已切换主分析数据", 2600);
  } else if (remove) {
    await api(`/api/projects/${state.projectId}/datasets/${remove.dataset.remove}`, { method: "DELETE" });
    await refreshHome();
    await renderDataPage();
    toast("已从项目移除（文件仍在全局数据里）", 3200);
  }
});

async function renderGlobalPicker() {
  const sel = $("#dpAddSel");
  if (!sel) return;
  let rows = [];
  try {
    rows = await api("/api/datasets");
  } catch (e) {
    rows = [];
  }
  const used = new Set(projectDatasetIds());
  const rest = rows.filter((r) => !used.has(r.dataset_id));
  sel.innerHTML =
    `<option value="">从已有数据中添加…</option>` +
    rest
      .map((r) => `<option value="${r.dataset_id}">${escapeHtml(r.display_name)} · ${r.n_rows} 行</option>`)
      .join("");
  sel.disabled = !rest.length;
}

$("#dpAddBtn").addEventListener("click", async () => {
  const id = $("#dpAddSel").value;
  if (!id) return toast("先选一份数据");
  await api(`/api/projects/${state.projectId}/datasets`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ dataset_id: id }),
  });
  await refreshHome();
  await renderDataPage();
  toast("已加入项目", 2600);
});

$("#dpUploadBtn").addEventListener("click", () => $("#fileInput").click());

$("#dpMergeBtn2").addEventListener("click", () => analyseMerge());

/* ---------------- 第 2 步：研究问题 ---------------- */
const DP_CHIPS = ["杠杆率是否影响企业成长", "数字金融发展是否促进企业成长", "研发投入是否影响创新产出"];

function renderQuestionChips() {
  const box = $("#dpChips");
  if (!box) return;
  const projectQ = (state.home && state.home.project.question) || "";
  const chips = [
    ...(projectQ ? [{ text: `用项目的问题：${projectQ}`, value: projectQ }] : []),
    ...DP_CHIPS.map((t) => ({ text: t, value: t })),
  ];
  box.innerHTML = chips
    .map((c) => `<button class="dp-chip" data-q="${escapeHtml(c.value)}">${escapeHtml(c.text)}</button>`)
    .join("");
  if (!$("#dpQuestion").value && projectQ) $("#dpQuestion").value = projectQ;
}

$("#dpChips").addEventListener("click", (e) => {
  const b = e.target.closest("[data-q]");
  if (!b) return;
  $("#dpQuestion").value = b.dataset.q;
  runDataPlan();
});

$("#dpPlanBtn").addEventListener("click", () => runDataPlan());
$("#dpQuestion").addEventListener("keydown", (e) => {
  if (e.key === "Enter") runDataPlan();
});

async function runDataPlan() {
  const q = ($("#dpQuestion").value || "").trim();
  if (!q) return toast("先写一句研究问题");
  if (!state.projectId) return toast("先建一个项目");
  const btn = $("#dpPlanBtn");
  btn.disabled = true;
  btn.textContent = "拆解中…";
  try {
    DP.plan = await api("/api/assistant/data-plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: state.projectId, question: q }),
    });
    renderStep3(DP.plan);
    renderStep4(DP.plan);
    setDataStep("dpStep3");
    $("#dpStep3").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) {
    toast(`拆解失败：${e.message}`, 4200);
  } finally {
    btn.disabled = false;
    btn.textContent = "拆解";
  }
}

/* ---------------- 第 3 步：需求匹配 ---------------- */
const NEED_TEXT = { ok: "已有", partial: "部分可用", missing: "缺失", suggest: "建议补充", todo: "待拆解" };

/** 机制/异质性/识别的一条建议：怎么做、缺什么字段、去哪拿、能不能直接跑 */
function dnItem(it) {
  const fields = (it.fields || [])
    .map(
      (f) =>
        `<span class="dn-field ${f.have && f.have.length ? "ok" : "miss"}">${escapeHtml(f.label)}${
          f.have && f.have.length ? ` ✓ ${escapeHtml(f.have[0])}` : " ✗"
        }</span>`
    )
    .join("");
  const params = encodeURIComponent(JSON.stringify(it.effect_params || {}));
  return `<li class="dn-item">
    <div class="dn-item-head">
      <b>${escapeHtml(it.label)}</b>
      ${it.feasibility_text ? `<span class="dn-feas ${it.feasibility}">${escapeHtml(it.feasibility_text)}</span>` : ""}
    </div>
    ${it.why ? `<div class="dn-why">${escapeHtml(it.why)}</div>` : ""}
    ${it.design ? `<div class="dn-line"><span class="dn-tag">怎么做</span>${escapeHtml(it.design)}</div>` : ""}
    ${fields ? `<div class="dn-line"><span class="dn-tag">需要的字段</span>${fields}</div>` : ""}
    ${
      it.source
        ? `<div class="dn-line"><span class="dn-tag">数据在哪</span>${escapeHtml(it.source.dataset)}${
            it.source.note ? `<em>${escapeHtml(it.source.note)}</em>` : ""
          }</div>`
        : ""
    }
    ${
      it.effect_kind
        ? `<button class="btn ghost small dn-run" data-eff="${escapeHtml(it.effect_kind)}" data-eff-params="${params}">去跑这条</button>`
        : ""
    }
  </li>`;
}

$("#dpStep3").addEventListener("click", (e) => {
  const btn = e.target.closest("[data-eff]");
  if (!btn) return;
  let params = {};
  try {
    params = JSON.parse(decodeURIComponent(btn.dataset.effParams || "%7B%7D"));
  } catch (err) {
    params = {};
  }
  goRunEffect(btn.dataset.eff, params);
});

function renderStep3(p) {
  const box = $("#dpStep3");
  box.classList.remove("hidden");
  const c = p.counts || {};
  const metric = (label, n, cls) =>
    `<div class="dp-metric ${n ? cls : "zero"}"><div class="dm-label">${label}</div><div class="dm-num">${n || 0}</div></div>`;

  const rows = (p.needs || [])
    .map(
      (n) => `<details class="dp-need ${n.status}">
        <summary>
          <span class="dn-role">${escapeHtml(n.role)}</span>
          <span class="dn-want">${escapeHtml(n.want)}</span>
          <span class="dn-found">${
            n.found && n.found.length ? escapeHtml(n.found.join("、")) : NEED_TEXT[n.status]
          }</span>
          <span class="dn-caret">›</span>
        </summary>
        <div class="dn-body">
          ${
            (n.items || []).length
              ? `<ul class="dn-items">${n.items.map(dnItem).join("")}</ul>`
              : `<p><span class="dn-tag">依据</span>${escapeHtml(n.why || "—")}</p>`
          }
          <p><span class="dn-tag">需要你确认</span>${escapeHtml(n.confirm || "—")}</p>
          <p><span class="dn-tag">没有它</span>${escapeHtml(n.if_absent || "—")}</p>
          ${
            n.dropped_guess
              ? `<p class="dn-drop">模型曾建议用 ${escapeHtml(n.dropped_guess)} 代替，但和数据里的字段对不上，已丢弃。</p>`
              : ""
          }
        </div>
      </details>`
    )
    .join("");

  const v = p.verdict || {};
  const tone = v.level === "can" ? "ok" : v.level === "partial" ? "warn" : "bad";
  // 三类各能落地几条：学生不用自己数，也不用猜「建议补充」到底能不能做
  const ch = p.channels || {};
  const chLine = ["mechanism", "hetero", "ident"]
    .map((k) => {
      const c = ch[k];
      if (!c || !c.total) return "";
      const bits = [];
      if (c.runnable) bits.push(`${c.runnable} 条现在能跑`);
      if (c.buildable) bits.push(`${c.buildable} 条补字段后可跑`);
      if (c.blocked) bits.push(`${c.blocked} 条缺数据`);
      return `<span class="dp-ch ${c.runnable ? "ok" : c.buildable ? "warn" : "off"}">${c.label}：${bits.join(" · ")}</span>`;
    })
    .join("");
  box.innerHTML = `<div class="card-head">
      <h2><span class="dp-no">3</span>需要哪些变量，你有多少</h2>
      <span class="hint">共 ${(p.needs || []).length} 类需求</span>
    </div>
    <div class="dp-metrics">
      ${metric("已有", c.ok, "ok")}${metric("部分可用", c.partial, "warn")}
      ${metric("缺失", c.missing, "bad")}${metric("建议补充", c.suggest, "muted")}
      ${metric("待拆解", c.todo, "muted")}
    </div>
    ${chLine ? `<div class="dp-chline">${chLine}</div>` : ""}
    <div class="dp-needs">${rows}</div>
    <div class="dp-verdict ${tone}">${escapeHtml(v.sentence || "")}</div>
    <p class="hint" style="margin-top:8px">点任意一行展开：依据是算出来的，研究意义需要你自己判断。</p>`;
}

/* ---------------- 第 4 步：路径 ---------------- */
function renderStep4(p) {
  const box = $("#dpStep4");
  box.classList.remove("hidden");
  const cards = (p.paths || [])
    .map(
      (x) => `<div class="dp-path ${x.available ? "ok" : "off"}">
        <div class="dpath-key">路径 ${escapeHtml(x.key)}</div>
        <div class="dpath-title">${escapeHtml(x.title)}</div>
        <div class="dpath-what">${escapeHtml(x.what)}</div>
        <div class="dpath-cost">${escapeHtml(x.cost)}</div>
      </div>`
    )
    .join("");
  const canApply = (p.variables && p.variables.y && (p.variables.x || []).length) || false;
  box.innerHTML = `<div class="card-head">
      <h2><span class="dp-no">4</span>选一条路走</h2>
      <span class="hint">不同路径回答的是不同问题，不是「哪个更好」</span>
    </div>
    <div class="dp-paths">${cards}</div>
    <div class="actions" style="margin-top:12px">
      <button class="btn primary small" id="dpApply" ${canApply ? "" : "disabled"}>采用现有数据开始</button>
      <button class="btn ghost small" id="dpGapBtn">看需要补什么</button>
      <button class="btn ghost small" id="dpToModel">去模型设定</button>
    </div>
    <p class="hint">「采用」只是把变量填进计量页，仍可逐项修改。</p>`;

  $("#dpApply").addEventListener("click", () => applyPlanVars(p));
  $("#dpGapBtn").addEventListener("click", () => {
    const miss = $$("#dpStep3 .dp-need.missing, #dpStep3 .dp-need.partial");
    if (!miss.length) return toast("当前没有缺口");
    miss[0].open = true;
    miss[0].scrollIntoView({ behavior: "smooth", block: "center" });
  });
  $("#dpToModel").addEventListener("click", () => go("model"));
}

function applyPlanVars(p, navigate = true) {
  const v = p.variables || {};
  if (!v.y) return toast("方案里没有被解释变量");
  pushHistory("应用数据方案");
  if ($("#ySelect")) $("#ySelect").value = v.y;
  state.xPicked = new Set([...(v.x || []), ...(v.controls || [])]);
  renderXList();
  const rec = state.vars?.recommended || {};
  if (rec.model) $("#modelSelect").value = rec.model;
  if (rec.se) $("#seSelect").value = rec.se;
  if (rec.cluster) $("#clusterSelect").value = rec.cluster;
  syncModelUI();
  schedulePrecheck();
  if (!navigate) return;
  go("model");
  toast("已按数据方案设好变量，先看预检查再运行", 4200);
}

/* ---------------- 合并（项目内多份数据） ---------------- */
let mergeCtx = null;

async function analyseMerge(overrides) {
  const ids = projectDatasetIds();
  if (ids.length < 2) return toast("项目里至少要有两份数据才能合并");
  const box = $("#dpMergeBox");
  box.classList.remove("hidden");
  box.innerHTML = `<div class="typing">正在比对 ${ids.length} 份数据的字段与取值…</div>`;
  const body = { dataset_ids: ids };
  if (overrides) body.overrides = overrides;
  try {
    const r = await api("/api/assistant/merge-plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    mergeCtx = { ids, overrides: overrides || {}, plan: r };
    box.innerHTML = renderMergePlan(r);
    $$("#dpMergeBox .mk-key").forEach((sel) =>
      sel.addEventListener("change", () => {
        const step = Number(sel.dataset.step);
        const c = r.steps[step].candidates.find((x) => x.column === sel.value);
        if (!c) return;
        const next = { ...(mergeCtx.overrides || {}) };
        next[step] = c.keys_a.map((a, j) => ({ a, b: c.keys_b[j] }));
        analyseMerge(next);
      })
    );
    if ($("#mergeGo")) $("#mergeGo").addEventListener("click", runMerge);
  } catch (e) {
    box.innerHTML = `<div class="empty">比对失败：${escapeHtml(e.message)}</div>`;
  }
}

function renderMergePlan(r) {
  const main = r.datasets[0];
  const head = `<p class="muted">主表 <b>${escapeHtml(main.name)}</b>（${main.rows} 行 × ${main.cols} 列）
    · 依次并入 ${r.datasets.length - 1} 份辅助表 · 合并后 ${r.rows_after} 行 × ${r.cols_after} 列</p>`;
  const steps = r.steps
    .map((s, i) => {
      if (!s.ok) {
        return `<div class="merge-key"><div class="mk-name">${escapeHtml(s.source)}</div>
          <div class="mk-verdict">${escapeHtml(s.reason)}</div></div>`;
      }
      const p = s.preview;
      const opts = s.candidates
        .map(
          (c) =>
            `<option value="${escapeHtml(c.column)}" ${c.column === s.label ? "selected" : ""}>${escapeHtml(
              c.column
            )}（重叠 ${(c.overlap * 100).toFixed(0)}%）</option>`
        )
        .join("");
      const loss = p.loss.rows
        ? `丢掉主表 ${p.loss.rows} 行（${(p.loss.share * 100).toFixed(1)}%）` +
          Object.entries(p.loss)
            .filter(([, info]) => info && info.distinct)
            .map(([col, info]) => `：${escapeHtml(col)} 涉及 ${info.distinct} 个取值（${info.top.map((t) => escapeHtml(String(t.value))).join("、")}）`)
            .join("")
        : "无样本损失";
      return `<div class="merge-key best">
        <div class="mk-name">第 ${i + 1} 步 · ${escapeHtml(s.source)}</div>
        <div class="mk-stat">键 <b>${escapeHtml(s.label)}</b> · 覆盖率 ${(p.key_coverage * 100).toFixed(0)}% · 合并后 ${p.rows_after} 行</div>
        <div class="mk-verdict">${escapeHtml(p.grain)}</div>
        <div class="mk-stat">${loss}</div>
        <select class="select mk-key" data-step="${i}">${opts}</select>
      </div>`;
    })
    .join("");
  return `<div class="pq-feedback" style="white-space:normal">
    ${head}${steps}
    <div class="actions" style="margin-top:10px">
      <select id="mergeHow" class="select">
        <option value="inner">内连接（只保留两边都有的）</option>
        <option value="left">左连接（保留主表全部）</option>
        <option value="outer">外连接（两边都保留）</option>
      </select>
      <select id="mergeConflict" class="select">
        <option value="keep_left">同名列：保留主表</option>
        <option value="keep_right">同名列：保留辅助表</option>
        <option value="rename_both">同名列：两份都留</option>
      </select>
      <button class="btn primary" id="mergeGo">确认合并</button>
    </div>
    <p class="hint">预览按内连接计算；实际连接方式以上面选择为准。</p>
  </div>`;
}

async function runMerge() {
  if (!mergeCtx) return toast("先生成合并方案");
  const how = $("#mergeHow") ? $("#mergeHow").value : "inner";
  const policy = $("#mergeConflict") ? $("#mergeConflict").value : "keep_left";
  const box = $("#dpMergeBox");
  box.innerHTML = `<div class="typing">正在合并 ${mergeCtx.ids.length} 份数据…</div>`;
  try {
    const r = await api("/api/assistant/merge", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dataset_ids: mergeCtx.ids,
        overrides: mergeCtx.overrides || {},
        how,
        conflict_policy: policy,
      }),
    });
    const before = r.rows_before.map((x) => `${escapeHtml(x.name)} ${x.rows}`).join(" + ");
    box.innerHTML = `<div class="pq-feedback" style="white-space:normal">
      <p><b>已生成分析数据集：${escapeHtml(r.filename || "")}</b></p>
      <p>${before} → <b>${r.rows_after}</b> 行 · 新增列 ${r.new_columns.length} 个</p>
      ${r.notes.length ? `<ul class="elig-advice">${r.notes.map((n) => `<li>${escapeHtml(n)}</li>`).join("")}</ul>` : ""}
      <div class="actions" style="margin-top:10px">
        <button class="btn primary small" id="mergeUse">设为当前数据</button>
        <button class="btn ghost small" id="mergeGoModel">进入模型设定</button>
      </div>
    </div>`;
    if (r.dataset_id) {
      const use = async () => {
        await api(`/api/projects/${state.projectId}/datasets`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ dataset_id: r.dataset_id }),
        });
        await useDataset(r.dataset_id);
        await refreshHome();
        await renderDataPage();
      };
      $("#mergeUse").addEventListener("click", async () => {
        await use();
        toast("已设为当前数据", 3000);
      });
      $("#mergeGoModel").addEventListener("click", async () => {
        await use();
        go("model");
      });
    }
  } catch (e) {
    box.innerHTML = `<div class="empty">合并失败：${escapeHtml(e.message)}</div>`;
  }
}

/* ---------------- 折叠区 ---------------- */
$("#dpDetailBtn").addEventListener("click", () => {
  const body = $("#dpDetailBody");
  const open = body.classList.contains("hidden");
  body.classList.toggle("hidden", !open);
  $("#dpFoldHint").textContent = open ? "收起 ›" : "展开 ›";
});

$("#dpNewProject").addEventListener("click", async () => {
  go("project");
  await openProjectForm(true);
});

/* ================= 研究项目 ================= */
/** 只回答一个问题：现在先修什么。学生容易被「成功 16 次」误导，以为快做完了。 */
function renderTodos(d) {
  const box = $("#todoCard");
  if (!box) return;
  const list = d.todos || [];
  if (!list.length) {
    box.classList.add("hidden");
    return;
  }
  box.classList.remove("hidden");
  box.innerHTML = `<div class="card-head"><h2>当前最值得处理</h2><span class="hint">先修这几件，其余可以往后放</span></div>
    <div class="todo-list">${list
      .map(
        (t, i) => `<div class="todo-item ${t.level}" data-go="${escapeHtml(t.view)}">
        <span class="todo-no">${i + 1}</span>
        <div class="todo-body">
          <div class="todo-label">${escapeHtml(t.label)}</div>
          <div class="todo-hint">${escapeHtml(t.hint)}</div>
        </div>
        <span class="todo-go">去处理 ›</span>
      </div>`
      )
      .join("")}</div>`;
  $$("#todoCard .todo-item").forEach((el) => el.addEventListener("click", () => go(el.dataset.go)));
}

/** 当前研究项目：优先取还没走完的那个。 */
function activeProjectId() {
  const items = (state.dash && state.dash.projects && state.dash.projects.items) || [];
  const active = items.find((p) => !p.stage.complete) || items[0];
  return active ? active.project_id : null;
}

function bindProjectConfirm() {
  $$("#projList .ps-ok").forEach((el) =>
    el.addEventListener("click", async () => {
      await api(`/api/projects/${el.dataset.proj}/confirm`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stage: el.dataset.stage }),
      });
      toast("已确认这一步", 2600);
      await loadDashboard();
    })
  );
}

function renderProjects(pj) {
  if (!pj) return;
  const hint = $("#projHint");
  if (hint) hint.textContent = pj.count ? `共 ${pj.count} 个 · ${pj.active} 个进行中` : "";
  const box = $("#projList");
  if (!box) return;
  if (!pj.items.length) {
    box.innerHTML = `<div class="empty">还没有研究项目。去「论文」页跑一次流水线会自动建一个。</div>`;
    return;
  }
  // 概览只给「一眼看清」：每个项目一行进度 + 下一步，最多三个。
  // 七个阶段的完整状态在「项目」页，那里才是逐项确认的地方。
  const SHOW = 3;
  const shown = pj.items.slice(0, SHOW);
  box.innerHTML =
    shown
      .map((p) => {
        const st = p.stage;
        const pct = Math.round(st.progress * 100);
        const waiting = st.next_status === "pending" || st.next_status === "recheck";
        const act = st.complete
          ? ""
          : waiting
            ? `<button class="btn ghost small ps-ok" data-proj="${p.project_id}" data-stage="${st.next_key}">确认这一步</button>`
            : st.next_view
              ? `<button class="btn ghost small proj-go" data-go="${st.next_view}">继续</button>`
              : "";
        return `<div class="proj-card">
          <div class="proj-title">${escapeHtml(p.title)}<span class="rmeta">${escapeHtml(
            p.question || "（未填研究问题）"
          )}</span></div>
          <div class="proj-next">
            <i class="proj-bar"><b style="width:${pct}%"></b></i>
            <span class="pn-count">${st.done_count}/7</span>
            <span class="pn-text">${st.complete ? "七步都走完了" : `下一步：${escapeHtml(st.next || "—")}`}</span>
            ${act}
          </div>
          <div class="actions" style="margin-top:6px">
            <button class="btn primary small proj-open" data-proj="${p.project_id}">打开项目</button>
            <button class="btn ghost small proj-doc" data-proj="${p.project_id}">看档案</button>
          </div>
        </div>`;
      })
      .join("") +
    (pj.items.length > SHOW
      ? `<div class="proj-more"><button class="btn ghost small proj-all">还有 ${pj.items.length - SHOW} 个项目，去项目页 →</button></div>`
      : "");
  $$("#projList .proj-go").forEach((el) => el.addEventListener("click", () => go(el.dataset.go)));
  const all = $("#projList .proj-all");
  if (all) all.addEventListener("click", () => go("project"));
  $$("#projList .proj-open").forEach((el) =>
    el.addEventListener("click", () => {
      state.projectId = el.dataset.proj;
      go("project");
      loadProjectHome(el.dataset.proj);
    })
  );
  $$("#projList .proj-doc").forEach((el) =>
    el.addEventListener("click", () => {
      state.dossierPid = el.dataset.proj;
      go("paper");
      loadDossier(el.dataset.proj);
    })
  );
  bindProjectConfirm();
}

async function loadProjectOptions() {
  try {
    const list = await api("/api/projects");
    const sel = $("#pProject");
    if (!sel) return;
    sel.innerHTML =
      `<option value="__new__">自动新建项目</option>` +
      `<option value="">不关联</option>` +
      list.map((p) => `<option value="${p.project_id}">${escapeHtml(p.title)}</option>`).join("");
  } catch (e) {
    /* 忽略 */
  }
}

/* ================= 命令面板 ================= */
const cmdkState = { items: [], idx: 0, open: false };

function cmdkCommands() {
  return [
    { icon: "◎", label: "概览", desc: "进度 · 最近 · 快捷入口", run: () => go("dashboard") },
    { icon: "✎", label: "教学", desc: "概念 · 追问 · 诊断", run: () => go("tutor") },
    { icon: "▤", label: "数据", desc: "上传 · 体检 · 面板识别", run: () => go("data") },
    { icon: "∑", label: "计量", desc: "设定 · 估计 · 诊断", run: () => go("model") },
    { icon: "¶", label: "论文", desc: "设计 · 流水线 · 初稿", run: () => go("paper") },
    { icon: "◔", label: "档案", desc: "掌握度 · 误解记录", run: () => go("profile") },
    { icon: "＋", label: "载入示例数据", desc: "60 家公司 × 8 年平衡面板", run: () => $("#loadSampleBtn").click() },
    { icon: "↑", label: "上传数据文件", desc: "CSV / Excel / Stata", run: () => { go("data"); $("#fileInput").click(); } },
    { icon: "▶", label: "运行论文流水线", desc: "设计 → 估计 → 稳健性 → 初稿", run: () => { go("paper"); $("#pRunBtn").click(); } },
    { icon: "↓", label: "导出最近一篇论文", desc: "下载 Word 初稿", run: () => {
        const p = state.dash && state.dash.papers && state.dash.papers.items[0];
        if (p) window.open(`/api/papers/${p.paper_id}/docx`, "_blank");
        else toast("还没有论文初稿");
      } },
  ];
}

function fuzzyMatch(q, text) {
  if (!q) return { score: 1, idx: [] };
  const t = String(text).toLowerCase(), s = q.toLowerCase();
  let i = 0;
  const idx = [];
  for (let j = 0; j < t.length && i < s.length; j++) {
    if (t[j] === s[i]) { idx.push(j); i++; }
  }
  if (i < s.length) return null;
  return { score: 1 - idx[0] / Math.max(1, t.length), idx };
}

function markMatch(text, idx) {
  if (!idx || !idx.length) return escapeHtml(text);
  const set = new Set(idx);
  let out = "", open = false;
  for (let i = 0; i < text.length; i++) {
    const hit = set.has(i);
    if (hit && !open) { out += "<mark>"; open = true; }
    if (!hit && open) { out += "</mark>"; open = false; }
    out += escapeHtml(text[i]);
  }
  return open ? out + "</mark>" : out;
}

function cmdkRender(q) {
  const all = cmdkCommands();
  const scored = [];
  all.forEach((c) => {
    const m = fuzzyMatch(q, c.label);
    if (m) { scored.push({ c, m, rank: 2 }); return; }
    const d = fuzzyMatch(q, c.desc || "");
    if (d) scored.push({ c, m: { score: 0.4, idx: [] }, rank: 1 });
  });
  scored.sort((a, b) => b.rank - a.rank || b.m.score - a.m.score);
  cmdkState.items = scored.map((x) => x.c);
  if (cmdkState.idx >= cmdkState.items.length) cmdkState.idx = 0;

  if (!cmdkState.items.length) {
    $("#cmdkList").innerHTML = `<div class="cmdk-empty">没有匹配的命令</div>`;
    return;
  }
  $("#cmdkList").innerHTML = scored
    .map(
      (x, i) => `<div class="cmdk-item ${i === cmdkState.idx ? "sel" : ""}" data-i="${i}">
        <div class="ci">${x.c.icon}</div>
        <div><div class="cl">${markMatch(x.c.label, x.m.idx)}</div><div class="cd">${escapeHtml(x.c.desc || "")}</div></div>
      </div>`
    )
    .join("");
  $$("#cmdkList .cmdk-item").forEach((el) =>
    el.addEventListener("click", () => cmdkRun(Number(el.dataset.i)))
  );
}

function cmdkRun(i) {
  const cmd = cmdkState.items[i];
  if (!cmd) return;
  cmdkClose();
  setTimeout(() => cmd.run(), 60);
}

function cmdkOpen() {
  const el = $("#cmdk");
  if (!el) return;
  el.classList.remove("hidden");
  cmdkState.open = true;
  cmdkState.idx = 0;
  $("#cmdkInput").value = "";
  cmdkRender("");
  setTimeout(() => $("#cmdkInput").focus(), 20);
}

function cmdkClose() {
  const el = $("#cmdk");
  if (!el) return;
  el.classList.add("hidden");
  cmdkState.open = false;
}

$("#cmdkBtn").addEventListener("click", cmdkOpen);
$("#cmdk").addEventListener("click", (e) => { if (e.target.id === "cmdk") cmdkClose(); });
$("#cmdkInput").addEventListener("input", (e) => { cmdkState.idx = 0; cmdkRender(e.target.value.trim()); });
$("#cmdkInput").addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown") { e.preventDefault(); cmdkState.idx = Math.min(cmdkState.items.length - 1, cmdkState.idx + 1); cmdkRender($("#cmdkInput").value.trim()); }
  else if (e.key === "ArrowUp") { e.preventDefault(); cmdkState.idx = Math.max(0, cmdkState.idx - 1); cmdkRender($("#cmdkInput").value.trim()); }
  else if (e.key === "Enter") { e.preventDefault(); cmdkRun(cmdkState.idx); }
  else if (e.key === "Escape") { e.preventDefault(); cmdkClose(); }
});
document.addEventListener("keydown", (e) => {
  const mod = e.metaKey || e.ctrlKey;
  if (mod && e.key.toLowerCase() === "k") { e.preventDefault(); cmdkState.open ? cmdkClose() : cmdkOpen(); }
  else if (e.key === "Escape" && cmdkState.open) cmdkClose();
});


/* ================= 运行前预检查 ================= */
let _pcTimer = null;
function schedulePrecheck() {
  if (!state.dataset) return;
  clearTimeout(_pcTimer);
  _pcTimer = setTimeout(() => {
    const spec = currentSpec();
    if (!spec || !spec.x.length) return;
    runPrecheck(spec).then(renderPrecheck);
  }, 400);
}

async function runPrecheck(spec) {
  try {
    return await api("/api/analysis/precheck", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dataset_id: state.dataset, spec }),
    });
  } catch (e) {
    return null;
  }
}

function renderPrecheck(pc) {
  const order = { error: 0, warn: 1, info: 2 };
  const tagText = { error: "阻断", warn: "注意", info: "参考" };
  // 展示顺序固定下来，按钮才能用下标找回对应的条目
  const items = pc && pc.items && pc.items.length ? [...pc.items].sort((a, b) => order[a.severity] - order[b.severity]) : [];
  state.precheck = items.length ? { items, summary: pc.summary } : null;
  renderNextStep();

  const box = $("#precheckBox");
  if (!box) return;
  if (!items.length) {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }
  box.classList.remove("hidden");
  box.innerHTML =
    `<div class="pc-head ${pc.summary.blocked ? "bad" : pc.summary.warn ? "warn" : "ok"}">
      运行前检查 · ${escapeHtml(pc.summary.headline)}
    </div>` +
    items
      .map(
        (i, idx) => `<div class="pc-item ${i.severity}">
          <div class="pc-tag">${tagText[i.severity] || i.severity}</div>
          <div>
            <div class="pc-label">${escapeHtml(i.label)}</div>
            ${i.plain ? `<div class="pc-plain">${escapeHtml(i.plain)}</div>` : ""}
            <div class="pc-msg"><span class="pc-why">为什么</span>${escapeHtml(i.message)}</div>
            ${
              i.autofix
                ? `<button class="btn primary small pc-act" data-idx="${idx}">${escapeHtml(i.action || "自动修正")}</button>`
                : i.action
                ? `<div class="pc-fix"><span class="pc-why">建议</span>${escapeHtml(i.action)}</div>`
                : ""
            }
            ${i.fix && i.autofix ? `<div class="pc-more">其他处理方式：${escapeHtml(i.fix)}</div>` : i.fix ? `<div class="pc-fix"><span class="pc-why">建议</span>${escapeHtml(i.fix)}</div>` : ""}
          </div>
        </div>`
      )
      .join("");

  $$("#precheckBox .pc-act").forEach((el) =>
    el.addEventListener("click", () => applyPrecheckFix(Number(el.dataset.idx)))
  );
}

/** 只做一件事：把学生卡住的那条修掉，然后立刻重查。 */
function applyPrecheckFix(idx) {
  const item = state.precheck && state.precheck.items[idx];
  if (!item || !item.autofix) return;
  pushHistory(`修正：${item.action || item.label}`);
  const f = item.autofix;

  if (f.type === "drop_x") {
    const drop = new Set(f.vars || []);
    state.xPicked = new Set(
      $$("#xList input:checked")
        .map((i) => i.value)
        .filter((v) => !drop.has(v))
    );
    renderXList();
    toast(`已取消勾选 ${(f.vars || []).join("、")}`, 3200);
  } else if (f.type === "set_se") {
    $("#seSelect").value = f.se || "cluster";
    if (f.cluster && $("#clusterSelect")) $("#clusterSelect").value = f.cluster;
    syncModelUI();
    toast("已改用聚类标准误", 3200);
  }
  schedulePrecheck();
  renderNextStep();
}

/* ================= 下一步引导 ================= */
/** 把六个模块串成一条任务链：当前该做什么，一眼能看到 */
/**
 * 全局上下文条：我在哪 / 现在做什么 / 做完去哪。
 *
 * 学生切过几次数据集之后会忘记自己在分析哪一份，所以「项目 · 数据 · 结构」
 * 要一直看得见；「下一步」要能点，不要让他自己找入口。
 */
function renderNextStep() {
  const box = $("#nextStep");
  if (!box) return;
  box.classList.remove("hidden");

  // 有项目就以项目为准（七个阶段，服务端算状态）；没有项目才退回本地的粗粒度判断。
  // 两套逻辑不能同时显示，否则学生会看到两条互相矛盾的「下一步」。
  const home = state.home;
  const stages = home && home.stages ? home.stages : null;

  const steps = stages
    ? stages.map((st) => ({ label: st.label, done: st.status === "student", go: st.view, status: st.status }))
    : [
        { label: "载入数据", done: !!state.dataset, go: "data" },
        { label: "确认数据结构", done: !!state.el, go: "model" },
        { label: "选定变量", done: !!(selectedX().length && $("#ySelect") && $("#ySelect").value), go: "model" },
        { label: "看预检查", done: !!(state.precheck && !state.precheck.summary.blocked), go: "model" },
        { label: "运行估计", done: !!state.run, go: "model" },
        { label: "解读结果", done: !!state.critiqueDone, go: "tutor" },
      ];
  const cur = steps.findIndex((s) => !s.done);

  const ctx = [];
  ctx.push(home ? `项目「${home.project.title}」` : "未建研究项目");
  const bound = home && home.dataset && home.dataset.id;
  if (bound) {
    const p = state.dataset === bound && state.profile ? state.profile.panel : null;
    const differs = state.dataset && state.dataset !== bound;
    ctx.push(
      `数据 ${home.dataset.name}${p ? ` · 面板 ${p.n_entities}×${p.n_periods}` : ""}${differs ? "（正在看另一份）" : ""}`
    );
  } else if (home) {
    // 有项目但项目里还没有数据：别把全局随便一份说成「当前数据」
    ctx.push("项目还没有数据");
  } else if (state.profile) {
    ctx.push(`数据 ${state.profile.filename}`);
  } else {
    ctx.push("未载入数据");
  }
  if (state.el && state.el.structure) ctx.push(`结构 ${STRUCT_LABEL[state.el.structure] || state.el.structure}`);

  const chain = steps
    .map(
      (s, i) =>
        `<button class="ns-step ${s.done ? "done" : ""} ${i === cur ? "cur" : ""}" data-go="${s.go}" title="${
          s.status ? STATUS_TEXT[s.status] || "" : ""
        }">${s.label}</button>`
    )
    .join("");

  const next = cur === -1 ? "整条流程已经走完" : `下一步：${steps[cur].label}`;
  const after =
    home && home.stage && home.stage.next_hint
      ? home.stage.next_hint
      : cur > -1 && steps[cur + 1]
      ? `完成后进入「${steps[cur + 1].label}」`
      : "";

  const last = state.history[state.history.length - 1];
  box.innerHTML = `<div class="ns-ctx">${ctx.map((c) => `<span>${escapeHtml(c)}</span>`).join("")}</div>
    <div class="ns-row">
      <span class="ns-title">${escapeHtml(next)}</span>
      ${after ? `<span class="ns-hint">${escapeHtml(after)}</span>` : ""}
      ${
        last
          ? `<button class="ns-undo" id="nsUndo" title="撤销：${escapeHtml(last.label)}">↶ 撤销${
              state.history.length > 1 ? `（${state.history.length}）` : ""
            }</button>`
          : ""
      }
      <span class="ns-chain">${chain}</span>
    </div>`;
  $$("#nextStep .ns-step").forEach((el) => el.addEventListener("click", () => go(el.dataset.go)));
  const ub = $("#nsUndo");
  if (ub) ub.addEventListener("click", undo);
}

/* 新建项目：按钮和表单一直在 DOM 里，绑一次就够，不依赖有没有项目 */
$("#projNewBtn").addEventListener("click", () =>
  openProjectForm($("#projNewForm").classList.contains("hidden"))
);
// 概览页那个「＋ 新建项目」也绑一次；以前写在 renderProjects 里，
// 每次重渲染都重复绑，点一下会弹好几遍
$$(".js-proj-new").forEach((el) =>
  el.addEventListener("click", async () => {
    go("project");
    await openProjectForm(true);
  })
);
$("#pnCancel").addEventListener("click", () => openProjectForm(false));
$("#pnSubmit").addEventListener("click", createProject);
$("#pnTitle").addEventListener("keydown", (e) => {
  if (e.key === "Enter") createProject();
});

/* ================= 项目主页 ================= */
const STATUS_TEXT = {
  todo: "还没开始",
  pending: "系统已完成 · 等你确认",
  recheck: "产物变了 · 需要重新检查",
  student: "你已确认",
};

/* ---------------- 新建项目 ---------------- */
async function openProjectForm(show = true) {
  const form = $("#projNewForm");
  if (!form) return;
  form.classList.toggle("hidden", !show);
  if (!show) return;
  // 数据下拉每次都重取：刚上传的文件要能立刻选
  try {
    const rows = await api("/api/datasets");
    $("#pnDataset").innerHTML =
      `<option value="">先不绑定</option>` +
      rows
        .map(
          (r) =>
            `<option value="${r.dataset_id}" ${r.dataset_id === state.dataset ? "selected" : ""}>${escapeHtml(
              r.display_name
            )} · ${r.n_rows} 行</option>`
        )
        .join("");
  } catch (e) {
    /* 取不到就只留「先不绑定」 */
  }
  $("#pnTitle").focus();
}

async function createProject() {
  const title = ($("#pnTitle").value || "").trim();
  if (!title) return toast("先给项目起个名字");
  const body = {
    title,
    question: ($("#pnQuestion").value || "").trim(),
    dataset_id: $("#pnDataset").value || null,
  };
  try {
    const p = await api("/api/projects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    state.projectId = p.project_id;
    state.home = null;
    $("#pnTitle").value = "";
    $("#pnQuestion").value = "";
    await openProjectForm(false);
    toast(`已创建「${p.title}」`, 3000);
    await loadDashboard();
    if (state.pendingReturn === "data") {
      state.pendingReturn = "";
      go("data");
      await enterDataPage();
    } else {
      await loadProjectHome(p.project_id);
    }
  } catch (e) {
    toast(`创建失败：${e.message}`, 4000);
  }
}

/** 只刷新上下文，不重建整页——改完设定后「下一步」要立刻跟上。 */
async function refreshHome() {
  if (!state.projectId) return;
  try {
    state.home = await api(`/api/projects/${state.projectId}/home`);
    renderNextStep();
    if (currentView() === "project") {
      $("#projHome").innerHTML = renderProjectHome(state.home);
      bindProjectHome();
    }
    // 数据页的主任务条要跟着更新：否则「项目用的是哪份数据」永远慢一拍
    if (currentView() === "data") renderDataTask();
  } catch (e) {
    /* 项目可能已被删除，忽略 */
  }
}

function bindProjectHome() {
  const id = state.projectId;
  $$("#projHome .pj-go").forEach((el) => el.addEventListener("click", () => go(el.dataset.go)));
  $$("#projHome .pj-ok").forEach((el) =>
    el.addEventListener("click", async () => {
      await api(`/api/projects/${id}/confirm`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stage: el.dataset.stage }),
      });
      toast("已确认这一步", 2400);
      await loadProjectHome(id);
      await loadDashboard();
    })
  );
}

async function loadProjectHome(pid) {
  const box = $("#projHome");
  const sel = $("#projHomeSel");
  if (!box) return;
  try {
    const list = await api("/api/projects");
    if (!list.length) {
      box.innerHTML = `<div class="empty">还没有研究项目。在概览页新建一个，或跑一次论文流水线。</div>`;
      if (sel) sel.innerHTML = "";
      $("#projRepro").classList.add("hidden");
      return;
    }
    const id = pid || state.projectId || list[0].project_id;
    state.projectId = id;
    if (sel) {
      sel.innerHTML = list
        .map(
          (p) =>
            `<option value="${p.project_id}" ${p.project_id === id ? "selected" : ""}>${escapeHtml(
              p.title
            )} · ${Math.round(p.stage.progress * 100)}%</option>`
        )
        .join("");
      sel.onchange = () => loadProjectHome(sel.value);
    }

    const h = await api(`/api/projects/${id}/home`);
    state.home = h;
    box.innerHTML = renderProjectHome(h);
    renderNextStep();
    bindProjectHome();

    const rb = $("#projRepro");
    rb.classList.remove("hidden");
    $("#reproBtn").onclick = () => {
      window.location = `/api/projects/${id}/reproduce`;
    };
  } catch (e) {
    box.innerHTML = `<div class="empty">读取失败：${escapeHtml(e.message)}</div>`;
  }
}

/** 一屏回答：每步做了什么决定、还差什么、下一步去哪。 */
function renderProjectHome(h) {
  const st = h.stage;
  const ds = h.dataset;
  const pct = Math.round((st.progress || 0) * 100);

  const dsLine = !ds.id
    ? `<div class="pj-dataset empty-line">还没有选定数据版本</div>`
    : ds.exists === false
    ? `<div class="pj-dataset empty-line">项目绑定的数据集 <code>${escapeHtml(
        ds.id
      )}</code> 已不在列表里（可能被归档或删除），需要重新选一份</div>`
    : `<div class="pj-dataset">
        <span class="pj-ds-name">${escapeHtml(ds.name)}</span>
        <span class="pj-ds-meta">${ds.rows} 行 × ${ds.cols} 列${
        ds.sources && ds.sources.length ? ` · 由 ${ds.sources.length} 份数据合并` : ""
      }</span>
      </div>`;

  const rows = h.stages
    .map((s) => {
      const decisions = (s.decisions || [])
        .map(
          (d) =>
            `<div class="pj-decision"><span class="pj-when">${escapeHtml(String(d.at).slice(5, 16).replace("T", " "))}</span>${
              escapeHtml(d.title)
            }${d.detail ? `：${escapeHtml(d.detail)}` : ""}</div>`
        )
        .join("");
      const issues = (s.issues || [])
        .map((i) => `<div class="pj-issue ${i.severity}">${escapeHtml(i.label)}</div>`)
        .join("");
      const canConfirm = s.status === "pending" || s.status === "recheck";
      return `<div class="pj-row ${s.status}">
        <div class="pj-no">${s.index}</div>
        <div class="pj-body">
          <div class="pj-line">
            <span class="pj-name">${escapeHtml(s.label)}</span>
            <span class="pj-badge ${s.status}">${escapeHtml(s.status_label)}</span>
            ${s.after ? `<span class="pj-after">完成后进入「${escapeHtml(s.after)}」</span>` : ""}
          </div>
          <div class="pj-hint">${escapeHtml(s.hint)}</div>
          ${decisions}
          ${issues}
        </div>
        <div class="pj-acts">
          <button class="btn ghost small pj-go" data-go="${s.view}">${escapeHtml(s.action)}</button>
          ${canConfirm ? `<button class="btn primary small pj-ok" data-stage="${s.key}">确认</button>` : ""}
        </div>
      </div>`;
    })
    .join("");

  return `<div class="pj-head">
      <div>
        <div class="pj-title">${escapeHtml(h.project.title)}</div>
        <div class="pj-question">${escapeHtml(h.project.question || "（未填研究问题）")}</div>
      </div>
      <div class="pj-progress">
        <div class="pj-pct">${pct}%</div>
        <div class="pj-bar"><i style="width:${pct}%"></i></div>
        <div class="pj-pct-label">${st.done_count}/${h.stages.length} 步已确认</div>
      </div>
    </div>
    ${dsLine}
    ${st.complete ? `<div class="pj-done">七个阶段都确认过了。可以去下载复现包。</div>` : ""}
    <div class="pj-stages">${rows}</div>`;
}

/* ================= 失败诊断 ================= */
/** 一次失败要回答四件事：发生了什么 / 为什么 / 怎么修 / 改完再查 */
function renderDiagnosis(rec) {
  const d = rec.diagnosis || {
    what: "估计没有完成",
    why: "后端没有给出结构化原因",
    fixes: ["把原始报错发给我"],
    raw: rec.error || "",
  };
  return `<div class="diag-card">
    <div class="diag-head bad">估计失败 · 有具体原因，可以修</div>
    <div class="diag-step"><b>发生了什么</b><p>${escapeHtml(d.what)}</p></div>
    <div class="diag-step"><b>为什么</b><p>${escapeHtml(d.why)}</p></div>
    <div class="diag-step"><b>怎么修</b><ol>${d.fixes.map((f) => `<li>${escapeHtml(f)}</li>`).join("")}</ol></div>
    <div class="diag-step"><b>改完之后</b><p>回到上面的设定重新点「运行估计」——预检查会跟着重跑一遍。</p></div>
    ${d.raw ? `<details class="diag-raw"><summary>原始报错</summary><pre class="code-block">${escapeHtml(d.raw)}</pre></details>` : ""}
  </div>`;
}

/* ================= 变量体检 ================= */
async function loadDataAudit(id) {
  try {
    const a = await api(`/api/datasets/${id}/audit`);
    renderDataAudit(a);
  } catch (e) {
    $("#auditBody").innerHTML = `<div class="empty">体检失败：${escapeHtml(e.message)}</div>`;
  }
}

function fmt(x, d = 3) {
  if (x === null || x === undefined || x === "") return "—";
  const n = Number(x);
  return Number.isFinite(n) ? n.toFixed(d) : String(x);
}

/** 一行小条：把比例画出来，比只给数字更容易看出「这个变量有没有信息量」。 */
function barCell(pct, cls) {
  const w = Math.max(0, Math.min(100, (pct || 0) * 100));
  return `<span class="mini-bar"><i class="${cls || ""}" style="width:${w.toFixed(1)}%"></i></span>`;
}

/** 组内 / 组间各占多少：左边深色是组内，右边浅色是组间。 */
function splitBar(share) {
  const w = Math.max(0, Math.min(1, share || 0)) * 100;
  return `<span class="split-bar"><i style="width:${w.toFixed(1)}%"></i><b style="width:${(100 - w).toFixed(1)}%"></b></span>`;
}

function renderDataAudit(a) {
  const p = a.panel;
  const panelHtml =
    p && p.ok
      ? `<div class="meta-grid" style="margin-bottom:14px">
          <div class="meta-box"><div class="k">个体 × 时期</div><div class="v">${p.n_entities} × ${p.n_periods}</div></div>
          <div class="meta-box"><div class="k">面板完整度</div><div class="v">${(p.fill_rate * 100).toFixed(1)}%</div></div>
          <div class="meta-box"><div class="k">每单位期数</div><div class="v">${p.obs_per_entity.min}–${p.obs_per_entity.max}</div></div>
          <div class="meta-box"><div class="k">重复个体-时间</div><div class="v">${p.duplicated_pairs}</div></div>
        </div>`
      : "";

  const rows = (a.variables || [])
    .map((v) => {
      const share = v.within_share;
      const shareCls = v.constant_within ? "bad" : share != null && share < 0.1 ? "warn" : "";
      // 只给数字不够：要说明「这在固定效应里意味着什么」
      const shareTxt =
        share == null
          ? "—"
          : v.constant_within
          ? "0% · 会被吸收"
          : share < 0.1
          ? `${(share * 100).toFixed(0)}% · 信息主要在个体之间`
          : `${(share * 100).toFixed(0)}%`;
      return `<tr>
        <td class="coef-name">${escapeHtml(v.name)}</td>
        <td class="num">${v.n}</td>
        <td class="num">${
          v.missing_rate != null
            ? barCell(v.missing_rate, v.missing_rate > 0.3 ? "bad" : v.missing_rate > 0.1 ? "warn" : "") +
              (v.missing_rate * 100).toFixed(1) +
              "%"
            : "—"
        }</td>
        <td class="num">${fmt(v.mean)}</td>
        <td class="num">${fmt(v.sd)}</td>
        <td class="num">${fmt(v.within_sd)}</td>
        <td class="num">${fmt(v.between_sd)}</td>
        <td class="num">${share != null ? splitBar(share) : ""}<span class="${shareCls}">${shareTxt}</span></td>
        <td class="num">${fmt(v.skew, 2)}</td>
      </tr>`;
    })
    .join("");

  const issueHtml = (a.issues || []).length
    ? `<ul class="warn-list" style="margin-top:14px">${a.issues
        .slice(0, 8)
        .map((i) => `<li class="${i.level === "info" ? "ok" : ""}"><b>${escapeHtml(i.var)}</b>：${escapeHtml(i.text)}</li>`)
        .join("")}</ul>`
    : "";

  $("#auditBody").innerHTML =
    panelHtml +
    `<div class="table-scroll"><table>
      <thead><tr><th>变量</th><th class="num">N</th><th class="num">缺失</th><th class="num">均值</th>
      <th class="num">标准差</th><th class="num">组内 SD</th><th class="num">组间 SD</th>
      <th class="num">组内占比</th><th class="num">偏度</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
     <p class="hint" style="margin-top:10px">组内占比 = 组内方差 / 总方差。占比很低说明该变量的信息主要来自个体之间的差异，个体固定效应下几乎用不上；为 0 则会被完全吸收。</p>` +
    issueHtml;
}


/* ================= 数据结构判定与模型适用性 ================= */
const STRUCT_LABEL = {
  panel: "面板数据",
  cross_section: "横截面数据",
  time_series: "时间序列",
  text: "文本语料",
  unknown: "结构不明",
};

async function loadEligibility(id) {
  try {
    state.el = await api(`/api/datasets/${id}/eligibility`);
    applyEligibility(state.el);
    renderDataTask();
  } catch (e) {
    /* 判定失败不阻塞主流程 */
  }
}

const MODEL_STATUS = {
  recommended: ["推荐基准", "rec"],
  runnable: ["可以运行", "run"],
  assumption: ["需额外假设", "asm"],
  avoid: ["不建议使用", "no"],
};

function modelHintFor(model) {
  const m = state.el && state.el.models.find((x) => x.model === model);
  if (!m) return "";
  const [label, cls] = MODEL_STATUS[m.status] || MODEL_STATUS.runnable;
  return `<span class="mh-tag ${cls}">${label}</span>${escapeHtml(m.reason)}`;
}

function applyEligibility(el) {
  const sel = $("#modelSelect");
  const byModel = {};
  el.models.forEach((m) => (byModel[m.model] = m));

  Array.from(sel.options).forEach((o) => {
    const m = byModel[o.value];
    const ok = m ? m.allowed : true;
    o.disabled = !ok;
    o.textContent = `${m ? m.label : o.value}${
      !ok ? "（不适用）" : m && m.status === "recommended" ? "（推荐基准）" : ""
    }`;
    o.title = m ? m.reason : "";
  });
  if (byModel[sel.value] && !byModel[sel.value].allowed) {
    const first = el.models.find((m) => m.allowed);
    if (first) sel.value = first.model;
  }

  const fill = (node, cands, emptyText) => {
    if (!cands || !cands.length) {
      node.innerHTML = `<option value="">${emptyText}</option>`;
      node.disabled = true;
      return;
    }
    node.disabled = false;
    node.innerHTML = cands
      .map((c) => `<option value="${c.name}">${c.name}（${c.n_unique} 个取值）</option>`)
      .join("");
  };
  fill($("#entitySelect"), el.entity_candidates, "未识别到个体标识");
  fill($("#timeSelect"), el.time_candidates, "未识别到时间标识");
  fill($("#clusterSelect"), el.entity_candidates, "未识别到聚类变量");

  const box = $("#eligBox");
  box.classList.remove("hidden");
  const rows = el.models
    .map((m) => {
      const [label, cls] = MODEL_STATUS[m.status] || MODEL_STATUS.runnable;
      return `<div class="elig-model ${cls}">
        <span class="em-state">${label}</span>
        <b>${escapeHtml(m.label)}</b>
        <i>${escapeHtml(m.reason)}</i>
      </div>`;
    })
    .join("");
  box.innerHTML =
    `<div class="elig-head">
      <span class="elig-tag">${STRUCT_LABEL[el.structure] || el.structure}</span>
      <span class="elig-sub">${el.n_rows} 行 × ${el.n_cols} 列 · 数值变量 ${el.numeric_count} 个</span>
      <span class="elig-legend">「可以运行」不等于「推荐」：需额外假设的模型要在文中交代代价</span>
    </div>
    <p class="elig-reason">${escapeHtml(el.structure_reason)}</p>
    <div class="elig-models">${rows}</div>
    ${el.advice && el.advice.length ? `<ul class="elig-advice">${el.advice.map((a) => `<li>${escapeHtml(a)}</li>`).join("")}</ul>` : ""}`;

  const anyAllowed = el.models.some((m) => m.allowed);
  if (!anyAllowed) {
    sel.innerHTML = `<option value="">当前数据没有可用模型</option>`;
    sel.disabled = true;
  } else {
    sel.disabled = false;
  }
  const runBtn = $("#runBtn");
  runBtn.disabled = !anyAllowed;
  runBtn.title = anyAllowed ? "" : "当前数据不满足任何回归模型的条件";
  syncModelUI();
  renderXList();
}


/* ================= 练习闭环 ================= */
const pq = { problem: null, answer: "", submitted: false };

async function loadPractice(concept) {
  try {
    const qs = concept ? `?concept=${encodeURIComponent(concept)}` : "";
    const n = await api(`/api/practice/next${qs}`);
    if (!n.problem) {
      $("#pqStem").innerHTML = `<div class="empty">${escapeHtml(n.reason || "没有可用的题目")}</div>`;
      return;
    }
    pq.problem = n.problem;
    pq.answer = "";
    pq.submitted = false;
    $("#pqReason").textContent = n.reason || "";
    $("#pqResult").classList.add("hidden");
    renderProblem(n);
    await refreshPracticeSide(n.concept.key);
  } catch (e) {
    $("#pqStem").innerHTML = `<div class="empty">加载失败：${escapeHtml(e.message)}</div>`;
  }
}

function renderProblem(n) {
  const p = n.problem;
  $("#pqConceptName").textContent = n.concept ? n.concept.name : "";
  $("#pqHead").innerHTML = `
    <span class="pq-chip">${escapeHtml(p.concept_name)}</span>
    <span class="pq-chip dim">${escapeHtml(p.dimension_label)}</span>
    <span class="pq-chip">难度 ${"●".repeat(p.difficulty)}${"○".repeat(3 - p.difficulty)}</span>
    ${n.is_review ? `<span class="pq-chip">复习</span>` : ""}`;
  $("#pqStem").textContent = p.stem;

  const box = $("#pqAnswer");
  if (p.kind === "choice") {
    box.innerHTML = p.options
      .map(
        (o, i) => `<label class="pq-opt" data-ltr="${"ABCD"[i]}">
          <input type="radio" name="pq" value="${"ABCD"[i]}" />
          <span>${escapeHtml(o)}</span>
        </label>`
      )
      .join("");
    $$("#pqAnswer .pq-opt").forEach((el) => {
      el.addEventListener("click", () => {
        $$("#pqAnswer .pq-opt").forEach((x) => x.classList.remove("sel"));
        el.classList.add("sel");
        pq.answer = el.dataset.ltr;
      });
    });
  } else if (p.kind === "numeric") {
    box.innerHTML = `<input class="pq-input" id="pqNum" type="text" inputmode="decimal" placeholder="直接填数字，例如 0.5 或 -1" />`;
    $("#pqNum").addEventListener("input", (e) => (pq.answer = e.target.value));
  } else {
    box.innerHTML = `<textarea class="pq-input" id="pqText" rows="5" placeholder="写出你的推理过程，不用只写结论"></textarea>`;
    $("#pqText").addEventListener("input", (e) => (pq.answer = e.target.value));
  }
  $("#pqSubmitBtn").disabled = false;
  $("#pqSubmitBtn").textContent = "提交";
}

async function submitPractice() {
  if (!pq.problem || pq.submitted) return;
  if (!pq.answer.trim()) return toast("先作答再提交");
  const btn = $("#pqSubmitBtn");
  btn.disabled = true;
  try {
    const r = await api("/api/practice/submit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ problem_id: pq.problem.id, answer: pq.answer }),
    });
    if (!r.ok) return toast(r.error || "提交失败");
    pq.submitted = true;
    renderPracticeResult(r);
    await refreshPracticeSide(r.concept);
    await loadBank(r.concept);
  } catch (e) {
    toast("提交失败：" + e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "已提交";
  }
}

function renderPracticeResult(r) {
  const box = $("#pqResult");
  box.classList.remove("hidden");
  const cls = r.correct === true ? "ok" : r.correct === false ? "no" : "mid";
  box.innerHTML = `
    <div class="pq-verdict ${cls}">${escapeHtml(r.verdict)} · 掌握度 ${(r.mastery_after * 100).toFixed(0)}%</div>
    <div class="pq-feedback">${escapeHtml(r.feedback)}</div>
    ${
      r.misconception
        ? `<div class="pq-mis"><b>命中的误解：${escapeHtml(r.misconception.title)}</b><br/>
           你倾向于认为：${escapeHtml(r.misconception.belief)}<br/>
           问题在于：${escapeHtml(r.misconception.why_wrong)}</div>`
        : ""
    }
    ${
      r.followup
        ? `<div class="followup">
            <div class="followup-head">换一个情境再判断一次</div>
            <div class="followup-stem">${escapeHtml(r.followup.stem)}…</div>
            <button class="btn primary small" id="pqFollowBtn">做这道新题</button>
          </div>`
        : ""
    }
    <div class="actions" style="margin-top:12px">
      <button class="btn ghost small" id="pqRemedyBtn">让助教讲这一步</button>
      <span class="hint">带着这道题的维度和误解回到讲解</span>
    </div>`;
  const btn = $("#pqRemedyBtn");
  if (btn) btn.addEventListener("click", () => sendRemedy(r));
  const fb = $("#pqFollowBtn");
  if (fb) fb.addEventListener("click", () => loadProblemById(r.followup.id));
}

/** 练习答错 → 带着上下文回到教学页，讲解是定制的而不是从头讲一遍 */
async function sendRemedy(r) {
  go("tutor");
  addMessage("user", `<p>（从练习回到讲解：${escapeHtml(r.dimension_label)}）</p>`);
  const typing = addMessage("assistant", `<div class="typing">助教正在组织讲解…</div>`);
  try {
    const res = await api("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: "",
        remedy: {
          concept: r.concept,
          dimension: r.dimension,
          misconception: (r.misconception || {}).key || "",
        },
      }),
    });
    const body = typing.querySelector(".msg-body");
    body.innerHTML =
      md(res.answer) +
      (res.probe ? `<div class="probe"><b>再确认一下</b><br/>${escapeHtml(res.probe)}</div>` : "") +
      `<div class="tag-row"><span class="tag">来自练习</span><span class="tag src">${escapeHtml(r.dimension_label)}</span></div>`;
  } catch (e) {
    typing.querySelector(".msg-body").innerHTML = `<p>出错了：${escapeHtml(e.message)}</p>`;
  }
}

async function refreshPracticeSide(concept) {
  try {
    const prof = await api("/api/practice/profile");
    const topic = prof.topics.find((t) => t.topic === concept);
    const dims = topic && Object.keys(topic.dimensions).length
      ? Object.entries(topic.dimensions).map(([k, v]) => ({ key: k, ...v }))
      : null;

    const order = ["conceptual", "mathematical", "application", "judgment"];
    const hints = { conceptual: "这个量在说什么", mathematical: "算不算得对", application: "该选哪个模型", judgment: "结论能不能这么说" };
    $("#pqDims").innerHTML = order
      .map((d) => {
        const row = dims && dims.find((x) => x.key === d);
        const score = row ? row.score : null;
        const pct = score == null ? 0 : Math.round(score * 100);
        return `<div class="dim-row">
          <div class="dim-top"><span>${escapeHtml(row ? row.label : { conceptual: "概念理解", mathematical: "数学理解", application: "模型应用", judgment: "研究判断" }[d])}</span>
          <span>${score == null ? "未测" : pct + "%"}</span></div>
          <div class="dim-track"><div class="dim-fill ${score != null && score < 0.45 ? "low" : ""}" style="width:${pct}%"></div></div>
          <div class="dim-hint">${hints[d]}</div>
        </div>`;
      })
      .join("");

    $("#pqDueHint").textContent = prof.due.length ? `${prof.due.length} 项` : "";
    $("#pqDue").innerHTML = prof.due.length
      ? prof.due
          .map(
            (d) => `<div class="due-item"><span class="dn">${escapeHtml(d.name)} · ${escapeHtml(d.dimension_label)}</span>
              <span class="dd">${d.overdue_days > 0 ? `逾期 ${d.overdue_days} 天` : "今天"}</span></div>`
          )
          .join("")
      : `<div class="empty">没有到期的复习。</div>`;

    setBadge(document.querySelector('.nav-badge[data-badge="due"]'), prof.due.length);
  } catch (e) {
    /* 忽略 */
  }
}

async function loadPracticeConcepts() {
  try {
    const list = await api("/api/concepts");
    $("#pqConcept").innerHTML =
      `<option value="">自动选题</option>` +
      list.map((c) => `<option value="${c.key}">${c.name}</option>`).join("");
  } catch (e) {
    /* 忽略 */
  }
}

$("#pqSubmitBtn").addEventListener("click", submitPractice);
$("#pqNextBtn").addEventListener("click", () => nextInConcept());
$("#pqConcept").addEventListener("change", (e) => loadPractice(e.target.value || null));
loadPracticeConcepts();

/* ---------- 换一题：优先留在当前知识点 ---------- */
async function nextInConcept() {
  const picked = $("#pqConcept").value;
  const key = picked || (pq.problem ? pq.problem.concept : "");
  if (!key) return loadPractice();
  const cur = pq.problem ? pq.problem.id : "";
  try {
    const n = await api(
      `/api/practice/next?concept=${encodeURIComponent(key)}&stay=1&exclude=${encodeURIComponent(cur)}`
    );
    if (n.exhausted) {
      toast(n.reason || "这个知识点的题做完了");
      return loadPractice();
    }
    pq.problem = n.problem;
    pq.answer = "";
    pq.submitted = false;
    $("#pqReason").textContent = n.reason || "";
    $("#pqResult").classList.add("hidden");
    renderProblem(n);
    await refreshPracticeSide(n.concept.key);
    await loadBank(n.concept.key);
  } catch (e) {
    toast("换题失败：" + e.message);
  }
}

/* ---------- 题库浏览 ---------- */
let bankData = null;

async function loadBank(focus) {
  try {
    bankData = await api("/api/practice/bank");
    const key = focus || (pq.problem ? pq.problem.concept : bankData.focus);
    $("#bankHint").textContent = `${bankData.stats.total} 道题 · ${bankData.concepts.length} 个知识点`;
    renderBankTabs(key);
    renderBankList(key);
  } catch (e) {
    $("#bankList").innerHTML = `<div class="empty">题库加载失败：${escapeHtml(e.message)}</div>`;
  }
}

function renderBankTabs(focus) {
  $("#bankTabs").innerHTML = bankData.concepts
    .map((c) => {
      const cls = c.key === focus ? "sel" : "";
      const full = c.done >= c.total ? " full" : "";
      const pct = c.total ? Math.round((c.done / c.total) * 100) : 0;
      return `<button class="bank-tab ${cls}${full}" data-key="${c.key}" title="${escapeHtml(c.name)} ${c.done}/${c.total}">
        <span class="bt-name">${escapeHtml(c.name)}</span>
        <i class="bt-bar"><b style="width:${pct}%"></b></i></button>`;
    })
    .join("");
  $$("#bankTabs .bank-tab").forEach((el) =>
    el.addEventListener("click", () => {
      renderBankTabs(el.dataset.key);
      renderBankList(el.dataset.key);
    })
  );
}

function renderBankList(key) {
  const c = bankData.concepts.find((x) => x.key === key);
  if (!c) return;
  const order = ["conceptual", "mathematical", "application", "judgment"];
  const groups = order
    .map((d) => {
      const rows = c.problems.filter((p) => p.dimension === d);
      if (!rows.length) return "";
      const items = rows
        .map(
          (p) => `<div class="bank-item ${p.done ? "done" : ""}" data-id="${p.id}">
            <span class="bi-stem">${escapeHtml(p.stem)}</span>
            <span class="bi-kind">${p.kind === "choice" ? "选择" : p.kind === "numeric" ? "数值" : "简答"} · 难度${p.difficulty}</span>
            <span class="bi-mark">${p.done ? "已做" : ""}</span>
          </div>`
        )
        .join("");
      return `<div class="bank-group"><div class="bank-group-head">${escapeHtml(
        bankData.dimensions.find((x) => x.key === d).label
      )}<span>${bankData.dimensions.find((x) => x.key === d).hint}</span></div>${items}</div>`;
    })
    .join("");
  // 数字只在这里出现一次：上面那一排标签只用细线表示完成度
  const pct = c.total ? Math.round((c.done / c.total) * 100) : 0;
  // 能力边界：知识库里有这个知识点，不等于系统能真的算。
  // 不写清楚，学生问「帮我跑个 PSM」时会以为系统会做。
  const runNote = {
    diagnose: "这一项不单独估计，是模型跑完后的自动诊断项。",
    explain: "这个知识点目前只有讲解和练习题，系统还不会真的跑。",
    unsupported: "按课程要求不实现，只讲原理。",
  }[c.runnable] || "";
  const head = `<div class="bank-focus">
    <span class="bf-name">${escapeHtml(c.name)}</span>
    ${c.runnable_label ? `<span class="bf-run ${c.runnable}">${escapeHtml(c.runnable_label)}</span>` : ""}
    <span class="bf-count">已做 ${c.done} / ${c.total}</span>
    <i class="bf-bar"><b style="width:${pct}%"></b></i>
  </div>${runNote ? `<div class="bank-run-note">${runNote}</div>` : ""}`;
  $("#bankList").innerHTML = head + (groups || `<div class="empty">这个知识点还没有题目。</div>`);

  $$("#bankList .bank-item").forEach((el) =>
    el.addEventListener("click", () => loadProblemById(el.dataset.id))
  );
}

async function loadProblemById(id) {
  try {
    const n = await api(`/api/practice/one?problem_id=${encodeURIComponent(id)}`);
    pq.problem = n.problem;
    pq.answer = "";
    pq.submitted = false;
    $("#pqReason").textContent = n.reason || "";
    $("#pqResult").classList.add("hidden");
    renderProblem(n);
    $("#pqConcept").value = n.concept.key;
    await refreshPracticeSide(n.concept.key);
    $("#view-practice").scrollTop = 0;
  } catch (e) {
    toast("加载题目失败：" + e.message);
  }
}

init();
