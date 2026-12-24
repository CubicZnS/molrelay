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
const dialog = $("dialog");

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
    if (age >= n) return Math.floor(age/n) + " " + unit + "前";
  return "刚刚";
}
function badge(state) {
  const [name, , path] = badges[state];
  const tag = element("span",name,"badge " + state);
  tag.prepend(icon(path, !["claimed","running"].includes(state)));
  return tag;
}

function details() {
  const job = jobs.find(item => item.id === selected);
  $("#title").textContent = job?.name ?? "任务详情";
  const detail = $("#detail");
  $("#download").hidden = job?.state !== "succeeded";
  if (!job) {
    detail.textContent = available ? "该任务已不在当前列表中。" : "队列暂不可用。";
    return;
  }
  const list = element("dl");
  const add = (label, value) => {
    if (value != null) list.append(element("dt",label),element("dd",value));
  };
  add("任务 ID",job.id);
  add("批次",job.batch);
  add("步骤",job.step);
  add("队列状态", badges[job.state][0]);
  add("领取节点",job.worker ?? "未领取");
  add("提交时间",timestamp(job.created));
  if (job.started) add("开始计算", timestamp(Date.parse(job.started)/1000));
  if (job.finished) add("结束计算", timestamp(Date.parse(job.finished)/1000));
  add(job.state === "succeeded" ? "结果回传" : "最近更新",timestamp(job.updated));
  add("计算设置",job.model);
  add("资源",job.resources);
  add("计算阶段", phases[job.phase]);
  add("优化步数",job.step);
  add("SCF 循环",job.cycle);
  add("SCF 完成次数",job.events);
  add("计算用时",job.seconds != null ? job.seconds + " 秒" : null);
  add("SCF 能量",job.energy != null ? job.energy + " Eh" : null);
  add("虚频数",job.imaginary);
  add("执行端检查",science[job.science]);
  add("错误代码",job.error);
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
  if (notes[job.state]) detail.append(element("p",notes[job.state]));
}

function row(job) {
  const button = element("button",null,"grid");
  const label = element("span");
  label.append(element("b",job.name),element("code",job.id.slice(0,8)));
  const worker = element("span",job.worker || "—");
  if (job.state === "running") worker.append(element("code", phases[job.phase] || "Gaussian"));
  button.append(label,badge(job.state),worker,
    element("span",timestamp(job.created)),element("span",ago(job.age)),icon("m9 5 7 7-7 7"));
  button.dataset.id = job.id;
  button.onclick = () => {
    if (job.id !== selected) $("#review").hidden = true;
    selected = job.id;
    $("#download p").textContent = "校验文件后保存到所选文件夹";
    $("#download p").className = "";
    details();
    dialog.showModal();
  };
  return button;
}
tabs.forEach((name,index) => {
  const tab = element("button",name);
  tab.append(element("span"));
  tab.onclick = () => { filter = index; render(); };
  $("nav").append(tab);
});

function render() {
  const search = $("input").value.trim().toLowerCase();
  const matches = jobs.filter(j => [j.id,j.name,j.worker,j.model].join(" ").toLowerCase().includes(search));
  const inTab = (j,i) => !i || badges[j.state][1] === i;
  Array.from($("nav").children).forEach((tab,i) => {
    tab.setAttribute("aria-pressed",String(i === filter));
    tab.lastChild.textContent = available ? matches.filter(j => inTab(j,i)).length : "–";
  });
  const rows = matches.filter(j => inTab(j,filter)).map(row);
  const focus = document.activeElement?.dataset.id;
  $("#rows").replaceChildren(...rows);
  if (focus) rows.find(b => b.dataset.id === focus)?.focus({preventScroll:true});
  if (!rows.length) {
    const empty = !available ? (pending ? "正在读取队列…" : "未能读取队列，请检查 Mac mini 的连接。") :
      !jobs.length ? "队列中还没有任务" : search ? "没有匹配的任务" : "暂无" + tabs[filter] + "任务";
    $("#rows").append(element("div",empty,"empty"));
  }
  if (dialog.open) details();
}

function deviceStatus(selector, label, cls, text) {
  const line = $(selector), light = line.closest("article").querySelector("small");
  light.textContent = label;
  light.className = cls;
  line.textContent = text;
}
function receive(snapshot) {
  pending = false;
  $("#refresh").disabled = false;
  const incoming = snapshot ?? {};
  const mini = incoming.mini ?? null;
  const win = incoming.win ?? null;
  if (mini) { lastMini = mini; lastMiniAt = Date.now(); }
  const cached = !mini && Boolean(lastMini);
  const shown = mini ?? lastMini;
  available = Boolean(shown?.jobs);
  jobs = shown?.jobs ?? [];
  const queued = jobs.filter(j => j.state === "queued").length;
  const active = jobs.filter(j => j.state === "running").length;
  const seen = shown?.seen;
  const lastAge = Math.max(0, Math.floor((Date.now() - lastMiniAt) / 1000));
  if (!shown) deviceStatus("#queue","未连接","bad","SSH 连接不可用");
  else if (!shown.api) deviceStatus("#queue","异常","warn","队列服务未响应");
  else if (cached) deviceStatus("#queue","延迟","warn","本次读取超时，显示 " + ago(lastAge) + "的数据");
  else deviceStatus("#queue","在线","online",available ? queued + " 个任务待领取" : "队列读取失败");
  const fresh = seen != null && seen <= 60;
  const live = win?.active ?? active;
  const info = live ? live + " 个任务计算中" :
    seen == null ? "暂无节点心跳" : !fresh ? "节点心跳过期" :
    (shown.busy ? "已领取" : "空闲") + " · " + ago(seen) + "通信";
  deviceStatus("#worker",win ? "在线" : fresh ? "近期在线" : "未确认",
    win || fresh ? "online" : "warn", info);
  $("#worker").className = live ? "blue" : "";
  $("#updated").textContent = "更新于 " + new Date().toTimeString().slice(0,8);
  const messages = [];
  if (cached) messages.push("Mac mini 本次读取超时，保留 " + ago(lastAge) + "成功读取的数据");
  if (!win) messages.push("Windows 进程不可用，无法确认计算阶段");
  if (seen > 60) messages.push("win01 上次通信在 " + ago(seen) + "，无法仅凭心跳确定进程状态");
  if (shown && !shown.api && available) messages.push("仅显示已保存的队列");
  if (shown?.truncated) messages.push("仅显示最近 50 条已结束任务");
  $("#note").textContent = messages.join(" · ");
  render();
}
function refresh() {
  if (pending || document.hidden) return;
  pending = true;
  $("#refresh").disabled = true;
  if (!available) render();
  window.webkit.messageHandlers.refresh.postMessage(null);
}
$("input").oninput = render;
$("#close").onclick = () => dialog.close();
$("#refresh").onclick = refresh;
document.addEventListener("visibilitychange",refresh);
window.addEventListener("focus",refresh);
setInterval(refresh,10000);
refresh();
