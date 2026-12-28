"use strict";

const insightDialog = $("#studioInsight");
const llmDialog = $("#llmDialog");

function scrollInsightTop() {
  const scroll = document.getElementById("insightScroll");
  if (scroll) scroll.scrollTop = 0;
  else insightDialog.scrollTop = 0;
  chatRefreshBottom(chatScrollState.insight);
}

function setInsightSidebar(open) {
  const sidebar = document.getElementById("insightSidebar");
  if (!sidebar) return;
  sidebar.hidden = !open;
  insightDialog.classList.toggle("is-sidebar-open", Boolean(open));
  const toggle = document.getElementById("insightSidebarToggle");
  if (toggle) toggle.setAttribute("aria-expanded", String(Boolean(open)));
}

let insightReply = null;
let insightStream = null;
let insightTarget = null;
let insightTurns = [];
let insightHistory = [];
let insightFollowStream = null;
let insightRefreshQuestion = null;
let insightEvidenceRefreshed = false;
let llmSettingsReply = null;
let llmPendingRetry = null;
let llmHasKey = false;

function insightStepState(step) {
  return t((badges[step.state] || [step.state])[0]);
}

function scienceText(status) {
  return ({normal: "正常", review: "需复核", error: "异常"})[status] || status;
}

let insightBatchNotice = "";
let insightBatchCancelQueue = [];
let insightBatchCancelTotal = 0;
const INSIGHT_BATCH_ACTIVE = ["waiting", "queued", "running", "claimed", "stale", "returning"];

function insightBatchIsActive(job) {
  return Boolean(job) && INSIGHT_BATCH_ACTIVE.includes(job.state);
}

function renderInsightBatchRoster() {
  const box = $("#insightBatchBox");
  if (!box) return;
  const isBatch = Boolean(insightTarget && insightTarget.kind === "batch");
  box.hidden = !isBatch;
  if (!isBatch) return;
  const members = studioConversationMembers(insightTarget.id);
  const counts = stateCounts(members);
  const order = ["running", "claimed", "queued", "waiting", "blocked", "succeeded", "failed", "cancelled", "stale", "returning"];
  const countText = order.filter(state => counts[state]).map(state => {
    return t((badges[state] || [state])[0]) + " " + counts[state];
  }).join(" · ");
  $("#insightBatchSummary").textContent = countText || t("运行台记录");
  $("#insightBatchStopHint").textContent = insightBatchNotice;
  const keys = new Map();
  for (const step of (insightReply?.digest?.steps || [])) {
    if (step.job_id && step.key) keys.set(step.job_id, step.key);
  }
  const keyOf = job => keys.get(job.id) || (typeof job.step === "string" ? job.step : "");
  const ordered = [...members].sort((a, b) =>
    keyOf(a).localeCompare(keyOf(b), undefined, {numeric: true}) || a.id.localeCompare(b.id));
  const host = $("#insightBatchRows");
  const scrollTop = host.scrollTop;
  const focus = host.contains(document.activeElement) ? document.activeElement.dataset.id : null;
  host.replaceChildren();
  if (!ordered.length) {
    host.append(element("p", t("队列里还没有这个批次的步骤。"), "insight-batch-empty"));
  } else {
    const head = element("div", null, "insight-batch-row insight-batch-columns");
    for (const text of [t("步骤"), t("任务 / ID"), t("状态"), t("节点"), t("提交"), t("更新")]) {
      head.append(element("span", text));
    }
    host.append(head);
    for (const job of ordered) {
      const row = element("button", null, "insight-batch-row");
      row.type = "button";
      row.setAttribute("aria-pressed", String(job.id === selected));
      row.setAttribute("aria-controls", "insightTaskDetails");
      row.title = [keyOf(job), job.name, job.id, job.model].join(" · ");
      row.onclick = () => studioSelectStep(job.id);
      row.dataset.id = job.id;
      const task = element("span", null, "insight-batch-task");
      const name = jobName(job.name);
      name.classList.add("insight-batch-name");
      task.append(name, element("code", job.id.slice(0, 8)));
      const worker = element("span", job.worker || "—");
      if (job.state === "running" && job.phase) {
        worker.append(element("code", t(phases[job.phase] ?? job.phase)));
      }
      const state = badge(job.state);
      if (job.science) state.title = t("科学检查：{state}", {state: t(scienceText(job.science))});
      row.append(
        element("span", keyOf(job) || "—", "batch-step-key"),
        task, state, worker,
        element("span", timestamp(job.created)),
        element("span", ago(job.age))
      );
      host.append(row);
      if (focus === job.id) row.focus({preventScroll:true});
    }
  }
  host.scrollTop = scrollTop;
  const active = ordered.filter(insightBatchIsActive);
  const stop = $("#insightBatchStop");
  stop.hidden = active.length === 0;
  stop.disabled = Boolean(operation) || active.length === 0;
  stop.title = t("一键停止这个批次中未完成的步骤");
}

