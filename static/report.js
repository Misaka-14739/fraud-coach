// The axes show percentages so the 10- and 30-point dimensions are comparable.
function radar(rows, labels) {
  const pt = (n, d) => [
    180 + Math.sin((n * Math.PI) / 3) * d,
    126 - Math.cos((n * Math.PI) / 3) * d,
  ];
  const shape = (f) => rows.map((_, n) => pt(n, f(n)).join(",")).join(" ");
  return `<svg viewBox="0 0 360 252" role="img" aria-label="六维能力得分率，外圈为满分">
 ${[1, 0.75, 0.5, 0.25].map((x) => `<polygon points="${shape(() => 94 * x)}" fill="#f4faf9" stroke="#ccdfdf"/>`).join("")}
 ${rows.map((_, n) => `<path d="M180 126 L${pt(n, 94)}" stroke="#ccdfdf"/><text x="${pt(n, 132)[0]}" y="${pt(n, 112)[1] + 4}" text-anchor="middle" font-size="13" fill="#34526b">${labels[n]}</text>`).join("")}
 <polygon points="${shape((n) => (94 * rows[n].score) / max[n])}" stroke="#008979" stroke-width="2" fill="#19bc9840"/>
 ${rows
   .map((r, n) => {
     const [x, y] = pt(n, (94 * r.score) / max[n]);
     return `<circle cx="${x}" cy="${y}" r="4" fill="#00776a"/>`;
   })
   .join("")}</svg>`;
}
function review(r, mode = ai) {
  const total = r.rows.reduce((s, x) => s + x.score, 0);
  const grade =
    total >= 90
      ? "优秀"
      : total >= 70
        ? "良好"
        : total >= 60
          ? "合格"
          : "待加强";
  const labels = [
    "沟通",
    "事实核查",
    "风险解释",
    "业务处置",
    "独立核实",
    "确认行动",
  ];
  const turns = new Map();
  const actions =
    r.actions ||
    r.rows.flatMap((row, n) =>
      row.turns.map((turn) => ({ turn, label: names[n], note: row.tip })),
    );
  for (const a of actions)
    if (a.turn > 0) {
      if (!turns.has(a.turn)) turns.set(a.turn, []);
      turns.get(a.turn).push(a);
    }

  $("app").innerHTML = `<section class="report">
 <div class="row controls"><button onclick="home()">‹ 场景库</button><div class="row"><button onclick="printSummary()">打印摘要</button><button onclick="printReport()">完整报告 / PDF</button></div></div>
 <div class="hero"><small>${esc(c[0])}　 /　${mode ? "AI 复盘" : "离线规则估分"}　·　${(h.length - 1) / 2} 轮</small>
 <div class="score"><strong>${total}</strong> / 100 分　<span class="tag">${session?.taskId ? (total>=session.taskThreshold?"本次达标":"本次未达标") : grade}</span>　${esc(r.outcome || "历史复盘")}</div>
 ${session?.taskId ? `<p>任务 · ${esc(session.taskTitle)}　及格线 ${session.taskThreshold} 分　按最高分统计</p>` : ""}
 ${esc(r.summary)}${r.reason ? `<div><small>结束原因　${esc(r.reason)}</small></div>` : ""}</div>
 <article><div class="row"><h3>六维能力</h3><small>雷达图按各项得分率展示</small></div>
 <div class="metrics">${radar(r.rows, labels)}<div>${r.rows.map((x, n) => `<div class="row"><span>${names[n]}</span><b>${x.score} / ${max[n]}</b></div><div class="track"><div style="width:${(100 * x.score) / max[n]}%"></div></div>`).join("")}</div></div></article>
 <div class="grid insights">${["值得保持", "需要留意", "下次可以这样说"].map((s, n) => `<article><h3>${s}</h3>${esc([r.good || r.rows.find((x, j) => x.score >= max[j] * 0.8)?.tip || "可展开下方记录，回看本次沟通。", r.issue || r.rows.find((x, j) => x.score < max[j])?.tip || "继续保持核实习惯。", r.rewrite][n])}</article>`).join("")}</div>
 ${behaviorReport(r.trace)}
 ${knowledgeCoach(r, mode)}
 <article class="evidence dialogue">
 ${dialogueReport(r, turns, mode)}
 ${r.actions ? `<details><summary>评分明细与遗漏项</summary><small>每项只计一次，各维度独立封顶、最低为零。系统操作单列。</small>${r.actions.map((a) => `<div class="row rule"><span>${esc(a.label)} · ${a.turn ? "第 " + Number(a.turn) + " 轮" : a.system ? "查询记录" : a.unverified ? "原话或信息可见时间未核对通过" : "未识别"}</span><b>${a.turn || a.system ? (a.points > 0 ? "+" : "") + Number(a.points) : "0 / " + Number(a.points)}</b></div>`).join("")}</details>` : ""}

 ${session?.brief ? `<hr><b>本次案例 · ${esc(session.level)}</b><p>${esc(c[3])}　${esc(c[4])}</p>${session.statement ? `<p>${esc(session.statement)}</p>` : ""}` : ""}<hr><b>案例要点</b><p>${esc(c[10])}</p><small>评分仅用于练习，实际业务按本行制度执行。</small></article>
 <div class="row controls"><button onclick="home()">返回场景库</button>${session?.taskId ? '<button class="primary task-return" onclick="location.assign(&quot;/tasks&quot;)">返回我的任务 →</button>' : '<button class="primary" onclick="start(i,true)">再练一次</button>'}</div></section>`;
  scrollTo(0, 0);
}

