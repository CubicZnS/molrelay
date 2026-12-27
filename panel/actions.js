"use strict";
const editor = $("#create"), source = $("#source"), proceed = $("#proceed");
const modes = {
  drawing:["","支持单分子 MOL V2000 / V3000、受限 CDXML 或复制为 SMILES。"],
  text: ["计算乙醇在水中的结构优化和频率，4 核，8 GB", "本机解析 · 输入常见分子名或 CAS 号和计算要求"],
  cas: ["64-17-5", "离线查询 · 超过 7 万条记录，未收录时可用 SMILES 或 XYZ"],
  smiles: ["CCO", "输入单个分子的 SMILES，检查电荷和立体化学"],
  xyz: ["选择文件或粘贴带原子数和注释行的 XYZ 坐标", "单帧 XYZ · 坐标单位为 Å"]
};
const fields = Array.from($("#settings").querySelectorAll("select, input"));
$("#final_basis").replaceChildren(...Array.from($("#basis").options,o=>o.cloneNode(true)));
const defaults = Object.fromEntries(fields.map(f=>[f.id, f.type==="checkbox"? false : f.value]));
defaults.final_basis = "Def2TZVP";
let mode, previewID, operation, parsed, ref, templates=[];
let downloadProgressState = null;
function templateInfo(tmpl=templates.find(item=>item.id===$("#task").value)) {
  $("#template").textContent = !tmpl || $("#settings").hidden ? "" :
    [tmpl.version, t(tmpl.level), t("1 个任务"), tmpl.steps.join(" → "), t(tmpl.scope)].join(" · ");
}
const sources = {};
function applyOptions(values) {
  for (const field of fields) {
    if (field.type==="checkbox") field.checked = values[field.id];
    else field.value = values[field.id] ?? defaults[field.id];
  }
  $("#final_basis").parentElement.hidden = $("#task").value !== "refine";
}
function readOptions() {
  const options = {};
  for (const f of fields) {
    if (f.id==="final_basis" && $("#task").value !== "refine") continue;
    if (!f.reportValidity()) return null;
    options[f.id] = f.type==="checkbox" ? f.checked : f.type==="number" ? f.valueAsNumber : f.value || null;
  }
  return options;
}
function hint(message, error=false) {
  const target = ["openCube","chooseCubes"].includes(operation) ? $("#cloud-status")
    : operation === "recover" ? $("#recover-hint")
    : operation === "cancel" ? $("#cancel-hint")
    : operation === "appendCubes" ? $("#append-hint")
    : ["download","note"].includes(operation) ? $("#download p") : $("#hint");
  target.className = error ? "error" : "";
  target.textContent = message;
}
function paintDownloadProgress() {
  const wrap = $("#download-progress");
  if (!wrap) return;
  if (!downloadProgressState) {
    wrap.hidden = true;
    return;
  }
  const state = downloadProgressState;
  const known = state.total > 0;
  const percent = known ? Math.max(0, Math.min(100, Math.round(state.done * 100 / state.total))) : 0;
  $("#download-progress-fill").style.width = percent + "%";
  $("#download-progress-track").setAttribute("aria-valuenow", String(percent));
  const text = !known
    ? t("正在连接 Mac mini，等待下载数据…")
    : state.done >= state.total
    ? t("已下载，正在校验并分析…")
    : t("正在下载 {file} · {done} / {total} MB", {
        file: state.file,
        done: (state.done / 1000000).toFixed(1),
        total: (state.total / 1000000).toFixed(1),
      });
  $("#download-progress-label").textContent = text;
  $("#download-progress-track").setAttribute("aria-valuetext", text);
  wrap.hidden = false;
}
function beginDownloadProgress() {
  downloadProgressState = {done: 0, total: 0, file: ""};
  paintDownloadProgress();
}
function clearDownloadProgress() {
  downloadProgressState = null;
  paintDownloadProgress();
  $("#download-progress-fill").style.width = "0%";
  $("#download-progress-track").setAttribute("aria-valuenow", "0");
  $("#download-progress-track").removeAttribute("aria-valuetext");
  $("#download-progress-label").textContent = "";
}
window.downloadProgress = function (payload) {
  if (operation !== "download" || !payload) return;
  const total = Number(payload.total), done = Number(payload.done);
  if (!Number.isFinite(total) || !Number.isFinite(done) || total <= 0) return;
  downloadProgressState = {done: Math.min(Math.max(done, 0), total), total, file: String(payload.file || "…")};
  paintDownloadProgress();
};
function invalidate(inputChanged, discard=inputChanged) {
  if (previewID || (inputChanged && ref)) {
    window.webkit.messageHandlers.operator.postMessage({action:"invalidate",discard:!!discard});
  }
  previewID = null;
  $("#verified").checked = false;
  $("#verified").parentElement.hidden = true;
  if (inputChanged) {
    ref=null;
    $("#original").parentElement.hidden=true;
    displayModel(null);
  }
  $("#deck").hidden = true;
  if (inputChanged) {
    parsed = false;
    $("#identity").textContent = t(modes[mode][1]);
    if (mode==="text") applyOptions(defaults);
  }
  $("#settings").hidden = mode==="text" && !parsed;
  $("#final_basis").parentElement.hidden = $("#task").value !== "refine";
  templateInfo();
  proceed.textContent = t("生成预览");
  hint(t(mode==="text" && !parsed ? "未指定的参数会在预览中显示默认值。" : "修改后请重新预览。"));
}
function choose(next) {
  if (mode) sources[mode] = source.value;
  mode = next;
  source.value = sources[mode] || "";
  source.placeholder = t(modes[mode][0]);
  source.maxLength = mode==="xyz" ? 65536 : 500;
  $("#import").hidden = mode!=="xyz";
  for (const b of document.querySelectorAll(".modes button")) b.setAttribute("aria-pressed",String(b.dataset.mode===mode));
  invalidate(true);
  source.hidden = mode==="drawing";
  $("#reader").hidden = mode!=="drawing";
  (source.hidden?$("#pick"):source).focus();
}
function busy(value) {
  if ($("#saveNote")) $("#saveNote").disabled=$("#review textarea").disabled=value;
  $("fieldset").disabled = proceed.disabled = $("#dismiss").disabled = value;
  $("#download button").disabled = $("#close").disabled = value;
  $("#recover-button").disabled = value;
  $("#recoverAll").disabled = $("#newBatch").disabled = $("#new").disabled = value;
  $("#cancel-button").disabled = value;
  $("#append-cube").disabled = value;
  $("#append-mode").disabled = value;
  $("#cloud-folder").disabled = value;
  for (const button of $("#cloud-files").children) button.disabled = value || button.dataset.large === "true";
}
function send(action, payload={}) {
  if (operation) return;
  if (["pasteDrawing","selectDrawing","conformer"].includes(action) && editor.open) {
    invalidate(true, action!=="conformer");
  }
  operation = action;
  busy(true);
  if (action === "download") beginDownloadProgress();
  hint(t({openCube:"正在加载电子云…",chooseCubes:"请选择结果目录…",note:"正在追加复核意见…",catalog:"正在读取模板…",pasteDrawing:"正在解析剪贴板…",selectDrawing:"请选择单分子文件…",conformer:"正在核对构象…",preview:"正在本机生成输入…",submit:"正在提交到 Mac mini…",download:"正在准备下载并校验文件…",recover:"正在恢复任务…",recoverAll:"正在一键恢复…",cancel:"正在取消并清理…",batchCancel:"正在停止批次…",appendCubes:"正在追加生成电子结构文件…",batchExplain:"正在读取结果并请大模型解读…",llmSettings:"正在读取模型设置…",llmConfig:"正在保存模型设置…",import:"请选择 XYZ 文件…"}[action]));
  window.webkit.messageHandlers.operator.postMessage({action,...payload});
}
function recoverAllText() {
  const receipt = $("#receipt");
  const count = Number(receipt.dataset.recoverCount || 0);
  const first = count
    ? t("一键恢复：已把 {n} 个中断任务标为失败，并以同名新任务重新排队。", {n: count})
    : t("一键恢复：没有需要恢复的中断任务。");
  const state = receipt.dataset.workerState;
  let worker = "";
  if (state === "online") worker = t("win01 worker 心跳正常。");
  else if (state === "started") worker = t("win01 worker 已启动。");
  else if (state === "timeout") worker = t("win01 worker 启动后尚未收到心跳，请检查 Windows 登录状态。");
  else if (state === "error") worker = t("win01 worker 启动失败，请检查 Windows 登录任务。");
  return [first, worker].filter(Boolean).join(" ");
}
function operatorResult(reply) {
  const action = operation;
  if (action === "download") clearDownloadProgress();
  if (window.studioOperatorResult && window.studioOperatorResult(action, reply)) {
    busy(false);
    operation = null;
    return;
  }
  if (window.batchOperatorResult && window.batchOperatorResult(action, reply)) {
    operation = null;
    return;
  }
  busy(false);
  if (window.insightOperatorResult) {
    try {
      if (window.insightOperatorResult(action, reply)) {
        operation = null;
        return;
      }
    } catch (error) {
      operation = null;
      window.insightPending = null;
      const receipt = $("#receipt");
      receipt.hidden = false;
      receipt.className = "error";
      delete receipt.dataset.receiptKind;
      delete receipt.dataset.receiptId;
      receipt.textContent = t("解读显示失败：{error}", {
        error: String((error && error.message) || error || "unknown"),
      });
      setTimeout(render, 0);
      return;
    }
  }
  if (action === "recoverAll") {
    const receipt = $("#receipt");
    receipt.hidden = false;
    delete receipt.dataset.receiptId;
    if (reply.error) {
      receipt.className = "error";
      receipt.textContent = translateDiagnostic(reply.error);
      receipt.dataset.receiptKind = "recoverAllError";
    } else {
      receipt.className = "";
      receipt.dataset.receiptKind = "recoverAll";
      receipt.dataset.recoverCount = String(reply.count ?? 0);
      receipt.dataset.workerState = String(reply.worker ?? "");
      receipt.textContent = recoverAllText();
      filter = 0;
      $("input[type=search]").value = "";
      refresh();
    }
    operation = null;
    return;
  }
  if (action==="catalog" && reply.templates) {
    templates=reply.templates;
    $("#task").replaceChildren(...templates.map(tmpl=>new Option(t(tmpl.name),tmpl.id)));
    defaults.task="optfreq";
    applyOptions(defaults);
    if (molecule) $("#charge").value=molecule.charge;
    templateInfo();
    hint(t("选择来源后核对结构和计算条件。"));
  } else if (reply.error) {
    hint(translateDiagnostic(reply.error), true);
  } else if (reply.cancelled) {
    hint(t("操作已取消。"));
  } else if (reply.ref && reply.structure) {
    ref=reply.ref;
    displayModel(reply.structure);
    $("#original").parentElement.hidden=!reply.structure.has3d;
    $("#original").checked=reply.structure.origin==="MOL 3D";
    $("#charge").value=reply.structure.charge;
    $("#identity").textContent=reply.structure.format+" · "+reply.structure.source_sha256.slice(0,12);
    hint(t("请核对电荷和多重度，确认三维结构后生成预览。"));
  } else if (action==="import") {
    source.value = reply.xyz;
    invalidate(true);
  } else if (action==="preview") {
    if (mode==="drawing" && ref!==reply.structure?.conformer) {
      invalidate(true);
      hint(t("三维构象已更改，请重新导入。"),true);
      operation=null;
      return;
    }
    displayModel(reply.structure,mode==="drawing");
    parsed = true;
    previewID = reply.id;
    $("#identity").textContent = t("本机解析 · {identity}", {identity:reply.identity});
    $("#settings").hidden = false;
    applyOptions(reply.options);
    templateInfo(reply.template);
    $("#verified").parentElement.hidden=false;
    $("#deck").hidden = false;
    $("#deck").open = true;
    $("#deck summary").textContent = t("Gaussian 输入预览 · {n} 个原子", {n:reply.atoms});
    $("#deck pre").textContent = reply.deck;
    proceed.textContent = t("确认提交");
    $("#verified").scrollIntoView({block:"center"});
    const task = reply.options.task;
    if (task.startsWith("irc") || task==="ts") hint(t("请确认已提供合适的过渡态结构和自旋。"));
    else if (task==="freq" && mode!=="xyz") hint(t("当前初始构型未经优化。判断极小点建议选择“优化 + 频率”。"));
    else hint(t("核对结构、电荷和自旋后提交。"));
  } else if (action==="submit") {
    previewID=null;
    editor.close();
    $("#receipt").hidden = false;
    $("#receipt").textContent = t("Mac mini 已接收 · {id}", {id:reply.id});
    $("#receipt").dataset.receiptKind = "job";
    $("#receipt").dataset.receiptId = reply.id;
    filter = 0;
    $("input[type=search]").value = "";
    refresh();
  } else if (action==="note") {
    const input=$("#review textarea");
    input.before(element("p",t("已追加 · {note}", {note:input.value.trim()})));
    input.value="";
    hint(t("复核意见已单独保存，原判定未修改。"));
  } else if (action==="chooseCubes") {
    operation = null;
    receiveCubeFiles(reply);
    return;
  } else if (action==="openCube") {
    hint(t("已打开 {file}", {file:reply.opened}));
  } else if (action==="download") {
    requestCubeFiles();
    hint(t(reply.via === "windows-relay" ? "已校验并保存，已在访达中显示（经 Windows 中转）。" : "已校验并保存，已在访达中显示。"));
    showReview(reply);
  } else if (action==="recover") {
    $("#receipt").hidden = false;
    $("#receipt").textContent = t("已恢复 · 新任务 ID {id}", {id:reply.id});
    $("#receipt").dataset.receiptKind = "recover";
    $("#receipt").dataset.receiptId = reply.id;
    window.studioCloseTask?.();
    filter = 0;
    $("input[type=search]").value = "";
    refresh();
  } else if (action==="appendCubes") {
    requestCubeFiles();
    hint(t("已追加生成并校验 {files}。", {files: (reply.files || []).join("、")}));
  } else if (action==="cancel") {
    const receipt = $("#receipt");
    receipt.hidden = false;
    receipt.className = "";
    delete receipt.dataset.recoverCount;
    delete receipt.dataset.workerState;
    const done = reply.cleanup && reply.cleanup.ok;
    receipt.dataset.receiptKind = done ? "cancel" : "cancelPartial";
    receipt.dataset.receiptId = reply.id;
    receipt.textContent = t(done ? "已取消任务并清理相关文件。" : "已取消任务，但相关文件/进程清理未确认，请检查 Windows。");
    window.studioCloseTask?.();
    filter = 0;
    $("input[type=search]").value = "";
    refresh();
  }
  operation = null;
  if (action==="drop" && !templates.length && reply.structure) send("catalog");
}
$("#new").onclick = () => {
  for (const key of Object.keys(sources)) delete sources[key];
  mode = null;
  $("#deck").open = false;
  $("#createViews").append($("#inspector"));
  applyOptions(defaults);
  choose("drawing");
  editor.showModal();
  if (!templates.length) send("catalog");
};
$(".modes").onclick = event => {
  const next = event.target.dataset.mode;
  if (next && next!==mode) choose(next);
};
source.oninput = () => invalidate(true);
$("#settings").oninput = () => invalidate(false);
$("#import").onclick = () => send("import");
$("#dismiss").onclick = () => editor.close();
editor.oncancel = event => { if (operation) event.preventDefault(); };
proceed.onclick = () => {
  if (previewID) {
    if (!$("#verified").checked) return hint(t("请先核对输入并勾选确认。"),true);
    return send("submit",{id:previewID});
  }
  if (!templates.length) return send("catalog");
  if (mode==="drawing") {
    if (!ref) return hint(t("请先导入单个分子。"),true);
    const options=readOptions();
    if (options) send("preview",{mode,ref,options,selection});
    return;
  }
  if (!source.value.trim()) return hint(t("请先输入分子或计算需求。"),true);
  const options = readOptions();
  if (options) send("preview",{mode,text:source.value.trim(), options:mode==="text" && !parsed ? null : options});
};
$("#pick").onclick=()=>send("selectDrawing");
$("#paste").onclick=()=>send("pasteDrawing");
$("#original").onchange=e=>send("conformer",{use3d:e.target.checked});
editor.onclose=()=>invalidate(true);
function pasteSelection() {
  if (!editor.open || mode!=="drawing" || document.activeElement.matches("input,textarea")) return false;
  send("pasteDrawing");
  return true;
}
function beginDrop() {
  if ($("#batchEditor").open) {
    operation = "batchDrop";
    batchSetBusy(true);
    batchHint(t("正在本机检查分子…"));
    return;
  }
  if (!editor.open) mode=null;
  if (window.studioTaskOpen?.()) window.studioCloseTask?.();
  if (!editor.open) {
    applyOptions(defaults);
    editor.showModal();
  }
  choose("drawing");
  operation="drop";
  busy(true);
  hint(t("正在本机检查分子…"));
}
$("#cloud-folder").onclick = () => send("chooseCubes",{id:selected});
$("#download button").onclick = () => send("download",{id:selected});
$("#recover-button").onclick = () => {
  const job = jobs.find(item => item.id === selected);
  if (!job) return;
  send("recover", {id:selected, label:job.batch ? groupName(job.batch) : ""});
};
$("#cancel-button").onclick = () => send("cancel", {id:selected});
$("#append-cube").onclick = () => {
  const job = jobs.find(item => item.id === selected);
  if (!job) return;
  send("appendCubes", {id:selected, mode:$("#append-mode").value});
};
$("#recoverAll").onclick = () => {
  if (operation) return;
  const labels = {};
  for (const job of jobs) if (job.batch && !labels[job.batch]) labels[job.batch] = groupName(job.batch);
  const receipt = $("#receipt");
  receipt.hidden = false;
  receipt.className = "";
  receipt.textContent = t("正在一键恢复…");
  send("recoverAll", {labels});
};

window.relocalizeActions = function () {
  const receipt = $("#receipt");
  if (receipt.dataset.receiptKind === "recoverAll") receipt.textContent = recoverAllText();
  else if (receipt.dataset.receiptKind === "cancel") receipt.textContent = t("已取消任务并清理相关文件。");
  else if (receipt.dataset.receiptKind === "cancelPartial") receipt.textContent = t("已取消任务，但相关文件/进程清理未确认，请检查 Windows。");
  else if (receipt.dataset.receiptId) {
    receipt.textContent = receipt.dataset.receiptKind === "batch"
      ? t("Mac mini 已接收批次 · {id}", {id:receipt.dataset.receiptId})
      : receipt.dataset.receiptKind === "recover"
      ? t("已恢复 · 新任务 ID {id}", {id:receipt.dataset.receiptId})
      : t("Mac mini 已接收 · {id}", {id:receipt.dataset.receiptId});
  }
  templateInfo();
  paintDownloadProgress();
};
