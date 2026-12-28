(() => {
  const get = id => document.getElementById(id);
  const dialog = get("invitation");
  const code = dialog.querySelector("input");
  function filter() {
    const status = get("filter").value;
    const query = get("query").value.trim().toLowerCase();
    let count = 0;
    for (const row of document.querySelectorAll(".member")) {
      row.hidden = !row.dataset.name.includes(query) || !!(status && status !== row.dataset.state);
      if (!row.hidden) count++;
    }
    get("empty").hidden = count > 0;
  }
  get("filter").onchange = get("query").oninput = filter;
  filter();
  get("closeDialog").onclick = () => dialog.close();
  dialog.onclose = () => { code.value = ""; };
  get("copyCode").onclick = async () => {
    try {
      await navigator.clipboard.writeText(code.value);
      get("copyCode").textContent = "已复制";
    } catch {
      code.select();
      get("copyCode").textContent = "请手动复制";
    }
  };
  document.querySelector("section").onclick = async event => {
    const button = event.target.closest("button");
    if (!button || button.disabled) return;
    const action = button.dataset.action;
    const member = button.closest(".member")?.dataset;
    const name = member?.name;
    if (action === "disable" && !confirm("停用 " + name + "？该账号所有登录将失效，训练记录保留。")) return;
    if (action === "reset" && !confirm("为 " + name + " 生成新重置码？之前的重置码将失效。")) return;
    const path = action ? "/admin/employees/" + member.id + "/" + action : "/auth/invite";
    get("notice").textContent = "";
    button.disabled = true;
    try {
      const response = await fetch(path, {method:"POST"});
      const result = await response.json();
      if (!response.ok) throw Error(result.error || "操作失败，请刷新后重试。");
      if (!result.code) return location.reload();
      get("title").textContent = action ? "重置密码 · " + name : "邀请员工注册";
      get("instructions").textContent = action
        ? "请让员工在登录页点击「忘记密码」，用此码设置新密码。30 分钟内有效，限用一次。修改成功后所有旧登录失效。"
        : "请将邀请码发给一名员工，在登录页选择「注册员工账号」。24 小时内有效，限用一次。";
      code.value = result.code;
      get("copyCode").textContent = "复制";
      dialog.showModal();
      code.select();
    } catch (error) {
      get("notice").textContent = error.message;
    } finally { button.disabled = false; }
  };
})();
