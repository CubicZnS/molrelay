"use strict";
const batchDialog = $("#batchEditor");
let batchPreviewData = null;
let batchBusy = false;

function batchHint(message, error=false) {
  const node = $("#batchHint");
  node.className = error ? "error" : "";
  node.textContent = message;
}
function batchInvalidate() {
  if (!batchPreviewData) return;
  batchPreviewData = null;
  $("#batchPreview").hidden = true;
  $("#batchConfirmed").hidden = true;
  $("#batchSubmit").hidden = true;
  $("#batchVerified").checked = false;
  batchHint("输入或参数已变，请重新生成预览。");
}
function batchToggleKind() {
  const sdf = $("#batchKind").value === "sdf";
  $("#batchRecords").parentElement.hidden = !sdf;
  $("#batchConformers").parentElement.hidden = sdf;
  $("#batchEmbed").parentElement.hidden = !sdf;
  $("#batchCharge").parentElement.hidden = sdf;
  $("#batchFile").hidden = !sdf;
  $("#batchText").placeholder = sdf
    ? "粘贴 SDF 文本，或选择 .sdf 文件。"
    : "SMILES，例如 CCO；将生成多个初始候选构象。";
  batchInvalidate();
}
function batchSetBusy(value) {
  batchBusy = value;
  $("#batchBuild").disabled = value;
  $("#batchSubmit").disabled = value;
  $("#batchClose").disabled = value;
}
function batchDraft() {
  const kind = $("#batchKind").value;
  const text = $("#batchText").value.trim();
  if (!text) { batchHint("请先输入 SMILES 或 SDF 文本。", true); return null; }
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
  if (kind === "smiles") options.charge = $("#batchCharge").valueAsNumber;
  const draft = {
    kind, text, options,
    records: kind === "sdf" ? ($("#batchRecords").value.trim() || null) : null,
    conformers: kind === "smiles" ? $("#batchConformers").valueAsNumber : 4,
    embed: kind === "sdf" && $("#batchEmbed").checked,
    follow_basis: $("#batchFollow").value || null,
    parallel: $("#batchParallel").valueAsNumber,
    label: $("#batchLabel").value.trim()
  };
  for (const name of ["cores","memory_gb","multiplicity"]) {
    if (!Number.isFinite(options[name]) || options[name] < 1) {
      batchHint("请检查核数、内存和多重度。", true); return null;
    }
  }
  if (kind === "smiles" && !Number.isFinite(options.charge)) {
    batchHint("请填写电荷。", true); return null;
  }
  if (kind === "sdf" && !Number.isFinite(draft.parallel)) {
    batchHint("请检查并行上限。", true); return null;
  }
  return draft;
}

$("#newBatch").onclick = () => {
  batchInvalidate();
  $("#batchHint").textContent = "先选择来源与设置，生成预览；预览不入队。";
  $("#batchText").value = "";
  $("#batchFile").value = "";
  batchDialog.showModal();
};
$("#batchClose").onclick = () => batchDialog.close();
$("#batchKind").onchange = batchToggleKind;
$("#batchFile").onchange = async event => {
  const file = event.target.files && event.target.files[0];
  if (!file) return;
  if (file.size > 4 * 1024 * 1024) { batchHint("SDF 文件最大 4 MiB。", true); return; }
  $("#batchText").value = await file.text();
  batchInvalidate();
  batchHint("已读入 SDF 文本；请核对记录选择并生成预览。");
};
for (const node of batchDialog.querySelectorAll("input, select, textarea")) {
  node.addEventListener("input", event => { if (event.target.id !== "batchFile") batchInvalidate(); });
}
$("#batchBuild").onclick = () => {
  if (batchBusy) return;
  const draft = batchDraft();
  if (!draft) return;
  batchSetBusy(true);
  operation = "batchPreview";
  batchHint("正在本机生成批次预览…");
  window.webkit.messageHandlers.operator.postMessage({action:"batchPreview", draft});
};
$("#batchSubmit").onclick = () => {
  if (batchBusy || !batchPreviewData) return;
  if (!$("#batchVerified").checked) return batchHint("请先核对批次并勾选确认。", true);
  batchSetBusy(true);
  operation = "batchSubmit";
  batchHint("正在提交到 Mac mini…");
  window.webkit.messageHandlers.operator.postMessage({action:"batchSubmit", id:batchPreviewData.id});
};
window.batchOperatorResult = (action, reply) => {
  if (action !== "batchPreview" && action !== "batchSubmit") return false;
  batchSetBusy(false);
  if (reply.error) {
    batchHint(reply.error, true);
    return true;
  }
  if (action === "batchPreview") {
    batchPreviewData = reply;
    const s = reply.summary;
    const lines = [
      "批次 " + reply.id,
      "步骤 " + s.steps + " · 依赖 " + s.dependencies + " · max_jobs " + s.budget.max_jobs + " · max_parallel " + s.budget.max_parallel,
      ...s.preview.map(p => p.key + "  " + p.task + " " + p.method + "/" + p.basis +
        (p.after.length ? "  after=" + p.after.join(",") : "") +
        (p.geometry_from ? "  geometry_from=" + p.geometry_from : "") +
        (p.cubes && p.cubes !== "none" ? "  cubes=" + p.cubes : "") +
        "  " + p.atoms + " atoms")
    ];
    $("#batchPreview").textContent = lines.join("\n");
    $("#batchPreview").hidden = false;
    $("#batchConfirmed").hidden = false;
    $("#batchSubmit").hidden = false;
    batchHint("这是预览，尚未入队。确认后才提交，提交后将使用这个批次 ID。");
  } else {
    $("#receipt").hidden = false;
    $("#receipt").textContent = "Mac mini 已接收批次 · " + reply.id;
    batchPreviewData = null;
    batchDialog.close();
    filter = 0;
    $("input[type=search]").value = "";
    refresh();
  }
  return true;
};
batchToggleKind();
