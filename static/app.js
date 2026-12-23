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
  report;
function home() {
  h = null;
  $("app").innerHTML =
    '<div class="hero"><small>网点实训　 /　 综合演练</small><h1>先听客户说，再判断风险</h1><p>从一笔柜面业务开始，逐步了解真实需求，和客户一起找到安全的处理办法。</p><button onclick="start(Math.floor(Math.random()*cases.length))">随机挑战　→</button></div><div class="row"><h2>选择训练场景</h2><label>客户性格 <select id="persona"><option>平和</option><option>急躁</option><option>谨慎</option><option>随机</option></select></label><small>共 ' +
    cases.length +
    ' 个场景 · 自由对话</small></div><div class="grid">' +
    cases
      .map(
        (a, j) =>
          `<button class="card" onclick="start(${j})"><div class="row"><span class="tag">${a[1]}</span><small>0${j + 1}　/　${a[2]}</small></div><h3>${a[0]}</h3><p>${a[4]}</p><div class="row"><small>${a[3]}</small><b>开始陪练 →</b></div></button>`,
      )
      .join("") +
    '</div><p style="margin-top:20px">所有案例均为虚构练习。仅输入模拟信息，请勿填写真实客户资料。' +
    (ai
      ? "对话将发送至配置的模型服务。"
      : "离线版按关键词模拟客户与评分，适合体验流程。") +
    "</p>";
  recordsPanel();
}
function start(j, replay = false) {
  if (!replay) persona = $("persona")?.value || "平和";
  if (persona === "随机")
    persona = ["急躁", "平和", "谨慎"][Math.floor(Math.random() * 3)];
  i = j;
  c = cases[i];
  h = [c[5]];
  outcome = null;
  report = null;
  $("app").innerHTML =
    `<div class="row"><button onclick="if(!busy&&confirm('退出将清空本次对话，确定退出？'))home()">‹ 场景库</button><small>模拟训练　/　${c[1]}</small></div><div class="split"><article><span class="tag">柜面简报</span><h2 style="margin-top:12px">${c[0]}</h2><p>${c[4]}</p><hr><b>你的任务</b><p>以银行员工身份接待客户。用自己的话了解情况，商量下一步，再确认客户的决定。</p>${!i ? '<button onclick="flow()">查询账户流水</button><p id="flow"></p>' : ""}<details><summary>需要一点提示？</summary>先解释询问原因，一次问一件事。遇到抵触，先回应客户的顾虑。</details></article><article><div class="row"><strong>${c[3]} · ${persona}</strong><small id="round"></small></div><div id="log"></div><textarea id="input" maxlength="600" placeholder="输入你想对客户说的话…" rows="2"></textarea><div id="notice"></div><div class="row"><button id="end" onclick="run(true)">结束并复盘</button><button class="primary" id="send" onclick="run(false)">发送 ↑</button></div></article></div>`;
  $("input").onkeydown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      run(false);
    }
  };
  draw();
}
function flow() {
  $("flow").innerText = c[16];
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
    "暂缓操作",
    "独立核实与升级",
    "确认行动",
  ],
  max = [15, 30, 20, 10, 15, 10];
const key = "fraud-coach-v1";
function records() {
  try {
    return JSON.parse(localStorage.getItem(key)) || [];
  } catch {
    return [];
  }
}
function save(r) {
  try {
    localStorage.setItem(
      key,
      JSON.stringify(
        [
          { i, h, r, ai, persona, time: new Date().toLocaleString() },
          ...records(),
        ].slice(0, 20),
      ),
    );
  } catch {
    alert("浏览器存储不可用，本次报告未保存。");
  }
}
function recordsPanel() {
  const list = records();
  $("app").insertAdjacentHTML(
    "beforeend",
    '<hr><div class="row"><h2>训练记录</h2>' +
      (list.length
        ? '<button onclick="clearRecords()">清空记录</button>'
        : "") +
      "</div><p>最近 20 次完整对话及评分仅保存在当前浏览器。共用电脑请及时清空。</p>" +
      list
        .map(
          (a, j) =>
            `<button style="width:100%;margin:5px 0" class="row" onclick="openRecord(${j})"><span>${esc(cases[a.i][0])} · ${a.ai ? "AI" : "离线"}</span><small>${esc(a.time)}</small>${Number(a.r.rows.reduce((sum, x) => sum + x.score, 0))} 分</button>`,
        )
        .join(""),
  );
}
function clearRecords() {
  if (confirm("删除本浏览器的全部训练记录？")) {
    localStorage.removeItem(key);
    home();
  }
}
function openRecord(j) {
  const item = records()[j];
  i = item.i;
  c = cases[i];
  h = item.h;
  persona = item.persona || "平和";
  review(item.r, item.ai);
}
async function init() {
  cases = await (await fetch("/static/cases.json")).json();
  ai = await (await fetch("/mode")).json();
  $("mode").innerText = ai ? "AI 陪练 · OpenAI" : "离线演练";
  home();
}
init().catch(
  () => ($("app").innerText = "请运行 app.py 并访问 http://127.0.0.1:8000"),
);

async function requestTurn(end) {
  const response = await fetch("/agent", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      i,
      h,
      end,
      ai,
      flow: Boolean($("flow")?.textContent),
      outcome: outcome || "manual",
      persona,
    }),
  });
  if (!response.headers.get("content-type")?.includes("application/json"))
    throw Error("请求未完成，请检查终端信息。");
  const result = await response.json();
  if (!response.ok) throw Error(result.error || "生成失败，请重试");
  return result;
}
async function run(end) {
  const input = $("input"),
    text = input.value.trim(),
    notice = $("notice");
  if (busy || (!end && (!text || outcome))) return;
  if (end && h.length < 3) {
    notice.innerText = "请先和客户交流。";
    return;
  }
  if (end && text && !confirm("草稿未发送，仍要结束吗？")) return;
  busy = true;
  $("end").disabled = $("send").disabled = input.disabled = true;
  if ($("flow")) $("flow").previousElementSibling.disabled = true;
  let waiting = false;
  try {
    if (!end) {
      h.push(text);
      waiting = true;
      $("log").innerHTML = bubbles();
      $("log").scrollTop = 1e6;
      notice.innerText = "客户正在思考…";
      const data = await requestTurn(false);
      if (!data.reply || !data.state) throw Error("请同步更新前后端文件");
      h.push(data.reply);
      waiting = false;
      input.value = "";
      draw();
      if (data.state === "continue") {
        notice.innerText = h.length === 39 ? "下一轮为最后一轮。" : "";
        return;
      }
      outcome = data.state;
      notice.innerText = data.label + " · 本次训练结束，即将复盘…";
      await new Promise((resolve) => setTimeout(resolve, 2000));
    }
    outcome ||= "manual";
    notice.innerText = "正在生成复盘报告…";
    const result = await requestTurn(true);
    save(result);
    review(result);
  } catch (e) {
    if (waiting) {
      h.pop();
      draw();
    }
    notice.innerText =
      e.message + (outcome ? " · 已保留对话，可重试评分。" : "");
  } finally {
    busy = false;
    if ($("end")) {
      $("end").disabled = false;
      if (outcome) $("end").innerText = "重试评分";
      else {
        $("send").disabled = input.disabled = false;
        input.focus();
        if ($("flow")) $("flow").previousElementSibling.disabled = false;
      }
    }
  }
}
