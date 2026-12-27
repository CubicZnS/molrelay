"use strict";

const insightDialog = $("#studioInsight");
const llmDialog = $("#llmDialog");

function scrollInsightTop() {
  const scroll = document.getElementById("insightScroll");
  if (scroll) scroll.scrollTop = 0;
  else insightDialog.scrollTop = 0;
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
let llmSettingsReply = null;
let llmPendingRetry = null;
let llmHasKey = false;

function appendInline(node, text) {
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let start = 0, match;
  while ((match = pattern.exec(text))) {
    if (match.index > start) node.append(document.createTextNode(text.slice(start, match.index)));
    const token = match[0];
    if (token.startsWith("**")) {
      const strong = document.createElement("strong");
      strong.textContent = token.slice(2, -2);
      node.append(strong);
    } else {
      const code = document.createElement("code");
      code.textContent = token.slice(1, -1);
      node.append(code);
    }
    start = pattern.lastIndex;
  }
  if (start < text.length) node.append(document.createTextNode(text.slice(start)));
}

function renderInsightMarkdown(target, text) {
  target.replaceChildren();
  let list = null;
  const flush = () => { if (list) { target.append(list); list = null; } };
  for (const raw of String(text || "").split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) { flush(); continue; }
    const heading = /^(#{2,4})\s+(.*)$/.exec(line);
    if (heading) {
      flush();
      const node = document.createElement(heading[1].length <= 2 ? "h3" : "h4");
      appendInline(node, heading[2]);
      target.append(node);
      continue;
    }
    const bullet = /^[-*]\s+(.*)$/.exec(line);
    if (bullet) {
      if (!list) list = document.createElement("ul");
      const item = document.createElement("li");
      appendInline(item, bullet[1]);
      list.append(item);
      continue;
    }
    flush();
    const paragraph = document.createElement("p");
    appendInline(paragraph, line);
    target.append(paragraph);
  }
  flush();
}

function insightStepState(step) {
  return t((badges[step.state] || [step.state])[0]);
}

function scienceText(status) {
  return ({normal: "正常", review: "需复核", error: "异常"})[status] || status;
}

let insightBatchNotice = "";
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
  const members = jobs.filter(job => job.batch === insightTarget.id);
  const counts = stateCounts(members);
  const order = ["running", "claimed", "queued", "waiting", "blocked", "succeeded", "failed", "cancelled", "stale", "returning"];
  const countText = order.filter(state => counts[state]).map(state => {
    return t((badges[state] || [state])[0]) + " " + counts[state];
  }).join(" · ");
  $("#insightBatchSummary").textContent = t("{n} 步", {n: members.length}) +
    (countText ? " · " + countText : "") + " · " + t("含未完成步骤");
  $("#insightBatchStopHint").textContent = insightBatchNotice;
  const keys = new Map();
  for (const step of (insightReply?.digest?.steps || [])) {
    if (step.job_id && step.key) keys.set(step.job_id, step.key);
  }
  const keyOf = job => keys.get(job.id) || (typeof job.step === "string" ? job.step : "");
  const ordered = [...members].sort((a, b) =>
    keyOf(a).localeCompare(keyOf(b), undefined, {numeric: true}) || a.id.localeCompare(b.id));
  const host = $("#insightBatchRows");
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
      const row = element("div", null, "insight-batch-row");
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
    }
  }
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
    return job ? job.name : target.id.slice(0, 8);
  }
  return groupName(target.id);
}

function setInsightTitle(prefix = "结果讨论 · {name}") {
  $("#insightTitle").textContent = t(prefix, {name: insightName()});
}

function setFollowHint(text, error = false) {
  const node = $("#insightFollowHint");
  node.className = error ? "error" : "";
  node.textContent = text || "";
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
  assistant.append(element("div", t("AI 基于证据回答"), "turn-role"));
  if (turn.reasoning) {
    const details = document.createElement("details");
    details.className = "turn-reasoning";
    details.open = Boolean(turn.streaming) || Boolean(turn.reasoningOpen);
    details.append(element("summary", t("思考过程（模型返回的 reasoning）")));
    details.append(element("pre", turn.reasoning));
    details.ontoggle = () => { turn.reasoningOpen = details.open; };
    assistant.append(details);
  }
  if (turn.text) {
    const text = document.createElement("div");
    text.className = "insight-text";
    renderInsightMarkdown(text, turn.text);
    assistant.append(text);
  }
  if (turn.streaming) {
    assistant.append(element("p", turn.text || turn.reasoning ? t("模型正在生成…") : t("模型正在思考…"), "turn-meta"));
  }
  if (turn.error) assistant.append(element("p", turn.error, "turn-error"));
  if (turn.cancelled) assistant.append(element("p", t("讨论已取消。"), "turn-meta"));
  if (turn.meta) {
    const bits = [];
    if (turn.meta.model) bits.push(turn.meta.model);
    if (turn.meta.elapsed_seconds != null) bits.push(t("模型用时 {n} 秒", {n: Number(turn.meta.elapsed_seconds).toFixed(1)}));
    if (turn.meta.usage && turn.meta.usage.total_tokens != null) bits.push(turn.meta.usage.total_tokens + " tokens");
    if (bits.length) assistant.append(element("p", bits.join(" · "), "turn-meta"));
  }
  wrap.append(assistant);
  return wrap;
}

