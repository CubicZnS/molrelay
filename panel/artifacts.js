"use strict";

// A chart is always bound to one persisted answer, including during asynchronous rendering.
const artifactViews = new WeakMap();
const artifactQueue = new Map();
let artifactPending = null;
let artifactTimer = null;
let selectedArtifact = null;

function queueArtifact(view, command) {
  if (!view.root.isConnected || view.owner !== insightReply) return;
  const key = view.chart.id;
  if (command.receipt && artifactQueue.has(key)) return;
  if (!command.receipt) {
    if (view.root.inert) return;
    view.root.inert=true;
    view.root.setAttribute("aria-busy","true");
  }
  artifactQueue.set(key, {view, command:{...command, id:key, revision:view.chart.versions.length}});
  dispatchArtifact();
}

function dispatchArtifact() {
  clearTimeout(artifactTimer);
  if (!artifactQueue.size) return;
  if (operation || artifactPending) {
    artifactTimer = setTimeout(dispatchArtifact, 100);
    return;
  }
  const [key, entry] = artifactQueue.entries().next().value;
  artifactQueue.delete(key);
  const {view, command} = entry;
  if (view.owner !== insightReply || !view.root.isConnected || command.revision !== view.chart.versions.length) {
    dispatchArtifact();
    return;
  }
  artifactPending = entry;
  send("resultArtifact", {target:view.owner.digest.target || {kind:"batch",id:view.owner.digest.batch.id},
    revision:view.owner.revision,command});
}

function receiveArtifact(reply) {
  const entry = artifactPending;
  artifactPending = null;
  artifactTimer = setTimeout(dispatchArtifact, 0);
  if (!entry || entry.view.owner !== insightReply) return;
  const {view,command} = entry;
  if (!command.receipt) {
    view.root.inert=false;
    view.root.removeAttribute("aria-busy");
  }
  if (reply.error) {
    view.feedback.textContent = t(reply.error);
    view.feedback.classList.add("turn-error");
    return;
  }
  const chart = reply.artifact;
  if (chart?.id !== view.chart.id || reply.target?.id !== insightTarget?.id ||
      reply.target.kind !== insightTarget.kind || command.revision !== view.chart.versions.length) return;
  Object.assign(view.chart, chart);
  insightReply.revision = reply.revision;
  if (command.receipt) return;
  insightReply.memory = reply.memory;
  renderResearchMemory(insightReply);
  selectedArtifact = chart.id;
  document.querySelectorAll(".artifact-select").forEach(b=>{
    b.setAttribute("aria-pressed","false");
    b.textContent=t("选中此图");
  });
  const next = artifactCard(view.owner, view.chart, view.original);
  view.root.replaceWith(next);
  next.scrollIntoView({block:"nearest"});
}

function artifactData(result,spec) {
  const byKey = new Map(result.dataset.rows.map(r=>[r.key,r]));
  const values = new Map(result.values.map(v=>[v.group,v]));
  const rows = [];
  for (const group of spec.series_order) {
    const v = values.get(group);
    const keys = [...v.keys];
    if (v.ranks) keys.sort((a,b)=>v.ranks[a]-v.ranks[b]);
    for (const key of keys) {
      const r = byKey.get(key);
      rows.push({key,group,series:spec.color_by==="group"?group:spec.y,
        x:spec.x==="key"?key:r.values[spec.x],y:r.values[spec.y],
        rank:v.ranks?.[key], difference:v.differences?.[key], omission:v.omissions?.[key]});
    }
  }
  const index = new Map(result.dataset.rows.map((r,i)=>[r.key,i]));
  const order = (a,b) => {
    if (spec.group==="grouped" && a.group!==b.group)
      return spec.series_order.indexOf(a.group)-spec.series_order.indexOf(b.group);
    if (spec.sort==="key") return a.key.localeCompare(b.key);
    if (spec.sort==="ascending" || spec.sort==="descending")
      return (a.y-b.y)*(spec.sort==="descending"?-1:1);
    return spec.group==="merged"?index.get(a.key)-index.get(b.key):0;
  };
  return rows.sort(order);
}

