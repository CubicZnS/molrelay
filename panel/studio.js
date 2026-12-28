"use strict";

// Two-pane workspace. The legacy task-detail dialog becomes the right pane,
// so selecting another task never requires closing a modal.
const studioRoot = $("#studio");
const studioTaskView = $("#studioTaskView");
const studioPlanView = $("#studioPlanView");
const structureDialog = $("#structureDialog");
const legacyTaskDialog = $("#taskDialog");
while (legacyTaskDialog.firstChild) studioTaskView.append(legacyTaskDialog.firstChild);
legacyTaskDialog.remove();
const legacyInsightDialog = $("#insight");
while (legacyInsightDialog.firstChild) $("#studioInsight").append(legacyInsightDialog.firstChild);
legacyInsightDialog.remove();
// The old task dialog becomes the collapsed "task details" fold of the result discussion.
const taskDetailFold = document.createElement("details");
taskDetailFold.id = "insightTaskDetails";
taskDetailFold.className = "insight-task-details";
const taskDetailSummary = element("summary", t("任务详情 · 参数 · 下载"));
taskDetailSummary.dataset.i18n = "任务详情 · 参数 · 下载";
taskDetailFold.append(taskDetailSummary);
const taskDetailFoldBody = document.createElement("div");
taskDetailFoldBody.id = "insightTaskDetailsBody";
while (studioTaskView.firstChild) taskDetailFoldBody.append(studioTaskView.firstChild);
taskDetailFold.append(taskDetailFoldBody);
$("#insightSidebarBody").append($("#insightBatchBox"), taskDetailFold);
for (const selector of [".insight-table-wrap", "#insightSaved", "#insightEvidence"]) {
  const node = document.querySelector(selector);
  if (node) $("#insightSidebarBody").append(node);
}
$("#close").onclick = () => window.studioCloseTask();

let studioView = "";
let studioStructureWaiting = false;
let studioSubmitWaiting = false;
let studioSubmitMessage = null;
let studioPendingSelection = null;
let studioInsightReturn = "empty";

let agentStructure = null;
let agentThread = [];
let agentStreaming = false;
let agentCurrent = null;
let agentPendingMessage = null;
let agentLastPrompt = "";

const AGENT_PARAM_LABELS = {
  task: "任务类型", method: "方法", basis: "基组", final_basis: "精修单点基组",
  solvent: "溶剂", charge: "电荷", multiplicity: "自旋多重度", cores: "核数",
  memory_gb: "内存 GB", npa: "NPA 布居", cubes: "电子结构文件"
};

function agentSourceHint(text, error = false) {
  const node = $("#agentSourceHint");
  node.className = error ? "error" : "";
  node.textContent = text || "";
}

function agentComposerHint(text, error = false) {
  const node = $("#agentComposerHint");
  node.className = "agent-composer-hint" + (error ? " error" : "");
  node.textContent = text || "";
}

function studioConversationRow(id, kind, members) {
  const batch = kind === "batch";
  const title = batch ? groupName(id) : projectNames[id] || members[0].name;
  const counts = stateCounts(members);
  const state = stateOrder.find(key => counts[key] && key !== "succeeded") || "succeeded";
  const label = t(badges[state][0]);
  const progress = batch
    ? t("已回传 {done}/{total}", {done: counts.succeeded || 0, total: members.length})
    : id.slice(0, 8);
  const row = element("div", null, "studio-conversation");
  const button = element("button", null, "studio-task");
  button.type = "button";
  button.dataset.studioId = id;
  button.title = title + " · " + id;
  if (studioView === "insight" && insightTarget?.kind === kind && insightTarget.id === id) {
    button.classList.add("is-active");
    button.setAttribute("aria-current", "true");
  }
  const copy = element("span", null, "studio-task-copy");
  const meta = batch && state === "succeeded" ? progress : label + " · " + progress;
  copy.append(batch || projectNames[id] ? element("b", title) : jobName(title), element("small", meta));
  button.append(element("span", null, "studio-dot " + state), copy);
  button.onclick = () => studioOpenConversation({kind, id});
  const rename = element("button", "⋯", "studio-rename");
  rename.type = "button";
  rename.title = t("重命名项目");
  rename.setAttribute("aria-label", rename.title + " · " + title);
  rename.onclick = () => openProjectDialog(id);
  row.append(button, rename);
  return row;
}

function studioPlanTitle(thread = agentThread) {
  const first = (thread || []).find(message => message.role === "user" && String(message.content || "").trim());
  if (!first) return t("新研究规划");
  const text = String(first.content).replace(/\s+/g, " ").trim();
  return text.length > 30 ? text.slice(0, 30) + "…" : text;
}

function studioUpdatePlanTopbar() {
  const title = $("#planSessionTitle");
  if (title) title.textContent = studioPlanTitle(agentThread);
  syncStructureDialog();
}

