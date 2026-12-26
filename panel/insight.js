"use strict";

const insightDialog = $("#insight");
const llmDialog = $("#llmDialog");
let insightReply = null;
let insightStream = null;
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

function renderInsight(reply) {
  insightReply = reply;
  const digest = reply.digest;
  const batch = digest.batch;
  insightDialog.dataset.batch = batch.id;
  $("#insightTitle").textContent = t("批次解读 · {name}", {name: groupName(batch.id)});
  const meta = $("#insightMeta");
  meta.replaceChildren();
  const coverage = digest.coverage;
  const scientific = coverage.scientific_counts || {};
  const states = coverage.state_counts || {};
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
  const guide = $("#insightGuide");
  guide.replaceChildren(...(digest.reading_guide || []).map(text => element("li", t(text))));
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
  const reasoning = String(reply.analysis.reasoning_text || "").trim();
  const reasoningWasOpen = $("#insightReasoning").open;
  $("#insightReasoning").hidden = !reasoning;
  $("#insightReasoning").open = reasoningWasOpen;
  $("#insightReasoningText").textContent = reasoning;
  $("#insightSaved").textContent = reply.saved ? t("已保存：{path}", {path: reply.saved}) : "";
  $("#insightEvidenceCode").textContent = JSON.stringify(digest, null, 2);
  $("#insightEvidence").open = false;
  $("#insightLive").textContent = "";
  if (!insightDialog.open) insightDialog.showModal();
  syncInsightButtons();
  insightDialog.scrollTop = 0;
}

function scienceText(status) {
  return ({normal: "正常", review: "需复核", error: "异常"})[status] || status;
}

function showInsightError(message) {
  const receipt = $("#receipt");
  receipt.hidden = false;
  receipt.className = "error";
  delete receipt.dataset.receiptKind;
  delete receipt.dataset.receiptId;
  receipt.textContent = t("批次解读失败：{error}", {error: translateDiagnostic(message)});
}

function llmKeyNote() {
  return llmHasKey
    ? t("API Key 已保存在 macOS 登录钥匙串中；留空表示保留现有 Key。")
    : t("尚未保存 API Key；请输入你的 API Key。");
}

function openLLMDialog(retryBatch = null) {
  if (operation) return;
  llmPendingRetry = retryBatch;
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
$("#insightClose").onclick = () => insightDialog.close();
$("#insightDone").onclick = () => insightDialog.close();
$("#insightCancel").onclick = requestCancelInsight;
insightDialog.addEventListener("cancel", event => {
  if (insightStream) {
    event.preventDefault();
    requestCancelInsight();
  }
});
$("#insightAgain").onclick = () => {
  if (operation || !insightDialog.dataset.batch) return;
  beginInsightLive(insightDialog.dataset.batch);
  window.insightPending = insightDialog.dataset.batch;
  send("batchExplain", {id: insightDialog.dataset.batch});
};
$("#insightConfig").onclick = () => {
  openLLMDialog(insightDialog.dataset.batch || null);
};

function beginInsightLive(id) {
  insightReply = null;
  insightStream = {id, reasoning: "", text: "", digest: null, scrolled: false};
  insightDialog.dataset.batch = id;
  $("#insightTitle").textContent = t("批次解读 · {name}", {name: groupName(id)});
  $("#insightMeta").replaceChildren(element("span", t("正在读取批次结果…")));
  $("#insightLive").textContent = t("正在读取批次结果并准备证据摘要…");
  $("#insightGuide").replaceChildren();
  $("#insightTable").querySelector("tbody").replaceChildren();
  $("#insightText").textContent = "";
  $("#insightSaved").textContent = "";
  $("#insightEvidenceCode").textContent = "";
  $("#insightEvidence").open = false;
  const reasoning = $("#insightReasoning");
  reasoning.hidden = true;
  reasoning.open = false;
  $("#insightReasoningText").textContent = "";
  if (!insightDialog.open) insightDialog.showModal();
  syncInsightButtons();
  insightDialog.scrollTop = 0;
}

function syncInsightButtons() {
  const streaming = Boolean(insightStream);
  for (const id of ["insightClose", "insightDone", "insightAgain", "insightConfig"]) {
    const node = document.getElementById(id);
    if (node) node.hidden = streaming;
  }
  const cancel = document.getElementById("insightCancel");
  cancel.hidden = !streaming;
  cancel.textContent = t("取消解读");
}

function requestCancelInsight() {
  if (!insightStream || operation !== "batchExplain") return;
  const cancel = $("#insightCancel");
  if (cancel.disabled) return;
  cancel.disabled = true;
  $("#insightLive").textContent = t("正在取消解读…");
  window.webkit.messageHandlers.cancelExplain.postMessage(null);
}

window.insightProgress = function (payload) {
  if (operation !== "batchExplain" || !insightStream || !payload) return;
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
  if (action === "batchExplain") {
    const pendingId = window.insightPending || insightDialog.dataset.batch || null;
    window.insightPending = null;
    setTimeout(render, 0);
    if (reply.cancelled) {
      insightStream = null;
      syncInsightButtons();
      if (insightDialog.open) insightDialog.close();
      const receipt = $("#receipt");
      receipt.hidden = false;
      receipt.className = "";
      delete receipt.dataset.receiptKind;
      delete receipt.dataset.receiptId;
      receipt.textContent = t("已取消解读。");
      return true;
    }
    if (reply.code === "llm_config_required") {
      insightStream = null;
      if (insightDialog.open) insightDialog.close();
      setTimeout(() => openLLMDialog(pendingId), 0);
      return true;
    }
    if (reply.error) {
      insightStream = null;
      syncInsightButtons();
      if (insightDialog.open) {
        $("#insightLive").textContent = "";
        $("#insightText").textContent = t("批次解读失败：{error}", {error: translateDiagnostic(reply.error)});
      }
      showInsightError(reply.error);
      return true;
    }
    insightStream = null;
    renderInsight(reply);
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
      setTimeout(() => {
        window.insightPending = next;
        beginInsightLive(next);
        send("batchExplain", {id: next});
      }, 0);
    }
    return true;
  }
  return false;
};

window.relocalizeInsight = function () {
  if (insightStream) return;
  if (insightReply && insightDialog.open) renderInsight(insightReply);
  if (llmSettingsReply) $("#llmKeyNote").textContent = llmKeyNote();
};