function renderInsightFollowups() {
  const host = $("#insightFollowups");
  host.replaceChildren(...insightTurns.map(insightTurnNode));
}

function renderInsight(reply) {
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
  const coverage = digest.coverage;
  const scientific = coverage.scientific_counts || {};
  const states = coverage.state_counts || {};
  if (insightTarget.kind === "job") meta.append(element("span", t("单任务")));
  for (const text of [
    t("{n} 步", {n: coverage.total}),
    t("正常 {n}", {n: scientific.normal || 0}),
    t("需复核 {n}", {n: scientific.review || 0}),
    t("失败 {n}", {n: states.failed || 0}),
  ]) meta.append(element("span", text));
  meta.append(element("code", batch.id));
  const model = reply.analysis && reply.analysis.model;
  if (model) meta.append(element("span", "LLM · " + model));
  const elapsed = Number(reply.analysis && reply.analysis.elapsed_seconds);
  if (Number.isFinite(elapsed)) {
    meta.append(element("span", t("模型用时 {n} 秒", {n: elapsed.toFixed(1)})));
  }
  if (batch.state === "open") meta.append(element("span", t("批次尚未结束；这是当前快照。")));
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
  renderInsightMarkdown($("#insightText"), reply.analysis.text || "");
  if (!insightHistory.length && reply.analysis && reply.analysis.text) {
    insightHistory = [{role: "assistant", content: reply.analysis.text}];
  }
  const reasoning = String(reply.analysis.reasoning_text || "").trim();
  const reasoningWasOpen = $("#insightReasoning").open;
  $("#insightReasoning").hidden = !reasoning;
  $("#insightReasoning").open = reasoningWasOpen;
  $("#insightReasoningText").textContent = reasoning;
  $("#insightSaved").textContent = reply.saved ? t("已保存：{path}", {path: reply.saved}) : "";
  $("#insightEvidenceCode").textContent = JSON.stringify(digest, null, 2);
  $("#insightEvidence").open = false;
  $("#insightLive").textContent = "";
  if (!window.studioInsightOpen?.()) window.studioOpenInsight?.();
  renderInsightFollowups();
  syncInsightButtons();
  renderInsightBatchRoster();
  scrollInsightTop();
}

function restoreInsightState(state) {
  const digest = state && state.digest;
  if (!digest) return;
  const target = state.target && state.target.id
    ? state.target : (digest.target && digest.target.id ? digest.target : {kind: "batch", id: digest.batch.id});
  insightTarget = {kind: target.kind === "job" ? "job" : "batch", id: target.id};
  const initial = state.initial && typeof state.initial === "object" ? state.initial : {text: ""};
  insightReply = {digest, analysis: initial, saved: state.saved || "", local_paths: state.local_paths || []};
  insightHistory = Array.isArray(state.history) && state.history.length
    ? state.history.map(row => ({role: row.role, content: row.content}))
    : [{role: "assistant", content: initial.text || ""}];
  insightTurns = (Array.isArray(state.turns) ? state.turns : []).map(turn => ({
    question: turn.question || "", text: turn.text || "", reasoning: turn.reasoning || "",
    streaming: false, error: null, cancelled: false, meta: {model: turn.model, elapsed_seconds: turn.elapsed_seconds, usage: turn.usage},
  }));
  insightStream = null;
  insightFollowStream = null;
  renderInsight(insightReply);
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
$("#insightClose").onclick = () => window.studioCloseInsight?.();
$("#insightSidebarToggle").onclick = () => setInsightSidebar(true);
$("#insightSidebarClose").onclick = () => setInsightSidebar(false);
$("#insightCancel").onclick = requestCancelInsight;
$("#insightFollowCancel").onclick = requestCancelInsight;
$("#insightBatchStop").onclick = () => {
  if (operation || !insightTarget || insightTarget.kind !== "batch") return;
  const active = jobs.filter(job => job.batch === insightTarget.id && insightBatchIsActive(job));
  if (!active.length) return;
  insightBatchNotice = t("正在停止批次…");
  $("#insightBatchStopHint").textContent = insightBatchNotice;
  $("#insightBatchStop").disabled = true;
  send("batchCancel", {id: insightTarget.id});
};

$("#insightForm").onsubmit = event => {
  event.preventDefault();
  sendInsightFollowup();
};
$("#insightInput").onkeydown = event => {
  if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
    event.preventDefault();
    $("#insightForm").requestSubmit();
  }
};