const artifactMetrics = {
  "strongest_transition.nm":"最强跃迁波长","strongest_transition.f":"最大振子强度",
  "strongest_transition.eV":"激发能","gibbs_hartree":"Gibbs 自由能","dipole_debye":"偶极矩",
  "temperature_K":"温度","pressure_atm":"压力","electronic_energy_hartree":"电子能",
  "enthalpy_hartree":"焓","zpe_hartree":"零点能","delta_g_kj_mol":"相对自由能","imaginary_modes":"虚频数"
};
function axisName(spec,k) {
  if (k==="key") return t("步骤");
  const name = Object.hasOwn(artifactMetrics,k)?t(artifactMetrics[k]):k;
  return name+(spec.units[k]?" ("+spec.units[k]+")":"");
}

function artifactTable(rows,spec) {
  const frame=element("div",null,"answer-scroll");
  const table=element("table");
  const columns=[["key",t("步骤")]];
  if (spec.series_order.length>1) columns.push(["group",t("分组")]);
  if (spec.x!=="key") columns.push(["x",axisName(spec,spec.x)]);
  columns.push(["y",axisName(spec,spec.y)]);
  for (const [key,name] of [["rank","名次"],["difference","差值 Y−X"],["omission","剔除该行后的 r"]])
    if (rows.some(r=>r[key]!==undefined)) columns.push([key,t(name)+(key==="difference"?" ("+spec.units[spec.y]+")":"")]);
  table.setAttribute("aria-label",spec.label || axisName(spec,spec.y));
  const headings=table.createTHead().insertRow();
  for (const [,name] of columns) {
    const th=element("th",name);
    th.scope="col";
    headings.append(th);
  }
  const body=table.createTBody();
  for (const row of rows) {
    const tr=body.insertRow();
    for (const [key] of columns) {
      const value=row[key];
      const cell=element("td",value==null?"—":typeof value==="number"?Number(value.toPrecision(12)):value);
      if (typeof value==="number") cell.style.textAlign="right";
      tr.append(cell);
    }
  }
  frame.append(table);
  return frame;
}

function artifactPalette(spec) {
  const names=spec.color_by==="group"?spec.series_order:[spec.y];
  const hues={blue:225,green:141,orange:26,purple:274,teal:183};
  const colors=new Map();
  // A stable series color survives order changes. Never read CSS from model output.
  for (const [i,name] of [...names].sort().entries()) {
    const hue=(hues[spec.palette]+i*137.508)%360;
    colors.set(name,`hsl(${hue} 64% var(--artifact-lightness))`);
  }
  return {names,colors};
}

