(() => {
  const el = id => document.getElementById(id), form = el("editor");
  const api = "/api/admin/cases";
  let rows = [], current = {}, dirty = false, busy = false;
  const fields = [
    ["title","场景名称",80], ["business","业务类型",40],
    ["brief","柜面简报（员工可见）",1000], ["opening","客户开场白",500],
    ["background","客户背景与演练设定",2000], ["clues","隐藏线索",2000],
    ["statement","当时可查的交易流水",2000], ["goals","训练目标与评分要点",2000],
    ["missing","待核实或待补充的信息",1000]
  ];
  function message(text, error=false) {
    el("message").textContent = text;
    el("message").classList.toggle("error",error);
  }
  async function request(url, method="GET", data) {
    const res = await fetch(url,{method,headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
    const value = await res.json();
    if (!res.ok) throw Error(value.error || "请求失败");
    return value;
  }
  async function task(work) {
    if (busy) return;
    busy = true;
    form.inert = true;
    el("new").disabled=true;
    message("");
    try { await work(); }
    catch (e) { message(e.message,true); }
    finally { busy = false; form.inert = false; el("new").disabled=false; }
  }
  const fiction=el("fiction"), note=el("fictionNote"), review=el("review");
  const profileLabels={salutation:"称呼",gender:"性别",age:"年龄",occupation:"职业"};
  const hints={salutation:"如 蔡某",age:"如 52岁",occupation:"如 教师"};
  const hasSettings=row=>!!row.fiction || !!Object.keys(row.profile||{}).length;
  for(const [name] of businessGroups) el("businessTypes").append(new Option(name,name));
  function fillProfile(profile={}) {
    el("profile").replaceChildren();
    for(const [key,label] of Object.entries(profileLabels)) {
      const row=document.createElement("div"), item=profile[key];
      const input=key==="gender" ? '<select><option value="">未填写</option><option>男</option><option>女</option></select>'
        : `<input maxlength="24" placeholder="${hints[key]}">`;
      row.innerHTML=`<label>${label}${input}</label>
        <select aria-label="${label}来源"><option value="" disabled>未设置</option><option>虚构</option><option>原文</option></select>
        <label><input type="checkbox">柜面可见</label>`;
      row.dataset.attribute=key;
      const field=row.querySelector("label").lastElementChild;
      const origin=row.children[1], visible=row.querySelector("input[type=checkbox]");
      field.value=item?.value||"";
      origin.value=item?.origin||"";
      visible.checked=!!item?.visible;
      function sync() {
        const empty=!field.value.trim();
        origin.disabled=visible.disabled=empty;
        if(empty) {
          origin.value="";
          visible.checked=false;
        } else if(!origin.value) origin.value="虚构";
      }
      field.oninput=sync;
      origin.oninput=()=>{visible.checked=origin.value==="原文";};
      sync();
      el("profile").append(row);
    }
  }
  function readProfile() {
    const profile={};
    for(const row of el("profile").children) {
      const key=row.dataset.attribute;
      let value=row.querySelector("label").lastElementChild.value.trim();
      if(!value) continue;
      if(key==="age" && /^[0-9]+$/.test(value)) value+="岁";
      profile[key]={value,origin:row.children[1].value,visible:row.querySelector("input[type=checkbox]").checked};
    }
    return profile;
  }
  function fit(area){
    if(!area.offsetWidth) return;
    area.style.height="auto";
    area.style.height=(area.scrollHeight+3)+"px";
  }
  function fitAll(){form.querySelectorAll("textarea").forEach(fit);}
  window.addEventListener("resize",fitAll);
  form.addEventListener("toggle",fitAll,true);
  form.addEventListener("input",event=>{
    if(event.target.tagName==="TEXTAREA") fit(event.target);
  });
  function stage(row){
    return row.status==="archived"?"archived":row.live?"published":row.event?"withdrawn":"draft";
  }
  function publicationText(row){
    if(row.live) return "已发布 v"+row.live+(row.live!==row.version?" · 新草稿 v"+row.version:"");
    return {archived:"已归档",withdrawn:"已下架",draft:"草稿"}[stage(row)];
  }
  for(const action of ["publish","withdraw"]){
    el(action).onclick=()=>{
      const {id,version,event,live}=current;
      const text=action==="publish"?"发布 v"+version+(live?" 并替换 v"+live:""):"下架 v"+live+" 并保留草稿";
      if(dirty || !confirm("确认"+text+"？")) return;
      task(async()=>{
        saved(await request(api+"/"+id+"/"+action,"POST",{version,event}));
        message(publicationText(current));
      });
    };
  }
  function reviewState(){
    el("publication").hidden=!current.id || current.status==="archived";
    el("pubState").textContent=publicationText(current);
    el("withdraw").hidden=!current.live;
    el("withdraw").disabled=dirty;
    el("publish").textContent=current.live?"发布更新":"发布";
    el("publish").hidden=!!current.live && current.live===current.version;
    const hint=dirty?"请先保存修改。":hasSettings(current) && !current.reviewed?"发布前请审核资料与设定。":"";
    el("publish").disabled=!!hint;
    el("pubHint").textContent=hint || (current.live?"保存草稿不会改变发布版。归档前请先下架。":"");

    el("tryBar").hidden=!current.id || current.status==="archived";
    const blocked=dirty?"请先保存修改":current.scenes?.length!==1?"请先保存一个场景":
      hasSettings(current) && !current.reviewed?"请先审核资料与设定":
      !current.scenes[0].brief || !current.scenes[0].opening?"请补全简报和开场白":"";
    el("tryOpen").disabled=!!blocked;
    el("tryHint").textContent=blocked || "仅管理员可见，不写入训练记录";
    const profile=readProfile();
    const shown=Object.values(profile).filter(item=>item.visible).map(item=>item.value);
    if(!profile.salutation?.visible) shown.unshift("模拟客户");
    el("profilePreview").textContent="柜面显示　"+shown.join(" · ");
    const hasText=!!fiction.value.trim() || !!Object.keys(profile).length, approved=current.reviewed && !dirty;
    el("reviewState").textContent=!hasText?"未补充":approved?"已审核":dirty?"待保存":"待审核";
    review.hidden=!hasText || approved || current.status==="archived";
    review.disabled=dirty;
    el("reviewHint").textContent=hasText && dirty?"保存后可审核。修改案件或设定后需重新审核。":"";
  }
  el("tryOpen").onclick=()=>{
    const {id,version}=current;
    const send=(action,message="",history=[],state={})=>request(api+"/"+id+"/trial","POST",{version,action,message,history,...state});
    task(async()=>window.startTrial(await send("start"),version,send));
  };
  function sceneData(panel){
    const scene={id:panel.dataset.id};
    for(const input of panel.querySelectorAll("[data-field]")) scene[input.dataset.field]=input.value;
    return scene;
  }
  const choices=el("choices"), picker=el("picker");
  el("simulate").onclick=()=>{
    const scene=sceneData(el("scenes").firstElementChild);
    const text=form.elements.text.value.trim();
    if(!text || !scene.title.trim() || !scene.missing.trim()){
      note.textContent="请填写概述、场景名称和待核实信息。";
      return;
    }
    note.textContent="正在生成虚构设定…";
    task(async()=>{
      try{
        const result=await request(api+"/simulate","POST",{text,scene,fiction:fiction.value});
        choices.replaceChildren();
        note.textContent=result.items.length?"":"暂无合适的补充建议，可直接手写。";
        if(!result.items.length) return;
        for(const item of result.items){
          const label=document.createElement("label"),box=document.createElement("input");
          box.type="checkbox";
          const value=document.createElement("span");
          value.textContent=item.setting;
          label.append(box,item.gap,value);
          choices.append(label);
        }
        el("take").disabled=true;
        el("pickError").textContent="";
        picker.showModal();
        choices.scrollTop=0;
      } catch(e){note.textContent=e.message;}
    });
  };
  choices.onchange=()=>el("take").disabled=!choices.querySelector(":checked");
  el("skip").onclick=()=>picker.close();
  el("take").onclick=()=>{
    const selected=Array.from(choices.querySelectorAll(":checked"),box=>box.nextElementSibling.textContent);
    const value=[fiction.value.trim(),...selected].filter(Boolean).join("\n");
    if(value.length>fiction.maxLength){
      el("pickError").textContent="合计超过 4000 字，请减少勾选项。";
      return;
    }
    picker.close();
    fiction.value=value;
    fit(fiction);
    mark();
    note.textContent="已追加到虚构设定，请核对后保存。";
    fiction.focus();
  };
  review.onclick=()=>{
    if(dirty || !confirm("已核对人物资料、来源、柜面可见范围和演练设定？确认后记录审核版本，不会发布。")) return;
    task(async()=>saved(await request(api+"/"+current.id+"/approve","POST",{version:current.version})));
  };
  function mark() { dirty = true; reviewState(); message("有未保存的修改"); }
  function leave() { return !dirty || confirm("放弃未保存的修改？"); }
  window.onbeforeunload = event => { if (dirty) { event.preventDefault(); event.returnValue = ""; } };
  form.oninput = mark;
  form.addEventListener("invalid", e => {
    const panel = e.target.closest("details");
    if(panel) panel.open = true;
  },true);
  function addScene(scene={}) {
    const panel = document.createElement("details");
    panel.dataset.id = scene.id || "";
    panel.open = true;
    const summary = document.createElement("summary");
    summary.textContent = scene.title || "新场景";
    panel.append(summary);
    for (const [name,label,max] of fields) {
      const wrapper = document.createElement("label");
      if(name==="missing") wrapper.className="gap";
      wrapper.textContent = label;
      const input = document.createElement(max<=80 ? "input":"textarea");
      if(name==="business") input.setAttribute("list","businessTypes");
      input.dataset.field = name;
      input.value = scene[name] || "";
      input.maxLength = max;
      if (name==="title") {
        input.required = true;
        input.oninput = () => {input.dataset.custom="1"; summary.textContent = input.value || "新场景";};
      }
      wrapper.append(input);
      panel.append(wrapper);
    }
    if (current.scenes?.length > 1) {
      const label = document.createElement("label");
      const pick = document.createElement("input");
      pick.type="radio"; pick.name="primaryScene"; pick.required=true;
      pick.style.width="auto";
      label.append(pick," 选为主场景");
      panel.insertBefore(label,summary.nextSibling);
      pick.onchange=()=>{
        for (const item of el("scenes").children) {
          for (const input of item.querySelectorAll("[data-field]")) input.readOnly=item!==panel;
        }
      };
      for (const input of panel.querySelectorAll("[data-field]")) input.readOnly=true;
    }
    el("scenes").append(panel);
    return panel;
  }
  function list() {
    const target = el("items"), filter = el("filter").value;
    target.replaceChildren();
    for (const row of rows) {
      if ((filter && filter!==stage(row)) || !row.title.toLowerCase().includes(el("search").value.trim().toLowerCase())) continue;
      const button = document.createElement("button");
      button.setAttribute("aria-current",String(current.id===row.id));
      button.textContent=row.title;
      const meta=document.createElement("small");
      meta.textContent=publicationText(row)+" · "+(row.count===0?"待生成场景":row.count>1?"待选择主场景":row.reviewed?"设定已审核":row.has_fiction?"设定待审核":"单场景");
      button.append(meta);
      button.onclick=()=>{if(leave()) task(async()=>open(await request(api+"/"+row.id)));};
      target.append(button);
    }
    if(!target.childElementCount) {
      const empty=document.createElement("p");
      empty.textContent=rows.length?"没有匹配的案件":"暂无案件，先在表单中保存一份草稿。";
      target.append(empty);
    }
  }
  function open(row={}) {
    current=row; dirty=false; message("");
    const archived=row.status==="archived";
    el("heading").textContent=archived?"已归档":row.id?"编辑草稿":"新增案件";
    el("version").textContent=row.id?"版本 "+row.version:"尚未保存";
    form.elements.title.value=row.title||"";
    form.elements.analysis.value=row.analysis||"";
    form.elements.text.value=row.text||"";
    el("fields").disabled=archived;
    el("aiBox").hidden=archived || row.scenes?.length>1;
    el("aiStatus").textContent="";
    el("save").hidden=archived;
    el("archive").hidden=!row.id || !!row.live;
    el("archive").textContent=archived?"恢复为草稿":"归档案件";
    el("scenes").replaceChildren();
    el("generate").textContent=row.scenes?.length?"✦ 重新生成训练场景":"✦ AI 生成训练场景";
    el("legacy").hidden=!(row.scenes?.length>1);
    if(row.scenes?.length) row.scenes.forEach(addScene);
    else addScene({title:(row.title||"").slice(0,80)});
    fillProfile(row.profile);
    fiction.value=row.fiction||"";
    note.textContent="";
    el("extras").hidden=row.scenes?.length>1;
    el("simulate").hidden=archived;
    reviewState();
    fitAll();
    list();
  }
  function saved(row) {
    rows=[{...row,has_fiction:hasSettings(row),count:row.scenes.length},...rows.filter(r=>r.id!==row.id)];
    el("search").value=""; el("filter").value="";
    const unchanged=dirty && current.reviewed && row.reviewed;
    open(row);
    message("已保存 · 版本 "+row.version+(unchanged?" · 有效内容未变，保留已审核状态":hasSettings(row) && !row.reviewed?" · 设定待审核":""));
  }
  const dialog=el("preview"), status=el("aiStatus");
  let proposal=null;
  dialog.onclose=()=>{proposal=null;};
  el("discard").onclick=()=>dialog.close();
  el("generate").onclick=async()=>{
    const text=form.elements.text.value.trim();
    if(!text){
      status.textContent="请先粘贴案例概述。";
      form.elements.text.focus();
      return;
    }
    if(busy) return;
    const analysis=form.elements.analysis.value.trim();
    status.textContent="正在整理案例，请稍候…";
    await task(async()=>{
      try {
        proposal=await request(api+"/generate","POST",{text,analysis});
        const list=el("suggestions");
        list.replaceChildren();
        for(const [label,value] of [["案件标题",proposal.title],...Object.entries(profileLabels).map(([key,label])=>[label+"（原文）",proposal.profile?.[key]?.value]),...fields.map(([key,label])=>[label,proposal.scene[key]])]){
          const dt=document.createElement("dt"),dd=document.createElement("dd");
          dt.textContent=label; dd.textContent=value||"未提供";
          list.append(dt,dd);
        }
        status.textContent="";
        dialog.showModal();
        list.scrollTop=0;
      } catch(error){
        status.textContent=error.message+" 当前表单已保留。";
      }
    });
  };
  el("apply").onclick=()=>{
    if(!proposal) return;
    const panel=el("scenes").firstElementChild;
    const existing=readProfile();
    if(!Object.keys(existing).length || confirm("用本次提取结果替换现有人物资料？取消将保留原资料，仅更新场景。")) {
      const next=proposal.profile||{};
      for(const [key,item] of Object.entries(next)) {
        const prev=existing[key];
        if(prev && prev.origin===item.origin && prev.value===item.value) item.visible=prev.visible;
      }
      fillProfile(next);
    }
    form.elements.title.value=proposal.title;
    for(const input of panel.querySelectorAll("[data-field]")){
      input.value=proposal.scene[input.dataset.field];
      input.dataset.custom="1";
    }
    panel.querySelector("summary").textContent=proposal.scene.title;
    panel.open=true;
    dialog.close();
    mark();
    status.textContent="已填入表单。请核对金额、时间和待核实项，修改后点击「保存草稿」。";
    fitAll();
    panel.scrollIntoView({block:"start"});
  };
  el("new").onclick=()=>{if(!busy && leave()){open(); form.elements.title.focus();}};
  el("filter").onchange=el("search").oninput=list;
  form.elements.title.oninput=()=>{
    const input=el("scenes").querySelector('[data-field="title"]');
    if(!current.scenes?.length && !input.dataset.custom){
      input.value=form.elements.title.value.trim().slice(0,80);
      el("scenes").querySelector("summary").textContent=input.value||"新场景";
    }
  };
  el("archive").onclick=()=>{
    if(dirty) return message("请先保存修改。", true);
    const action=current.status==="archived"?"restore":"archive";
    if(confirm("确认"+el("archive").textContent+"？")) task(async()=>saved(
      await request(api+"/"+current.id+"/"+action,"POST",{version:current.version})));
  };
  form.onsubmit=event=>{
    event.preventDefault();
    const legacy=current.scenes?.length>1;
    if(legacy && !confirm("仅保存选中的主场景及案件资料，其他场景将留在旧版本中。确认保存？")) return;
    const scenes=Array.from(el("scenes").children).filter(panel=>!legacy || panel.querySelector("input:checked")).map(sceneData);
    const data={profile:readProfile(),fiction:fiction.value,title:form.elements.title.value,text:form.elements.text.value,analysis:form.elements.analysis.value,scenes,version:current.version};
    task(async()=>saved(await request(current.id?api+"/"+current.id:api,current.id?"PATCH":"POST",data)));
  };
  task(async()=>{ rows=await request(api); open(); });
})();