function studioRenderList() {
  const host = $("#studioList");
  const focus = document.activeElement?.dataset.studioId;
  const groups = new Map();
  const replaced = studioReplacedJobs();
  for (const job of jobs) {
    if (replaced.has(job.id)) continue;
    const id = studioConversationId(job);
    if (!groups.has(id)) groups.set(id, []);
    groups.get(id).push(job);
  }
  const q = $("#studioSearch").value.trim().toLowerCase();
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  const conversations = [];
  for (const [id, members] of groups) {
    const kind = studioConversationKind(id);
    const title = kind === "batch" ? groupName(id) : projectNames[id] || members[0].name;
    if (q && !members.some(job => [title, id, job.id, job.name, job.worker, job.model, job.step, job.recovered_from || ""]
      .join(" ").toLowerCase().includes(q))) continue;
    conversations.push({id, kind, members, updated: Math.max(...members.map(job => job.updated)) * 1000});
  }
  const list = document.createDocumentFragment();
  let lastDay;
  for (const {id, kind, members, updated} of conversations.sort((a, b) => b.updated - a.updated)) {
    const day = updated >= today ? "今天" : updated >= yesterday ? "昨天" : "更早";
    if (day !== lastDay) list.append(element("h3", t(day), "studio-day"));
    lastDay = day;
    list.append(studioConversationRow(id, kind, members));
  }
  if (!conversations.length) {
    const message = !available ? (pending || !lastSnapshot ? t("正在读取队列…") : queueFailure(lastSnapshot.mini_error))
      : jobs.length ? t("没有匹配的任务") : t("队列中还没有任务");
    list.append(element("div", message, "studio-empty-line"));
  }
  host.replaceChildren(list);
  if (focus) Array.from(host.querySelectorAll(".studio-task")).find(b => b.dataset.studioId === focus)?.focus({preventScroll:true});
}

window.studioSync = function () {
  studioRenderList();
  refreshStudioInsightButton();
  if (studioView === "insight") window.refreshInsightRoster?.();
};

function setWorkspaceVisible(visible) {
  studioRoot.hidden = !visible;
  document.body.classList.toggle("studio-open", visible);
  const name = $("#pageName");
  const title = $("title");
  name.dataset.i18n = visible ? "工作台" : "运行台";
  title.dataset.i18n = visible ? "MolRelay · 工作台" : "MolRelay · 运行台";
  name.textContent = t(name.dataset.i18n);
  title.textContent = t(title.dataset.i18n);
}

function studioShow(view) {
  studioView = view;
  setWorkspaceVisible(true);
  studioTaskView.hidden = view !== "task";
  studioPlanView.hidden = view !== "plan";
  $("#studioInsight").hidden = view !== "insight";
  $("#studioEmpty").hidden = view !== "empty";
  studioRenderList();
  if (view === "task" || view === "insight") details();
  if (typeof refreshStudioInsightButton === "function") refreshStudioInsightButton();
  if (view === "plan") {
    agentMountInspector();
    agentRenderStructure();
    renderAgentThread();
    syncAgentControls();
    studioUpdatePlanTopbar();
  }
  requestAnimationFrame(drawViews);
}

function studioOpenPlan() {
  studioClearSelection();
  studioShow("plan");
  if (!agentThread.length) $("#agentInput").focus();
}

function studioClearSelection() {
  selected = null;
  $("#review").hidden = true;
  studioRenderList();
}

window.studioTaskOpen = () => (studioView === "task" || studioView === "insight") && !studioRoot.hidden;
window.studioPlanOpen = () => studioView === "plan" && !studioRoot.hidden;
window.studioInsightOpen = () => studioView === "insight" && !studioRoot.hidden;
window.studioOpenInsight = function () {
  if (studioView !== "insight") studioInsightReturn = studioView || "plan";
  studioShow("insight");
};
window.studioCloseInsight = function () {
  if (studioView !== "insight") return;
  studioShow(studioInsightReturn || "empty");
};

function studioShowJobDetails(job) {
  taskDetailFold.hidden = false;
  if (job.id !== selected) $("#review").hidden = true;
  selected = job.id;
  localCubes = [];
  $("#cloud-status").textContent = "";
  if (job.state === "succeeded") requestCubeFiles();
  $("#download p").textContent = t("校验文件后保存到所选文件夹");
  $("#download p").className = "";
  $("#recover-hint").textContent = t("旧任务将标记为失败，并用相同输入新建一个任务重新排队。");
  $("#recover-hint").className = "";
  $("#cancel-hint").textContent = t("取消任务会终止相关进程，并删除本次计算的文件。");
  $("#cancel-hint").className = "";
  $("#append-hint").textContent = t("该任务没有申请电子结构文件，可用已下载的 job.fchk 直接追加生成，不重跑 SCF。");
  $("#append-hint").className = "";
  clearDownloadProgress();
  details();
  refreshStudioInsightButton();
}

// The detail selection is independent of the discussion and its draft.
function studioSelectStep(id) {
  if (insightTarget?.kind !== "batch") return;
  const job = jobs.find(item => item.id === id && studioConversationId(item) === insightTarget.id);
  if (!job) return;
  if (operation && !["resultOpen", "batchExplain", "resultFollowup"].includes(operation)) return;
  studioShowJobDetails(job);
  taskDetailFold.open = true;
  for (const row of $("#insightBatchRows").querySelectorAll("button")) {
    row.setAttribute("aria-pressed", String(row.dataset.id === id));
  }
  taskDetailSummary.focus({preventScroll:true});
  taskDetailSummary.scrollIntoView({block:"nearest"});
}