function artifactGraph(rows,spec,figure) {
  const bars=spec.mark==="bar";
  if (!rows.length || rows.some(r=>!Number.isFinite(r.y) || (!bars&&!Number.isFinite(r.x))))
    throw new Error("Incomplete series");
  const grouped=spec.group==="grouped" && spec.series_order.length>1;
  let gaps=0;
  const offsets=rows.map((r,i)=>{
    if(grouped && i && rows[i-1].group!==r.group) gaps+=0.55;
    return i+gaps;
  });
  const width=Math.max(540,bars?(rows.length+gaps)*86+110:560);
  const left=85,right=width-38,top=29,bottom=220;
  const frame=element("div",null,"answer-scroll");
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox",`0 0 ${width} 289`);
  svg.setAttribute("role","img");
  svg.setAttribute("aria-label",spec.label || axisName(spec,spec.y));
  svg.style.minWidth=bars?width+"px":"min(100%, 360px)";
  svg.style.maxWidth="none";
  function draw(type,attrs,text) {
    const node=document.createElementNS(svg.namespaceURI,type);
    for (const [key,value] of Object.entries(attrs)) node.setAttribute(key,String(value));
    if (text!=null) node.textContent=text;
    svg.append(node);
    return node;
  }
  const {names,colors}=artifactPalette(spec);
  const ys=rows.map(r=>r.y),xs=rows.map(r=>r.x);
  const ymin=Math.min(...ys,bars?0:Infinity),ymax=Math.max(...ys,bars?0:-Infinity);
  const xmin=bars?0:Math.min(...xs),xmax=bars?rows.length+gaps:Math.max(...xs);
  const y=v=>ymax===ymin?(top+bottom)/2:bottom-(v-ymin)/(ymax-ymin)*(bottom-top);
  const x=v=>xmax===xmin?(left+right)/2:left+(v-xmin)/(xmax-xmin)*(right-left);
  const compact=v=>String(Number(v.toPrecision(5)));
  const ticks=(lo,hi)=>lo===hi?[lo]:Array.from({length:5},(_,i)=>lo+(hi-lo)*i/4);
  for (const v of ticks(ymin,ymax)) {
    draw("line",{x1:left,x2:right,y1:y(v),y2:y(v),stroke:"var(--line)"});
    draw("text",{x:left-10,y:y(v)+4,"text-anchor":"end"},compact(v));
  }
  if (bars) draw("line",{x1:left,x2:right,y1:y(0),y2:y(0),stroke:"var(--ink-soft)"});
  else for (const v of ticks(xmin,xmax)) draw("text",{x:x(v),y:246},compact(v));
  if (spec.mark==="line") {
    for (const group of spec.series_order) {
      const points=rows.filter(r=>r.group===group).sort((a,b)=>a.x-b.x);
      if (points.length<2 || new Set(points.map(p=>p.x)).size!==points.length) throw new Error("Invalid X");
      draw("polyline",{points:points.map(r=>x(r.x)+","+y(r.y)).join(" "),fill:"none",
        stroke:colors.get(points[0].series),"stroke-width":1.7});
    }
  }
  const occupied=[];
  const points=bars?[]:rows.map(r=>[x(r.x),y(r.y)]);
  const short=s=>s.length>11?s.slice(0,5)+"…"+s.slice(-4):s;
  rows.forEach((r,i)=>{
    const cx=bars?x(offsets[i]+.5):x(r.x),cy=y(r.y);
    const attrs={fill:colors.get(r.series),"data-series":r.series,"data-row":r.key};
    const tip=[r.key,r.group,bars?"":axisName(spec,spec.x)+" = "+r.x,axisName(spec,spec.y)+" = "+r.y].filter(Boolean).join(" · ");
    const mark=bars?draw("rect",{...attrs,x:cx-18,y:Math.min(y(0),cy),width:36,height:Math.abs(cy-y(0))}):
      draw("circle",{...attrs,cx,cy,r:4.5});
    const title=document.createElementNS(svg.namespaceURI,"title");
    title.textContent=tip;
    mark.append(title);
    if (bars) draw("text",{x:cx,y:250},short(r.key));
    if (spec.labels) {
      const px=Math.max(left+39,Math.min(width-43,cx)),py=cy-12;
      const obscuresPoint=points.some(([a,b])=>Math.abs(px-a)<44 && Math.abs(py-4-b)<12);
      if (!obscuresPoint && !occupied.some(([a,b])=>Math.abs(px-a)<85 && Math.abs(py-b)<16)) {
        draw("text",{x:px,y:py},bars?compact(r.y):short(r.key));
        occupied.push([px,py]);
      }
    }
  });
  draw("text",{x:(left+right)/2,y:277},axisName(spec,bars?"key":spec.x));
  frame.append(svg);
  figure.append(element("figcaption",spec.label?spec.label+" · "+axisName(spec,spec.y):axisName(spec,spec.y)),frame);
  if (spec.legend) {
    const legend=element("div",null,"answer-legend");
    for (const name of names) {
      const item=element("span",null,"answer-legend-item");
      item.dataset.legend=name;
      const swatch=element("i",null,"answer-swatch");
      swatch.style.backgroundColor=colors.get(name);
      item.append(swatch,document.createTextNode(spec.color_by==="single"?axisName(spec,spec.y):name));
      legend.append(item);
    }
    figure.append(legend);
  }
}

function observeArtifact(view,version,failed) {
  const {root,feedback}=view;
  if (!root.isConnected || insightReply !== view.owner) return;
  const theme=document.documentElement.dataset.theme==="dark"?"dark":"light";
  const marks=[...root.querySelectorAll("svg [data-row]")];
  const keys=[...new Set(marks.map(m=>m.dataset.series))];
  const legend=[...root.querySelectorAll("[data-legend]")];
  const spec=version.spec;
  const series=legend.length?legend.map(n=>n.dataset.legend):
    (spec.color_by==="group"?spec.series_order:[spec.y]).filter(k=>keys.includes(k));
  const colors=series.map(k=>{
    const mark=marks.find(m=>m.dataset.series===k);
    return mark?getComputedStyle(mark).fill:"";
  });
  if (!failed && spec.mark!=="table" && (marks.length!==root.querySelectorAll("tbody tr").length ||
      colors.includes("") || new Set(colors).size!==colors.length)) {
    root.querySelector("figure")?.remove();
    const source=root.querySelector(".artifact-source");
    source.replaceWith(source.querySelector(".answer-scroll"));
    return observeArtifact(view,version,true);
  }
  const receipt={status:failed?"failed":"ok",rows:root.querySelectorAll("tbody tr").length,
    marks:marks.length,legend:legend.length,series,colors,theme};
  feedback.textContent=failed?t("绘图失败，已保留数据表。"):
    t("数据行 {n}",{n:receipt.rows})+(receipt.marks?" · "+t("图形标记 {n}",{n:receipt.marks}):"");
  if (!version.receipt || Object.keys(receipt).some(k=>JSON.stringify(receipt[k])!==JSON.stringify(version.receipt[k])))
    queueArtifact(view,{receipt});
}