function insightName(target = insightTarget) {
  if (!target) return "";
  if (target.kind === "job") {
    const job = jobs.find(item => item.id === target.id);
    return projectNames[target.id] || job?.name || target.id.slice(0, 8);
  }
  return groupName(target.id);
}

function setInsightTitle(prefix = "结果讨论 · {name}") {
  const title = $("#insightTitle");
  const name = insightName();
  setFormulaTitle(title, name);
  title.prepend(t(prefix, {name: ""}));
  title.title = t(prefix, {name});
}

function setFollowHint(text, error = false) {
  const node = $("#insightFollowHint");
  node.className = error ? "error" : "";
  node.textContent = text || "";
}

function insightElapsedText(seconds) {
  return seconds != null && Number.isFinite(Number(seconds))
    ? t("模型用时 {n} 秒", {n: Number(seconds).toFixed(1)}) : "";
}

function insightTurnNode(turn) {
  const wrap = document.createElement("div");
  wrap.className = "insight-turn";
  const user = document.createElement("div");
  user.className = "insight-turn user";
  const question = document.createElement("div");
  question.className = "insight-question";
  question.textContent = turn.question;
  user.append(question);
  wrap.append(user);
  const assistant = document.createElement("div");
  assistant.className = "insight-turn assistant";
  const elapsed = insightElapsedText(turn.meta?.elapsed_seconds);
  if (elapsed) assistant.append(element("p", elapsed, "turn-meta model-elapsed"));
  const activity = Array.isArray(turn.activity) && turn.activity.length
    ? turn.activity : insightActivityFor(turn.meta || {});
  appendThinking(assistant, turn, "turn-reasoning", activity);
  if (turn.text) {
    const text = document.createElement("div");
    text.className = "insight-text";
    renderResearchAnswer(text, turn.text, turn.meta);
    assistant.append(text);
  }
  if (turn.error) assistant.append(element("p", turn.error, "turn-error"));
  if (turn.cancelled) assistant.append(element("p", t("讨论已取消。"), "turn-meta"));
  wrap.append(assistant);
  return wrap;
}

function insightDigestStale() {
  const digest = insightReply?.digest;
  if (!digest || !insightTarget) return false;
  const steps = Array.isArray(digest.steps) ? digest.steps : [];
  if (insightTarget.kind === "batch") {
    if (digest.coverage?.transition_count == null && steps.some(s => s.task === "td" && s.state === "succeeded")) return true;
    const members = studioConversationMembers(insightTarget.id);
    if (members.length !== steps.length) return true;
    const byKey = new Map(members.map(job => [job.step, job]));
    for (const step of steps) {
      const job = byKey.get(step.key);
      if (!job || job.state !== step.state || (step.job_id && step.job_id !== job.id)) return true;
      if (job.science && step.scientific_status !== job.science) return true;
    }
    return false;
  }
  if (insightTarget.kind === "job") {
    const job = jobs.find(item => item.id === insightTarget.id);
    const step = steps[0];
    if (!job || !step) return false;
    return job.state !== step.state || Boolean(job.science && step.scientific_status !== job.science);
  }
  return false;
}

function renderInsightFollowups() {
  const host = $("#insightFollowups");
  const count = Math.max(0, ((insightReply?.evidence_start || 1)-1)/2);
  const current = insightTurns.slice(count);
  if (insightFollowStream && host.children.length === current.length && current.length) {
    host.lastElementChild.replaceWith(insightTurnNode(current.at(-1)));
  } else {
    host.replaceChildren(...current.map(insightTurnNode));
  }
}

let researchDirty = false;
const researchForm = $("#researchForm");
researchForm.oninput = () => {
  researchDirty = true;
  $("#researchStatus").textContent = "";
};
researchForm.onsubmit = event => {
  event.preventDefault();
  if (operation || !insightTarget || !insightReply) return;
  send("resultContext", {target: insightTarget, revision: insightReply.revision, research: Object.fromEntries(new FormData(researchForm))});
};

function inspectResearch(id) {
  setInsightSidebar(true);
  $(id).open = true;
  $("#insightSidebarBody").scrollTop = 0;
  $(id).scrollIntoView({block:"nearest"});
}

function updateArchive(reply) {
  const archive = $("#insightArchive");
  const initial = $("#insightInitial");
  const findings = $("#currentFindings");
  const old = $("#archivedTurns");
  const count = Math.max(0, ((reply?.evidence_start || 1)-1)/2);
  findings.hidden = archive.hidden = !reply?.evidence_start;
  archive.open = false;
  archive.after(initial);
  old.replaceChildren();
  findings.replaceChildren();
  if (archive.hidden) return;
  old.append(initial, ...insightTurns.slice(0,count).map(insightTurnNode));
  const coverage = reply.digest.coverage || {};
  const science = coverage.scientific_counts || {};
  findings.append(element("strong",t("已回传 {n}/{total} · 正常 {ok} · 需复核 {review}",{
    n:reply.digest.batch.counts?.succeeded || 0,total:reply.digest.steps.length,
    ok:science.normal || 0,review:science.review || 0
  })));
}

