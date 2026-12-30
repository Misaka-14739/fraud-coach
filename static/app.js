let published = [], templates = [], level = "中级";
let cases = [],
  persona = "平和";
const $ = (id) => document.getElementById(id),
  esc = (s) =>
    String(s)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;");
let ai = false,
  c,
  i,
  h,
  outcome,
  busy = false,
  session;
function home() {
  h = null;
  session = null;
  scrollTo(0, 0);
  $("app").innerHTML =
    '<div class="hero"><small>网点实训　 /　 综合演练</small><h1>先听客户说，再判断风险</h1><p>从一笔柜面业务开始，逐步了解真实需求，和客户一起找到安全的处理办法。</p><button id="randomScene" onclick="challenge()">随机挑战　→</button></div><div id="progress"></div><div class="row options"><h2>选择训练场景</h2><label>训练模式 <select id="level" onchange="scenePage=1;changeLevel()"><option>初级</option><option>中级</option><option>高级</option><option>经典</option></select></label><label>客户性格 <select id="persona"><option>平和</option><option>急躁</option><option>谨慎</option><option>随机</option></select></label></div><div id="sceneTools"><p id="guide"></p><input type="search" id="sceneSearch" placeholder="搜索场景名称" aria-label="搜索场景名称"></div><div id="categories" role="group" aria-label="业务分类"></div><div id="catalogNotice" role="status"></div><div class="grid" id="cards">' +
    '</div><div id="scenePages" aria-label="场景分页"></div><p style="margin-top:20px">所有案例均为虚构练习。仅输入模拟信息，请勿填写真实客户资料。' +
    (ai
      ? "对话将发送至配置的模型服务。"
      : "离线版按关键词模拟客户与评分，适合体验流程。") +
    "</p>";
  $("app").insertAdjacentHTML("beforeend", '<section id="history"></section>');
  $("level").value = level;
  $("persona").value = preferred;
  $("sceneSearch").value=sceneQuery;
  $("sceneSearch").oninput=()=>{
    sceneQuery=$("sceneSearch").value;
    scenePage=1;
    renderCatalog();
  };
  changeLevel();
  loadPublished();
  dashboard();

}
let preferred = "平和";
function changeLevel() {
  level = $("level").value;
  const fixed = level === "经典";
  const list = fixed ? cases.map((a, base) => ({base, title: a[0]})) : templates;
  $("guide").textContent = {
    初级: "动态案例 · 简报附核查提示，适合熟悉业务。",
    中级: "提供完整简报。动态场景每次生成新细节，固定场景保留原有情节。",
    高级: "动态案例 · 只提供基本业务信息，请独立核查。",
    经典: "固定案例 · 保留原版客户、金额和情节。"
  }[level];
  const entries = list.map(({base,title},n) => {
    const a = cases[base];
    return {title, category:categoryOf(a[1]), description:fixed ? a[4] : descriptions[base],
      mode:fixed ? a[2] : level, label:fixed ? a[3] : "动态生成",
      launch:() => start(base,false,n)};
  });
  for (const scene of published) {
    entries.push({title:scene.title, category:categoryOf(scene.business), mode:level,
      label:`固定场景 · v${scene.version}`, disabled:!ai,
      description:level === "高级" ? "请独立核实客户的业务需求。" : scene.brief,
      launch:() => startPublished(scene.id, scene.version)});
  }
  catalogEntries = entries;
  renderCatalog();
}
let catalogEntries=[], availableScenes=[], category="全部", scenePage=1, sceneQuery="";
function renderCatalog() {
  const size=9, query=sceneQuery.trim().toLowerCase();
  const matches=catalogEntries.filter(s=>s.title.toLowerCase().includes(query));
  const groups=$("categories"), pages=$("scenePages"), cards=$("cards");
  groups.replaceChildren();
  function action(parent,label,selected,click) {
    const button=document.createElement("button");
    button.textContent=label;
    if(selected) button.className="primary";
    button.onclick=click;
    parent.append(button);
    return button;
  }
  for(const name of ["全部",...businessGroups.map(([name])=>name)]) {
    if(name!=="全部" && name!==category && !catalogEntries.some(s=>s.category===name)) continue;
    const count=name==="全部"?matches.length:matches.filter(s=>s.category===name).length;
    action(groups,`${name} · ${count}`,category===name,()=>{
      category=name;
      scenePage=1;
      renderCatalog();
      groups.querySelector(".primary").focus({preventScroll:true});
    }).setAttribute("aria-pressed",String(category===name));
  }
  const results=matches.filter(s=>category==="全部" || category===s.category);
  availableScenes=results.filter(s=>!s.disabled);
  $("randomScene").disabled=!availableScenes.length;
  const total=Math.ceil(results.length/size);
  scenePage=Math.max(1,Math.min(scenePage,total));
  const offset=(scenePage-1)*size;
  cards.replaceChildren();
  results.slice(offset,offset+size).forEach((s,n)=>{
    const card=document.createElement("button");
    card.className="card";
    const description=s.description.slice(0,60)+(s.description.length>60?"…":"");
    card.innerHTML=`<div class="row"><span class="tag">${esc(s.category)}</span><small>${String(offset+n+1).padStart(2,"0")}　/　${esc(s.mode)}</small></div>
      <h3>${esc(s.title)}</h3><p>${esc(description)}</p>
      <div class="row"><small>${esc(s.label)}</small><b>${s.disabled?"需启用 AI":"开始陪练 →"}</b></div>`;
    card.disabled=!!s.disabled;
    card.onclick=s.launch;
    cards.append(card);
  });
  pages.replaceChildren();
  if(!total) {
    pages.append("没有匹配的场景");
    action(pages,"清空筛选",false,()=>{
      category="全部";
      $("sceneSearch").value="";
      $("sceneSearch").oninput();
    });
  }
  if(total<=1) return;
  function flip(page) {
    scenePage=page;
    renderCatalog();
    groups.scrollIntoView({block:"start"});
  }
  action(pages,"上一页",false,()=>flip(scenePage-1)).disabled=scenePage===1;
  let last=0;
  for(let i=1;i<=total;i++) {
    if(i!==1 && i!==total && Math.abs(i-scenePage)>2) continue;
    if(i>last+1) pages.append("…");
    const button=action(pages,i,i===scenePage,()=>flip(i));
    if(i===scenePage) button.setAttribute("aria-current","page");
    last=i;
  }
  action(pages,"下一页",false,()=>flip(scenePage+1)).disabled=scenePage===total;
}
function startPublished(sceneId, sceneVersion, replay=false) {
  if (!replay) persona = preferred = $("persona").value;
  if (persona==="随机") persona=["急躁","平和","谨慎"][Math.floor(Math.random()*3)];
  openSession(null,{sceneId,sceneVersion,ai,persona,level:replay?session.level:level});
}
const descriptions = ["接待办理现金支取的新客户，可查询账户流水。","了解客户的开户需求和账户使用安排。","接待希望尽快完成转账的客户。","核查追加资金的用途和收款信息。","处理手机银行退款咨询。","了解家庭缴费需求，协助确认付款安排。","根据项目资料核对尾款和收款信息。"];
function challenge() {
  availableScenes[Math.floor(Math.random()*availableScenes.length)]?.launch();
}
function start(j, replay = false, n = 0) {
  if (replay && session?.taskId) return location.assign("/tasks");
  if (replay && session?.sceneId) return startPublished(session.sceneId, session.sceneVersion, true);
  if (!replay) persona = preferred = $("persona")?.value || "平和";
  if (persona === "随机")
    persona = ["急躁", "平和", "谨慎"][Math.floor(Math.random() * 3)];
  const template = replay ? session?.template : level === "经典" ? null : templates[n].key;
  const options = template ? { template, level: replay ? session.level : level } : {};
  openSession(null, { i: j, ai, persona, ...options });
}
function setupDraftSize(input) {
  // Chromium sizes the field natively. Older browsers use the same CSS bounds.
  if (CSS.supports("field-sizing", "content")) return;
  function resize() {
    input.style.height = "auto";
    const borders = input.offsetHeight - input.clientHeight;
    input.style.height = (input.scrollHeight + borders) + "px";
  }
  input.addEventListener("input", resize);
  resize();
}

