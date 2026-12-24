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
    r.normal ? "业务处理" : "暂缓操作",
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
  const ordered = [...turns].sort(([a], [b]) => a - b);
  $("app").innerHTML = `<section class="report">
 <div class="row controls"><button onclick="home()">‹ 场景库</button><div class="row"><button onclick="printSummary()">打印摘要</button><button onclick="printReport()">完整报告 / PDF</button></div></div>
 <div class="hero"><small>${esc(c[0])}　 /　${mode ? "AI 复盘" : "离线规则估分"}　·　${(h.length - 1) / 2} 轮</small>
 <div class="score"><strong>${total}</strong> / 100 分　<span class="tag">${grade}</span>　${esc(r.outcome || "历史复盘")}</div>
 ${esc(r.summary)}${r.reason ? `<div><small>结束原因　${esc(r.reason)}</small></div>` : ""}</div>
 <article><div class="row"><h3>六维能力</h3><small>雷达图按各项得分率展示</small></div>
 <div class="metrics">${radar(r.rows, labels)}<div>${r.rows.map((x, n) => `<div class="row"><span>${n === 3 && r.normal ? "业务处理" : names[n]}</span><b>${x.score} / ${max[n]}</b></div><div class="track"><div style="width:${(100 * x.score) / max[n]}%"></div></div>`).join("")}</div></div></article>
 <div class="grid insights">${["值得保持", "需要留意", "下次可以这样说"].map((s, n) => `<article><h3>${s}</h3>${esc([r.good || r.rows.find((x, j) => x.score >= max[j] * 0.8)?.tip || "可展开下方记录，回看本次沟通。", r.issue || r.rows.find((x, j) => x.score < max[j])?.tip || "继续保持核实习惯。", r.rewrite][n])}</article>`).join("")}</div>
 <article class="evidence"><h3>关键对话复盘</h3>${
   ordered
     .map(
       ([k, items]) =>
         `<details><summary>第 ${Number(k)} 轮　${items.map((a) => `<span class="tag ${a.points < 0 ? "warn" : ""}">${esc(a.label)}</span>`).join(" ")}</summary><p>员工　${esc(h[k * 2 - 1])}</p><p>客户　${esc(h[k * 2])}</p>${items
           .map((a) => esc(a.note))
           .filter(Boolean)
           .join("<br>")}</details>`,
     )
     .join("") || "<p>没有识别到可引用的关键行为。</p>"
 }
 ${r.actions ? `<details><summary>评分明细与遗漏项</summary><small>每项只计一次，各维度独立封顶、最低为零。系统操作单列。</small>${r.actions.map((a) => `<div class="row rule"><span>${esc(a.label)} · ${a.turn ? "第 " + Number(a.turn) + " 轮" : a.system ? "查询记录" : "未识别"}</span><b>${a.turn || a.system ? (a.points > 0 ? "+" : "") + Number(a.points) : "0 / " + Number(a.points)}</b></div>`).join("")}</details>` : ""}
 <details><summary>查看完整对话</summary>${bubbles()}</details>
 <hr><b>案例要点</b><p>${esc(c[10])}</p><small>评分仅用于练习，实际业务按本行制度执行。</small></article>
 <div class="row controls"><button onclick="home()">返回场景库</button><button class="primary" onclick="start(i,true)">再练一次</button></div></section>`;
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