function studioOpenConversation(target, jobId = null) {
  const {kind, id} = target;
  const members = studioConversationMembers(id);
  if (!members.length) return;
  if (window.studioInsightOpen() && insightTarget?.kind === kind && insightTarget.id === id &&
      (insightStream || insightReply || insightFollowStream)) {
    studioPendingSelection = null;
    return;
  }
  if (operation) {
    studioPendingSelection = {target, jobId};
    if (["batchExplain", "jobExplain", "resultFollowup"].includes(operation)) requestCancelInsight();
    setTimeout(studioResumePendingSelection, 100);
    return;
  }
  studioPendingSelection = null;
  const job = kind === "job" ? members[0] : members.find(item => item.id === jobId);
  selected = null;
  taskDetailFold.hidden = !job;
  taskDetailFold.open = false;
  if (job) studioShowJobDetails(job);
  $("#insightBatchDetails").open = true;
  $("#insightBatchRows").scrollTop = 0;
  $("#insightSidebarBody").scrollTop = 0;
  if (members.some(item => item.state === "succeeded")) startResultDiscussion(target);
  else showNoResult(members[0]);
  studioRenderList();
}

function studioResumePendingSelection() {
  if (!studioPendingSelection) return;
  if (operation) {
    setTimeout(studioResumePendingSelection, 150);
    return;
  }
  const {target, jobId} = studioPendingSelection;
  studioPendingSelection = null;
  studioOpenConversation(target, jobId);
}

window.studioOpenTask = function (id) {
  const job = jobs.find(item => item.id === id);
  if (!job) return;
  const conversation = studioConversationId(job);
  studioOpenConversation({kind: studioConversationKind(conversation), id: conversation}, id);
};

window.studioCloseTask = function () {
  if (studioView === "task" || studioView === "insight") studioOpenPlan();
};

const studioInsightButton = document.createElement("button");
studioInsightButton.id = "studioInsightOpen";
studioInsightButton.type = "button";
studioInsightButton.className = "quiet studio-insight-open";
studioInsightButton.textContent = t("批次解读");
studioInsightButton.onclick = () => {
  const job = jobs.find(item => item.id === selected);
  if (!job || operation) return;
  const id = studioConversationId(job);
  if (studioConversationKind(id) !== "batch") return;
  window.insightPending = id;
  beginInsightLive(id);
  send("batchExplain", {id});
};
taskDetailFold.querySelector(".dialog-header").append(studioInsightButton);
function refreshStudioInsightButton() {
  const job = jobs.find(item => item.id === selected);
  studioInsightButton.hidden = !job || studioConversationKind(studioConversationId(job)) !== "batch";
  studioInsightButton.textContent = t("批次解读");
}

$("#enterLedger").onclick = () => {
  setWorkspaceVisible(false);
  $("#returnStudio").focus({preventScroll: true});
};
$("#studioRefresh").onclick = () => refresh();
$("#returnStudio").onclick = () => {
  setWorkspaceVisible(true);
  if (window.studioTaskOpen()) details();
  requestAnimationFrame(drawViews);
  $("#enterLedger").focus({preventScroll: true});
};
$("#studioEmptyPlan").onclick = () => studioOpenPlan();
$("#studioNewPlan").onclick = () => {
  if (agentStreaming) return agentComposerHint(t("请先停止当前生成。"), true);
  agentNewThread();
  agentStructure = null;
  $("#agentVerified").checked = false;
  studioOpenPlan();
};
$("#studioSearch").oninput = studioRenderList;

document.addEventListener("keydown", event => {
  if (event.key !== "Escape" || document.querySelector("dialog[open]")) return;
  if (studioRoot.hidden) return $("#returnStudio").click();
  if (window.studioInsightOpen()) {
    if (window.insightStream) requestCancelInsight();
    else window.studioCloseInsight();
  } else if (window.studioTaskOpen()) window.studioCloseTask();
});

// ---- Confirmed structure -------------------------------------------------
function syncStructureDialog() {
  const has = Boolean(agentStructure);
  const confirm = $("#structureDialogConfirm");
  if (confirm) confirm.disabled = !has || !$("#agentVerified").checked;
  const summary = $("#agentStructureSummary");
  if (summary) {
    summary.hidden = !has;
    summary.textContent = has
      ? t("{formula} · {n} 个原子", {formula: agentStructure.model.formula, n: agentStructure.model.atoms.length})
      : t("尚未选择结构");
  }
  const change = $("#agentChangeStructure");
  if (change) change.textContent = t(has ? "更换结构" : "选择结构");
  const welcomeStructure = $("#agentWelcomeStructure");
  if (welcomeStructure) welcomeStructure.textContent = t(has ? "更换结构" : "导入结构");
}

function agentOpenStructureDialog() {
  if (agentStreaming) return agentComposerHint(t("请先停止当前生成。"), true);
  if (!structureDialog || structureDialog.open) return;
  agentRenderStructure();
  agentSourceHint("");
  structureDialog.showModal();
  (agentStructure ? $("#agentVerified") : $("#agentPick")).focus();
}

function agentMountInspector() {
  const slot = $("#agentInspectorSlot");
  const inspector = $("#inspector");
  if (inspector.parentElement !== slot) slot.append(inspector);
  requestAnimationFrame(drawViews);
}

