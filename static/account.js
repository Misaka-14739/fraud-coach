(() => {
  const channel = new BroadcastChannel("fc-account");
  channel.onmessage = () => location.replace("/login");
  window.addEventListener("pageshow", event => {
    if (event.persisted) location.reload();
  });
  const send = window.fetch.bind(window);
  window.fetch = async (...args) => {
    const response = await send(...args);
    if (response.status === 401) location.replace("/login");
    return response;
  };
  const nav = document.querySelector("header nav");
  nav.insertAdjacentHTML("beforeend", `
    <small id="accountName"></small>
    <button id="logoutBtn">退出登录</button>`);
  fetch("/auth/me").then(r => r.json()).then(user => {
    if (!user.name) return;
    const admin = user.role === "admin";
    nav.querySelector("#accountName").textContent =
      (admin ? "管理员" : "员工") + " · " + user.name;
    if (!admin) {
      nav.querySelector("#accountName").insertAdjacentHTML("beforebegin", '<a href="/tasks" style="color:#08675e">我的任务</a>');
      return;
    }
    const wrap = document.createElement("div");
    wrap.id = "adminNav";
    wrap.innerHTML = `<button id="adminLink" aria-expanded="false" aria-controls="adminPanel">管理中心</button>
      <div id="adminPanel" hidden><div>
        <a href="/tasks">培训管理</a><a href="/admin">员工管理</a><a href="/admin/cases">案件管理</a>
      </div></div>`;
    nav.querySelector("#logoutBtn").before(wrap);
    const trigger = wrap.querySelector("button"), panel = wrap.querySelector("#adminPanel");
    for (const link of panel.querySelectorAll("a")) {
      if (link.pathname === location.pathname) link.setAttribute("aria-current","page");
    }
    let timer, hoverOpened = false;
    function show(open, hover=false) {
      clearTimeout(timer);
      hoverOpened = hover;
      panel.hidden = !open;
      trigger.setAttribute("aria-expanded",String(open));
      if (open) {
        panel.style.left = "0";
        const bounds = panel.getBoundingClientRect();
        panel.style.left = Math.min(0,document.documentElement.clientWidth-bounds.right-10)+"px";
      }
    }
    wrap.onpointerenter = event => {
      clearTimeout(timer);
      if (event.pointerType === "mouse" && panel.hidden) show(true,true);
    };
    wrap.onpointerleave = event => {
      if (event.pointerType === "mouse") timer=setTimeout(()=>show(false),180);
    };
    trigger.onclick = () => show(panel.hidden || hoverOpened);
    wrap.onkeydown = event => {
      if (event.key === "Escape") { show(false); trigger.focus(); }
      if (event.key === "ArrowDown" && event.target===trigger) {
        event.preventDefault(); show(true); panel.querySelector("a").focus();
      }
    };
    wrap.onfocusout = event => { if (!wrap.contains(event.relatedTarget)) show(false); };
    document.addEventListener("pointerdown",event=>{if(!wrap.contains(event.target)) show(false);});
    window.addEventListener("resize",()=>show(false));
  });
  nav.querySelector("#logoutBtn").onclick = async () => {
    try {
      const response = await fetch("/logout", {method:"POST"});
      if (!response.ok) throw Error();
      channel.postMessage("logout");
      location.replace("/login");
    } catch { alert("未能确认退出，请检查连接后重试。"); }
  };
})();
