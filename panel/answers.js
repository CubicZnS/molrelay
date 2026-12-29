"use strict";

// Model output is data. Only construct known elements, never load URLs or raw HTML.
function answerMath(source, display) {
  const box = element(display ? "div" : "span", null, display ? "answer-equation" : "answer-math");
  try {
    if (source.length > 2000) throw new Error("Formula too long");
    window.katex.render(source, box, {
      displayMode: display, trust: false, throwOnError: true, strict: "ignore",
      maxExpand: 250, maxSize: 12
    });
  } catch {
    box.textContent = source;
  }
  return box;
}

function appendInline(node, text, bold = true) {
  const tokens = /`([^`]+)`|\\\((.+?)\\\)|\$\$([^$]+)\$\$|\$([^$]+)\$|\*\*(.+?)\*\*|<(sub|sup)>([^<>]+)<\/\6>/g;
  let start = 0;
  for (const m of text.matchAll(tokens)) {
    node.append(text.slice(start, m.index));
    if (m[1]) node.append(element("code", m[1]));
    else if (m[6]) node.append(element(m[6], m[7]));
    else if (m[5]) {
      const strong = element("strong");
      if (bold) appendInline(strong, m[5], false);
      else strong.textContent = m[5];
      node.append(strong);
    } else node.append(answerMath(m[2] || m[3] || m[4], false));
    start = m.index + m[0].length;
  }
  node.append(text.slice(start));
}

function answerCells(line) {
  // Absolute values and code spans may contain unescaped pipes.
  const body = line.replace(/^\||(?<!\\)\|$/g, "");
  const tokens = /`[^`]+`|\\\(.+?\\\)|\$[^$]+\$|\\\||\|/g;
  const cells = [];
  let start = 0;
  for (const match of body.matchAll(tokens)) {
    if (match[0] !== "|") continue;
    cells.push(body.slice(start,match.index));
    start = match.index+1;
  }
  cells.push(body.slice(start));
  return cells.map(s => s.trim().replace(/\\\|/g, "|"));
}

function answerNumber(cell) {
  const value = cell.replace(/^\*\*(.+)\*\*$/, "$1").replace(/^\$(.+)\$$/, "$1").trim().replace(/−/g, "-");
  return /^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(value) ? Number(value) : NaN;
}

// Charts and their accessible source table share the same rows and units.
function answerPlot(headers, rows, col, line) {
  const values = rows.map(row => answerNumber(row[col]));
  const xs = rows.map(row => answerNumber(row[0]));
  const low = line ? Math.min(...values) : Math.min(0,...values);
  const high = line ? Math.max(...values) : Math.max(0,...values);
  const width = Math.max(540, rows.length * 86 + 100);
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${width} 250`);
  svg.style.minWidth = width + "px";
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", headers[col]);
  function draw(tag, attrs, label) {
    const child = document.createElementNS(svg.namespaceURI, tag);
    for (const [k,v] of Object.entries(attrs)) child.setAttribute(k,v);
    if (label != null) child.textContent = label;
    svg.append(child);
    return child;
  }
  const compact = n => String(n).length <= 9 ? String(n) : n.toExponential(3);
  const x = i => 96 + (width - 150) * (line ? (xs[i]-xs[0])/(xs.at(-1)-xs[0]) : i/(rows.length-1));
  const y = n => high === low ? 115 : 200 - (n-low)/(high-low)*166;
  for (let i = 0; i <= (high === low ? 0 : 4); i++) {
    const n = low + (high-low)*i/4;
    draw("line",{x1:78,x2:width-22,y1:y(n),y2:y(n),stroke:"var(--line-soft)"});
    draw("text",{x:70,y:y(n)+4,"text-anchor":"end"},compact(Number(n.toPrecision(6))));
  }
  if (line) draw("polyline",{points:values.map((v,i)=>[x(i),y(v)].join(",")).join(" "),
    fill:"none",stroke:"var(--accent)","stroke-width":2});
  else draw("line",{x1:78,x2:width-22,y1:y(0),y2:y(0),stroke:"var(--muted)"});
  let last = -Infinity;
  values.forEach((n,i) => {
    const mark = line ? draw("circle",{cx:x(i),cy:y(n),r:4}) :
      draw("rect",{x:x(i)-16,y:Math.min(y(0),y(n)),width:32,height:Math.abs(y(n)-y(0)),rx:2});
    mark.setAttribute("fill","var(--accent)");
    const label = rows[i][0].replace(/\*\*|`/g,"");
    const title = document.createElementNS(svg.namespaceURI,"title");
    title.textContent = label + " · " + n;
    mark.append(title);
    if (x(i)-last < 76) return;
    last = x(i);
    draw("text",{x:x(i),y:229},label.length > 10 ? label.slice(0,9)+"…" : label);
    draw("text",{x:x(i),y:y(n)+(n < 0 && !line ? 15 : -9)},compact(n));
  });
  return svg;
}