new MutationObserver(()=>{
  for (const root of document.querySelectorAll(".artifact-card")) {
    const view=artifactViews.get(root);
    if (!view) continue;
    const version=view.chart.versions.at(-1);
    observeArtifact(view,version,version.spec.mark!=="table" && !root.querySelector("figure"));
  }
}).observe(document.documentElement,{attributes:true,attributeFilter:["data-theme"]});

function artifactButton(text,fn,active) {
  const b=element("button",t(text),"quiet");
  b.type="button";
  if (active!=null) b.setAttribute("aria-pressed",String(active));
  b.onclick=fn;
  return b;
}

function artifactSelect(title,entries,current,fn) {
  const select=element("select");
  select.title=t(title);
  select.setAttribute("aria-label",select.title);
  for (const [key,label] of Object.entries(entries)) select.add(new Option(t(label),key));
  select.value=current;
  if (fn) select.onchange=()=>{ const value=select.value; select.value=current; fn(value); };
  return select;
}

function analysisEditor(view,result) {
  const details=element("details",null,"artifact-editor");
  details.append(element("summary",t("更改数据与分析")));
  const request=result.request,steps=view.owner.digest.steps || [];
  const metrics=new Set([request.field]);
  if (request.x_field) metrics.add(request.x_field);
  for (const step of steps) {
    for (const k of Object.keys(artifactMetrics)) {
      const value=k.split(".").reduce((obj,f)=>obj?.[f],step);
      if (Number.isFinite(value)) metrics.add(k);
    }
    for (const field of Object.keys(step.units || {})) if (Number.isFinite(step[field])) metrics.add(field);
  }
  const options=Object.fromEntries([...metrics].map(k=>[k,artifactMetrics[k] || k]));
  const fields=element("div",null,"answer-controls");
  const op=artifactSelect("分析方法",{compare:"比较",rank:"排名",summary:"描述统计",mean:"均值",difference:"配对差值",
    convert:"单位换算",pearson:"Pearson",spearman:"Spearman",regression:"线性回归",leave_one_out:"逐点剔除"},request.operation);
  const y=artifactSelect("纵轴指标",options,request.field);
  const x=artifactSelect("横轴指标",{"":"无横轴指标",...options},request.x_field || "");
  const groups={"":"不分组"};
  for (const key of ["task","method","basis","solvent","temperature_K","pressure_atm","group","batch","condition"])
    if (steps.some(s=>Object.hasOwn(s,key))) groups[key]=key;
  if (view.chart.condition_grouping || request.group_by==="condition") groups.condition="参考条件组合";
  const grouping=artifactSelect("分组字段",groups,request.group_by || "");
  const unit=artifactSelect("输出单位",Object.fromEntries(["","Eh","kJ/mol","kcal/mol","nm","Å","V","mV","s","ms"].map(u=>[u,u||"原单位"])),request.unit||"");
  const direction=artifactSelect("排名方向",{desc:"降序",asc:"升序"},request.descending?"desc":"asc");
  function sync() {
    x.disabled=!["compare","difference","pearson","spearman","regression","leave_one_out"].includes(op.value);
    direction.hidden=op.value!=="rank";
  }
  op.onchange=sync;
  sync();
  for (const control of [op,y,x,grouping,unit,direction]) {
    const label=element("label",control.title);
    label.append(control);
    fields.append(label);
  }
  const scope=element("div",null,"artifact-scope");
  const candidates=steps.filter(s=>!request.task || s.task===request.task);
  const checks=candidates.map(s=>{
    const label=element("label"),input=element("input");
    input.type="checkbox";input.value=s.key;
    input.checked=!request.scope || request.scope.includes(s.key);
    label.append(input,document.createTextNode(s.key));
    scope.append(label);
    return input;
  });
  details.append(fields,element("small",t("样本范围")),scope,artifactButton("重新核算",()=>{
    const chosen=checks.filter(c=>c.checked).map(c=>c.value);
    const xf=x.disabled?null:x.value || null;
    if (!chosen.length || (xf===y.value) || (!x.disabled && op.value!=="compare" && !xf)) {
      view.feedback.textContent=t("请选择样本和不重复的指标。"); return;
    }
    const analysis={...request,field:y.value,x_field:xf,operation:op.value,group_by:grouping.value || null,
      unit:unit.value || null,descending:direction.value==="desc",scope:chosen.length===checks.length?null:chosen};
    queueArtifact(view,{analysis});
  }));
  return details;
}

