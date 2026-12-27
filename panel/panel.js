"use strict";
const $ = selector => document.querySelector(selector);
const tabs = ["全部", "待领取", "已领取", "计算中", "已结束"];
const badges = {
  queued: ["待领取", 1, "M12 6v6l4 2"],
  waiting: ["等待依赖", 1, "M12 6v6l4 2"],
  blocked: ["依赖受阻", 4, "M8 8l8 8m0-8-8 8"],
  claimed: ["已领取", 2, "M2 6.5 12 1l10 5.5v11L12 23 2 17.5ZM2 6.5 12 12l10-5.5M12 12v11"],
  running: ["计算中", 3, "M10 2h4l.6 2.5 2 .9L19 4l2 3-1.4 2 .7 2L23 12l-1 4-2.5.1-1.5 1.8.4 2.5-3.7 1.6L13 20h-2l-1.7 2-3.7-1.6.4-2.5-1.5-1.8L2 16l-1-4 2.7-1 .7-2L3 7l2-3 2.4 1.4 2-.9ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0"],
  returning: ["待回传", 2, "M12 17V7m-4 4 4-4 4 4"],
  stale: ["心跳过期", 2, "M12 7v6m0 4v.1"],
  succeeded: ["已回传", 4, "M7 12l3 3 7-7"],
  failed: ["失败", 4, "M8 8l8 8m0-8-8 8"],
  cancelled: ["已取消", 4, "M5 19 19 5"]
};
const phases = {starting:"启动", link1:"Link 1", scf:"自洽场", optimization:"几何优化",
  frequency:"频率计算", irc:"反应路径", td:"激发态", finished:"阶段结束", error:"异常"};
const science = {normal:"正常", review:"需复核", error:"异常"};
let jobs = [], selected, filter = 0, pending = false, available = false;
let lastMini = null, lastMiniAt = 0;
let lastSnapshot = null, slowTimer, slowRefresh = false;
function queueFailure(code) {
  return t(({timeout:"查询超时（60 秒）", ssh:"SSH 连接失败", command:"远端查询失败",
    invalid:"队列数据格式异常", queue:"队列读取失败"})[code] || "本机探测失败");
}
let batchSummaries = new Map();
const expandedBatches = new Set();
const otherGroup = "__other__";
let projectNames = Object.assign({}, window.__panelProjectNames || {});
const stateOrder = ["running","claimed","stale","returning","queued","waiting","blocked","succeeded","failed","cancelled"];
let dialogOriginPoint = null;
document.addEventListener("pointerdown", event => {
  dialogOriginPoint = {x:event.clientX, y:event.clientY, at:performance.now()};
}, true);
document.addEventListener("keydown", () => { dialogOriginPoint = null; }, true);
const nativeShowModal = HTMLDialogElement.prototype.showModal;
HTMLDialogElement.prototype.showModal = function(...args) {
  const active = document.activeElement;
  const trigger = active instanceof Element ? active.closest("button, summary, a") : null;
  const rect = trigger?.getBoundingClientRect();
  const point = dialogOriginPoint && performance.now() - dialogOriginPoint.at < 5000
    ? dialogOriginPoint : rect?.width && rect.height
    ? {x:rect.left + rect.width / 2, y:rect.top + rect.height / 2} : null;
  if (point) {
    this.style.setProperty("--dialog-origin-x", Math.round(point.x - innerWidth / 2) + "px");
    this.style.setProperty("--dialog-origin-y", Math.round(point.y - innerHeight / 2) + "px");
  } else {
    this.style.removeProperty("--dialog-origin-x");
    this.style.removeProperty("--dialog-origin-y");
  }
  return nativeShowModal.apply(this, args);
};

function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function icon(path, circle = false) {
  const create = tag => document.createElementNS("http://www.w3.org/2000/svg", tag);
  const svg = create("svg"), shape = create("path");
  svg.setAttribute("viewBox", "0 0 24 24");
  shape.setAttribute("d", (circle ? "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 " : "") + path);
  svg.append(shape);
  return svg;
}