function renderResearchMemory(reply) {
  const box = $("#researchMemory");
  const host = $("#researchEntries");
  host.replaceChildren();
  box.hidden = !reply.memory && !reply.memory_warning;
  if (box.hidden) return;
  if (reply.memory_warning) {
    box.open = true;
    host.append(element("p", t(reply.memory_warning), "turn-error"));
    return;
  }
  const status = {supported:"已核算", open:"待验证", disputed:"有异议", stale:"依据已更新", superseded:"已修订"};
  const labels = {finding:"计算发现", risk:"注意事项", question:"待解决的问题", hypothesis:"待验证的假设",
    goal:"研究目标", review:"人工复核意见", preference:"偏好"};
  const origins = {model:"模型", user:"用户", program:"本地核算"};
  const items = [...reply.memory.items].reverse();
  if (!items.length) host.append(element("small",t("还没有研究记录")));
  for (const item of items) {
    const entry = element("article");
    const parts = [labels[item.kind],item.status === "supported" ? "" : origins[item.origin],item.note_field && item.status === "open" ? "" : status[item.status],item.reason];
    entry.append(element("small",[...new Set(parts.filter(Boolean))].map(v => t(v)).join(" · ")),element("p",item.text));
    function button(label, fn) {
      const b = element("button",t(label),"quiet");
      b.type = "button";
      b.onclick = () => {
        if (operation || insightReply !== reply) return;
        if (researchDirty) return inspectResearch("#researchNotes");
        fn(b);
      };
      entry.append(b);
    }
    function update(action, text = "") {
      send("resultContext", {target: insightTarget, revision: reply.revision,
        research: reply.research || {}, edit: {id:item.id,action,text}});
    }
    if (item.status === "stale" && item.request) {
      button("重新核算", () => {
        if ($("#insightInput").value.trim()) return setFollowHint(t("请先保留或发送当前草稿。"),true);
        $("#insightInput").value = t("重新核算") + " · " + item.request.field;
        sendInsightFollowup(item.id);
      });
    } else if (item.note_field && item.status !== "superseded") {
      button("编辑背景", () => inspectResearch("#researchNotes"));
    } else if (!["superseded","stale"].includes(item.status)) {
      if (item.kind === "finding" && item.status !== "disputed") button("质疑", () => update("dispute"));
      button("更正", b => {
        b.disabled = true;
        const field = element("textarea");
        field.maxLength = 600;
        field.placeholder = t("写下更正意见");
        entry.append(field);
        button("保存更正", () => { if (field.value.trim()) update("correct",field.value); });
        field.focus();
      });
      button("关闭记录", () => update("close"));
    }
    host.append(entry);
  }
}

function showResearch(reply) {
  renderResearchMemory(reply);
  const notes = reply.research || {};
  $("#researchNotes").hidden = false;
  if (!researchDirty) {
    for (const field of researchForm.querySelectorAll("textarea")) field.value = notes[field.name] || "";
  }
  const meta = $("#insightMeta");
  const context = element("button", t("研究背景"), "quiet");
  context.onclick = () => inspectResearch("#researchNotes");
  meta.append(context);
  if (reply.memory || reply.memory_warning) {
    const entries = element("button", t("研究记录"), "quiet");
    entries.onclick = () => inspectResearch("#researchMemory");
    meta.append(entries);
  }
  updateArchive(reply);
  if (insightTurns.length) {
    const latest = element("button",t("查看最近追问"),"quiet");
    latest.onclick = () => {
      const last = $("#insightFollowups").lastElementChild;
      if (!last) $("#insightArchive").open = true;
      (last || $("#archivedTurns").lastElementChild)?.scrollIntoView({block:"start"});
    };
    meta.append(latest);
  }
}