function artifactCard(owner,chart,original) {
  const root=element("section",null,"answer-data artifact-card");
  root.dataset.artifact=chart.id;
  const version=chart.versions.at(-1);
  const spec=version.spec;
  const result=chart.results[version.result_id] || original;
  const rows=artifactData(result,spec);
  const feedback=element("span",null,"turn-meta");
  feedback.setAttribute("role","status");
  const view={owner,chart,original,root,feedback};
  artifactViews.set(root,view);
  const patch=changes=>queueArtifact(view,{patch:changes});
  const toolbar=element("div",null,"answer-controls");
  const heading=element("div",null,"artifact-heading");
  const choose=artifactButton("选中此图",()=>{
    selectedArtifact=chart.id;
    document.querySelectorAll(".artifact-select").forEach(b=>{
      const chosen=b.closest("[data-artifact]").dataset.artifact===chart.id;
      b.setAttribute("aria-pressed",String(chosen)); b.textContent=t(chosen?"已选中":"选中此图");
    });
  },selectedArtifact===chart.id);
  choose.classList.add("artifact-select");
  if (selectedArtifact===chart.id) choose.textContent=t("已选中");
  const undo=artifactButton("撤销",()=>queueArtifact(view,{undo:true}));
  undo.disabled=!version.parent;
  heading.append(element("small","v"+chart.versions.length),feedback,choose,undo);
  root.append(heading);
  if (chart.reports[result.id]) {
    const changed=element("div",null,"artifact-analysis");
    renderInsightMarkdown(changed,chart.reports[result.id]);
    changed.querySelectorAll(".answer-data").forEach(el=>el.remove());
    if (version.result_id!==original.id) root.append(element("strong",t("重新核算的结果")));
    root.append(changed);
  }
  const marks={table:"表格",bar:"柱状图"};
  if (spec.x!=="key") {
    marks.scatter="散点图";
    if (!result.dataset.missing_ids.length && !Object.keys(result.dataset.exclusions).length &&
        result.dataset.expected_ids && !result.dataset.unexpected.length && spec.series_order.every(group=>{
          const values=rows.filter(r=>r.group===group).map(r=>r.x);
          return values.length>1 && new Set(values).size===values.length;
        })) marks.line="折线图";
  }
  for (const [mark,name] of Object.entries(marks)) {
    const b=artifactButton(name,()=>{ if(mark!==spec.mark) patch({mark}); },mark===spec.mark);
    b.dataset.mark=mark;
    toolbar.append(b);
  }
  toolbar.append(artifactSelect("排序",{original:"原始顺序",ascending:"升序",descending:"降序",key:"按步骤"},spec.sort,sort=>patch({sort})));
  if (spec.mark!=="table") {
    toolbar.append(artifactSelect("配色",{blue:"蓝色",green:"绿色",purple:"紫色",teal:"青色",orange:"橙色"},spec.palette,palette=>patch({palette})));
    toolbar.append(artifactButton("图例",()=>patch({legend:!spec.legend}),spec.legend),
      artifactButton("标签",()=>patch({labels:!spec.labels}),spec.labels));
  }
  if (spec.series_order.length>1) {
    toolbar.append(artifactButton(spec.group==="grouped"?"合并":"分组",()=>patch({group:spec.group==="grouped"?"merged":"grouped"})),
      artifactButton("反转组序",()=>patch({series_order:[...spec.series_order].reverse()})));
    if (spec.mark!=="table") toolbar.append(artifactButton("分组着色",()=>patch({color_by:spec.color_by==="group"?"single":"group"}),spec.color_by==="group"));
  }
  const rename=element("input");
  rename.maxLength=80;rename.value=spec.label;rename.placeholder=t("图表标题");
  rename.setAttribute("aria-label",rename.placeholder);
  rename.onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();rename.blur();}};
  rename.onchange=()=>{if(rename.value!==spec.label)patch({label:rename.value});};
  toolbar.append(rename);
  root.append(toolbar);
  let failed=false;
  if (spec.mark!=="table") {
    const figure=element("figure");
    try {artifactGraph(rows,spec,figure);root.append(figure);}
    catch {failed=true;}
  } else if (spec.label) root.append(element("strong",spec.label));
  const table=artifactTable(rows,spec);
  if (spec.mark==="table" || failed) root.append(table);
  else {
    const details=element("details",null,"artifact-source");
    details.append(element("summary",t("查看数据表")),table);
    root.append(details);
  }
  appendResearchDetails(root,{research_results:[result]});
  root.append(analysisEditor(view,result));
  requestAnimationFrame(()=>observeArtifact(view,version,failed));
  return root;
}