function agentRenderStructure() {
  const has = Boolean(agentStructure);
  syncStructureDialog();
  $("#agentStructureEmpty").hidden = has;
  $("#agentStructureCard").hidden = !has;
  if (!has) {
    $("#agentStructureFacts").replaceChildren();
    displayModel(null);
    return;
  }
  const model = agentStructure.model;
  const facts = $("#agentStructureFacts");
  facts.replaceChildren();
  const add = (text, cls) => {
    const node = element("span", text, "fact" + (cls ? " " + cls : ""));
    facts.append(node);
    return node;
  };
  const formula = element("span", null, "fact");
  formula.append(formulaNode(model.formula));
  facts.append(formula);
  add(t("电荷") + " " + model.charge);
  add(t("{n} 个原子", {n: model.atoms.length}));
  const stereos = model.atoms.filter(atom => atom.stereo).length;
  const ezes = model.bonds.filter(bond => bond.stereo).length;
  if (stereos) add(t("立体中心 {n}", {n: stereos}));
  if (ezes) add(t("E/Z 标记 {n}", {n: ezes}));
  add(model.origin || "");
  add("source " + String(model.source_sha256 || "").slice(0, 12), "fact");
  for (const warning of (model.warnings || [])) add(translateDiagnostic(warning), "warning");
  agentMountInspector();
  displayModel(model);
  requestAnimationFrame(drawViews);
}

function agentApplyStructure(source, model) {
  const kind = source.kind || source.mode;
  const text = source.text;
  if (!["mol", "cdxml", "smiles"].includes(kind) || typeof text !== "string" || !model) {
    return agentSourceHint(t("无法读取这个结构。"), true);
  }
  agentStructure = {kind, text, model};
  agentThread = [];
  agentPendingMessage = null;
  agentCurrent = null;
  agentStreaming = false;
  agentLastPrompt = "";
  $("#agentVerified").checked = false;
  agentRenderStructure();
  renderAgentThread();
  agentComposerHint("");
  agentSourceHint(t("已读取结构。请核对二维/三维结构、电荷和立体化学，然后勾选确认。"));
  $("#agentVerified").focus();
  studioUpdatePlanTopbar();
}

function agentWaitStructure(action) {
  if (agentStreaming) return agentComposerHint(t("请先停止当前生成。"), true);
  if (operation) return agentSourceHint(t("当前有操作正在进行，请稍候。"), true);
  studioStructureWaiting = true;
  agentSourceHint(t(action === "selectDrawing" ? "正在选择结构文件…" : "正在读取剪贴板中的结构…"));
  send(action);
}

function agentSmiles() {
  if (agentStreaming || operation) return;
  const text = $("#agentSmiles").value.trim();
  if (!text) return agentSourceHint(t("请先输入一个 SMILES。"), true);
  studioStructureWaiting = true;
  agentSourceHint(t("正在读取 SMILES…"));
  send("agentStructure", {kind: "smiles", text, use_3d: false});
}

$("#agentPick").onclick = () => agentWaitStructure("selectDrawing");
$("#agentPaste").onclick = () => agentWaitStructure("pasteDrawing");
$("#agentSmilesLoad").onclick = agentSmiles;
$("#agentSmiles").onkeydown = event => {
  if (event.key === "Enter") { event.preventDefault(); agentSmiles(); }
};
$("#structureDialogClose").onclick = () => structureDialog.close();
$("#structureDialogCancel").onclick = () => structureDialog.close();
$("#structureDialogConfirm").onclick = () => {
  if (operation) return;
  if (!agentStructure) return agentSourceHint(t("请先导入一个结构。"), true);
  if (!$("#agentVerified").checked) return agentSourceHint(t("请先核对结构并勾选确认。"), true);
  structureDialog.close();
  agentComposerHint("");
  $("#agentInput").focus();
};
$("#agentVerified").onchange = () => {
  syncStructureDialog();
  if ($("#agentVerified").checked) agentSourceHint("");
};

// ---- Planner thread ------------------------------------------------------
function agentNewThread() {
  agentThread = [];
  agentPendingMessage = null;
  agentCurrent = null;
  agentLastPrompt = "";
  agentComposerHint("");
  renderAgentThread({scroll: true});
  syncAgentControls();
}

function agentApiMessages() {
  return agentThread
    .filter(message => message.role === "user" || Boolean(message.content))
    .filter(message => message.role === "user" || ["plan", "needs_input", "invalid"].includes(message.type))
    .map(message => ({role: message.role, content: message.content}));
}

function agentPushExample(text) {
  if (agentStreaming) return;
  $("#agentInput").value = text;
  $("#agentInput").focus();
}

function agentIntroNode() {
  const intro = element("div", null, "agent-intro");
  intro.append(
    element("p", t("流程：确认结构 → 用自然语言说明目标 → 查看 LLM 方案 → 核对预览 → 确认提交。")),
    element("p", t("LLM 只选任务参数；本地程序校验参数并生成精确 deck。没有你的确认，不会入队。"))
  );
  const suggestions = [
    "4 个候选构象的水相 Opt+Freq，B3LYP/6-31G(d)，再加 Def2TZVP 单点",
    "只做一次单点能，B3LYP/6-31G(d)，气相，2 核 / 2 GB",
    "水相 TD 垂直激发，10 个态"
  ];
  const box = element("div", null, "agent-suggestions");
  for (const text of suggestions) {
    const button = element("button", t(text));
    button.type = "button";
    button.onclick = () => agentPushExample(t(text));
    box.append(button);
  }
  intro.append(box);
  return intro;
}