const ANSWER_SERIES_COLORS = ["var(--accent)", "#2d7a8a", "#b7651c", "#6b5aa8", "#3f7f50", "#a84a64"];

function answerGroupedPlot(headers, rows, cols, line) {
  const series = cols.map((col, index) => ({
    label: headers[col],
    values: rows.map(row => answerNumber(row[col])),
    color: ANSWER_SERIES_COLORS[index % ANSWER_SERIES_COLORS.length],
  }));
  const values = series.flatMap(series => series.values).filter(Number.isFinite);
  const low = line ? Math.min(...values) : Math.min(0, ...values);
  const high = line ? Math.max(...values) : Math.max(0, ...values);
  const width = Math.max(620, rows.length * 150 + 100);
  const height = 290;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.style.minWidth = width + "px";
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", series.map(s => s.label).join(" / "));
  function draw(tag, attrs, label) {
    const child = document.createElementNS(svg.namespaceURI, tag);
    for (const [k,v] of Object.entries(attrs)) child.setAttribute(k,v);
    if (label != null) child.textContent = label;
    svg.append(child);
    return child;
  }
  const compact = n => String(n).length <= 9 ? String(n) : n.toExponential(3);
  const left = 96, right = width - 22, top = 44, bottom = 236;
  const y = n => high === low ? (top + bottom) / 2 : bottom - (n - low) / (high - low) * (bottom - top);
  for (let i = 0; i <= (high === low ? 0 : 4); i++) {
    const n = low + (high - low) * i / 4;
    draw("line", {x1:78, x2:right, y1:y(n), y2:y(n), stroke:"var(--line-soft)"});
    draw("text", {x:70, y:y(n) + 4, "text-anchor":"end"}, compact(Number(n.toPrecision(6))));
  }
  const step = (right - left) / rows.length;
  if (line) {
    for (const s of series) {
      let segment = [];
      for (let i=0;i<=s.values.length;i++) {
        if (Number.isFinite(s.values[i])) {
          segment.push([left+(i+.5)*step, y(s.values[i])].join(","));
        } else {
          if (segment.length>1) draw("polyline", {points:segment.join(" "), fill:"none", stroke:s.color, "stroke-width":2});
          segment=[];
        }
      }
      s.values.forEach((v,i) => {
        if (!Number.isFinite(v)) return;
        const mark = draw("circle", {cx:left + (i + .5) * step, cy:y(v), r:4, fill:s.color});
        const title = document.createElementNS(svg.namespaceURI, "title");
        title.textContent = s.label + " · " + v;
        mark.append(title);
      });
    }
  } else {
    const groupWidth = step * .82;
    const barWidth = Math.max(6, Math.min(28, groupWidth / series.length - 2));
    const span = barWidth * series.length + 2 * (series.length - 1);
    rows.forEach((row,i) => {
      const start = left + (i + .5) * step - span / 2;
      series.forEach((s,si) => {
        const n = s.values[i];
        if (!Number.isFinite(n)) return;
        const bar = draw("rect", {x:start + si * (barWidth + 2), y:Math.min(y(0), y(n)),
          width:barWidth, height:Math.abs(y(0) - y(n)), rx:1, fill:s.color});
        const title = document.createElementNS(svg.namespaceURI, "title");
        title.textContent = String(row[0]).replace(/\*\*|`/g, "") + " · " + s.label + " · " + n;
        bar.append(title);
      });
    });
  }
  rows.forEach((row,i) => {
    const label = String(row[0]).replace(/\*\*|`/g, "");
    draw("text", {x:left + (i + .5) * step, y:257},
      label.length > 14 ? label.slice(0,13) + "…" : label);
  });
  return svg;
}

function answerTable(headers, separator, rows, plot) {
  const block = element("div", null, "answer-data");
  const scroll = element("div", null, "answer-scroll");
  const table = element("table");
  const columns = headers.map((_,i) => rows.map(row => answerNumber(row[i])));
  const numeric = columns.map(values => values.every(v => Number.isFinite(v) && Math.abs(v)<1e100));
  const head = table.createTHead(), body = table.createTBody();
  for (const [i,row] of [headers,...rows].entries()) {
    const tr = (i ? body : head).insertRow();
    row.forEach((value,j) => {
      const cell = element(i ? "td" : "th");
      const spec = separator[j];
      const left = spec.startsWith(":"), right = spec.endsWith(":");
      cell.style.textAlign = left && right ? "center" : right || (!left && numeric[j]) ? "right" : "left";
      appendInline(cell,value);
      tr.append(cell);
    });
  }
  scroll.append(table);
  block.append(scroll);
  if (rows.length < 2 || rows.length > 60 || !numeric.slice(1).some(Boolean)) return block;
  const line = numeric[0] && columns[0].every((v,i,a) => !i || v > a[i-1]);
  const controls = element("div",null,"answer-controls");
  const select = element("select");
  select.setAttribute("aria-label",t("绘图列"));
  numeric.forEach((ok,i) => {
    if (!i || !ok) return;
    const label = head.rows[0].cells[i].cloneNode(true);
    label.querySelectorAll(".katex-mathml").forEach(node => node.remove());
    select.add(new Option(label.textContent, String(i)));
  });
  const graph = element("figure");
  let mode = "";
  const buttons = [];
  function show(next) {
    mode = next;
    graph.replaceChildren();
    for (const b of buttons) b.setAttribute("aria-pressed",String(b.value === mode));
    if (!mode) return;
    const col = Number(select.value);
    const caption = element("figcaption");
    appendInline(caption,headers[col]+"  /  "+headers[0]);
    const frame = element("div",null,"answer-scroll");
    frame.append(answerPlot(headers,rows,col,mode === "line"));
    graph.append(caption,frame);
  }
  select.onchange = () => show(mode || "bar");
  controls.append(select);
  for (const kind of line ? ["bar","line"] : ["bar"]) {
    const b = element("button",kind === "bar" ? t("柱状图") : t("折线图"),"quiet");
    b.type = "button";
    b.value = kind;
    b.onclick = () => show(mode === kind ? "" : kind);
    buttons.push(b);
    controls.append(b);
  }
  block.append(controls,graph);
  const plotCols = plot ? String(plot[2]).split(",").map(Number) : [];
  const drawCols = plotCols.filter(n => Number.isInteger(n) && n >= 2 && n <= headers.length
    && columns[n-1].some(Number.isFinite));
  if (drawCols.length > 1) {
    controls.style.display = "none";
    const caption = element("figcaption");
    appendInline(caption, drawCols.map(n => headers[n-1]).join("  /  ") + "  /  " + headers[0]);
    const frame = element("div", null, "answer-scroll");
    frame.append(answerGroupedPlot(headers, rows, drawCols.map(n => n-1), plot[1] === "line"));
    const legend = element("div", null, "answer-legend");
    drawCols.forEach((n,i) => {
      const item = element("span", null, "answer-legend-item");
      const swatch = element("i", null, "answer-swatch");
      swatch.style.background = ANSWER_SERIES_COLORS[i % ANSWER_SERIES_COLORS.length];
      item.append(swatch, document.createTextNode(headers[n-1].replace(/\*\*|`/g, "")));
      legend.append(item);
    });
    frame.append(legend);
    graph.replaceChildren(caption, frame);
    return block;
  }
  if (plot && numeric[Number(plot[2])-1] && Number(plot[2]) >= 2) {
    select.value = String(Number(plot[2])-1);
    show(line ? plot[1] : "bar");
  }
  return block;
}

function renderInsightMarkdown(target, text) {
  const root = document.createDocumentFragment();
  const lines = String(text || "").split(/\r?\n/).map(s => s.trim());
  let list = null;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const bullet = /^([-*]|\d+[.)])\s+(.*)$/.exec(line);
    if (bullet) {
      const tag = /^\d/.test(bullet[1]) ? "ol" : "ul";
      if (list?.localName !== tag) {
        list = element(tag);
        if (tag === "ol") list.start = parseInt(bullet[1],10);
        root.append(list);
      }
      const item = element("li");
      appendInline(item,bullet[2]);
      list.append(item);
      continue;
    }
    list = null;
    if (!line) continue;
    if (line.startsWith("```")) {
      const start = ++i;
      while (i < lines.length && !lines[i].startsWith("```")) i++;
      root.append(element("pre",lines.slice(start,i).join("\n")));
      continue;
    }
    if (line.startsWith("$$") || line.startsWith("\\[")) {
      const end = line.startsWith("$$") ? "$$" : "\\]";
      let j = i;
      while (j < lines.length && j < i+40 && !lines[j].slice(j === i ? 2 : 0).endsWith(end)) j++;
      if (j < lines.length && j < i+40) {
        root.append(answerMath(lines.slice(i,j+1).join("\n").slice(2,-2).trim(),true));
        i = j;
        continue;
      }
    }
    if (line.includes("|") && lines[i+1]?.includes("|")) {
      const headers = answerCells(line), separator = answerCells(lines[i+1]);
      if (headers.length >= 2 && headers.length === separator.length && separator.every(s => /^:?-+:?$/.test(s))) {
        const rows = [];
        i++;
        while (lines[i+1]?.includes("|")) {
          const cells = answerCells(lines[i+1]);
          if (cells.length !== headers.length) break;
          rows.push(cells);
          i++;
        }
        while (lines[i+1] === "") i++;
        const plot = /^\[\[plot:(bar|line):(\d+(?:\s*,\s*\d+)*)\]\]$/.exec(lines[i+1] || "");
        if (plot) i++;
        root.append(answerTable(headers,separator,rows,plot));
        continue;
      }
    }
    const heading = /^(#{1,6})\s+(.*)$/.exec(line);
    const node = element(heading ? (heading[1].length <= 2 ? "h3" : "h4") : "p");
    appendInline(node,heading ? heading[2] : line);
    root.append(node);
  }
  target.replaceChildren(root);
}

function submitChatOnEnter(event) {
  // WebKit can end composition just before the keydown that commits an IME candidate.
  if (event.key !== "Enter" || event.isComposing || event.keyCode === 229 ||
      event.shiftKey || event.altKey || event.defaultPrevented) return;
  event.preventDefault();
  if (!event.repeat) event.currentTarget.form.requestSubmit();
}

function updateThinking(block, text, live) {
  const activity = block.querySelector(".answer-activity");
  const hasActivity = Boolean(activity && !activity.hidden);
  block.hidden = !text && !hasActivity;
  const pre = block.querySelector("pre");
  pre.textContent = text;
  const row = block.querySelector(".insight-thinking-row");
  if (row) row.hidden = !text;
  let preview = block.querySelector(".thinking-preview");
  if (!live || !text) {
    preview?.remove();
    block.open = hasActivity;
    return;
  }
  if (!preview) {
    if (!hasActivity) block.open = false;
    preview = element("span", null, "thinking-preview");
    preview.setAttribute("aria-hidden", "true");
    preview.append(element("span"));
    block.querySelector("summary").append(preview);
  }
  // Clip rendered lines, including wrapped paragraphs without line breaks.
  preview.firstChild.textContent = text.trimEnd().slice(-2400);
}

function appendThinking(parent, message, className, activity) {
  const list = Array.isArray(activity) ? activity : null;
  const actions = list ? list.filter(event => event && ["tool", "file"].includes(event.kind)) : [];
  const notice = message.meta?.retrieval?.notice || "";
  if (!message.reasoning && !actions.length && !notice) return;
  const block = element("details", null, className);
  block.append(element("summary", t("思考过程")));
  if (list) {
    const host = element("div", null, "answer-activity");
    renderInsightActivity(host, list, notice);
    block.append(host);
    const row = element("div", null, "insight-activity-row insight-thinking-row");
    const mark = element("span", "◇", "insight-activity-icon");
    mark.setAttribute("aria-hidden", "true");
    row.append(mark, element("span", t("思考"), "insight-activity-kind"),
      element("span", "·", "insight-activity-sep"),
      element("pre", null, "insight-activity-detail insight-reasoning-text"));
    block.append(row);
  } else {
    block.append(element("pre"));
  }
  updateThinking(block, message.reasoning, message.streaming && !message.text);
  if (!message.streaming) {
    block.open = message.reasoningOpen == null
      ? Boolean(actions.length || notice) : Boolean(message.reasoningOpen);
    block.ontoggle = () => { message.reasoningOpen = block.open; };
  }
  parent.append(block);
}

// Keep the provenance of each table with its saved answer.
function fieldReviewControl(result) {
  const owner=insightReply;
  const box=element("details");
  box.append(element("summary",t("按指标复核")+" · "+result.request.operation));
  const controls=element("div",null,"answer-controls");
  const choices=element("select"),action=element("select");
  choices.setAttribute("aria-label",t("样本与指标"));
  action.setAttribute("aria-label",t("复核意见"));
  result.dataset.decisions.forEach((use,i)=>choices.add(new Option(use.step+" · "+use.field,String(i))));
  action.add(new Option(t("记录意见，保留原检查"),"acknowledge"));
  action.add(new Option(t("从本用途排除"),"exclude"));
  const reason=element("input");
  reason.maxLength=600;
  reason.placeholder=t("复核理由");
  reason.setAttribute("aria-label",reason.placeholder);
  const save=element("button",t("保存复核"),"quiet");
  save.type="button";
  save.onclick=()=>{
    if (operation || owner!==insightReply) return;
    if (researchDirty) return inspectResearch("#researchNotes");
    const use=result.dataset.decisions[Number(choices.value)];
    if (!reason.value.trim()) {reason.focus();return;}
    send("resultContext",{target:insightTarget,revision:owner.revision,research:owner.research || {},
      edit:{action:action.value,id:result.id,step:use.step,field:use.field,text:reason.value.trim()}});
  };
  controls.append(choices,action,reason,save);
  box.append(controls,element("small",t("仅影响后续核算，历史结果保留。"),"turn-meta"));
  return box;
}

function appendResearchDetails(host, analysis) {
  for (const result of analysis?.research_results || []) {
    const data = result.dataset;
    if (!data || result.schema_version !== "research-v1") continue;
    const details = element("details", null, "answer-evidence");
    details.append(element("summary", t("核算依据 · {n} 条记录", {n:data.rows.length})));
    const info = element("p", result.request.operation + " · " + result.id, "turn-meta");
    info.title = data.revision;
    details.append(info);
    for (const row of data.rows) {
      for (const ref of row.sources) {
        const field = ref.field_path;
        const line = element("p", row.key + " · " + field + " = " +
          row.values[field] + " " + (data.units[field] || ""), "turn-meta");
        line.title = ref.source_version;
        details.append(line);
      }
    }
    for (const [key,reason] of Object.entries(data.exclusions || {}))
      details.append(element("p",key+" · "+t("排除")+" · "+reason,"turn-meta"));
    for (const use of data.decisions || []) {
      if (use.status==="usable" && !use.review_id) continue;
      details.append(element("p",[use.step,use.field,use.reason,...use.issues].join(" · "),"turn-meta"));
    }
    if (data.decisions?.length && result.question?.version==="question-v1")
      details.append(fieldReviewControl(result));
    for (const [key, fields] of Object.entries(data.missing_fields)) {
      details.append(element("p", key + " · " + t("缺少字段") + " · " + fields.join(", "), "turn-meta"));
    }
    host.append(details);
  }
}

// References are resolved against this answer's verified slices only.
function renderAnswerSources(host, text, analysis) {
  host.replaceChildren();
  const audit = analysis?.retrieval;
  const sources = analysis?.sources || [];
  if (audit?.notice) host.append(element("p", t(audit.notice), "turn-error"));
  if (!audit && !sources.length) return;
  const details = element("details", null, "answer-evidence");
  const summary = t("证据来源 · {n} 个片段 · {calls} 次检索", {n:sources.length,calls:audit?.trace?.length || 0});
  details.append(element("summary",summary));
  if (audit?.tokens) details.append(element("p",t("检索用量约 {n} tokens",{n:audit.tokens}),"turn-meta"));
  const refs = new Map();
  for (const source of sources) {
    const item = element("details");
    const label = source.ref+" · "+source.step+" · "+source.file+" · L"+source.start+"–"+source.end;
    const title = element("summary", label);
    title.title = "SHA-256 "+source.sha256;
    const numbered = source.text.split("\n").map((line,i)=>String(source.start+i).padStart(5)+"  "+line);
    item.append(title,element("pre",numbered.join("\n")));
    details.append(item);
    refs.set(source.ref, {item,label});
  }
  if (sources.length || audit?.trace?.length) host.append(details);
  const walk = document.createTreeWalker(text,NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walk.nextNode()) {
    if (!walk.currentNode.parentElement.closest("pre,code,svg,.katex,button,select")) nodes.push(walk.currentNode);
  }
  for (const node of nodes) {
    if (!/\[G\d+\]/.test(node.data)) continue;
    const parts = node.data.split(/(\[G\d+\])/g);
    node.replaceWith(...parts.map((part,index) => {
      if (index % 2 === 0) return part;
      const ref = refs.get(part.slice(1,-1));
      if (!ref) return t("〔引用未核实〕");
      const button = element("button",part,"source-link");
      button.type = "button";
      button.title = ref.label;
      button.setAttribute("aria-label",ref.label);
      button.onclick = () => {
        details.open = ref.item.open = true;
        ref.item.scrollIntoView({block:"nearest"});
        ref.item.firstElementChild.focus({preventScroll:true});
      };
      return button;
    }));
  }
}

const RETRIEVAL_TOOL_LABELS = {
  propose_note: "记录待验证问题",
  list_calculations: "查看步骤清单",
  get_research_context: "查看研究背景",
  compare_results: "对比步骤结果",
  analyze_results: "本地核算",
  search_logs: "搜索日志",
  read_log: "读取日志",
  get_section: "读取日志章节",
};

// Progress payloads and saved retrieval.events share the same kind/detail shape.
function insightActivityFromPayload(payload) {
  if (!payload) return null;
  if (payload.kind) return payload;
  if (payload.done) return {kind: "done", calls: payload.calls, files: payload.files};
  if (payload.file) return {kind: "file", step: payload.step, file: payload.file, files: payload.files};
  if (payload.tool) return {kind: "tool", round: payload.round, tool: payload.tool, calls: payload.calls};
  if (payload.round) return {kind: "round", round: payload.round, calls: payload.calls};
  return null;
}

function insightActivityFor(analysis) {
  const events = analysis?.retrieval?.events;
  if (Array.isArray(events) && events.length) return events;
  const trace = analysis?.retrieval?.trace;
  if (!Array.isArray(trace) || !trace.length) return [];
  // Older records stored only the call trace. Reconstruct a compact timeline.
  const rebuilt = [];
  let round = 0;
  for (const call of trace) {
    if (call.round && call.round > round) {
      round = call.round;
      rebuilt.push({kind: "round", round});
    }
    rebuilt.push({kind: "tool", tool: call.tool, round: call.round});
  }
  const seen = new Set();
  for (const source of analysis.sources || []) {
    const key = source.step + "\n" + source.file;
    if (seen.has(key)) continue;
    seen.add(key);
    rebuilt.push({kind: "file", step: source.step, file: source.file});
  }
  rebuilt.push({kind: "done", calls: trace.length, files: analysis.retrieval.files});
  return rebuilt;
}

function insightActivityRow(event) {
  const row = element("div", null, "insight-activity-row");
  row.dataset.kind = event.kind;
  let glyph = "·";
  let kind = "";
  let detail = "";
  if (event.kind === "round") {
    glyph = "◇";
    kind = t("思考");
    detail = t("第 {n} 轮检索规划", {n: event.round});
  } else if (event.kind === "tool") {
    glyph = "⌕";
    kind = t(RETRIEVAL_TOOL_LABELS[event.tool] || "检索");
    const statuses = {pending:"尚未查",found:"查到",absent:"未找到",unavailable:"不可读取",truncated:"被截断"};
    const steps = Object.entries(event.by_step || {}).map(([key, value]) => key + " " + t(statuses[value]));
    detail = [event.detail, steps.join(" / ") || (statuses[event.status] && t(statuses[event.status]))].filter(Boolean).join(" · ");
    row.dataset.tool = event.tool || "";
  } else if (event.kind === "file") {
    glyph = "▤";
    kind = t("读取文件");
    detail = [event.step, event.file].filter(Boolean).join(" · ");
  }
  const mark = element("span", glyph, "insight-activity-icon");
  mark.setAttribute("aria-hidden", "true");
  row.append(mark, element("span", kind, "insight-activity-kind"));
  if (detail) {
    row.append(element("span", "·", "insight-activity-sep"), element("span", detail, "insight-activity-detail"));
  }
  return row;
}

function renderInsightActivity(host, events, notice = "") {
  host.replaceChildren();
  const all = Array.isArray(events) ? events : [];
  const list = all
    .filter(event => event && ["round", "tool", "file"].includes(event.kind));
  const acted = list.some(event => event.kind === "tool" || event.kind === "file");
  host.hidden = !acted && !notice;
  if (host.hidden) return;
  if (acted) {
    const done = [...all].reverse().find(event => event && event.kind === "done") || {};
    const calls = done.calls ?? list.filter(event => event.kind === "tool").length;
    const files = done.files ?? new Set(list.filter(event => event.kind === "file")
      .map(event => event.step + "\n" + event.file)).size;
    const box = element("div", null, "insight-activity-list");
    for (const event of list) box.append(insightActivityRow(event));
    box.append(element("p", t("{calls} 次调用 · {files} 个文件", {calls, files}),
      "insight-activity-count"));
    host.append(box);
  }
  if (notice) host.append(element("p", t(notice), "turn-error"));
}

function retrievalLabel(payload) {
  if (payload.done) return t("检索完成 · 已读取 {n} 个文件，正在生成回答…",{n:payload.files});
  if (payload.file) return t("正在读取 {step} · {file} · 第 {n} 个文件",{step:payload.step,file:payload.file,n:payload.files});
  if (payload.tool) return t("第 {n} 次检索 · {tool}",{n:payload.calls,tool:payload.tool});
  return t("正在核对证据 · 第 {n} 轮",{n:payload.round});
}