function renderResearchAnswer(host,text,meta) {
  // Keep prose and unsupported records intact. Only substitute exact local reports.
  let rest=text || "";
  const parts=[];
  for (const chart of meta?.artifacts || []) {
    const report=chart.reports?.[chart.original];
    const result=meta.research_results?.find(r=>r.id===chart.original);
    const index=report?rest.indexOf(report):-1;
    if (index<0 || !result || chart.version!=="artifact-v1") continue;
    try {
      const card=artifactCard(insightReply,chart,result);
      parts.push(rest.slice(0,index),card);
      rest=rest.slice(index+report.length);
    } catch { /* Preserve the original local report and its readable tables. */ }
  }
  if (!parts.length) {
    renderInsightMarkdown(host,text);
    appendResearchDetails(host,meta);
    return;
  }
  host.replaceChildren();
  for (const part of [...parts,rest]) {
    if (typeof part!=="string") host.append(part);
    else if (part.trim()) {
      const block=element("div");
      renderInsightMarkdown(block,part.trim());
      host.append(block);
    }
  }
}

function editFromChat(text) {
  const key=text.trim().replace(/^(请|帮我|把图|把这张图|将图|给我|改成|换成|切换为|改为|用|显示)+/,"").replace(/[。！!]+$/,"");
  const commands={"散点图":{mark:"scatter"},"折线图":{mark:"line"},"柱状图":{mark:"bar"},"表格":{mark:"table"},
    "合并":{group:"merged"},"分组":{group:"grouped"},"蓝色":{palette:"blue"},"绿色":{palette:"green"},
    "紫色":{palette:"purple"},"橙色":{palette:"orange"},"升序":{sort:"ascending"},"降序":{sort:"descending"},
    "按升序排列":{sort:"ascending"},"按降序排列":{sort:"descending"},"隐藏图例":{legend:false},"图例":{legend:true},
    "显示标签":{labels:true},"标签":{labels:true},"隐藏标签":{labels:false},"按组着色":{color_by:"group"}};
  const undo=["撤销","恢复上一版","撤销上一步"].includes(key);
  if (!undo && !Object.hasOwn(commands,key)) return false;
  const views=[...insightDialog.querySelectorAll(".artifact-card")].map(el=>artifactViews.get(el)).filter(v=>v?.owner===insightReply);
  if (!views.length) return false;
  const edit=view=>{
    selectedArtifact=view.chart.id;
    $("#insightInput").value="";
    setFollowHint("");
    view.root.scrollIntoView({block:"nearest"});
    queueArtifact(view,undo?{undo:true}:{patch:commands[key]});
  };
  const active=views.find(v=>v.chart.id===selectedArtifact);
  if (active || views.length===1) edit(active||views[0]);
  else {
    setFollowHint(t("请选择要修改的图表"));
    for (const [i,v] of views.entries()) {
      const spec=v.chart.versions.at(-1).spec;
      $("#insightFollowHint").append(artifactButton((i+1)+" · "+(spec.label||axisName(spec,spec.y))+" · "+spec.mark,()=>edit(v)));
    }
  }
  return true;
}
