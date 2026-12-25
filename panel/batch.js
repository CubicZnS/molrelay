"use strict";
const batchDialog = $("#batchEditor");
let batchPreviewData = null;
let batchBusy = false;
let batchMode = "cdxml";
let batchSource = null;
let batchModel = null;

function batchHint(message, error=false) {
  const node = $("#batchHint");
  node.className = error ? "error" : "";
  node.textContent = message;
}
function batchClearPreview() {
  batchPreviewData = null;
  $("#batchPreview").hidden = true;
  $("#batchDeck").hidden = true;
  $("#batchTemplate").textContent = "";
  $("#batchConfirmed").hidden = true;
  $("#batchVerified").checked = false;
  $("#batchBuild").textContent = t("生成预览");
}
function batchInvalidate(sourceChanged=false) {
  const hadPreview = batchPreviewData !== null;
  if (hadPreview) batchClearPreview();
  if (sourceChanged) {
    batchModel = null;
    displayModel(null);
    $("#batchIdentity").textContent = "";
  }
  if (hadPreview) batchHint(t("输入或参数已变，请重新生成预览。"));
}
function batchSetBusy(value) {
  batchBusy = value;
  batchDialog.querySelector("fieldset").disabled = value;
  $("#batchClose").disabled = value;
  $("#batchBuild").disabled = value;
}
function batchShowMode(mode) {
  const drawing = mode === "cdxml";
  const sdf = mode === "sdf";
  $("#batchReader").hidden = !drawing;
  $("#batchText").hidden = drawing;
  $("#batchFile").hidden = !sdf;
  $("#batchRecordsField").hidden = !sdf;
  $("#batchEmbedField").hidden = !sdf;
  $("#batchConformersField").hidden = sdf;
  $("#batchChargeField").hidden = sdf;
  for (const button of document.querySelectorAll("#batchModes button"))
    button.setAttribute("aria-pressed", String(button.dataset.bmode === mode));
  $("#batchText").placeholder = t(sdf
    ? "粘贴 SDF 文本，或选择 .sdf 文件。"
    : "SMILES，例如 CCO；将生成多个初始候选构象。");
}
function batchShowModeHint(mode) {
  return t(mode === "cdxml" ? "请导入 CDXML 或 MOL 文件，核对结构后生成批次预览。"
    : mode === "sdf" ? "粘贴 SDF 文本或选择 .sdf 文件，核对记录选择后生成批次预览。"
    : "输入 SMILES，核对结构参数后生成批次预览。");
}
function batchApplyDefaults() {
  for (const [id, value] of batchDefaults) {
    const node = document.getElementById(id);
    if (!node || node.type === "file") continue;
    if (node.type === "checkbox") node.checked = value;
    else node.value = value;
  }
}
function batchReset() {
  batchPreviewData = null;
  batchSource = null;
  batchModel = null;
  batchMode = "cdxml";
  batchApplyDefaults();
  $("#batchFile").value = "";
  batchShowMode(batchMode);
  batchClearPreview();
  displayModel(null);
  $("#batchIdentity").textContent = "";
  $("#batchHint").textContent = t("先选择来源与设置，生成预览；预览不入队。");
  batchSetBusy(false);
}
function batchDraft() {
  const text = batchMode === "cdxml"
    ? (batchSource ? batchSource.text : "")
    : $("#batchText").value.trim();
  if (!text) {
    batchHint(t(batchMode === "cdxml" ? "请先选择 CDXML 或 MOL 文件。"
      : "请先输入 SMILES 或 SDF 文本。"), true);
    return null;
  }
  const options = {
    task: $("#batchTask").value,
    method: $("#batchMethod").value,
    basis: $("#batchBasis").value,
    final_basis: null,
    solvent: $("#batchSolvent").value || null,
    multiplicity: $("#batchMultiplicity").valueAsNumber,
    cores: $("#batchCores").valueAsNumber,
    memory_gb: $("#batchMemory").valueAsNumber,
    npa: $("#batchNpa").checked,
    cubes: $("#batchCubes").value
  };
  if (batchMode !== "sdf") options.charge = $("#batchCharge").valueAsNumber;
  const draft = {
    kind: batchMode === "cdxml" ? (batchSource.kind === "mol" ? "mol" : "cdxml") : batchMode,
    text,
    options,
    records: batchMode === "sdf" ? ($("#batchRecords").value.trim() || null) : null,
    conformers: batchMode === "sdf" ? 4 : $("#batchConformers").valueAsNumber,
    embed: batchMode === "sdf" && $("#batchEmbed").checked,
    follow_basis: $("#batchFollow").value || null,
    parallel: $("#batchParallel").valueAsNumber,
    label: $("#batchLabel").value.trim()
  };
  for (const name of ["cores","memory_gb","multiplicity"]) {
    if (!Number.isFinite(options[name]) || options[name] < 1) {
      batchHint(t("请检查核数、内存和多重度。"), true); return null;
    }
  }
  if (batchMode !== "sdf" && !Number.isFinite(options.charge)) {
    batchHint(t("请填写电荷。"), true); return null;
  }
  if (batchMode !== "sdf" && (!Number.isInteger(draft.conformers) || draft.conformers < 1 || draft.conformers > 24)) {
    batchHint(t("请检查构象数（1–24）。"), true); return null;
  }
  if (!Number.isInteger(draft.parallel) || draft.parallel < 1 || draft.parallel > 8) {
    batchHint(t("请检查并行上限。"), true); return null;
  }
  return draft;
}
function batchApplyStructure(reply) {
  const source = reply.source;
  const model = reply.structure;
  if (!source || !model) return batchHint(t("无法读取该结构。"), true);
  if (source.mode === "smiles") {
    batchMode = "smiles";
    $("#batchText").value = source.text;
  } else if (source.mode === "cdxml" || source.mode === "mol") {
    batchMode = "cdxml";
    batchSource = {kind: source.mode, text: source.text};
  } else {
    return batchHint(t("仅支持 CDXML、MOL 或 SMILES。"), true);
  }
  batchShowMode(batchMode);
  batchModel = model;
  displayModel(model);
  $("#batchIdentity").textContent = [model.format, model.formula, model.smiles].join(" · ");
  $("#batchCharge").value = model.charge;
  batchClearPreview();
  batchHint(t("已读取结构；请核对构象与计算参数，然后生成批次预览。"));
}
function batchShowPreview(reply) {
  if (reply.structure) {
    batchModel = reply.structure;
    displayModel(reply.structure);
    $("#batchIdentity").textContent = [reply.structure.format, reply.structure.formula, reply.structure.smiles].join(" · ");
    $("#batchCharge").value = reply.structure.charge;
  }
  const s = reply.summary;
  const lines = [
    t("批次 {id}", {id:reply.id}),
    t("步骤 {steps} · 依赖 {dependencies} · max_jobs {max_jobs} · max_parallel {max_parallel}", {steps:s.steps,dependencies:s.dependencies,max_jobs:s.budget.max_jobs,max_parallel:s.budget.max_parallel}),
    ...s.preview.map(p => p.key + "  " + p.task + " " + p.method + "/" + p.basis +
      (p.after.length ? "  after=" + p.after.join(",") : "") +
      (p.geometry_from ? "  geometry_from=" + p.geometry_from : "") +
      (p.cubes && p.cubes !== "none" ? "  cubes=" + p.cubes : "") +
      "  " + p.atoms + " atoms")
  ];
  $("#batchPreview").textContent = lines.join("\n");
  $("#batchPreview").hidden = false;
  if (reply.deck) {
    const first = s.preview[0];
    $("#batchDeck").hidden = false;
    $("#batchDeck").open = true;
    $("#batchDeck summary").textContent = t("Gaussian 输入预览 · {key} · {n} 个原子", {key:first.key, n:first.atoms});
    $("#batchDeck pre").textContent = reply.deck;
  }
  if (reply.template) {
    const tmpl = reply.template;
    $("#batchTemplate").textContent = [tmpl.version, t(tmpl.level), tmpl.steps.join(" → "), t(tmpl.scope)].join(" · ");
  }
  const confirmed = $("#batchConfirmed");
  confirmed.hidden = false;
  $("#batchVerified").checked = false;
  $("#batchBuild").textContent = t("确认提交批次");
  batchHint(t("这是预览，尚未入队。确认后才提交，提交后将使用这个批次 ID。"));
  confirmed.scrollIntoView({block:"center"});
}
function batchSendDrawing(action) {
  if (batchBusy) return;
  batchSetBusy(true);
  operation = action === "selectDrawing" ? "batchSelectDrawing" : "batchPasteDrawing";
  batchHint(t("正在本机检查分子…"));
  window.webkit.messageHandlers.operator.postMessage({action});
}