function agentOptionValue(key, value) {
  if (value === null || value === undefined || value === "") {
    return t(key === "solvent" ? "气相" : key === "follow_basis" ? "不追加" : "未指定");
  }
  if (typeof value === "boolean") return t(value ? "是" : "否");
  if (key === "task") {
    const tmpl = templates.find(item => item.id === value);
    return tmpl ? t(tmpl.name) : String(value);
  }
  if (key === "solvent") return t(String(value));
  if (key === "cubes") return value === "none" ? t("不生成") : String(value);
  return String(value);
}

function agentStepTable(preview) {
  const rows = preview?.summary?.preview || [];
  if (!rows.length) return null;
  const table = document.createElement("table");
  const head = document.createElement("tr");
  for (const label of ["步骤", "任务", "方法 / 基组", "依赖", "原子数"]) head.append(element("th", t(label)));
  table.append(head);
  for (const row of rows) {
    const tr = document.createElement("tr");
    const method = [row.method, row.basis].filter(Boolean).join(" / ") +
      (row.final_basis ? " → " + row.final_basis : "") +
      (row.cubes && row.cubes !== "none" ? " · " + row.cubes : "");
    const deps = (row.after || []).join(", ") +
      (row.geometry_from ? " (geom " + row.geometry_from + ")" : "");
    for (const text of [row.key, row.task, method, deps || "—", String(row.atoms)]) tr.append(element("td", text));
    table.append(tr);
  }
  return table;
}

function agentPlanCard(message, index) {
  const plan = message.plan;
  const preview = message.preview;
  const card = element("section", null, "agent-plan");
  const top = element("div", null, "agent-plan-top");
  top.append(element("h3", plan.label), element("code", t("已通过本地校验")));
  card.append(top, element("p", plan.summary, "agent-plan-summary"));
  if (plan.checks && plan.checks.length) {
    const ul = element("ul", null, "agent-checks");
    for (const line of plan.checks) ul.append(element("li", line));
    card.append(ul);
  }
  const optionGrid = (options) => {
    const params = document.createElement("dl");
    params.className = "agent-params";
    for (const key of Object.keys(options || {})) {
      const div = document.createElement("div");
      div.append(element("dt", t(AGENT_PARAM_LABELS[key] || key)), element("dd", agentOptionValue(key, options[key])));
      params.append(div);
    }
    return params;
  };
  if (Array.isArray(plan.variants)) {
    const wrap = element("div", null, "agent-variants");
    plan.variants.forEach((variant, vi) => {
      const box = element("div", null, "agent-variant");
      const head = element("div", null, "agent-variant-head");
      head.append(element("b", t("变体 {n}", {n: vi + 1})));
      if (variant.name) head.append(element("span", variant.name, "agent-variant-name"));
      head.append(element("small", t("{n} 个构象", {n: variant.conformers}) +
        (variant.follow_basis ? " · " + t("追加 SP 基组") + " " + variant.follow_basis : "")));
      box.append(head, optionGrid(variant.options));
      wrap.append(box);
    });
    card.append(wrap);
    card.append(element("p", t("并行上限") + " " + plan.parallel, "agent-meta"));
  } else {
    const params = optionGrid(plan.options);
    const extra = document.createElement("div");
    extra.append(
      element("dt", t("构象数")), element("dd", String(plan.conformers)),
      element("dt", t("追加 SP 基组")), element("dd", agentOptionValue("follow_basis", plan.follow_basis)),
      element("dt", t("并行上限")), element("dd", String(plan.parallel))
    );
    params.append(extra);
    card.append(params);
  }

  if (preview) {
    const area = element("div", null, "agent-preview");
    const summary = preview.summary || {};
    area.append(element("h4", t("批次预览 · 尚未入队")));
    const line = [
      t("{n} 步", {n: summary.steps}), t("并行上限 {n}", {n: summary.budget?.max_parallel ?? "—"}),
      t("依赖 {n}", {n: summary.dependencies ?? 0}), preview.id
    ].join(" · ");
    area.append(element("p", line));
    const table = agentStepTable(preview);
    if (table) area.append(table);
    if (preview.deck) {
      const deck = document.createElement("details");
      deck.append(element("summary", t("Gaussian 输入预览 · {n} 个原子", {n: summary.preview?.[0]?.atoms ?? "?"})));
      deck.append(element("pre", preview.deck));
      area.append(deck);
    }
    const raw = document.createElement("details");
    raw.append(element("summary", t("方案 JSON")), element("pre", JSON.stringify(plan, null, 2)));
    area.append(raw);
    card.append(area);
  }

  if (message.submitted) {
    card.append(element("p", t("已提交批次 · {id}", {id: message.submittedId}), "agent-meta"));
  } else if (message === agentPendingMessage && !agentStreaming) {
    const confirm = element("div", null, "agent-confirm");
    const label = element("label", null, "check");
    const check = document.createElement("input");
    check.type = "checkbox";
    check.checked = Boolean(message.checked);
    check.id = "agentCheck" + index;
    check.onchange = () => { message.checked = check.checked; submit.disabled = !check.checked; };
    label.append(check, element("span", t("我已核对上述方案、结构和预览")));
    const submit = element("button", t("确认提交批次"), "primary");
    submit.type = "button";
    submit.disabled = !message.checked;
    submit.onclick = () => submitAgentPlan(message);
    confirm.append(label, submit,
      element("p", t("确认后会弹出 Operator 口令；提交使用这个预览的批次 ID。"), "agent-confirm-note"));
    card.append(confirm);
  }
  if (message.submitError) card.append(element("p", message.submitError, "agent-error"));
  return card;
}

