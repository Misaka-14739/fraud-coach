const states = {
  active: "进行中",
  paused: "已暂停",
  pending: "待评分",
  done: "已完成",
  abandoned: "已放弃",
};
let listing = [];
function recordRow(item) {
  const {
    status,
    id,
    version,
    i,
    rounds,
    persona,
    ai,
    score,
    result,
    updated,
  } = item;
  const action =
    { done: "查看报告", abandoned: "查看对话", pending: "继续评分" }[status] ||
    "继续训练";
  return `<div class="entry row"><div><b>${item.taskTitle ? "任务 · "+esc(item.taskTitle)+" ／ " : ""}${esc(item.title || cases[i]?.[0] || "旧案例")}</b>　<span class="tag">${states[status]}</span>
 <div><small>${new Date(updated).toLocaleString()} · ${item.level ? esc(item.level+" · "+item.customer)+" · " : ""}${esc(persona)} · ${ai ? "AI" : "离线"} · ${rounds} 轮</small></div></div>
 <div class="row">${score != null ? `<strong>${score} 分</strong><small>${esc(result)}</small>` : ""}
 <button onclick="openSession('${id}')">${action}</button>
 ${["active", "paused"].includes(status) ? `<button class="muted" onclick="manage('${id}',${version},'abandon')">放弃</button>` : ""}
 <button class="muted" onclick="manage('${id}',${version},'delete')">删除</button></div></div>`;
}
async function manage(id, version, action) {
  if (
    busy ||
    !confirm(
      action === "delete"
        ? "永久删除这次训练及其报告？已完成的任务成绩仍会保留。"
        : "结束本次练习并保留对话？放弃后无法继续。",
    )
  )
    return;
  busy = true;
  try {
    await api("/" + id, { version, action });
    await dashboard();
  } catch (e) {
    alert(e.message);
  } finally {
    busy = false;
  }
}
async function pendingTasks(progress) {
  try {
    const response = await fetch("/api/tasks/pending");
    if (!response.ok) return;
    const {count, overdue} = await response.json();
    if (count && progress.isConnected) {
      progress.insertAdjacentHTML("afterbegin", `<article class="resume row"><b>还有 ${count} 项培训任务未完成${overdue ? "，其中 "+overdue+" 项已逾期" : ""}</b>
        <a href="/tasks">查看我的任务 →</a></article>`);
    }
  } catch { /* The navigation link remains available. */ }
}
async function dashboard() {
  const box = $("history"),
    progress = $("progress");
  const prev = $("filterStatus")?.value || "",
    prevCase = $("filterCase")?.value || "";
  try {
    listing = await api("");
    if (box !== $("history")) return;
    const live = listing.filter((x) =>
      ["active", "paused", "pending"].includes(x.status),
    );
    progress.innerHTML = live.length
      ? `<article class="resume"><div class="row"><h3>接着上次练习</h3><a href="#history">全部未完成 · ${live.length}</a></div>${recordRow(live[0])}</article>`
      : "";
    pendingTasks(progress);
    box.innerHTML = `<div class="row"><h2>训练记录</h2><div class="row">
 <select aria-label="场景筛选" id="filterCase" onchange="filterHistory()"><option value="">全部场景</option>${cases.map((c, n) => `<option value="${n}">${esc(c[0])}</option>`).join("")}</select>
 <select aria-label="状态筛选" id="filterStatus" onchange="filterHistory()"><option value="">全部状态</option><option value="live">未完成</option>${Object.entries(
   states,
 )
   .map(([k, v]) => `<option value="${k}">${v}</option>`)
   .join("")}</select></div></div>
 <p>训练自动保存在本机数据库。统计仅包含所选场景已完成的新版本训练。</p>
 <article id="stats"></article><article id="entries"></article>`;
    const seen = new Set();
    for (const x of listing) {
      if (!x.sceneId || seen.has(x.sceneId)) continue;
      seen.add(x.sceneId);
      $("filterCase").add(new Option(x.title, x.sceneId));
    }
    $("filterCase").value = prevCase;
    $("filterStatus").value = prev;
    if (live.length)
      progress.querySelector("a").onclick = () => {
        $("filterStatus").value = "live";
        $("filterCase").value = "";
        filterHistory();
      };
    filterHistory();
  } catch (e) {
    box.innerText = "读取训练记录失败，刷新重试。" + e.message;
  }
}
function filterHistory() {
  const scene = $("filterCase").value,
    status = $("filterStatus").value;
  const filtered = listing.filter((x) => scene === "" || (x.sceneId || String(x.i)) === scene);
  const done = filtered.filter((x) => x.status === "done"),
    scores = done.map((x) => x.score);
  const recent = done.slice(0, 10).reverse();
  $("stats").innerHTML = `<div class="summaryStats">${[
    ["已完成", done.length],
    [
      "平均分",
      done.length
        ? (scores.reduce((a, b) => a + b, 0) / done.length).toFixed(1)
        : "—",
    ],
    ["最高分", done.length ? Math.max(...scores) : "—"],
  ]
    .map(
      ([label, n]) =>
        `<div><small>${label}</small><br><strong>${n}</strong></div>`,
    )
    .join("")}</div>
 ${recent.length ? `<hr><small>最近 ${recent.length} 次成绩　从早到晚 · 点击查看报告</small><div class="trend">${recent.map((x) => `<button title="${esc(x.title || cases[x.i]?.[0] || "旧案例").replaceAll('"','&quot;')}" onclick="openSession('${x.id}')">${x.score}<span style="height:${2 + x.score * 0.7}px"></span></button>`).join("")}</div>` : ""}`;
  $("entries").innerHTML =
    filtered
      .filter(
        (x) =>
          !status ||
          (status === "live"
            ? !["done", "abandoned"].includes(x.status)
            : x.status === status),
      )
      .map(recordRow)
      .join("") || "<small>暂无符合条件的训练。</small>";
}