function timestamp(seconds) {
  const d = new Date(seconds * 1000);
  const pad = n => String(n).padStart(2, "0");
  return pad(d.getMonth()+1) + "-" + pad(d.getDate()) + " " + d.toTimeString().slice(0,8);
}
function ago(age) {
  for (const [n, unit] of [[86400,"天"],[3600,"小时"],[60,"分钟"],[1,"秒"]])
    if (age >= n) return t("{n} " + unit + "前", {n:Math.floor(age/n)});
  return t("刚刚");
}
function badge(state) {
  const [name, , path] = badges[state];
  const tag = element("span",t(name),"badge " + state);
  tag.prepend(icon(path, !["claimed","running"].includes(state)));
  return tag;
}


function mathNode(latex, label) {
  const node = document.createElement("span");
  node.className = "math";
  if (window.katex && window.katex.renderToString) {
    try {
      node.innerHTML = window.katex.renderToString(latex, {throwOnError: false, strict: "ignore"});
      node.setAttribute("aria-label", label || latex);
      return node;
    } catch (_) {}
  }
  node.textContent = label || latex;
  return node;
}

// Formula strings from RDKit (C10H12N5O7P-2) or the analyzer (C10H12N5O7P(2-)).
function formulaLatex(text) {
  const m = /^((?:[A-Z][a-z]?\d*)+)(.*)$/.exec(text || "");
  if (!m) return null;
  const pieces = m[1].match(/[A-Z][a-z]?\d*/g);
  if (!pieces || pieces.join("") !== m[1]) return null;
  const body = pieces.map(part => {
    const atom = /^([A-Z][a-z]?)(\d*)$/.exec(part);
    return "\\mathrm{" + atom[1] + "}" + (atom[2] ? "_{" + atom[2] + "}" : "");
  }).join("");
  let rest = m[2].trim(), sign = null, digits = "";
  if (rest) {
    let q = /^\(?([+-])(\d*)\)?$/.exec(rest);
    if (q) { sign = q[1]; digits = q[2]; }
    else { q = /^\(?(\d*)([+-])\)?$/.exec(rest); if (!q) return null; digits = q[1]; sign = q[2]; }
  }
  return body + (sign ? "^{" + digits + sign + "}" : "");
}

function setFormulaTitle(node, text) {
  node.replaceChildren();
  const cut = text.lastIndexOf(" · ");
  const head = cut >= 0 ? text.slice(0, cut) : text;
  const latex = formulaLatex(head);
  if (!latex) { node.textContent = text; return; }
  node.append(mathNode(latex, text));
  if (cut >= 0) node.append(document.createTextNode(text.slice(cut)));
}

function formulaNode(text) {
  const latex = formulaLatex(text);
  return latex ? mathNode(latex, text) : document.createTextNode(text);
}

function jobName(text) {
  const node = element("b");
  setFormulaTitle(node, text);
  return node;
}

let localCubes = [];
function requestCubeFiles() {
  window.webkit?.messageHandlers?.cubeFiles?.postMessage(selected);
}
function receiveCubeFiles({id, files}) {
  if (id !== selected) return;
  localCubes = files;
  $("#cloud-status").className = "";
  $("#cloud-status").textContent = files.length ? "" : t("请先下载或追加生成 Cube，已有文件可选择结果目录。");
  renderCubeButtons();
}
function renderCubeButtons() {
  const container = $("#cloud-files");
  container.replaceChildren();
  for (const {name, review, large} of localCubes) {
    const label = name === "density.cube" ? t("电子密度") :
      name.slice(0, -5).toUpperCase().replace("ALPHA_", "α ").replace("BETA_", "β ");
    const suffix = large ? t("超过 64 MB") : review ? t("需复核") : "";
    const button = element("button", label + (suffix ? " · " + suffix : ""), "quiet");
    button.title = name;
    button.classList.toggle("review", review);
    button.dataset.large = String(large);
    button.disabled = large || !!operation;
    button.onclick = () => send("openCube", {id:selected, name});
    container.append(button);
  }
}

