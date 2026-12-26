"use strict";
// Both views use the Gaussian input index. Projection never changes the model.
const plane = $("#plane"), space = $("#space");
const hits = new Map();
let molecule, selection = [], yaw, pitch, zoom, drag;

function resetView() {
  yaw = -0.35; pitch = 0.35; zoom = 1;
  drawViews();
}

function displayModel(model,keepSelection=false) {
  molecule = model;
  if (!keepSelection) {
    selection = [];
    $("#picked").textContent = t("点选原子或键");
  }
  $("#inspector").hidden = !model;
  if (!model) return;
  const stereo = [
    ...model.atoms.filter(a=>a.stereo).map(a=>a.id + a.stereo),
    ...model.bonds.filter(b=>b.stereo).map(b=>b.a + "–" + b.b + " " + b.stereo)
  ];
  const info = $("#graphInfo");
  info.replaceChildren();
  const bits = [formulaNode(model.formula), t("电荷") + " " + model.charge,
    t("{n} 个片段", {n:model.fragments}), model.origin, ...stereo, model.smiles,
    ...model.warnings.map(w => t(w))];
  bits.forEach((bit,i) => {
    if (i) info.append(document.createTextNode(" · "));
    info.append(typeof bit === "string" ? document.createTextNode(bit) : bit);
  });
  resetView();
}