function printReport() {
  const closed = [...document.querySelectorAll(".report details:not([open])")];
  closed.forEach((el) => (el.open = true));
  window.addEventListener(
    "afterprint",
    () => closed.forEach((el) => (el.open = false)),
    { once: true },
  );
  window.print();
}

function printSummary() {
  document.body.classList.add("brief");
  window.addEventListener(
    "afterprint",
    () => document.body.classList.remove("brief"),
    { once: true },
  );
  window.print();
}

function behaviorReport(trace) {
  if (!Array.isArray(trace) || trace.length < 2) return "";
  const last = trace.length - 1;
  const labels = ["信任程度", "焦虑程度", "防备程度", "风险认知", "配合意愿"];
  const colors = ["#007b69", "#b85c17", "#925086", "#315eae", "#117b92"];
  const lines = labels.map((label, k) => {
    const values = trace.map(point => Number(point.values[k]));
    const dots = values.map((v, j) => [6 + 388 * j / last, 53 - v * .48]);
    const delta = values[last] - values[0];
    return `<div class="signal">
      <div>${label}<br><b>${values[0]} → ${values[last]}</b></div>
      <svg viewBox="0 0 400 58" role="img" aria-label="${label}，开场至结束 ${values.join("，")}">
        <path d="M6 5H394 M6 29H394 M6 53H394" stroke="#dce5eb" stroke-dasharray="4 4"/>
        <polyline fill="none" stroke="${colors[k]}" stroke-width="2.6" points="${dots.join(" ")}"/>
        ${dots.map(([x,y], j) => `<circle cx="${x}" cy="${y}" r="4" fill="${colors[k]}"><title>${j ? "第 "+j+" 轮" : "开场"} · ${values[j]}</title></circle>`).join("")}
      </svg>
      <b style="color:${colors[k]}">${delta > 0 ? "+" : ""}${delta}</b>
    </div>`;
  }).join("");
  return `<article class="evidence behavior">
    <div class="signals"><h3>客户状态变化</h3>
    <small>从开场到第 ${last} 轮 · 右侧为净变化。数值由话术规则模拟（0–100），仅供练习，不计入评分。</small>
    ${lines}</div>
    </article>`;
}

function changes(trace, n) {
  const before = trace?.[n - 1]?.values, after = trace?.[n]?.values;
  if (!before || !after) return "";
  const cells = ["信任", "焦虑", "防备", "风险认知", "配合意愿"].map((label, k) => {
    const a = Number(before[k]), b = Number(after[k]);
    return `<div><small>${label}</small><br>${a === b ? "—" : `${a} → ${b}`}</div>`;
  });
  return `<div class="shifts" aria-label="模拟状态变化，横线表示不变">${cells.join("")}</div>`;
}