function agentMessageNode(message, index) {
  if (message.role === "user") {
    const article = element("article", null, "agent-msg user");
    article.append(element("div", message.content, "agent-bubble"));
    return article;
  }
  const article = element("article", null, "agent-msg assistant");
  if (message.streaming) article.append(element("p", t("正在规划…"), "agent-role"));
  const elapsed = insightElapsedText(message.meta?.elapsed);
  if (elapsed) article.append(element("p", elapsed, "agent-meta model-elapsed"));
  appendThinking(article, message, "agent-thinking");
  if (message.streaming) {
    if (message.text) {
      const pre = element("pre", message.text, "agent-prose streaming-text");
      article.append(pre);
    }
    article.append(element("p", t("模型正在生成方案…"), "agent-meta"));
    return article;
  }
  if (message.type === "plan") {
    article.append(agentPlanCard(message, index));
  } else if (message.type === "needs_input") {
    const prose = element("div", null, "agent-prose");
    prose.append(element("p", t("需要你补充：") + " " + (message.question || "")));
    article.append(prose);
  } else if (message.type === "invalid") {
    article.append(element("p", t("本地校验未通过：") + " " + (message.error || t("未知错误")), "agent-error"));
    const fix = element("button", t("让模型修正"), "quiet");
    fix.type = "button";
    fix.disabled = agentStreaming || index !== agentThread.length - 1;
    fix.onclick = () => agentSubmitMessage(
      "上一条方案未通过本地校验：" + (message.error || "") + "。请修正后只返回一个 plan-v1 JSON 方案。"
    );
    article.append(fix);
  } else if (message.type === "cancelled") {
    article.append(element("p", t("已停止生成。"), "agent-meta"));
  } else if (message.type === "error") {
    article.append(element("p", message.error || t("生成失败。"), "agent-error"));
  } else {
    article.append(element("p", t("没有返回可用的方案。"), "agent-meta"));
  }
  if (message.content && message.type !== "plan") {
    const raw = document.createElement("details");
    raw.className = "agent-raw";
    raw.append(element("summary", t("模型原文")), element("pre", message.content));
    article.append(raw);
  } else if (message.content && message.type === "plan") {
    const raw = document.createElement("details");
    raw.className = "agent-raw";
    raw.append(element("summary", t("模型原文")), element("pre", message.content));
    article.append(raw);
  }
  if (message.saved) article.append(element("p", t("已保存：{path}", {path: message.saved}), "agent-meta"));
  return article;
}

function agentWelcomeNode() {
  const wrap = element("section", null, "plan-welcome");
  wrap.setAttribute("aria-labelledby", "planWelcomeTitle");
  wrap.append(element("div", "MolRelay", "plan-welcome-mark"));
  const title = element("h2", t("新研究规划"), "plan-welcome-title");
  title.id = "planWelcomeTitle";
  wrap.append(title);
  wrap.append(element("p", t("从一个已确认的结构开始，用自然语言描述研究目标；本机校验参数并生成可核对的批次预览。"), "plan-welcome-lead"));
  const action = document.createElement("button");
  action.id = "agentWelcomeStructure";
  action.type = "button";
  action.className = "quiet";
  action.textContent = t(agentStructure ? "更换结构" : "导入结构");
  action.onclick = () => agentOpenStructureDialog();
  const actions = element("div", null, "plan-welcome-actions");
  actions.append(action);
  wrap.append(actions);
  return wrap;
}

// Both chats pin to the newest line while the reader is at the bottom. Once
// they scroll away, streaming leaves the view alone and offers a round arrow.
const CHAT_BOTTOM_SLACK = 24;
const chatScrollState = {
  agent: {
    scroll: $("#agentScroll"),
    content: $("#agentThread"),
    button: $("#agentToBottom"),
    stick: true,
  },
  insight: {
    scroll: $("#insightScroll"),
    content: document.querySelector("#insightScroll > .insight-body"),
    button: $("#insightToBottom"),
    stick: true,
  },
};

function chatAtBottom(chat) {
  return chat.scroll.scrollHeight - chat.scroll.scrollTop - chat.scroll.clientHeight <= CHAT_BOTTOM_SLACK;
}

function chatRefreshBottom(chat) {
  chat.stick = chatAtBottom(chat);
  chat.button.hidden = chat.stick;
}

function chatSyncBottom(chat) {
  if (chat.stick) chat.scroll.scrollTop = chat.scroll.scrollHeight;
  chatRefreshBottom(chat);
}

function chatStickBottom(chat) {
  chat.stick = true;
  chat.scroll.scrollTop = chat.scroll.scrollHeight;
  chat.button.hidden = true;
}