function details() {
  const job = jobs.find(item => item.id === selected);
  setFormulaTitle($("#title"), job?.name ?? t("任务详情"));
  const detail = $("#detail");
  $("#download").hidden = job?.state !== "succeeded";
  $("#cloud").hidden = job?.state !== "succeeded" || !window.webkit?.messageHandlers?.cubeFiles;
  if (!$("#cloud").hidden) renderCubeButtons();
  $("#recover").hidden = !job || job.state === "succeeded";
  $("#canceljob").hidden = !job || ["succeeded","failed","cancelled"].includes(job.state);
  $("#appendcubes").hidden = !job || job.state !== "succeeded" || job.cubes !== "none";
  if (!job) {
    detail.textContent = available ? t("该任务已不在当前列表中。") : t("队列暂不可用。");
    return;
  }
  const list = element("dl");
  const add = (label, value) => {
    if (value != null) list.append(element("dt",label),element("dd",value));
  };
  add(t("任务 ID"),job.id);
  add(t("批次"),job.batch ? studioConversationId(job) : null);
  add(t("步骤"),job.step);
  add(t("队列状态"), t(badges[job.state][0]));
  add(t("领取节点"),job.worker ?? t("未领取"));
  add(t("提交时间"),timestamp(job.created));
  if (job.started) add(t("开始计算"), timestamp(Date.parse(job.started)/1000));
  if (job.finished) add(t("结束计算"), timestamp(Date.parse(job.finished)/1000));
  add(job.state === "succeeded" ? t("结果回传") : t("最近更新"),timestamp(job.updated));
  add(t("计算设置"),job.model);
  add(t("资源"),job.resources);
  add(t("计算阶段"), job.phase ? t(phases[job.phase] ?? job.phase) : null);
  add(t("优化步数"),job.optimization_step);
  add(t("SCF 循环"),job.cycle);
  add(t("SCF 完成次数"),job.events);
  add(t("计算用时"),job.seconds != null ? t("{n} 秒", {n:job.seconds}) : null);
  add(t("SCF 能量"),job.energy != null ? job.energy + " Eh" : null);
  add(t("虚频数"),job.imaginary);
  add(t("执行端检查"),job.science ? t(science[job.science] ?? job.science) : null);
  add(t("错误代码"),job.error);
  add(t("恢复自"),job.recovered_from);
  detail.replaceChildren(list);
  const notes = {
    claimed:"控制端已分配任务，尚未确认对应的计算进程。",
    waiting:"等待批次内前置步骤正常完成，不会提前领取。",
    blocked:"前置步骤失败、复核或缺少几何，后继步骤不会自动执行。",
    stale:"超过 60 秒未收到任务心跳。计算可能仍在继续，请勿重复提交。",
    returning:"进程已结束，控制端尚未确认收到结果。",
    queued:"等待匹配的计算节点领取。",
    running: job.age > 60 ? "已确认 Gaussian 进程仍在运行，但任务心跳已过期。" : null,
    succeeded: job.science ? "已回传仅表示文件交付完成，请结合科学检查和原始日志判断结果。" : null
  };
  if (notes[job.state]) detail.append(element("p",t(notes[job.state])));
}

function row(job) {
  const button = element("button",null,"grid");
  const label = element("span");
  if (job.batch) {
    const line = element("span",null,"batch-step-line");
    line.append(element("span",job.step || "?", "batch-step-key"),jobName(job.name));
    label.append(line,element("code",job.id.slice(0,8)));
  } else {
    label.append(jobName(job.name),element("code",job.id.slice(0,8)));
  }
  const worker = element("span",job.worker || "—");
  if (job.state === "running") worker.append(element("code", job.phase ? t(phases[job.phase] ?? job.phase) : "Gaussian"));
  button.append(label,badge(job.state),worker,
    element("span",timestamp(job.created)),element("span",ago(job.age)),icon("m9 5 7 7-7 7"));
  button.dataset.id = job.id;
  button.onclick = () => window.studioOpenTask(job.id);
  return button;
}

function stateCounts(list) {
  return list.reduce((all,job) => {
    all[job.state] = (all[job.state] || 0) + 1;
    return all;
  },{});
}

function studioRecoveryBatch(job) {
  if (!job || !job.recovered_from) return null;
  const source = jobs.find(item => item.id === job.recovered_from);
  return source?.batch || null;
}

function studioConversationId(job) {
  return studioRecoveryBatch(job) || job.batch || job.id;
}