function drawViews() {
  if (!molecule || !($("#create").open || $("#batchEditor").open || window.studioPlanOpen?.())) return;
  for (const canvas of [plane, space]) {
    const three = canvas === space;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) continue;
    const density = window.devicePixelRatio;
    canvas.width = w * density; canvas.height = h * density;
    const ctx = canvas.getContext("2d");
    ctx.scale(density,density);
    const points = molecule.atoms.filter(a=>$("#hydrogen").checked || a.element!=="H" || !a.parent)
      .map(a=>{
        if (!three) return {...a,x:a.xy[0],y:-a.xy[1],z:0};
        const [x,y,z] = a.xyz;
        const dz = z*Math.cos(yaw)-x*Math.sin(yaw);
        return {...a,x:x*Math.cos(yaw)+z*Math.sin(yaw),y:dz*Math.sin(pitch)-y*Math.cos(pitch),z:dz*Math.cos(pitch)+y*Math.sin(pitch)};
      });
    const bounds = key => [Math.min(...points.map(a=>a[key])),Math.max(...points.map(a=>a[key]))];
    const [left,right]=bounds("x"), [top,bottom]=bounds("y");
    const scale = Math.min((w-52)/Math.max(1,right-left),(h-48)/Math.max(1,bottom-top))*(three?zoom:1);
    const byId=new Map();
    const targets = [];
    hits.set(canvas,targets);
    for (const a of points) {
      a.x=(a.x-(left+right)/2)*scale+w/2;
      a.y=(a.y-(top+bottom)/2)*scale+h/2;
      byId.set(a.id,a);
    }
    for (const bond of molecule.bonds) {
      const a=byId.get(bond.a), b=byId.get(bond.b);
      if (!a || !b) continue;
      const dx=b.x-a.x,dy=b.y-a.y,len=Math.hypot(dx,dy)||1;
      const active=selection.includes(a.id)&&selection.includes(b.id);
      ctx.strokeStyle=active?"#0756f8":three?"#8896ad":"#3c4a60";
      ctx.lineWidth=active?4:three?3:1.8;
      const count=Math.ceil(bond.order);
      for (let i=0;i<count;i++) {
        const d=(i-(count-1)/2)*4/len;
        ctx.setLineDash(i && bond.order===1.5?[3,3]:[]);
        ctx.beginPath();ctx.moveTo(a.x-dy*d,a.y+dx*d);ctx.lineTo(b.x-dy*d,b.y+dx*d);ctx.stroke();
      }
      ctx.setLineDash([]);
      if (bond.stereo && !three) {
        ctx.fillStyle="#0556cc"; ctx.font="bold 12px sans-serif";
        ctx.fillText(bond.stereo,(a.x+b.x)/2+dy*15/len,(a.y+b.y)/2-dx*15/len);
      }
      targets.push({ids:[a.id,b.id],distance(x,y) {
        const t=Math.min(1,Math.max(0,((x-a.x)*dx+(y-a.y)*dy)/(len*len)));
        return Math.hypot(x-a.x-t*dx,y-a.y-t*dy);
      }});
    }
    for (const a of points.sort((a,b)=>a.z-b.z)) {
      const active=selection.includes(a.id);
      const color=({O:"#d83c38",N:"#215dd7",S:"#946000",Cl:"#138041",F:"#128755",H:"#718095"})[a.element]||"#273649";
      const radius=Math.max(5,Math.min(a.element==="H"?9:13,scale*.24));
      ctx.beginPath();ctx.arc(a.x,a.y,radius,0,2*Math.PI);
      if (three) {
        const light=ctx.createRadialGradient(a.x-radius*.3,a.y-radius*.4,0,a.x,a.y,radius);
        light.addColorStop(0,"#ffffff");light.addColorStop(.65,color);light.addColorStop(1,"#17263c");
        ctx.fillStyle=light;
      } else ctx.fillStyle="#f7f9fc";
      ctx.fill();
      if (active) {ctx.strokeStyle="#0070ff";ctx.lineWidth=3;ctx.stroke();}
      ctx.fillStyle=three?"white":color;
      ctx.textAlign="center";ctx.textBaseline="middle";ctx.font="bold 12px sans-serif";
      ctx.fillText(a.element,a.x,a.y+1);
      const mark=[a.charge?(a.charge>0?"+":"")+a.charge:"",a.stereo,$("#numbers").checked?a.id:""].filter(Boolean).join(" ");
      ctx.fillStyle="#0756d4";ctx.font="bold 11px sans-serif";ctx.fillText(mark,a.x,a.y-radius-6);
      targets.unshift({ids:[a.id],distance:(x,y)=>Math.hypot(x-a.x,y-a.y)-radius+5});
    }
  }
}
function pick(canvas,x,y) {
  if ($("#create").open && mode==="drawing" && previewID) invalidate(false);
  selection=hits.get(canvas)?.find(t=>t.distance(x,y)<7)?.ids || [];
  const [a,b]=selection.map(id=>molecule.atoms[id-1]);
  const name = a=>a.element+a.id;
  $("#picked").textContent=!a?t("点选原子或键"):b?name(a)+"–"+name(b)+" · "+
    Math.hypot(...a.xyz.map((v,i)=>v-b.xyz[i])).toFixed(3)+" Å":name(a)+" "+a.stereo+
    (a.parent?t(" · 补氢，母原子 {parent}", {parent:a.parent}):t(" · 源编号 {source}", {source:a.source}))+
    (a.map?t(" · 映射 {map}", {map:a.map}):"");
  drawViews();
}
for (const canvas of [plane,space]) {
  canvas.onpointerdown=e=>{
    canvas.setPointerCapture(e.pointerId);
    drag={x:e.clientX,y:e.clientY,yaw,pitch,moved:false};
  };
  canvas.onpointermove=e=>{
    if (!drag || canvas!==space || !canvas.hasPointerCapture(e.pointerId)) return;
    const dx=e.clientX-drag.x, dy=e.clientY-drag.y;
    if (Math.hypot(dx,dy)<3) return;
    drag.moved=true; yaw=drag.yaw+dx*.014; pitch=drag.pitch+dy*.014; drawViews();
  };
  canvas.onpointerup=e=>{
    if (drag && !drag.moved) pick(canvas,e.offsetX,e.offsetY);
    drag=null;
  };
  canvas.onpointercancel=()=>{drag=null;};
}
space.onwheel=e=>{e.preventDefault();zoom=Math.min(4,Math.max(.4,zoom*Math.exp(-e.deltaY*.003)));drawViews();};
$("#resetView").onclick=resetView;
$("#numbers").onchange=$("#hydrogen").onchange=drawViews;
new ResizeObserver(drawViews).observe(space);

