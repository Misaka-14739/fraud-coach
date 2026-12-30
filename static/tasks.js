"use strict";
const $ = id => document.getElementById(id);
const html = text => String(text).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;");
const date = n => new Date((n+8*3600)*1000).toISOString().slice(0,16).replace("T"," ");
const metric = (label,value) => `<div><small>${label}</small><strong>${value}</strong></div>`;
const rate = n => n == null ? "—" : n+"%";
const form = $("plan"), board = $("overview");
let data, filter = "全部";
async function api(url, body) {
  const r = await fetch(url,body ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)} : {});
  const result = await r.json();
  if (!r.ok) throw Error(result.error || "操作失败，请刷新。");
  return result;
}
function summary(m) {
  return m.best == null ? m.status : (m.late?"逾期补做":"已完成")+" · "+(m.passed?"已达标":"未达标");
}
function attempts(m) {
  return m.attempts.map(a=>a.score).join(" → ") || "—";
}
function listUrl(changes={}) {
  const params=new URLSearchParams(location.search);
  params.delete("task");
  for (const [key,value] of Object.entries(changes)) params.set(key,value);
  return "/tasks"+(params.size?"?"+params:"");
}
function trainingList(list) {
  const params=new URLSearchParams(location.search);
  board.innerHTML=`
    <article class="finder">
      <form id="lookup" action="/tasks" method="get">
        <label>培训名称或场景<input type="search" name="q" placeholder="例如：新开户、大额取现"></label>
        <label>发布日期<input type="date" name="published"></label>
        <label>任务状态<select name="status"><option value="">全部状态</option><option value="open">未关闭</option><option value="closed">已关闭</option></select></label>
        <button class="primary">搜索</button><a href="/tasks">重置</a>
      </form>
    </article>
    <div class="row"><h2>已发布培训</h2><small>共 ${list.total} 期 · 最新发布在前</small></div>
    <div class="publications">${list.items.map(t=>`
      <a class="publication" href="${html(listUrl({task:t.id}))}">
        <div><small>${date(t.created)} 发布</small>
          <h3>${html(t.title)} <span class="tag ${t.closed?"muted":""}">${t.closed?"已关闭":"未关闭"}</span></h3>
          <p>${html(t.scene)} · ${t.threshold} 分及格 · ${date(t.deadline)} 截止</p>
        </div>
        <div class="counts"><small>已完成 / 应参加</small><strong>${t.done} / ${t.total}</strong>
          <div class="bar"><div style="width:${t.total?100*t.done/t.total:0}%"></div></div>
        </div>
        <b>查看概览 →</b>
      </a>`).join("")||'<article class="empty">没有匹配的培训。可以调整搜索条件或新建任务。</article>'}</div>
    <div id="listPages" class="row"></div>`;
  for(const key of ["q","published","status"]) $("lookup").elements[key].value=params.get(key)||"";
  if(list.total>10) pager($("listPages"),list.total,list.page,page=>location.assign(listUrl({page})));
}
function metrics(t) {
  return `${metric("已完成 / 应参加",t.done+" / "+t.total)}${metric("完成率",rate(t.completion))}${metric("平均分",t.average??"—")}${metric("及格率 · 已完成人员",rate(t.passRate))}`;
}
function team(t) {
  const axes=Object.entries(t.axes).sort((a,b)=>a[1]-b[1]);
  return `<summary>团队六维均值　<small>按每人最高分统计 · ${t.done} 人</small></summary>
  ${t.done?`<div class="bars">${axes.map(([name,n])=>`<div class="${n===axes[0][1]&&n<100?"weak":""}"><div class="row">${name}<b>${rate(n)}</b></div><div class="bar"><div style="width:${n}%"></div></div></div>`).join("")}</div>`:'<p class="caption">首位员工完成评分后显示。</p>'}`;
}
function admin(t) {
  if(!Number.isInteger(t.staffPage)) throw Error("请更新培训管理服务并重启。");
  board.innerHTML=`
  <div class="row"><a class="back" href="${html(listUrl())}">‹ 返回培训列表</a>
  <div class="row"><a href="/api/tasks/${t.id}/export">导出 CSV ↓</a><button id="refresh">刷新</button>${t.closed?"":'<button id="closeTask">关闭任务</button>'}</div></div>
  <div><h2>${html(t.title)}${t.closed?" · 已关闭":""}</h2><p class="caption">${date(t.created)} 发布 · ${detail(t)} · ${t.total} 人参加${t.available?"":" · 原场景已更新或下架"}</p></div>
  <div class="summary">${metrics(t)}</div>
  <article><div class="row"><h3>员工进度</h3>
  <input type="search" id="staffSearch" placeholder="搜索员工账号" aria-label="搜索员工账号"></div>
  <div class="row filters" id="staffFilters" role="group" aria-label="按全期最高分筛选员工"></div>
  <div class="scroll"><table><thead><tr><th>员工</th><th>任务状态</th><th>首次完成</th><th>最高分</th><th>完成次数</th><th>个人明细</th></tr></thead>
  <tbody id="staffRows"></tbody></table></div><div class="row" id="staffPages"></div></article>
<article class="team"><details>${team(t)}</details></article>`;
  progress(t);
  $("refresh").onclick=()=>load(t.id);
  if ($("closeTask")) $("closeTask").onclick=async()=>{
    if (!confirm("关闭后不能新开训练或重练。已开始的训练仍可继续并计分。确认关闭？")) return;
    try {await api("/api/tasks/"+t.id+"/close",{}); await load(t.id);}
    catch(e){alert(e.message);}
  };
}
function pager(container,total,page,go) {
  const pages=Math.max(1,Math.ceil(total/10));
  container.innerHTML=`<small>共 ${total} 条</small>`;
  if(pages===1) return;
  const bar=document.createElement("div");
  bar.className="pageButtons";
  function add(label,n,current=false) {
    const button=document.createElement("button");
    button.textContent=label;
    button.disabled=n<1||n>pages;
    if(current) button.setAttribute("aria-current","page");
    else button.onclick=()=>go(n);
    bar.append(button);
  }
  add("上一页",page-1);
  const first=Math.max(2,Math.min(page-2,pages-5));
  const last=Math.min(pages-1,first+4);
  add("1",1,page===1);
  if(first>2) bar.append("…");
  for(let n=first;n<=last;n++) add(String(n),n,n===page);
  if(last<pages-1) bar.append("…");
  add(String(pages),pages,page===pages);
  add("下一页",page+1);
  container.append(bar);
}
function progress(t) {
  const input=$("staffSearch"), rows=$("staffRows"), pages=$("staffPages");
  const filters=$("staffFilters");
  let group="all", timer, serial=0;
  function render(result) {
    const labels=[["all","全部",result.total],["passed","已达标",result.passed],
      ["failed","未达标",result.done-result.passed],["pending","未完成",result.total-result.done]];
    filters.innerHTML=labels.map(([key,label,n])=>
      `<button data-group="${key}" aria-pressed="${group===key}">${label} · ${n}</button>`).join("");
    const slice=result.members;
    rows.innerHTML=slice.map((m,i)=>`<tr><td>${html(m.name)}${m.disabled?"（停用）":""}</td>
      <td class="${m.late?"late":""}">${summary(m)}${m.state?" · "+phase(m):""}</td>
      <td>${m.count?date(m.first):"—"}</td><td class="points">${m.best??"—"}</td>
      <td>${m.count}</td><td>${m.count?`<button data-person="${i}">培训记录 →</button>`:"—"}</td></tr>`).join("")||
      '<tr><td colspan="6">没有符合条件的员工，请调整筛选条件。</td></tr>';
    rows.querySelectorAll("[data-person]").forEach(b=>b.onclick=()=>openHistory(t,slice[b.dataset.person]));
    pager(pages,result.matched,result.staffPage,page=>query(page));
  }
  function query(page=1,delay=0) {
    clearTimeout(timer);
    const token=++serial;
    const params=new URLSearchParams({view:"detail",task:t.id,employee:input.value,group,staffPage:page});
    pages.replaceChildren();
    rows.innerHTML='<tr><td colspan="6">正在查询…</td></tr>';
    timer=setTimeout(async()=>{
      if(!input.isConnected) return;
      try {
        const result=(await api("/api/tasks?"+params)).tasks[0];
        if(token!==serial||!input.isConnected) return;
        render(result);
        board.querySelector(".summary").innerHTML=metrics(result);
        board.querySelector(".team details").innerHTML=team(result);
      } catch(e) {
        if(token===serial) rows.innerHTML=`<tr><td colspan="6">${html(e.message)} 请刷新重试。</td></tr>`;
      }
    },delay);
  }
  filters.onclick=e=>{
    if(!e.target.dataset.group) return;
    group=e.target.dataset.group;
    for(const b of filters.children) b.setAttribute("aria-pressed",String(b.dataset.group===group));
    query();
  };
  input.oninput=()=>query(1,200);
  render(t);
}
let revision=0;
function switchView(history) {
  revision++;
  $("overview").hidden=history;
  $("records").hidden=!history;
  $("current").hidden=!history;
  $("past").hidden=history;
  const detail=!!data.tasks.length;
  $("heading").textContent=history?"员工练习记录":detail?"培训概览":"培训管理";
  $("new").hidden=history||detail;
  $("current").textContent=detail?"‹ 返回培训概览":"‹ 返回培训列表";
  $("past").textContent=detail?"本期练习记录":"全部员工练习记录";
  $("message").textContent=history?"按完成时间倒序显示已评分的练习。时间均为北京时间。":
    detail?"每人取最高完成分，未完成者不计入平均分和及格率。时间均为北京时间。":
    "按培训名称、场景或发布日期查找培训。时间均为北京时间。";
}
function openHistory(t,m) {
  switchView(true);
  const search=$("search"), result=$("results");
  search.reset();
  search.elements.employee.value=m?.name||"";
  search.elements.title.value=t?.title||"";
  search.elements.title.readOnly=!!t;
  let uid=m?.uid;
  const task=t?.id;
  search.elements.employee.oninput=()=>{uid=null;};

  async function query(page=1) {
    const token=++revision;
    const params=new URLSearchParams(new FormData(search));
    if (uid) params.set("uid",uid);
    if (task) params.set("task",task);
    params.set("page",page);
    result.textContent="正在查询…";
    $("recordPages").replaceChildren();
    $("personal").hidden=true;
    try {
      const {total,records}=await api("/api/tasks/history?"+params);
      if(token!==revision) return;
      if (!records.length) {
        result.textContent="暂无匹配记录，请调整筛选条件。";
        return;
      }
      result.innerHTML=`<div class="scroll"><table><thead><tr>
        <th>员工</th><th>任务 / 场景</th><th>完成时间</th><th>次数</th><th>得分</th><th>结果</th><th>六维能力</th>
        </tr></thead><tbody>${records.map((r,i)=>`<tr>
        <td>${html(r.name)}</td><td class="titleCell">${html(r.title)}${r.closed?"（已关闭）":""}<br><small>${html(r.scene)}</small></td>
        <td>${date(r.at)}</td><td>第 ${r.ordinal} 次</td><td><b>${r.score}</b>${r.best===r.score?' <small>最高</small>':""}</td>
        <td class="${r.score>=r.threshold?"points":"late"}">${r.score>=r.threshold?"达标":"未达标"}</td>
        <td><button data-person="${i}">查看明细</button></td></tr>`).join("")}</tbody></table></div>`;
      const buttons=result.querySelectorAll("button");
      function select(i) {
        buttons.forEach((b,j)=>{
          b.setAttribute("aria-pressed",String(i===j));
          b.closest("tr").classList.toggle("selected",i===j);
          b.textContent=i===j?"正在查看":"查看明细";
        });
        showRecord(records[i]);
      }
      buttons.forEach((b,i)=>b.onclick=()=>{
        select(i);
        $("personal").scrollIntoView({block:"nearest"});
      });
      pager($("recordPages"),total,page,query);
      select(0);
    } catch(e) {
      if(token===revision) result.textContent=e.message;
    }
  }
  search.onsubmit=e=>{e.preventDefault();query();};
  $("clear").onclick=()=>openHistory(t);
  query();
  window.scrollTo(0,0);
}
function showRecord(a) {
    const panel=$("personal");
    panel.hidden=false;
    panel.innerHTML=`<div class="row"><h3>个人六维能力 · ${html(a.name)}</h3><b class="points">第 ${a.ordinal} 次 · ${a.score} 分</b></div>
      <div>${html(a.title)}</div><div id="breakdown" aria-live="polite"></div>`;
    const {parts,dimensions:dims}=a;
    if (!Array.isArray(dims) || dims.length!==6 || !Array.isArray(parts) ||
        parts.length!==6 || !dims.every((d,i)=>d?.name && Number.isFinite(d.cap) &&
          d.cap>0 && Number.isFinite(parts[i]) && parts[i]>=0 && parts[i]<=d.cap) ||
        parts.reduce((sum,x)=>sum+x,0)!==a.score) {
      $("breakdown").textContent="本次暂无完整六维明细。";
      return;
    }
    const rows=dims.map(({name,cap},i)=>({
      name,cap,score:parts[i],ratio:parts[i]/cap
    }));
    const min=Math.min(...rows.map(r=>r.ratio));
    const focus=rows.filter(r=>r.ratio===min).map(r=>r.name).join("、");
    $("breakdown").innerHTML=`
      <p class="caption">${date(a.at)}　${a.score>=a.threshold?"本次达标":"本次未达标"} · 及格线 ${a.threshold} 分</p>
      <div class="bars">${rows.map(r=>{
        const pc=Math.round(r.ratio*1000)/10;
        return `<div class="${r.ratio===min&&min<1?"weak":""}">
          <div class="row"><span>${html(r.name)}</span><b>${r.score} / ${r.cap}　${pc}%</b></div>
          <div class="bar"><div style="width:${pc}%"></div></div></div>`;
      }).join("")}</div>
      <div class="focus">${min===1?"六项均获满分":`建议优先练习　<b>${html(focus)}</b>`}</div>`;
}
function phase(m) {
  return {pending:"待评分",active:"进行中",paused:"已暂停"}[m.state] || "";
}
function detail(t) {
  return `${html(t.scene)} · ${t.ai?"AI":"离线"} · ${t.threshold} 分及格 · ${date(t.deadline)} 截止`;
}
function student() {
  const groups=["全部","待完成","已完成","已逾期","已关闭"];
  const subset=f=>data.tasks.filter(t=>f==="全部" || (t.closed?"已关闭":t.members[0].status)===f);
  board.innerHTML=`<div class="row filters">${groups.map(f=>`<button aria-pressed="${filter===f}" data-filter="${f}">${f} · ${subset(f).length}</button>`).join("")}</div>`;
  board.querySelectorAll("[data-filter]").forEach(b=>b.onclick=()=>{filter=b.dataset.filter;student();});
  const tasks=subset(filter).sort((a,b)=>a.deadline-b.deadline);
  if (!tasks.length) board.insertAdjacentHTML("beforeend",'<article class="empty">当前没有符合条件的任务。<a href="/">返回场景库</a></article>');
  for(const t of tasks) {
    const m=t.members[0], card=document.createElement("article");
    const reason=t.ai!==data.ai?"请联系管理员切换运行模式":m.active?"":t.closed?"任务已关闭":!t.available?"原场景已更新或下架，请联系管理员":"";
    card.className="student";
    card.innerHTML=`<div><span class="tag ${m.late?"warning":""}">${summary(m)}</span>
      ${m.state?html(phase(m)):""} ${t.closed&&m.status!=="已关闭"?"已关闭":""}
      <h3>${html(t.title)}</h3><p>${detail(t)}</p>
      ${m.best!=null?`<b class="points">最高 ${m.best} 分</b>　<small>历次得分　${attempts(m)}</small>`:""}
      </div><div class="row">${m.report?`<a href="/?training=${m.report}">查看报告</a>`:""}
      ${reason?`<small>${reason}</small>`:`<button class="primary">${m.active?"继续训练":m.best!=null?"再练一次":m.late?"补做任务":"开始任务"} →</button>`}</div>`;
    const b=card.querySelector("button");
    if (b) b.onclick=async()=>{
      b.disabled=true;
      try {
        const sid=m.active || (await api("/sessions",{taskId:t.id})).id;
        location.assign("/?training="+sid);
      } catch(e){alert(e.message);b.disabled=false;}
    };
    board.append(card);
  }
}
function openEditor() {
  form.reset();
  $("error").textContent="";
  const f=form.elements;
  const type=$("sceneType"), keyword=$("sceneFilter");
  type.replaceChildren(new Option("全部业务",""));
  for(const [name] of businessGroups) {
    if(data.scenes.some(s=>categoryOf(s.business)===name)) type.add(new Option(name,name));
  }
  function filterScenes() {
    const selected=f.scene.value, q=keyword.value.trim().toLowerCase();
    f.scene.replaceChildren();
    for(const s of data.scenes) {
      if(type.value && categoryOf(s.business)!==type.value || !s.title.toLowerCase().includes(q)) continue;
      const fixed=s.key.startsWith("case/");
      const option=new Option((fixed?"固定 · ":"动态 · ")+s.title,s.key);
      option.disabled=fixed&&!data.ai;
      f.scene.add(option);
      if(s.key===selected && !option.disabled) option.selected=true;
    }
    if(!f.scene.querySelector("option:enabled")) {
      f.scene.add(new Option(f.scene.length?"固定场景需启用 AI":"没有匹配的场景","",true,true),0);
    }
  }
  keyword.oninput=type.onchange=filterScenes;
  filterScenes();
  f.deadline.value=date(Date.now()/1000+7*86400).replace(" ","T");
  $("names").innerHTML=data.employees.map(e=>`<label><input type="checkbox" name="employee" value="${html(e.id)}"> ${html(e.name)}</label>`).join("");
  $("names").hidden=true;
  $("pick").hidden=true;
  f.scope.onchange=()=>$("pick").hidden=$("names").hidden=f.scope.value==="all";
  $("pick").oninput=()=>{
    const q=$("pick").value.trim().toLowerCase();
    for(const label of $("names").children) label.hidden=!label.textContent.toLowerCase().includes(q);
  };
  $("info").textContent=`当前有 ${data.employees.length} 名在用员工。客户性格为平和，使用${data.ai?" AI ":"离线"}模式。发布后不自动加入新员工。`;
  $("editor").showModal();
}
form.onsubmit=async e=>{
  e.preventDefault();
  const f=new FormData(form);
  $("publish").disabled=true;
  try {
    const result=await api("/api/tasks",{title:f.get("title"),scene:f.get("scene"),level:f.get("level"),
      deadline:Date.parse(f.get("deadline")+"+08:00")/1000,threshold:Number(f.get("threshold")),
      employees:f.get("scope")==="all"?null:f.getAll("employee")});
    $("editor").close();
    location.assign("/tasks?task="+encodeURIComponent(result.id));
  } catch(e){$("error").textContent=e.message;}
  finally {$("publish").disabled=false;}
};
$("cancel").onclick=()=>$("editor").close();
$("new").onclick=async()=>{
  $("new").disabled=true;
  try {
    const {employees,scenes,ai}=await api("/api/tasks?view=editor");
    Object.assign(data,{employees,scenes,ai});
    openEditor();
  } catch(e){alert(e.message);}
  finally {$("new").disabled=false;}
};
async function load(id) {
  try {
    const token=++revision;
    const params=new URLSearchParams(location.search);
    params.set("view",id?"detail":"list");
    const payload=await api("/api/tasks?"+params);
    if (token!==revision) return;
    data=payload;
    $("heading").textContent=data.manager?"培训管理":"我的任务";
    $("message").textContent=data.manager?"时间均为北京时间。每人取最高完成分，未完成者不计入平均分和及格率。":"时间均为北京时间。逾期可补做，重复练习取最高分。请从任务入口开始，自主练习不计入任务。";
    $("new").hidden=!data.manager;
    if (data.manager) {
      if (!id && !data.listing) throw Error("请更新培训管理服务并重启。");
      $("tabs").hidden=false;
      $("current").onclick=()=>switchView(false);
      $("past").onclick=()=>openHistory(data.tasks[0]);
      switchView(false);
      if(id) admin(data.tasks[0]);
      else trainingList(data.listing);
    }
    else student();
  } catch(e){
    $("message").textContent=e.message+" 请刷新重试。";
    if(id) board.innerHTML='<a href="/tasks">‹ 返回培训列表</a>';
  }
}
load(new URLSearchParams(location.search).get("task"));