function dialogueReport(r, turns, mode) {
  const rounds = h.filter((_, index) => index % 2 === 1).map((text, index) => {
    const n = index + 1, items = turns.get(n) || [], point = r.trace?.[n];
    const labels = new Map(items.map(a => [a.label, a.points < 0]));
    if (!labels.size) {
      for (const event of point?.events || []) {
        if (event !== "核查新线索" || point.fact == null) labels.set(event, false);
      }
    }
    const tags = [...labels].map(([name, warn]) =>
      `<span class="tag${warn ? " warn" : ""}">${esc(name)}</span>`).join(" ");
    const notes = [...new Set(items.map(a => a.note?.trim()).filter(Boolean))];
    const comment = mode && r.coaching?.[index];
    const feedback = comment || (mode ? notes.join(" ") : "");
    const titles = {empathy:"共情依据", compare:"交叉核实依据", decision:"处置依据",
      check:"合同核对", account:"收款账户", payment:"金额与付款时间", explain:"判断依据",
      harm:"后果或防范", verify:"独立核实", plan:"行动确认"};
    const evidence = comment ? items.filter(a => Object.hasOwn(titles, a.code) && a.note)
      .map(a => `<p><b>${titles[a.code]}</b> ${esc(a.note)}</p>`).join("") : "";
    const marker = point?.fact != null ? '<small>客户透露新线索</small>' : "";
    return `<details class="turn"${index === 0 ? " open" : ""}>
      <summary>第 ${n} 轮　${tags} ${marker}</summary>
      <p><b>员工</b>${esc(text)}</p>
      <p><b>客户</b>${esc(h[2*n] ?? "")}</p>
      ${changes(r.trace, n)}
      ${feedback ? `<div class="coach"><b>${comment ? "AI 教练点评" : "评分依据"}</b>${esc(feedback)}</div>` : ""}
    ${evidence}</details>`;
  });
  return `<div class="row"><h3>对话深度复盘</h3>
    <div class="controls"><button onclick="expandTurns(true)">全部展开</button>
    <button onclick="expandTurns(false)">全部收起</button></div></div>
    <p class="opening"><b>客户开场</b>${esc(h[0])}</p>
    ${r.trace ? "<small>下方数值为模拟变化，— 表示不变。</small>" : ""}
    ${rounds.join("")}`;
}

function expandTurns(open) {
  document.querySelectorAll(".dialogue .turn").forEach(el => el.open = open);
}

function openEvidenceTurn(n) {
  const turn = document.querySelectorAll(".dialogue .turn")[n-1];
  if (!turn) return;
  turn.open = true;
  turn.querySelector("summary").focus({preventScroll:true});
  turn.scrollIntoView({block:"center"});
}

function knowledgeCoach(r, mode) {
  if (!mode || !session || h.length < 3) return "";
  const a = r.coach;
  const legacy = a && !a.citations;
  const items = a?.citations || (legacy ? [{reference:a.reference,quote:a.quote}] : []);
  const n = Number(a?.turn);
  const entries = items.map(({reference:ref,quote,reason}) => `
    <div style="border-left:3px solid #8ed9c7;padding-left:16px;margin:18px 0">
      <span class="tag">${esc(ref.kind || "历史引用")}</span> <b>${esc(ref.section)}</b>
      ${reason ? `<p>${esc(reason)}</p>` : ""}
      <details><summary>查看引文及出处</summary>
        <p>“${esc(quote)}”</p>
        <small>${esc(ref.source)} · 片段 ${Number(ref.chunk)}</small>
        <details><summary>展开上下文</summary><p style="white-space:pre-wrap">${esc(ref.text)}</p></details>
      </details>
    </div>`).join("");
  return `<article class="evidence" style="overflow-wrap:anywhere">
    <div class="row" style="flex-wrap:wrap"><h3>核查依据</h3>
    ${a ? `<button class="controls" onclick="openEvidenceTurn(${n})">回看第 ${n} 轮 ↓</button>` : ""}</div>
    ${a ? `<small>${a.hybrid ? "混合检索" : "本地检索"} · ${items.length} 条资料 · ${legacy ? "旧版记录" : "AI 解读，仅供演练"}</small>` : ""}
    ${entries}
    ${!a || legacy ? `<div class="controls"><p>说明本次业务为什么要核查，列出可查证的资料。点击后将向 OpenAI 发送检索词、模拟对话和最多 3 条资料，可能计费。仅限获准外发的内容。</p>
    <button class="primary" onclick="addCoach(this)">${legacy ? "升级为新版核查依据" : "生成核查依据"}</button>
    <p role="status"></p></div>` : ""}
    </article>`;
}

async function addCoach(button) {
  const original = session, card = button.closest("article");
  button.disabled = true;
  card.querySelector("p[role]").textContent = "正在检索并核对依据…";
  try {
    const updated = await api("/" + original.id, {action:"coach",upgrade:Boolean(original.r.coach),version:original.version});
    if (session !== original || !card.isConnected) return;
    session = updated;
    card.outerHTML = knowledgeCoach(updated.r,updated.ai);
  } catch (err) {
    button.disabled = false;
    card.querySelector("p[role]").textContent = err.message;
  }
}