function showReview({review:r,attempt,structure}) {
  const root=$("#review");
  root.hidden=!r;
  if (!r) return;
  const status={...science,incomplete:"未完成"};
  root.replaceChildren(element("h3", t("分段结果 · {name}", {name:t(r.template.name)})));
  root.append(element("p",[r.revision||t("版本未打印"),r.parser,r.template.version].join(" · ")),
    element("p",t("尝试 {attempt} · 人工意见单独保存", {attempt:attempt||t("未知")})),
    element("p",t("本机科学检查 · {status}", {status:t(status[r.status])}),r.status==="normal"?"":"error"));
  const sourceLine=element("p");
  if (structure) sourceLine.append(formulaNode(structure.formula),
    document.createTextNode(" · "+structure.smiles+" · "+structure.origin));
  else sourceLine.textContent=t("无本机源图记录");
  root.append(sourceLine,element("p",t(r.template.scope)));
  for (const issue of r.issues) root.append(element("p",translateDiagnostic(issue),"error"));
  r.sections.forEach((s,i)=>{
    const block=element("details"),list=element("dl");
    block.open=true;
    block.append(element("summary",t("第 {n} 段 · {step} · {termination}", {n:i+1,step:s.step,termination:s.termination})),
      element("p",s.route),list);
    const field=(k,v)=>list.append(element("dt",k),element("dd",v??t("本段未打印")));
    field(t("电荷 / 多重度"),(s.charge??t("未知"))+" / "+(s.multiplicity??t("未知")));
    field(t("计算水平"),[s.scf_method,s.basis].filter(Boolean).join(" / ")||null);
    field("SCF / Eh",s.scf_hartree);
    if (/Opt|TS/.test(s.step)) field(t("优化收敛"),t(s.optimization_completed?"已确认":"未确认"));
    if (s.step.includes("Freq")||s.frequencies_cm_inverse.length) {
      field(t("虚频数"),s.imaginary_modes);
      field("ZPE / Eh",s.zpe_hartree);field("H / Eh",s.enthalpy_hartree);field("G / Eh",s.gibbs_hartree);
      field(t("温度 / K"),s.temperature_K);field(t("压力 / atm"),s.pressure_atm);
    }
    if (s.dipole_debye!=null) field(t("偶极矩 / D"),s.dipole_debye);
    if (s.polarizability_bohr3!=null) field(t("极化率 / a₀³"),s.polarizability_bohr3);
    for (const spin of ["alpha","beta"]) {
      const f=s[spin+"_frontier"];
      if (f) field(spin+" / Eh","HOMO "+f.homo_hartree+" · LUMO "+f.lumo_hartree+
        (f.homo_orbital!=null?t(" · 轨道 {a} / {b}", {a:f.homo_orbital,b:f.lumo_orbital}):""));
    }
    const table=(title,rows)=>{
      if (!rows.length) return;
      const fold=element("details");
      fold.append(element("summary",title),element("pre",rows.join("\n")));
      block.append(fold);
    };
    table(t("原子序号 · 原子序数 · 坐标 / Å"),s.geometry_atomic_number_angstrom.map((a,i)=>[i+1,...a].join("   ")));
    for (const key of ["mulliken_e","npa_e"]) table(key+t(" · 原子序号 / e"),s[key].map((v,i)=>(i+1)+"   "+v));
    table(t("频率 / cm⁻¹ · IR / km mol⁻¹"),s.frequencies_cm_inverse.map((v,j)=>v+"    "+(s.ir_km_mol.length===s.frequencies_cm_inverse.length?s.ir_km_mol[j]:t("未配对"))));
    table(t("TD 态 · eV · nm · f"),s.excitations.map(x=>[x.state,x.eV,x.nm,x.f].join("   ")));
    root.append(block);
  });
  if (r.electronic) {
    const e=r.electronic;
    root.append(element("h3",t("电子结构文件")));
    for (const f of e.files||[]) {
      const p=element("p");
      p.append(document.createTextNode(f.name+" · "+f.kind+" · "+(f.grid||[]).join("×")+" · "));
      if (f.role==="density") {
        p.append(mathNode("\\int \\rho\\,dV = "+Number(f.integral_electrons).toFixed(3)+"\\,\\mathrm{e}"));
        p.append(document.createTextNode(" / "+f.expected_electrons+" e"));
      } else {
        p.append(mathNode("\\int |\\varphi|^2\\,dV = "+Number(f.integral_squared).toFixed(4)));
        p.append(document.createTextNode(t(" · 轨道 {n}", {n:f.orbital_number??"?"})));
      }
      p.append(document.createTextNode(" · "+t(f.ok?"校验通过":"需复核")+" · "+(f.value_unit??"")));
      if (!f.ok) p.className="error";
      root.append(p);
    }
    for (const issue of e.issues||[]) root.append(element("p",translateDiagnostic(issue),"error"));
    root.append(element("p",t("Cube 为 Gaussian cubegen 原生文件，下载后可用 Electron Cloud 查看。")));
  }
  const note=element("textarea"), save=element("button",t("追加复核意见"));
  note.setAttribute("aria-label",t("人工复核意见"));
  note.placeholder=t("人工复核意见 · 保存在本次下载目录，不更改原判定");
  note.maxLength=1000;
  save.id="saveNote";
  save.onclick=()=>{if (note.value.trim()) send("note",{id:selected,note:note.value.trim()});};
  root.append(note,save);
  root.append(element("p",t("数据来自 job.log。完整记录与带单位的 CSV、结构和图谱见 analysis 文件夹。")));
  root.scrollIntoView({block:"start"});
}