function renderSession(record) {
  session = record;
  i = record.i;
  c = record.brief ? [...record.brief] : cases[i];
  // Older fixed-scene snapshots include the version in the fallback customer label.
  if (record.sceneId && c[3] === "模拟客户 · v"+record.sceneVersion) c[3]="模拟客户";
  if (record.brief) c[10] = record.takeaway;
  h = record.h;
  persona = record.persona;
  outcome = record.outcome;
  if (record.status === "done") {
    review(record.r, record.ai);
    return;
  }
  scrollTo(0, 0);
  $("app").innerHTML =
    `<div class="row"><button onclick="pauseSession()">‹ 暂停并返回</button><small>${record.taskTitle ? "任务 · "+esc(record.taskTitle)+"　/　" : ""}已自动保存　/　${esc(c[1])}</small></div><div class="split"><article><span class="tag">柜面简报${record.level ? " · "+esc(record.level) : ""}${record.sceneVersion ? " · v"+esc(record.sceneVersion) : ""}</span><h2 style="margin-top:12px">${esc(c[0])}</h2><p>${esc(c[4])}</p><hr><b>你的任务</b><p>以银行员工身份接待客户。用自己的话了解情况，商量下一步，再确认客户的决定。</p>${(record.sceneId ? record.hasFlow : i === 0) ? '<button onclick="flow()">查询账户流水</button><p id="flow"></p>' : ""}<details ${record.level === "高级" ? "hidden" : ""}><summary>需要一点提示？</summary>先解释询问原因，一次问一件事。遇到抵触，先回应客户的顾虑。</details></article><article><div class="row"><strong>${esc(c[3])} · ${persona}</strong><small id="round"></small></div><div id="log"></div><textarea id="input" maxlength="600" placeholder="输入你想对客户说的话…" rows="2"></textarea><div id="notice" role="status"></div><div class="row"><button id="end" onclick="run(true)">结束并复盘</button><button class="primary" id="send" onclick="run(false)">发送 ↑</button></div></article></div>`;
  if (record.ai && !outcome && record.status !== "abandoned") attachVoice();
  setupDraftSize($("input"));
  $("input").onkeydown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      run(false);
    }
  };
  draw();
  if (session.provisional) showConfirmation();
  if (session.flow) $("flow").innerText = session.statement || c[16];
  if (outcome) {
    $("end").innerText = "继续评分";
    $("notice").innerText = session.label + " · 对话已保存，点击继续评分。";
  }
  if (record.status === "abandoned") {
    $("input")
      .parentElement.querySelectorAll("textarea,button")
      .forEach((el) => (el.hidden = true));
    $("notice").innerText = "已放弃 · 仅供回看";
  }
  controls(false);
}
function bubbles() {
  return h
    .map(
      (s, k) =>
        '<div class="bubble ' + (k % 2 ? "me" : "") + '">' + esc(s) + "</div>",
    )
    .join("");
}
function draw() {
  $("log").innerHTML = bubbles();
  $("log").scrollTop = 1e6;
  $("round").innerText = "已对话 " + (h.length - 1) / 2 + " / 20 轮";
}
const names = [
    "沟通与尊重",
    "事实核查",
    "风险解释",
    "业务处置与决策",
    "独立核实与升级",
    "确认行动",
  ],
  max = [15, 30, 20, 10, 15, 10];