function renderInsight(reply, options = {}) {
  insightReply = reply;
  const digest = reply.digest;
  const batch = digest.batch;
  if (digest.target && digest.target.kind === "job") {
    insightTarget = {kind: "job", id: digest.target.id};
  } else if (!insightTarget || insightTarget.kind !== "batch") {
    insightTarget = {kind: "batch", id: batch.id};
  }
  insightDialog.dataset.batch = batch.id;
  insightDialog.dataset.kind = insightTarget.kind;
  setInsightTitle();
  const meta = $("#insightMeta");
  meta.replaceChildren();
  if (insightTarget.kind === "job") meta.append(element("span", t("单任务")));
  showResearch(reply);
  $("#insightInitial").hidden = false;
  $("#insightElapsed").textContent = insightElapsedText(reply.analysis.elapsed_seconds);
  if (Array.isArray(reply.local_paths) && reply.local_paths.length) {
    meta.append(element("span", t("本地结果：{path}", {path: reply.local_paths[0]})));
  }
  const body = $("#insightTable").querySelector("tbody");
  const steps = [...(digest.steps || [])].sort((a, b) => {
    const left = a.delta_g_kj_mol == null ? Infinity : a.delta_g_kj_mol;
    const right = b.delta_g_kj_mol == null ? Infinity : b.delta_g_kj_mol;
    return left - right || String(a.key).localeCompare(String(b.key));
  });
  body.replaceChildren(...steps.map(step => {
    const row = document.createElement("tr");
    const cell = (text, cls) => {
      const node = element("td", text == null ? "—" : String(text));
      if (cls) node.className = cls;
      return node;
    };
    const state = cell(insightStepState(step));
    const science = cell(step.scientific_status ? t(scienceText(step.scientific_status)) : "—");
    if (step.state !== "succeeded" || step.scientific_status !== "normal") {
      state.className = "warn-text";
      science.className = "warn-text";
    }
    const issues = (step.issues || []).join("；");
    row.append(
      cell(step.key),
      state,
      science,
      cell(step.gibbs_hartree == null ? "—" : Number(step.gibbs_hartree).toFixed(6)),
      cell(step.delta_g_kj_mol == null ? "—" : Number(step.delta_g_kj_mol).toFixed(3)),
      cell(issues || "—")
    );
    return row;
  }));
  renderResearchAnswer($("#insightText"), reply.analysis.text || "", reply.analysis);
  renderInsightActivity($("#insightActivity"), insightActivityFor(reply.analysis || {}),
    reply.analysis?.retrieval?.notice || "");
  if (!insightHistory.length && reply.analysis && reply.analysis.text) {
    insightHistory = [{role: "assistant", content: reply.analysis.text}];
  }
  const reasoning = String(reply.analysis.reasoning_text || "").trim();
  updateThinking($("#insightReasoning"), reasoning, false);
  $("#insightSaved").textContent = reply.saved ? t("已保存：{path}", {path: reply.saved}) : "";
  $("#insightEvidenceCode").textContent = JSON.stringify(digest, null, 2);
  $("#insightEvidence").open = false;
  $("#insightLive").textContent = "";
  if (!window.studioInsightOpen?.()) window.studioOpenInsight?.();
  renderInsightFollowups();
  syncInsightButtons();
  renderInsightBatchRoster();
  if (options.keepBottom) chatSyncBottom(chatScrollState.insight);
  else scrollInsightTop();
}

function restoreInsightState(state) {
  const digest = state && state.digest;
  if (!digest) return;
  const target = state.target && state.target.id
    ? state.target : (digest.target && digest.target.id ? digest.target : {kind: "batch", id: digest.batch.id});
  insightTarget = {kind: target.kind === "job" ? "job" : "batch", id: target.id};
  const initial = state.initial && typeof state.initial === "object" ? state.initial : {text: ""};
  insightReply = {digest, revision: state.revision, memory:state.memory, memory_warning:state.memory_warning, research: state.research, evidence_start: state.evidence_start, analysis: initial, saved: state.saved || "", local_paths: state.local_paths || []};
  insightHistory = Array.isArray(state.history) && state.history.length
    ? state.history.map(row => ({role: row.role, content: row.content}))
    : [{role: "assistant", content: initial.text || ""}];
  insightTurns = (Array.isArray(state.turns) ? state.turns : []).map(turn => ({
    question: turn.question || "", text: turn.text || "", reasoning: turn.reasoning || "",
    streaming: false, error: null, cancelled: false, meta: {model: turn.model, elapsed_seconds: turn.elapsed_seconds, usage: turn.usage, sources: turn.sources, retrieval: turn.retrieval, research_results: turn.research_results, artifacts: turn.artifacts},
    activity: insightActivityFor({sources: turn.sources, retrieval: turn.retrieval}),
  }));
  insightStream = null;
  insightFollowStream = null;
  insightRefreshQuestion = null;
  insightEvidenceRefreshed = false;
  renderInsight(insightReply);
  if (insightDigestStale()) setFollowHint(t("队列已有新结果：发送问题时会先刷新证据。"));
}

function showInsightError(message) {
  const receipt = $("#receipt");
  receipt.hidden = false;
  receipt.className = "error";
  delete receipt.dataset.receiptKind;
  delete receipt.dataset.receiptId;
  receipt.textContent = t("结果讨论失败：{error}", {error: translateDiagnostic(message)});
}

function llmKeyNote() {
  return llmHasKey
    ? t("API Key 已保存在 macOS 登录钥匙串中；留空表示保留现有 Key。")
    : t("尚未保存 API Key；请输入你的 API Key。");
}

function openLLMDialog(retryTarget = null) {
  if (operation) return;
  llmPendingRetry = retryTarget;
  $("#llmHint").textContent = "";
  $("#llmHint").className = "";
  $("#llmKey").value = "";
  $("#llmEndpoint").value = "";
  $("#llmModel").value = "";
  $("#llmKeyNote").textContent = t("正在读取设置…");
  if (!llmDialog.open) llmDialog.showModal();
  send("llmSettings");
}

