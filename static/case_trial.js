(() => {
  const get=id=>document.getElementById(id), modal=get("tryBox"), log=get("tryLog");
  const entry=get("tryEntry"), send=get("trySend"), flow=get("tryFlow"), status=get("tryStatus");
  let epoch=0, history=[], config, call, pending=false;
  const persona=get("tryPersona");
  let disclosures=[], provisional=null, finalLabel="";
  function metrics(values,events){
    const target=get("tryMetrics");
    target.replaceChildren();
    ["信任","焦虑","防备","风险认知","配合意愿"].forEach((name,i)=>{
      const row=document.createElement("div"), bar=document.createElement("progress");
      bar.max=100;
      bar.value=values[i];
      bar.setAttribute("aria-label",name);
      row.append(name,bar,String(values[i]));
      target.append(row);
    });
    get("tryEvents").textContent=events.join(" · ");
  }
  function bubble(text,me=false){
    const item=document.createElement("div");
    item.className=me?"agentLine":"clientLine";
    item.textContent=text;
    log.append(item);
    log.scrollTop=log.scrollHeight;
  }
  function controls(){
    const turns=history.length/2, ended=!!finalLabel || turns>=config.limit;
    persona.disabled=pending || turns>0;
    get("tryCount").textContent=turns+" / "+config.limit+" 轮";
    entry.disabled=send.disabled=pending || ended || !config.ai;
    flow.disabled=pending || !config.flow;
    status.classList.toggle("finished",ended);
    if(ended) status.textContent="试练结束 · "+(finalLabel||"达到轮次上限")+"。可重新开始或返回编辑。";
  }
  function reset(){
    epoch++; history=[]; pending=false;
    disclosures=[]; provisional=null; finalLabel="";
    get("tryCustomer").textContent=[config.customer||"模拟客户",persona.value].join(" · ");
    metrics(config.personas[persona.value],["开场"]);
    log.replaceChildren();
    bubble(config.opening);
    entry.value="";
    get("tryStatement").textContent="";
    flow.hidden=!config.flow;
    status.textContent=config.ai?"":"未启用 AI，可预览开场和流水。";
    controls();
  }
  async function perform(action,message=""){
    const token=epoch;
    pending=true;
    controls();
    status.textContent=action==="flow"?"正在查询…":"客户正在回复…";
    try{
      const result=await call(action,message,history,{persona:persona.value,disclosures,provisional});
      if(token!==epoch) return;
      status.textContent="";
      if(action==="flow"){
        get("tryStatement").textContent=result.statement;
        flow.hidden=true;
      }else{
        history.push(message,result.reply);
        disclosures.push(result.disclosed);
        provisional=result.provisional;
        if(result.state!=="continue") finalLabel=result.label;
        if(provisional) status.textContent="客户已接受安全建议，可再确认下一步安排。";
        metrics(result.values,result.events);
        bubble(message,true);
        bubble(result.reply);
        entry.value="";
      }
    }catch(e){
      if(token===epoch) status.textContent=e.message;
    }finally{
      if(token===epoch){ pending=false; controls(); if(action==="talk") entry.focus(); }
    }
  }
  flow.onclick=()=>perform("flow");
  get("tryChat").onsubmit=e=>{
    e.preventDefault();
    if(!pending && !send.disabled && entry.value.trim()) perform("talk",entry.value.trim());
  };
  persona.onchange=reset;
  get("tryReset").onclick=reset;
  get("tryClose").onclick=()=>modal.close();
  modal.onclose=()=>{epoch++;history=[];log.replaceChildren();entry.value="";};
  window.startTrial=(data,version,request)=>{
    config=data;call=request;
    persona.replaceChildren(...Object.keys(config.personas).map(name=>new Option(name,name)));
    persona.value="平和";
    get("tryDynamics").open=window.innerWidth>700;
    get("tryTitle").textContent=data.title;
    get("tryBrief").textContent=data.brief;
    get("tryVersion").textContent=[data.business,"场景 v"+version].filter(Boolean).join(" · ");
    reset();
    modal.showModal();
    modal.scrollTop=0;
  };
})();