for (const chat of Object.values(chatScrollState)) {
  chat.scroll.addEventListener("scroll", () => chatRefreshBottom(chat));
  chat.button.addEventListener("click", () => chatStickBottom(chat));
  if (window.ResizeObserver) new ResizeObserver(() => chatSyncBottom(chat)).observe(chat.content);
}

function renderAgentThread(options = {}) {
  const host = $("#agentThread");
  const chat = chatScrollState.agent;
  if (options.scroll) chat.stick = true;
  const welcome = !agentThread.length;
  studioPlanView.classList.toggle("is-welcome", welcome);
  const frag = document.createDocumentFragment();
  if (welcome) frag.append(agentWelcomeNode());
  agentThread.forEach((message, index) => frag.append(agentMessageNode(message, index)));
  host.replaceChildren(frag);
  chatSyncBottom(chat);
}

function syncAgentControls() {
  $("#agentSend").disabled = agentStreaming;
  $("#agentCancel").hidden = !agentStreaming;
  if (!agentStreaming) $("#agentCancel").disabled = false;
  $("#agentPick").disabled = agentStreaming;
  $("#agentPaste").disabled = agentStreaming;
}

function agentSubmitMessage(text) {
  const value = String(text || "").trim();
  if (!value) return agentComposerHint(t("请先输入研究目标。"), true);
  if (agentStreaming || operation) return;
  if (!agentStructure) {
    agentComposerHint(t("请先导入并确认结构。"), true);
    agentOpenStructureDialog();
    return;
  }
  if (!$("#agentVerified").checked) {
    agentComposerHint(t("请先核对结构并勾选确认。"), true);
    agentOpenStructureDialog();
    return;
  }
  if (agentPendingMessage) agentPendingMessage = null;
  agentLastPrompt = value;
  agentThread.push({role: "user", content: value});
  const api = agentApiMessages();
  agentThread.push({
    role: "assistant", type: "stream", content: "", text: "", reasoning: "",
    streaming: true, reasoningOpen: false, plan: null, preview: null, meta: null, saved: null
  });
  agentCurrent = agentThread[agentThread.length - 1];
  agentStreaming = true;
  $("#agentInput").value = "";
  agentComposerHint(t("模型正在思考并生成方案…"));
  syncAgentControls();
  renderAgentThread({scroll: true});
  studioUpdatePlanTopbar();
  send("agentPlan", {structure: {kind: agentStructure.kind, text: agentStructure.text}, messages: api});
}

$("#agentForm").onsubmit = event => {
  event.preventDefault();
  agentSubmitMessage($("#agentInput").value);
};
$("#agentInput").onkeydown = submitChatOnEnter;
$("#agentCancel").onclick = () => {
  if (!agentStreaming || operation !== "agentPlan") return;
  $("#agentCancel").disabled = true;
  agentComposerHint(t("正在停止生成…"));
  window.webkit.messageHandlers.cancelExplain.postMessage(null);
};

window.agentProgress = function (payload) {
  if (operation !== "agentPlan" || !agentCurrent || !payload) return;
  if (payload.phase === "reasoning") {
    agentCurrent.reasoning += payload.text || "";
    const block = $("#agentThread").lastElementChild?.querySelector(".agent-thinking");
    if (block) {
      updateThinking(block, agentCurrent.reasoning, !agentCurrent.text);
      chatSyncBottom(chatScrollState.agent);
      return;
    }
  }
  else if (payload.phase === "text") agentCurrent.text += payload.text || "";
  renderAgentThread();
};

function agentFinish(reply) {
  const message = agentCurrent;
  agentCurrent = null;
  agentStreaming = false;
  if (!message) return;
  message.streaming = false;
  if (reply.reasoning_text != null) message.reasoning = String(reply.reasoning_text || "");
  if (reply.reply != null) message.content = String(reply.reply || "");
  message.text = message.content;
  message.meta = {model: reply.model, elapsed: reply.elapsed_seconds, usage: reply.usage};
  message.saved = reply.saved || null;
  if (reply.cancelled) {
    message.type = "cancelled";
    agentComposerHint(t("已停止生成。"));
  } else if (reply.kind === "plan" && reply.plan && reply.preview) {
    message.type = "plan";
    message.plan = reply.plan;
    message.preview = reply.preview;
    message.checked = false;
    agentPendingMessage = message;
    agentComposerHint(t("方案已通过本地校验，并生成精确预览。请核对后确认提交。"));
  } else if (reply.kind === "needs_input") {
    message.type = "needs_input";
    message.question = reply.question || "";
    agentComposerHint(t("模型需要你补充信息。"));
  } else if (reply.kind === "invalid") {
    message.type = "invalid";
    message.error = translateDiagnostic(reply.error || t("未知错误"));
    agentComposerHint(t("方案未通过本地校验，可点击「让模型修正」。"), true);
  } else if (reply.error) {
    message.type = "error";
    message.error = reply.code === "llm_config_required"
      ? t("尚未配置大模型 API Key。请先用右上角「模型设置」配置，再重新发送。")
      : translateDiagnostic(reply.error);
    agentComposerHint(message.error, true);
    if (reply.code === "llm_config_required" && agentLastPrompt) $("#agentInput").value = agentLastPrompt;
  } else {
    message.type = "error";
    message.error = t("模型没有返回可用方案。");
    agentComposerHint(message.error, true);
  }
  syncAgentControls();
  renderAgentThread();
  studioUpdatePlanTopbar();
}