function fillLLMSettings(reply) {
  llmSettingsReply = reply;
  llmHasKey = Boolean(reply.key_present);
  $("#llmEndpoint").value = reply.endpoint || "";
  $("#llmModel").value = reply.model || "";
  $("#llmKeyNote").textContent = llmKeyNote();
}

$("#llmSettingsOpen").onclick = () => openLLMDialog();
$("#llmClose").onclick = () => { llmPendingRetry = null; llmDialog.close(); };
$("#llmCancel").onclick = () => { llmPendingRetry = null; llmDialog.close(); };
$("#llmSave").onclick = () => {
  if (operation) return;
  const endpoint = $("#llmEndpoint").value.trim();
  const model = $("#llmModel").value.trim();
  if (!endpoint || !model) {
    $("#llmHint").className = "error";
    $("#llmHint").textContent = t("请填写接口地址和模型名称。");
    return;
  }
  send("llmConfig", {endpoint, model, api_key: $("#llmKey").value.trim()});
};
$("#insightSidebarToggle").onclick = () => setInsightSidebar(true);
$("#insightSidebarClose").onclick = () => setInsightSidebar(false);
$("#insightCancel").onclick = requestCancelInsight;
$("#insightFollowCancel").onclick = requestCancelInsight;
window.insightBatchCancelStep = function () {
  if (operation || !insightBatchCancelQueue.length) return;
  send("batchCancel", {id: insightBatchCancelQueue.shift()});
};
$("#insightBatchStop").onclick = () => {
  if (operation || !insightTarget || insightTarget.kind !== "batch") return;
  const active = studioConversationMembers(insightTarget.id).filter(insightBatchIsActive);
  if (!active.length) return;
  const ids = [...new Set(active.map(job => job.batch).filter(Boolean))];
  if (!ids.length) return;
  insightBatchNotice = t("正在停止批次…");
  $("#insightBatchStopHint").textContent = insightBatchNotice;
  $("#insightBatchStop").disabled = true;
  insightBatchCancelQueue = ids;
  insightBatchCancelTotal = 0;
  window.insightBatchCancelStep();
};

$("#insightForm").onsubmit = event => {
  event.preventDefault();
  sendInsightFollowup();
};
$("#insightInput").onkeydown = submitChatOnEnter;

function beginInsightLive(target) {
  if (typeof target === "string") target = {kind: "batch", id: target};
  if (!target || !target.id) return;
  insightBatchNotice = "";
  updateArchive(null);
  researchDirty = false;
  $("#researchNotes").open = false;
  $("#researchNotes").hidden = true;
  $("#researchMemory").hidden = true;
  $("#researchEntries").replaceChildren();
  $("#researchStatus").textContent = "";
  setInsightSidebar(false);
  insightTarget = target;
  insightReply = null;
  insightTurns = [];
  insightHistory = [];
  insightFollowStream = null;
  insightRefreshQuestion = null;
  insightEvidenceRefreshed = false;
  insightStream = {id: target.id, reasoning: "", text: "", digest: null, activity: []};
  insightDialog.dataset.batch = target.id;
  insightDialog.dataset.kind = target.kind;
  setInsightTitle();
  $("#insightMeta").replaceChildren(element("span",
    t(target.kind === "job" ? "正在读取任务结果…" : "正在读取批次结果…")));
  $("#insightLive").textContent = t("正在读取结果并准备证据摘要…");
  $("#insightTable").querySelector("tbody").replaceChildren();
  $("#insightInitial").hidden = true;
  $("#insightElapsed").textContent = "";
  $("#insightText").textContent = "";
  renderInsightActivity($("#insightActivity"), []);
  $("#insightSaved").textContent = "";
  $("#insightEvidenceCode").textContent = "";
  $("#insightEvidence").open = false;
  updateThinking($("#insightReasoning"), "", false);
  renderInsightFollowups();
  setFollowHint("");
  $("#insightInput").value = "";
  if (!window.studioInsightOpen?.()) window.studioOpenInsight?.();
  syncInsightButtons();
  renderInsightBatchRoster();
  scrollInsightTop();
  chatScrollState.insight.stick = true;
}

function startResultDiscussion(target, fresh = false) {
  if (operation || !target || !target.id) return;
  window.insightPending = target.id;
  beginInsightLive(target);
  send("resultOpen", {target: {kind: target.kind, id: target.id}, force: Boolean(fresh)});
}