function studioReplacedJobs() {
  const replaced = new Set();
  for (const job of jobs) if (job.recovered_from) replaced.add(job.recovered_from);
  return replaced;
}

function studioConversationMembers(id) {
  const replaced = studioReplacedJobs();
  return jobs.filter(job => !replaced.has(job.id) && studioConversationId(job) === id);
}

function studioConversationKind(id) {
  if (batchSummaries.has(id)) return "batch";
  return jobs.some(job => studioConversationId(job) === id && job.batch === id) ? "batch" : "job";
}


function groupName(id) {
  if (projectNames[id]) return projectNames[id];
  if (id === otherGroup) return t("单批次任务");
  return batchSummaries.get(id)?.label || t("研究批次");
}

function openProjectDialog(id) {
  $("#projectDialog").dataset.group = id;
  const input = $("#projectName");
  input.value = projectNames[id] || "";
  input.placeholder = jobs.find(job => !job.batch && job.id === id)?.name || groupName(id);
  $("#projectDialog").showModal();
  input.focus();
  input.select();
}

$("#projectClose").onclick = () => $("#projectDialog").close();
$("#projectCancel").onclick = () => $("#projectDialog").close();
$("#projectName").onkeydown = event => {
  if (event.key !== "Enter") return;
  event.preventDefault();
  $("#projectSave").click();
};
$("#projectSave").onclick = () => {
  const id = $("#projectDialog").dataset.group;
  if (!id) return;
  const name = $("#projectName").value.trim().slice(0,120);
  if (name) projectNames[id] = name;
  else delete projectNames[id];
  if (window.webkit?.messageHandlers?.names) {
    window.webkit.messageHandlers.names.postMessage({id,name});
  }
  $("#projectDialog").close();
  if (insightTarget?.id === id) setInsightTitle();
  render();
};

function batchNode(id, members, info = batchSummaries.get(id)) {
  const detail = document.createElement("details");
  detail.className = "batch-group";
  detail.dataset.batch = id;
  detail.open = expandedBatches.has(id);
  const summary = document.createElement("summary");
  summary.className = "batch-head";
  summary.dataset.batch = id;
  summary.title = id;
  const title = element("span",null,"batch-title");
  title.append(element("b",groupName(id)));
  if (id !== otherGroup) title.append(element("code",id.slice(0,8)));
  const counts = info?.counts || stateCounts(members);
  const bits = [];
  for (const state of stateOrder) {
    if (counts[state]) bits.push(t((badges[state] || [state])[0]) + " " + counts[state]);
  }
  if (info?.max_parallel) bits.push(t("并行上限 {n}", {n:info.max_parallel}));
  const rename = element("button",null,"batch-rename");
  rename.type = "button";
  rename.title = t("重命名项目");
  rename.setAttribute("aria-label",t("重命名项目"));
  rename.append(icon("M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"));
  rename.onclick = event => {
    event.preventDefault();
    event.stopPropagation();
    openProjectDialog(id);
  };
  const actions = element("span",null,"batch-actions");
  if (id !== otherGroup) {
    const insight = element("button",null,"batch-insight");
    insight.type = "button";
    const pending = window.insightPending === id;
    insight.disabled = pending;
    insight.title = t("用大模型解读这个批次");
    insight.setAttribute("aria-label",t("用大模型解读这个批次"));
    insight.append(icon("M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8Z"),
      element("span",pending ? t("解读中…") : t("解读")));
    insight.onclick = event => {
      event.preventDefault();
      event.stopPropagation();
      if (operation) return;
      studioOpenConversation({kind:"batch", id});
    };
    actions.append(insight);
  }
  actions.append(rename);
  summary.append(icon("m9 5 7 7-7 7"),title,element("span",bits.join(" · "),"batch-meta"),actions);
  const steps = element("div",null,"batch-steps");
  members.forEach((job,index) => {
    const step = row(job);
    if (index < 6) step.style.setProperty("--step-order", String(index));
    steps.append(step);
  });
  detail.append(summary,steps);
  let wasOpen = detail.open;
  detail.addEventListener("toggle",() => {
    if (detail.open) expandedBatches.add(id);
    else expandedBatches.delete(id);
    if (detail.open && !wasOpen) detail.classList.add("stagger-steps");
    else if (!detail.open) detail.classList.remove("stagger-steps");
    wasOpen = detail.open;
  });
  return detail;
}
tabs.forEach((name,index) => {
  const tab = element("button",t(name));
  tab.append(element("span"));
  tab.onclick = () => { filter = index; render(); };
  $("nav").append(tab);
});