function beginInsightLive(target) {
  if (typeof target === "string") target = {kind: "batch", id: target};
  if (!target || !target.id) return;
  insightBatchNotice = "";
  setInsightSidebar(false);
  insightTarget = target;
  insightReply = null;
  insightTurns = [];
  insightHistory = [];
  insightFollowStream = null;
  insightStream = {id: target.id, reasoning: "", text: "", digest: null, scrolled: false};
  insightDialog.dataset.batch = target.id;
  insightDialog.dataset.kind = target.kind;
  setInsightTitle();
  $("#insightMeta").replaceChildren(element("span",
    t(target.kind === "job" ? "正在读取任务结果…" : "正在读取批次结果…")));
  $("#insightLive").textContent = t("正在读取结果并准备证据摘要…");
  $("#insightTable").querySelector("tbody").replaceChildren();
  $("#insightText").textContent = "";
  $("#insightSaved").textContent = "";
  $("#insightEvidenceCode").textContent = "";
  $("#insightEvidence").open = false;
  const reasoning = $("#insightReasoning");
  reasoning.hidden = true;
  reasoning.open = false;
  $("#insightReasoningText").textContent = "";
  renderInsightFollowups();
  setFollowHint("");
  $("#insightInput").value = "";
  if (!window.studioInsightOpen?.()) window.studioOpenInsight?.();
  syncInsightButtons();
  renderInsightBatchRoster();
  scrollInsightTop();
}

function startResultDiscussion(target, fresh = false) {
  if (operation || !target || !target.id) return;
  window.insightPending = target.id;
  beginInsightLive(target);
  send("resultOpen", {target: {kind: target.kind, id: target.id}, force: Boolean(fresh)});
}

window.openResultDiscussionForJob = function (jobId) {
  const job = jobs.find(item => item.id === jobId);
  if (!job) return;
  if (job.batch) {
    const hasResult = jobs.some(item => item.batch === job.batch && item.state === "succeeded");
    if (hasResult) return startResultDiscussion({kind: "batch", id: job.batch});
    return showNoResult(job);
  }
  if (job.state === "succeeded") return startResultDiscussion({kind: "job", id: job.id});
  return showNoResult(job);
};

function showNoResult(job) {
  insightBatchNotice = "";
  setInsightSidebar(false);
  insightTarget = job.batch ? {kind: "batch", id: job.batch} : {kind: "job", id: job.id};
  insightReply = null;
  insightStream = null;
  insightFollowStream = null;
  insightTurns = [];
  insightHistory = [];
  insightDialog.dataset.batch = insightTarget.id;
  insightDialog.dataset.kind = insightTarget.kind;
  setInsightTitle();
  $("#insightMeta").replaceChildren(element("span", t("暂无可讨论的结果")));
  $("#insightLive").textContent = t("这个任务还没有成功回传的结果，暂时不能与 AI 讨论。可在下方展开任务详情查看状态和参数。");
  $("#insightTable").querySelector("tbody").replaceChildren();
  $("#insightText").textContent = "";
  $("#insightSaved").textContent = "";
  $("#insightEvidenceCode").textContent = "";
  $("#insightEvidence").open = false;
  $("#insightReasoning").hidden = true;
  $("#insightReasoningText").textContent = "";
  renderInsightFollowups();
  setFollowHint("");
  $("#insightInput").value = "";
  if (!window.studioInsightOpen?.()) window.studioOpenInsight?.();
  syncInsightButtons();
  renderInsightBatchRoster();
}