function showNoResult(job) {
  updateArchive(null);
  $("#researchNotes").hidden = true;
  $("#researchMemory").hidden = true;
  $("#researchEntries").replaceChildren();
  researchDirty = false;
  insightBatchNotice = "";
  setInsightSidebar(false);
  insightTarget = job.batch ? {kind: "batch", id: job.batch} : {kind: "job", id: job.id};
  insightReply = null;
  insightStream = null;
  insightFollowStream = null;
  insightRefreshQuestion = null;
  insightEvidenceRefreshed = false;
  insightTurns = [];
  insightHistory = [];
  insightDialog.dataset.batch = insightTarget.id;
  insightDialog.dataset.kind = insightTarget.kind;
  setInsightTitle();
  $("#insightMeta").replaceChildren(element("span", t("暂无可讨论的结果")));
  $("#insightLive").textContent = t("尚无成功回传的结果。请在右侧详情中查看任务状态和参数。");
  $("#insightTable").querySelector("tbody").replaceChildren();
  $("#insightInitial").hidden = true;
  $("#insightElapsed").textContent = "";
  $("#insightText").textContent = "";
  renderInsightActivity($("#insightActivity"), []);
  $("#insightSaved").textContent = "";
  $("#insightEvidenceCode").textContent = "";
  $("#insightEvidence").open = false;
  updateThinking($("#insightReasoning"), "", false);
  renderInsightFollowups();
  setFollowHint("");
  $("#insightInput").value = "";
  if (!window.studioInsightOpen?.()) window.studioOpenInsight?.();
  syncInsightButtons();
  renderInsightBatchRoster();
}

function syncInsightButtons() {
  const streaming = Boolean(insightStream || insightFollowStream);
  const cancel = document.getElementById("insightCancel");
  cancel.hidden = !insightStream;
  cancel.disabled = false;
  cancel.textContent = t("取消解读");
  const followCancel = document.getElementById("insightFollowCancel");
  followCancel.hidden = !insightFollowStream;
  followCancel.disabled = false;
  followCancel.textContent = t("停止生成");
  const usable = Boolean(insightHistory.length) && !streaming;
  $("#insightInput").disabled = !usable;
  $("#insightSend").disabled = !usable;
}

function requestCancelInsight() {
  const initial = Boolean(insightStream);
  const follow = Boolean(insightFollowStream);
  if (!initial && !follow) return;
  if (!["batchExplain", "jobExplain", "resultFollowup", "resultOpen"].includes(operation)) return;
  if (initial) {
    const cancel = $("#insightCancel");
    if (cancel.disabled) return;
    cancel.disabled = true;
    $("#insightLive").textContent = t("正在取消解读…");
  }
  if (follow) {
    const cancel = $("#insightFollowCancel");
    if (cancel.disabled) return;
    cancel.disabled = true;
    setFollowHint(t("正在停止生成…"));
  }
  window.webkit.messageHandlers.cancelExplain.postMessage(null);
}

function sendInsightFollowup(recompute = null) {
  if (operation) return;
  if (!insightReply || !insightHistory.length) {
    return setFollowHint(t("请先等待初始解读完成。"), true);
  }
  if (insightStream || insightFollowStream) return;
  const value = $("#insightInput").value.trim();
  if (!value) return setFollowHint(t("请先输入一个追问。"), true);
  if (researchDirty) {
    inspectResearch("#researchNotes");
    $("#researchStatus").textContent = t("请先保存研究背景。");
    return;
  }
  if (!recompute && editFromChat(value)) return;
  if (!insightEvidenceRefreshed && insightDigestStale() && insightTarget?.kind === "batch") {
    insightRefreshQuestion = {value, recompute};
    setFollowHint(t("队列已有新结果，正在读取最新证据…"));
    send("resultRefresh", {id: insightTarget.id});
    return;
  }
  const history = [{role: "user", content: value}];
  const turn = {question: value, text: "", reasoning: "", streaming: true,
    reasoningOpen: null, error: null, meta: null, activity: []};
  insightTurns.push(turn);
  insightFollowStream = {turn, history};
  $("#insightInput").value = "";
  setFollowHint(t("模型正在思考…"));
  renderInsightFollowups();
  chatStickBottom(chatScrollState.insight);
  syncInsightButtons();
  const payload = {digest: insightReply.digest, history, revision: insightReply.revision};
  if ([...insightDialog.querySelectorAll(".artifact-card")].some(n=>n.dataset.artifact===selectedArtifact))
    payload.artifact_id=selectedArtifact;
  if (typeof recompute === "string") payload.recompute = recompute;
  if (insightEvidenceRefreshed) payload.refreshed = true;
  send("resultFollowup", payload);
}