function submitAgentPlan(message) {
  if (operation) return;
  if (!message.checked) return agentComposerHint(t("请先勾选我已核对上述方案、结构和预览。"), true);
  if (!message.preview) return;
  studioSubmitWaiting = true;
  studioSubmitMessage = message;
  message.submitError = null;
  agentComposerHint(t("正在提交批次…"));
  send("batchSubmit", {id: message.preview.id});
}

function finishStudioBatchSubmit(reply) {
  studioSubmitWaiting = false;
  const message = studioSubmitMessage;
  studioSubmitMessage = null;
  if (reply.error) {
    if (message) message.submitError = translateDiagnostic(reply.error);
    agentComposerHint(translateDiagnostic(reply.error), true);
    renderAgentThread();
    return;
  }
  if (message) {
    message.submitted = true;
    message.submittedId = reply.id;
    message.checked = false;
    if (message === agentPendingMessage) agentPendingMessage = null;
  }
  const receipt = $("#receipt");
  receipt.hidden = false;
  receipt.className = "";
  receipt.textContent = t("Mac mini 已接收批次 · {id}", {id: reply.id});
  receipt.dataset.receiptKind = "batch";
  receipt.dataset.receiptId = reply.id;
  agentComposerHint(t("批次已提交。左侧列表刷新后可继续查看状态。"));
  filter = 0;
  $("input[type=search]").value = "";
  refresh();
  renderAgentThread();
  studioUpdatePlanTopbar();
}

function agentHandleStructureResult(reply) {
  studioStructureWaiting = false;
  if (reply.error) return agentSourceHint(translateDiagnostic(reply.error), true);
  if (reply.cancelled) return agentSourceHint(t("已取消选择结构。"));
  if (reply.structure && reply.source) return agentApplyStructure(reply.source, reply.structure);
  return agentSourceHint(t("未读取到结构。"), true);
}

window.studioOperatorResult = function (action, reply) {
  if (action === "agentStructure") {
    agentHandleStructureResult(reply);
    return true;
  }
  if ((action === "selectDrawing" || action === "pasteDrawing") && studioStructureWaiting) {
    agentHandleStructureResult(reply);
    return true;
  }
  if (action === "agentPlan") {
    agentFinish(reply);
    return true;
  }
  if (action === "batchSubmit" && studioSubmitWaiting) {
    finishStudioBatchSubmit(reply);
    return true;
  }
  return false;
};

// Mirror the existing local receipt into the studio without changing its data.
const studioReceiptNode = $("#receipt");
const studioNoticeNode = $("#studioNotice");
let studioNoticeTimer = 0;
let studioNoticeHideTimer = 0;
function clearStudioNoticeTimers() {
  clearTimeout(studioNoticeTimer);
  clearTimeout(studioNoticeHideTimer);
  studioNoticeNode.classList.remove("notice-fade");
}
new MutationObserver(() => {
  const text = studioReceiptNode.textContent.trim();
  if (!studioReceiptNode.hidden && text) {
    clearStudioNoticeTimers();
    studioNoticeNode.hidden = false;
    studioNoticeNode.className = studioReceiptNode.className === "error" ? "error" : "";
    studioNoticeNode.textContent = text;
    studioNoticeNode.dataset.fromReceipt = "1";
    studioNoticeTimer = setTimeout(() => {
      studioNoticeNode.classList.add("notice-fade");
      studioNoticeHideTimer = setTimeout(() => {
        studioNoticeNode.hidden = true;
        studioNoticeNode.classList.remove("notice-fade");
        delete studioNoticeNode.dataset.fromReceipt;
      }, 500);
    }, 5000);
  } else if (studioNoticeNode.dataset.fromReceipt) {
    clearStudioNoticeTimers();
    studioNoticeNode.hidden = true;
    delete studioNoticeNode.dataset.fromReceipt;
  }
}).observe(studioReceiptNode, {childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: ["hidden", "class"]});

let studioTheme = "light";
function studioApplyTheme(theme) {
  studioTheme = theme === "dark" ? "dark" : "light";
  if (studioTheme === "dark") document.documentElement.dataset.theme = "dark";
  else delete document.documentElement.dataset.theme;
  const button = $("#themeToggle");
  if (button) {
    button.textContent = t(studioTheme === "dark" ? "浅色" : "深色");
    button.setAttribute("aria-label", t("切换深浅色"));
  }
}

$("#themeToggle").onclick = () => {
  studioApplyTheme(studioTheme === "dark" ? "light" : "dark");
  try { localStorage.setItem("molrelay.theme", studioTheme); } catch (_) {}
};

window.relocalizeStudio = function () {
  if (agentStructure) agentRenderStructure();
  renderAgentThread();
  studioRenderList();
  studioUpdatePlanTopbar();
  refreshStudioInsightButton();
  syncAgentControls();
  studioApplyTheme(studioTheme);
};

try {
  localStorage.removeItem("molrelay.studio.sessions.v1");
  localStorage.removeItem("molrelay.studio.active.v1");
  studioTheme = localStorage.getItem("molrelay.theme") === "dark" ? "dark" : "light";
} catch (_) {}
studioApplyTheme(studioTheme);
if (typeof window.studioSync === "function") window.studioSync();
studioShow("plan");