function render() {
  const search = $("input").value.trim().toLowerCase();
  const replaced = studioReplacedJobs();
  const liveJobs = jobs.filter(job => !replaced.has(job.id));
  const batchName = j => studioConversationKind(studioConversationId(j)) === "batch"
    ? groupName(studioConversationId(j)) : groupName(otherGroup);
  const matches = liveJobs.filter(j => [j.id,j.name,j.worker,j.model,j.batch || "",j.step || "",j.recovered_from || "",batchName(j)]
    .join(" ").toLowerCase().includes(search));
  const inTab = (j,i) => !i || badges[j.state][1] === i;
  Array.from($("nav").children).forEach((tab,i) => {
    tab.firstChild.nodeValue = t(tabs[i]);
    tab.setAttribute("aria-pressed",String(i === filter));
    tab.lastChild.textContent = available ? matches.filter(j => inTab(j,i)).length : "–";
  });
  const visible = matches.filter(j => inTab(j,filter));
  const groups = new Map(), entries = [];
  for (const job of visible) {
    const conversation = studioConversationId(job);
    if (studioConversationKind(conversation) !== "batch") {
      if (!groups.has(otherGroup)) { groups.set(otherGroup,[]); entries.push(otherGroup); }
      groups.get(otherGroup).push(job);
      continue;
    }
    if (!groups.has(conversation)) { groups.set(conversation,[]); entries.push(conversation); }
    groups.get(conversation).push(job);
  }
  const rows = entries.map(entry => {
    if (entry === otherGroup) {
      const all = liveJobs.filter(j => studioConversationKind(studioConversationId(j)) !== "batch");
      return batchNode(otherGroup,groups.get(entry),
        {total:all.length,counts:stateCounts(all)});
    }
    return batchNode(entry,groups.get(entry));
  });
  const focus = document.activeElement?.dataset.id;
  const focusBatch = document.activeElement?.dataset.batch;
  $("#rows").replaceChildren(...rows);
  if (focus) rows.find(b => b.dataset.id === focus)?.focus({preventScroll:true});
  else if (focusBatch) rows.find(b => b.dataset.batch === focusBatch)?.querySelector("summary")?.focus({preventScroll:true});
  if (!rows.length) {
    const empty = !available ? (pending ? t("正在读取队列…") : queueFailure(lastSnapshot?.mini_error)) :
      !jobs.length ? t("队列中还没有任务") : search ? t("没有匹配的任务") : t("暂无{tab}任务", {tab:t(tabs[filter])});
    $("#rows").append(element("div",empty,"empty"));
  }
  if (window.studioTaskOpen?.()) details();
  window.studioSync?.();
}