function syncInsightButtons() {
  const streaming = Boolean(insightStream || insightFollowStream);
  const close = document.getElementById("insightClose");
  if (close) close.hidden = streaming;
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

function sendInsightFollowup() {
  if (operation) return;
  if (!insightReply || !insightHistory.length) {
    return setFollowHint(t("请先等待初始解读完成。"), true);
  }
  if (insightStream || insightFollowStream) return;
  const value = $("#insightInput").value.trim();
  if (!value) return setFollowHint(t("请先输入一个追问。"), true);
  if (insightHistory.length + 2 > 24) return setFollowHint(t("对话较长，请重新打开这个结果。"), true);
  const history = [...insightHistory, {role: "user", content: value}];
  const turn = {question: value, text: "", reasoning: "", streaming: true,
    reasoningOpen: true, error: null, meta: null};
  insightTurns.push(turn);
  insightFollowStream = {turn, history};
  $("#insightInput").value = "";
  setFollowHint(t("模型正在思考…"));
  renderInsightFollowups();
  syncInsightButtons();
  send("resultFollowup", {digest: insightReply.digest, history});
}

window.insightProgress = function (payload) {
  if (!payload) return;
  if (operation === "resultFollowup" && insightFollowStream) {
    const turn = insightFollowStream.turn;
    if (payload.phase === "reasoning") turn.reasoning += payload.text || "";
    else if (payload.phase === "text") turn.text += payload.text || "";
    else if (payload.phase === "done") setFollowHint(t("正在保存解读…"));
    renderInsightFollowups();
    return;
  }
  if (!["batchExplain", "jobExplain", "resultOpen"].includes(operation) || !insightStream) return;
  const stream = insightStream;
  if (payload.phase === "digest" && payload.digest) {
    stream.digest = payload.digest;
    renderInsight({digest: payload.digest, analysis: {text: "", reasoning_text: "", model: ""}, saved: ""});
    $("#insightLive").textContent = t("证据已就绪，正在等待模型响应…");
    return;
  }
  if (payload.phase === "reasoning") {
    stream.reasoning += payload.text || "";
    const block = $("#insightReasoning");
    block.hidden = false;
    block.open = true;
    $("#insightReasoningText").textContent = stream.reasoning;
    $("#insightLive").textContent = t("模型正在思考…");
    if (!stream.scrolled) {
      stream.scrolled = true;
      block.scrollIntoView({block: "nearest"});
    }
    return;
  }
  if (payload.phase === "text") {
    stream.text += payload.text || "";
    if (stream.text) renderInsightMarkdown($("#insightText"), stream.text);
    $("#insightLive").textContent = t("模型正在生成解读…");
    return;
  }
  if (payload.phase === "done") {
    $("#insightLive").textContent = t("正在保存解读…");
  }
};

window.insightOperatorResult = function (action, reply) {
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
        $("#insightText").textContent = t("结果讨论失败：{error}", {error: translateDiagnostic(reply.error)});
      }
      showInsightError(reply.error);
      return true;
    }
    insightStream = null;
    renderInsight(reply);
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
      turn.cancelled = true;
      setFollowHint(t("已停止生成。"));
    } else if (reply.code === "llm_config_required") {
      turn.error = t("尚未配置大模型 API Key。请先点「模型设置」配置后重新发送这个问题。");
      setFollowHint(turn.error, true);
      $("#insightInput").value = turn.question;
    } else if (reply.error) {
      turn.error = translateDiagnostic(reply.error);
      setFollowHint(turn.error, true);
      $("#insightInput").value = turn.question;
    } else {
      const analysis = reply.analysis || {};
      turn.text = String(analysis.text || "");
      turn.reasoning = String(analysis.reasoning_text || "");
      turn.meta = analysis;
      turn.error = null;
      insightHistory = [...stream.history, {role: "assistant", content: turn.text}];
      setFollowHint("");
    }
    renderInsightFollowups();
    syncInsightButtons();
    return true;
  }
  if (action === "batchCancel") {
    if (reply.error) {
      insightBatchNotice = t("停止批次失败：{error}", {error: translateDiagnostic(reply.error)});
    } else {
      const n = Number(reply.cancelled_steps || 0);
      const clean = !reply.cleanup || reply.cleanup.ok !== false;
      insightBatchNotice = clean
        ? t("已停止批次：取消 {n} 个未完成步骤。", {n})
        : t("已停止批次：取消 {n} 个步骤，但 Windows 清理未确认。", {n});
      for (const job of jobs) {
        if (job.batch === insightTarget?.id && insightBatchIsActive(job)) job.state = "cancelled";
      }
    }
    setTimeout(() => { renderInsightBatchRoster(); refresh(); }, 0);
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