window.insightProgress = function (payload) {
  if (!payload) return;
  if (payload.phase === "retrieval") {
    const event = insightActivityFromPayload(payload);
    if (event?.kind === "resolved") {
      const stream = insightFollowStream?.turn || insightStream;
      const previous = stream?.activity?.find(item => item.kind === "tool" && item.calls === event.calls);
      if (previous) Object.assign(previous, {status:event.status, by_step:event.by_step});
      if (insightFollowStream) renderInsightFollowups();
      else if (insightStream) renderInsightActivity($("#insightActivity"), insightStream.activity);
      return;
    }
    if (insightFollowStream) {
      const turn = insightFollowStream.turn;
      turn.activity = turn.activity || [];
      if (event) turn.activity.push(event);
      setFollowHint(retrievalLabel(payload));
      if (event) renderInsightFollowups();
    } else if (insightStream) {
      insightStream.activity = insightStream.activity || [];
      if (event) insightStream.activity.push(event);
      $("#insightLive").textContent = retrievalLabel(payload);
      if (event) {
        renderInsightActivity($("#insightActivity"), insightStream.activity);
        updateThinking($("#insightReasoning"), insightStream.reasoning, !insightStream.text);
      }
    }
    chatSyncBottom(chatScrollState.insight);
    return;
  }
  if (operation === "resultFollowup" && insightFollowStream) {
    const turn = insightFollowStream.turn;
    if (payload.phase === "reasoning") {
      turn.reasoning += payload.text || "";
      const block = $("#insightFollowups").lastElementChild?.querySelector(".turn-reasoning");
      if (block) updateThinking(block, turn.reasoning, !turn.text);
      else renderInsightFollowups();
      chatSyncBottom(chatScrollState.insight);
      return;
    }
    if (payload.phase === "text") {
      if (!turn.text) setFollowHint(t("模型正在生成…"));
      turn.text += payload.text || "";
    } else if (payload.phase === "done") setFollowHint(t("正在保存解读…"));
    renderInsightFollowups();
    chatSyncBottom(chatScrollState.insight);
    return;
  }
  if (!["batchExplain", "jobExplain", "resultOpen"].includes(operation) || !insightStream) return;
  const stream = insightStream;
  $("#insightInitial").hidden = false;
  if (payload.phase === "digest" && payload.digest) {
    stream.digest = payload.digest;
    renderInsight({digest: payload.digest, analysis: {text: "", reasoning_text: "", model: ""}, saved: ""}, {keepBottom: true});
    chatStickBottom(chatScrollState.insight);
    $("#insightLive").textContent = t("证据已就绪，正在等待模型响应…");
    return;
  }
  if (payload.phase === "reasoning") {
    stream.reasoning += payload.text || "";
    const block = $("#insightReasoning");
    updateThinking(block, stream.reasoning, !stream.text);
    $("#insightLive").textContent = t("模型正在思考…");
    chatSyncBottom(chatScrollState.insight);
    return;
  }
  if (payload.phase === "text") {
    if (!stream.text && payload.text) updateThinking($("#insightReasoning"), stream.reasoning, false);
    stream.text += payload.text || "";
    if (stream.text) renderInsightMarkdown($("#insightText"), stream.text);
    $("#insightLive").textContent = t("模型正在生成解读…");
    chatSyncBottom(chatScrollState.insight);
    return;
  }
  if (payload.phase === "done") {
    $("#insightLive").textContent = t("正在保存解读…");
  }
};