function deviceStatus(selector, label, cls, text) {
  const line = $(selector), light = line.closest("article").querySelector("small");
  light.textContent = label;
  light.className = cls;
  line.textContent = text;
}
function receive(snapshot) {
  clearTimeout(slowTimer);
  slowRefresh = false;
  pending = false;
  $("#refresh").disabled = false;
  lastSnapshot = snapshot ?? {mini_error:"local"};
  if (Array.isArray(lastSnapshot.mini?.jobs)) {
    lastMini = lastSnapshot.mini;
    lastMiniAt = Date.now();
  }
  paintSnapshot(lastSnapshot);
}
function paintSnapshot(incoming) {
  const mini = incoming.mini ?? null;
  const win = incoming.win ?? null;
  const failed = !Array.isArray(mini?.jobs);
  const cached = failed && lastMini !== null;
  const shown = lastMini;
  const reason = queueFailure(incoming.mini_error || (mini ? "queue" : "local"));
  available = Boolean(shown?.jobs);
  jobs = shown?.jobs ?? [];
  batchSummaries = new Map((shown?.batches ?? []).map(b => [b.id,b]));
  for (const summary of batchSummaries.values()) {
    const members = studioConversationMembers(summary.id);
    if (members.length === summary.total) summary.counts = stateCounts(members);
  }
  const queued = jobs.filter(j => j.state === "queued").length;
  const active = jobs.filter(j => j.state === "running").length;
  const lastAge = Math.max(0, Math.floor((Date.now() - lastMiniAt) / 1000));
  const seen = shown?.seen == null ? null : shown.seen + lastAge;
  if (slowRefresh) deviceStatus("#queue",t("延迟"),"warn",t("刷新较慢，仍在等待结果…"));
  else if (failed) deviceStatus("#queue", cached ? t("缓存") : t("异常"), cached ? "warn" : "bad", reason);
  else if (!shown.api) deviceStatus("#queue",t("异常"),"warn",t("队列服务未响应"));
  else if (incoming.mini_seconds >= 10) deviceStatus("#queue",t("网络延迟"),"warn",
    t("已读取队列 · 耗时 {n} 秒",{n:Math.round(incoming.mini_seconds)}));
  else deviceStatus("#queue",t("在线"),"online",t("{n} 个任务待领取", {n:queued}));
  const secondary = shown?.workers?.win02 == null ? null : shown.workers.win02 + lastAge;
  const fresh = [seen, secondary].some(age => age != null && age <= 60);
  const live = win?.active ?? (cached ? 0 : active);
  let info = live ? t("{n} 个任务计算中", {n:live}) :
    seen == null ? t("暂无节点心跳") : !fresh ? t("节点心跳过期") :
    (shown.busy ? t("已领取") : t("空闲")) + t(" · {when}通信", {when:ago(seen)});
  if (secondary != null) {
    const slot = (name, age) => {
      const task = jobs.find(j => j.worker === name && ["claimed","running","returning","stale"].includes(j.state));
      const status = task ? badges[task.state][0] :
        age == null ? "未确认" : age > 60 ? "心跳过期" : "空闲";
      return name + " " + t(status);
    };
    info = [slot("win01",seen), slot("win02",secondary)].join(" · ");
  }
  deviceStatus("#worker",win ? t("在线") : fresh ? t("近期在线") : t("未确认"),
    win || fresh ? "online" : "warn", info);
  $("#worker").className = live ? "blue" : "";
  $("#updated").textContent = lastMiniAt
    ? t("队列更新于 {time}", {time:new Date(lastMiniAt).toTimeString().slice(0,8)})
    : t("尚未读取队列");
  const messages = [];
  if (cached || (slowRefresh && lastMini)) messages.push(t("正在显示缓存队列 · 上次成功读取于{age}", {age:ago(lastAge)}));
  if (!win && !slowRefresh) messages.push(t("Windows 进程不可用，无法确认计算阶段"));
  for (const [name, age] of [["win01",seen], ["win02",secondary]]) {
    if (age > 60) messages.push(t("{name} 上次通信在 {age}，无法仅凭心跳确定进程状态", {name,age:ago(age)}));
  }
  if (shown && !shown.api && available) messages.push(t("仅显示已保存的队列"));
  if (shown?.truncated) messages.push(t("显示最近 200 条已结束任务及相关批次的完整步骤"));
  $("#note").textContent = messages.join(" · ");
  render();
}
window.relocalizePanel = function () {
  if (lastSnapshot !== null || slowRefresh) paintSnapshot(lastSnapshot ?? {});
  else render();
  if (window.studioTaskOpen?.()) details();
  window.relocalizeStudio?.();
  if (typeof window.relocalizeActions === "function") window.relocalizeActions();
  if (typeof window.relocalizeBatch === "function") window.relocalizeBatch();
  if (typeof window.relocalizeInsight === "function") window.relocalizeInsight();
};

function refresh() {
  if (pending || document.hidden) return;
  pending = true;
  $("#refresh").disabled = true;
  if (!available) render();
  slowTimer = setTimeout(() => {
    slowRefresh = true;
    paintSnapshot(lastSnapshot ?? {});
  }, 10000);
  window.webkit.messageHandlers.refresh.postMessage(null);
}
$("input").oninput = render;
$("#refresh").onclick = refresh;
document.addEventListener("visibilitychange",refresh);
window.addEventListener("focus",refresh);
setInterval(refresh,10000);
refresh();