$("#newBatch").onclick = () => {
  $("#batchViews").append($("#inspector"));
  batchReset();
  batchDialog.showModal();
  batchHint(batchShowModeHint(batchMode));
};
$("#batchClose").onclick = () => batchDialog.close();
$("#batchModes").onclick = event => {
  const next = event.target.dataset.bmode;
  if (!next || next === batchMode || batchBusy) return;
  batchMode = next;
  batchSource = null;
  batchModel = null;
  displayModel(null);
  $("#batchIdentity").textContent = "";
  batchShowMode(next);
  batchClearPreview();
  batchHint(batchShowModeHint(next));
};
$("#batchPick").onclick = () => batchSendDrawing("selectDrawing");
$("#batchPaste").onclick = () => batchSendDrawing("pasteDrawing");
$("#batchFile").onchange = async event => {
  const file = event.target.files && event.target.files[0];
  if (!file) return;
  if (file.size > 4 * 1024 * 1024) { batchHint(t("SDF 文件最大 4 MiB。"), true); return; }
  $("#batchText").value = await file.text();
  batchInvalidate(true);
  batchHint(t("已读入 SDF 文本；请核对记录选择并生成预览。"));
};
for (const node of batchDialog.querySelectorAll("input, select, textarea")) {
  if (node.id === "batchVerified" || node.id === "batchFile") continue;
  node.addEventListener("input", event => batchInvalidate(event.target.id === "batchText"));
}
$("#batchBuild").onclick = () => {
  if (batchBusy) return;
  if (batchPreviewData) {
    if (!$("#batchVerified").checked) return batchHint(t("请先核对批次并勾选确认。"), true);
    batchSetBusy(true);
    operation = "batchSubmit";
    batchHint(t("正在提交到 Mac mini…"));
    window.webkit.messageHandlers.operator.postMessage({action:"batchSubmit", id:batchPreviewData.id});
    return;
  }
  const draft = batchDraft();
  if (!draft) return;
  batchSetBusy(true);
  operation = "batchPreview";
  batchHint(t("正在本机生成批次预览…"));
  window.webkit.messageHandlers.operator.postMessage({action:"batchPreview", draft});
};
batchDialog.oncancel = event => { if (batchBusy) event.preventDefault(); };
batchDialog.addEventListener("close", () => {
  displayModel(null);
  batchModel = null;
  batchPreviewData = null;
  batchHint(t("先选择来源与设置，生成预览；预览不入队。"));
});
window.batchOperatorResult = (action, reply) => {
  if (!["batchPreview","batchSubmit","batchSelectDrawing","batchPasteDrawing","batchDrop"].includes(action)) return false;
  batchSetBusy(false);
  if (reply.error) {
    batchHint(translateDiagnostic(reply.error), true);
    return true;
  }
  if (reply.cancelled) {
    batchHint(t("操作已取消。"));
    return true;
  }
  if (action === "batchSelectDrawing" || action === "batchPasteDrawing" || action === "batchDrop") {
    batchApplyStructure(reply);
    return true;
  }
  if (action === "batchPreview") {
    batchPreviewData = reply;
    batchShowPreview(reply);
    return true;
  }
  $("#receipt").hidden = false;
  $("#receipt").textContent = t("Mac mini 已接收批次 · {id}", {id:reply.id});
  $("#receipt").dataset.receiptKind = "batch";
  $("#receipt").dataset.receiptId = reply.id;
  batchPreviewData = null;
  batchDialog.close();
  filter = 0;
  $("input[type=search]").value = "";
  refresh();
  return true;
};
const batchDefaults = new Map(Array.from(
  batchDialog.querySelectorAll("input, select, textarea"),
  node => [node.id, node.type === "checkbox" ? node.checked : node.value]
));
batchShowMode(batchMode);

window.relocalizeBatch = function () {
  batchShowMode(batchMode);
  if (batchPreviewData) batchShowPreview(batchPreviewData);
};