window.insightOperatorResult = function (action, reply) {
  if (action === "resultArtifact") { receiveArtifact(reply); return true; }
  if (action === "resultContext") {
    if (!reply.error) {
      Object.assign(insightReply, reply);
      renderResearchMemory(insightReply);
      researchDirty = Array.from(new FormData(researchForm)).some(([k,v]) => (reply.research[k] || "") !== v);
    }
    if (reply.error) inspectResearch("#researchNotes");
    $("#researchStatus").textContent = reply.error || t("已保存背景");
    return true;
  }
  if (action === "resultRefresh") {
    if (reply.error) {
      insightRefreshQuestion = null;
      setFollowHint(translateDiagnostic(reply.error), true);
      return true;
    }
    if (reply.digest) {
      Object.assign(insightReply,reply);
      insightReply.evidence_start = reply.evidence_start ?? 0;
      insightEvidenceRefreshed = true;
      renderInsight(insightReply);
      setFollowHint(t("证据已更新。"));
    }
    const question = insightRefreshQuestion;
    insightRefreshQuestion = null;
    if (question != null) {
      setTimeout(() => {
        if (operation) return;
        $("#insightInput").value = question.value;
        sendInsightFollowup(question.recompute);
      }, 0);
    }
    return true;
  }
  if (action === "resultOpen" && reply.state) {
    window.insightPending = null;
    insightStream = null;
    restoreInsightState(reply.state);
    setTimeout(renderInsightBatchRoster, 0);
    return true;
  }
  if (action === "resultOpen" && reply.remote_required) {
    window.insightPending = null;
    insightStream = null;
    const target = insightTarget ? {kind: insightTarget.kind, id: insightTarget.id} : null;
    setTimeout(() => {
      if (!target || operation) return;
      beginInsightLive(target);
      send(target.kind === "job" ? "jobExplain" : "batchExplain", {id: target.id});
    }, 0);
    return true;
  }
  if (action === "batchExplain" || action === "jobExplain" || action === "resultOpen") {
    window.insightPending = null;
    if (insightStream) updateThinking($("#insightReasoning"), insightStream.reasoning, false);
    setTimeout(render, 0);
    if (reply.cancelled) {
      insightStream = null;
      insightReply = null;
      insightHistory = [];
      syncInsightButtons();
      window.studioCloseInsight?.();
      const receipt = $("#receipt");
      receipt.hidden = false;
      receipt.className = "";
      delete receipt.dataset.receiptKind;
      delete receipt.dataset.receiptId;
      receipt.textContent = t("已取消解读。");
      return true;
    }
    if (reply.code === "llm_config_required") {
      const retry = insightTarget;
      insightStream = null;
      insightReply = null;
      insightHistory = [];
      window.studioCloseInsight?.();
      setTimeout(() => openLLMDialog(retry), 0);
      return true;
    }
    if (reply.error) {
      insightStream = null;
      insightReply = null;
      insightHistory = [];
      syncInsightButtons();
      if (window.studioInsightOpen?.()) {
        $("#insightLive").textContent = "";
        $("#insightInitial").hidden = false;
        $("#insightText").textContent = t("结果讨论失败：{error}", {error: translateDiagnostic(reply.error)});
      }
      showInsightError(reply.error);
      return true;
    }
    insightStream = null;
    renderInsight(reply, {keepBottom: true});
    chatSyncBottom(chatScrollState.insight);
    return true;
  }
  if (action === "resultFollowup") {
    setTimeout(render, 0);
    const stream = insightFollowStream;
    insightFollowStream = null;
    if (!stream) return true;
    const turn = stream.turn;
    turn.streaming = false;
    if (reply.cancelled) {
      turn.text = "";
      turn.cancelled = true;
      setFollowHint(t("已停止生成。"));
    } else if (reply.code === "llm_config_required") {
      turn.error = t("尚未配置大模型 API Key。请先点「模型设置」配置后重新发送这个问题。");
      setFollowHint(turn.error, true);
      $("#insightInput").value = turn.question;
    } else if (reply.error) {
      turn.text = "";
      turn.error = translateDiagnostic(reply.error);
      setFollowHint(turn.error, true);
      $("#insightInput").value = turn.question;
    } else {
      const analysis = reply.analysis || {};
      turn.text = String(analysis.text || "");
      turn.reasoning = String(analysis.reasoning_text || "");
      turn.meta = analysis;
      if (reply.memory) {
        insightReply.memory = reply.memory;
        insightReply.revision = reply.revision;
        renderResearchMemory(insightReply);
      }
      turn.activity = insightActivityFor(analysis);
      turn.error = null;
      insightHistory = [...stream.history, {role: "assistant", content: turn.text}];
      insightEvidenceRefreshed = false;
      setFollowHint("");
    }
    renderInsightFollowups();
    syncInsightButtons();
    chatSyncBottom(chatScrollState.insight);
    return true;
  }
  if (action === "batchCancel") {
    let more = false;
    if (reply.error) {
      insightBatchNotice = t("停止批次失败：{error}", {error: translateDiagnostic(reply.error)});
      insightBatchCancelQueue = [];
    } else {
      const n = Number(reply.cancelled_steps || 0);
      insightBatchCancelTotal += n;
      for (const job of jobs) {
        if (job.batch === reply.id && insightBatchIsActive(job)) job.state = "cancelled";
      }
      if (insightBatchCancelQueue.length) {
        insightBatchNotice = t("正在停止批次…");
        more = true;
      } else {
        const clean = !reply.cleanup || reply.cleanup.ok !== false;
        insightBatchNotice = clean
          ? t("已停止批次：取消 {n} 个未完成步骤。", {n: insightBatchCancelTotal})
          : t("已停止批次：取消 {n} 个步骤，但 Windows 清理未确认。", {n: insightBatchCancelTotal});
        insightBatchCancelTotal = 0;
      }
    }
    setTimeout(() => { renderInsightBatchRoster(); refresh(); }, 0);
    if (more) setTimeout(() => window.insightBatchCancelStep(), 0);
    return true;
  }
  if (action === "llmSettings") {
    if (reply.error) {
      $("#llmHint").className = "error";
      $("#llmHint").textContent = translateDiagnostic(reply.error);
    } else {
      fillLLMSettings(reply);
    }
    return true;
  }
  if (action === "llmConfig") {
    if (reply.error) {
      $("#llmHint").className = "error";
      $("#llmHint").textContent = translateDiagnostic(reply.error);
      return true;
    }
    llmHasKey = Boolean(reply.key_present);
    $("#llmKey").value = "";
    $("#llmKeyNote").textContent = llmKeyNote();
    $("#llmHint").className = "";
    $("#llmHint").textContent = t("已保存模型设置。");
    const next = llmPendingRetry;
    llmPendingRetry = null;
    if (next) {
      llmDialog.close();
      setTimeout(() => { startResultDiscussion(next); }, 0);
    }
    return true;
  }
  return false;
};

window.relocalizeInsight = function () {
  if (insightStream || insightFollowStream) return;
  if (insightReply && window.studioInsightOpen?.()) renderInsight(insightReply);
  else if (insightTarget) setInsightTitle();
  renderInsightFollowups();
  syncInsightButtons();
  renderInsightBatchRoster();
  if (llmSettingsReply) $("#llmKeyNote").textContent = llmKeyNote();
};

window.refreshInsightRoster = renderInsightBatchRoster;