async function init() {
  templates = await (await fetch("/case-templates")).json();
  cases = await (await fetch("/static/cases.json")).json();
  ai = await (await fetch("/mode")).json();
  $("mode").innerText = ai ? "AI 陪练 · OpenAI" : "离线演练";
  home();
  const sid = new URLSearchParams(location.search).get("training");
  if (/^[a-f0-9]{32}$/.test(sid)) {
    history.replaceState(null, "", "/");
    await openSession(sid);
  }
}
init().catch(
  () => ($("app").innerText = "请运行 app.py 并访问 http://127.0.0.1:8000"),
);

async function api(url, data) {
  const response = await fetch(
    "/sessions" + url,
    data
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        }
      : {},
  );
  if (!response.headers.get("content-type")?.includes("application/json"))
    throw Error("请更新后端并重启 Flask。");
  const value = await response.json();
  if (!response.ok) throw Error(value.error || "操作失败");
  return value;
}
async function openSession(id, create) {
  if (busy) return;
  busy = true;
  try {
    const item = await api(id ? "/" + id : "", create);
    if (!["done", "abandoned"].includes(item.status) && item.ai !== ai)
      throw Error("请切回原来的运行模式并重启服务后再继续。");
    renderSession(item);
  } catch (err) {
    if (create?.sceneId) loadPublished();
    alert(err.message);
  } finally {
    busy = false;
  }
}
function controls(lock) {
  const frozen = lock || Boolean(outcome) || session.status === "abandoned";
  $("input").disabled = $("send").disabled = frozen;
  $("end").disabled = lock;
  if ($("voiceStart")) $("voiceStart").disabled = frozen;
  if ($("flow"))
    $("flow").previousElementSibling.disabled = frozen || session.flow;
}
async function update(action, text) {
  session = await api("/" + session.id, {
    version: session.version,
    action,
    text,
  });
  if (session.brief) c[10] = session.takeaway;
  h = session.h;
  outcome = session.outcome;
}
async function pauseSession() {
  if (voiceCancel) voiceCancel();
  if (busy) return;
  if (
    $("input").value.trim() &&
    !confirm("已完成的轮次会保留，未发送的草稿将丢失。确认返回？")
  )
    return;
  busy = true;
  controls(true);
  try {
    if (session.status === "active") await update("pause");
    home();
  } catch (e) {
    $("notice").innerText = e.message;
    controls(false);
  } finally {
    busy = false;
  }
}
async function flow() {
  if (busy) return;
  busy = true;
  controls(true);
  try {
    await update("flow");
    $("flow").innerText = session.statement || c[16];
  } catch (e) {
    $("notice").innerText = e.message;
  } finally {
    busy = false;
    controls(false);
  }
}
async function run(end) {
  if (voiceCancel) return;
  const input = $("input"),
    text = input.value.trim(),
    notice = $("notice");
  if (!end && input.value.length > input.maxLength) { notice.innerText = "请将发言缩短至 600 字以内。"; return; }
  if (busy || (!end && (!text || outcome))) return;
  if (end && h.length < 3) {
    notice.innerText = "请先和客户交流。";
    return;
  }
  if (end && text && !confirm("草稿未发送，仍要结束吗？")) return;
  busy = true;
  controls(true);
  try {
    if (!end) {
      $("log").innerHTML =
        bubbles() + '<div class="bubble me">' + esc(text) + "</div>";
      $("log").scrollTop = 1e6;
      notice.innerText = "客户正在思考…";
      await update("send", text);
      input.value = "";
      input.dispatchEvent(new Event("input"));
      if ($("voiceHint") && !$("voiceStart").hidden)
        $("voiceHint").textContent = "停止后送 OpenAI 转写，可能计费";
      draw();
      if (!outcome) {
        if (session.provisional) {
          showConfirmation();
          return;
        }
        notice.innerText = h.length === 39 ? "下一轮为最后一轮。" : "";
        return;
      }
      notice.innerText = session.label + " · 已保存，即将复盘…";
      await new Promise((resolve) => setTimeout(resolve, 2000));
    }
    notice.innerText = "正在生成复盘报告…";
    await update("grade");
    review(session.r, session.ai);
  } catch (e) {
    const message = e.message;
    try {
      const current = await api("/" + session.id);
      if (current.version !== session.version) {
        renderSession(current);
        if (!$("notice")) return;
      }
    } catch {}
    draw();
    $("notice").innerText = message + (outcome ? " · 可继续评分。" : "");
  } finally {
    busy = false;
    if ($("end")) {
      controls(false);
      if (outcome) $("end").innerText = "重试评分";
      else $("input").focus();
    }
  }
}

function showConfirmation() {
  $("notice").innerText =
    "客户已接受安全建议。可补充核实建议，或直接结束并复盘。";
}

async function loadPublished() {
  const section = $("catalogNotice");
  if (!section) return;
  const request = new AbortController();
  section.request?.abort();
  section.request = request;
  try {
    const res = await fetch("/api/published-scenes", {cache:"no-store", signal:request.signal});
    if (res.status === 401) return location.assign("/login");
    if (!res.ok) throw Error();
    const scenes = await res.json();
    if (request.signal.aborted || !section.isConnected) return;
    if (JSON.stringify(published) !== JSON.stringify(scenes)) {
      published = scenes;
      changeLevel();
    }
    section.textContent = "";
  } catch {
    if (request.signal.aborted || !section.isConnected) return;
    published = [];
    changeLevel();
    section.textContent = "部分场景加载失败。 ";
    const retry = document.createElement("button");
    retry.textContent = "重新加载";
    retry.onclick = loadPublished;
    section.append(retry);
  }
}
window.addEventListener("pageshow", e => { if (e.persisted) loadPublished(); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) loadPublished(); });
