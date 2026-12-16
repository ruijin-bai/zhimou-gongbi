// 路由只记短编号。筛选与页码仅留在当前标签页内存，返回时重新加载业务数据。
window.zbFlow = (() => {
  const visits = new Map(), bound = new WeakMap();
  let current, owner, next = 0;
  const names = { home:"随手记", shome:"随手拍", work:"经理首页", eng:"工程主管首页", sdash:"安全主管首页",
    sysh:"系统概况", cockpit:"项目总览", notices:"消息", logs:"施工日志", rpt:"报表", report:"报表详情",
    drive:"项目资料", circle:"现场圈", ledger:"隐患台账", safety:"安全台账", quality:"质量台账",
    conceal:"工序验收", tickets:"材料", meetings:"例会", agents:"智能体", week:"周进度确认", output:"产值" };
  function visit(name, params) {
    const me = store.me, id = me && [me.user.id, me.project?.id, me.user.role].join("/");
    const drill = api.drill;
    api.drill = false;
    store.fromPage = "";
    if (!id || id !== owner || name === "login") {
      current = null; visits.clear(); owner = id;
      if (!id || name === "login") return;
    }
    const previous = current;
    if (previous) previous.scroll = window.scrollY;
    const stored = visits.get(history.state?.zbVisit);
    if (stored && stored.hash === location.hash) current = stored;
    else {
      const source = previous && drill && (previous.name !== name || name === "drive" || (name === "circle" && params.key));
      const label = names[name] || navMatch(me.user.role, name, params, {})?.label;
      current = { key: ++next, hash: location.hash, name, label, from: source ? previous.key : null, fields: {} };
      try { history.replaceState({ ...history.state, zbVisit: next }, ""); } catch (_) { current.from = null; }
      visits.set(next, current);
      if (visits.size > 48) visits.delete(visits.keys().next().value);
    }
    const from = visits.get(current.from);
    store.fromPage = from?.label || "";
    if (current.scroll > 0) restoreScroll(current);
  }
  function restoreScroll(entry) {
    let attempts = 0;
    function apply() {
      if (entry !== current || ++attempts > 20) return;
      if (document.documentElement.scrollHeight >= entry.scroll + window.innerHeight - 1) {
        window.scrollTo(0, entry.scroll);
      } else setTimeout(apply, 65);
    }
    requestAnimationFrame(apply);
  }
  function install(app) {
    if (store.me && store.route.name && store.route.name !== "login") visit(store.route.name, store.route.params);
    app.config.globalProperties.$fromPage = () => store.fromPage;
    const fields = new Map([
      [Notices, ["notices", "restoreCount restoreId"]],
      [TodoBoard, ["todo", "tab f q all"]], [FindingBoard, ["findings", "status only scopeIds sel query lane"]],
      [DrivePage, ["drive", "q showAll"]], [LogList, ["logs", "term month period archive status query"]],
      [Alerts, ["alerts", "status lvl showAll onlyKey"]], [AuditPage, ["audit", "action failedOnly tab"]],
      [UsersPage, ["users", "role never"]], [TechHome, ["tech", "allNotes"]], [Reports, ["reports", "sel"]]
    ]);
    app.mixin({
      beforeMount() {
        if (!current) return;
        const type = this.$.type, spec = fields.get(type);
        if (type === ZbPaged && ["notices","logs","safety","quality","ledger","rpt"].includes(current.name)) {
          const state = current.fields, key = "pager:" + (this.cls || this.unit);
          if (state[key] > 1) {
            const page = state[key];
            if (this.items.length) this.p = Math.min(this.pages, page);
            else {
              const stop = this.$watch(() => this.items.length, n => {
                if (n) { stop(); this.p = Math.min(this.pages, page); }
              }, { flush: "post" });
            }
          }
          bound.set(this, { state, key, page: true });
        } else if (spec) {
          const [key, list] = spec, state = current.fields;
          bound.set(this, { state, key, list });
          if (state[key]) {
            Object.assign(this, state[key]);
            if (type === FindingBoard) this.autoAll = this.autoCand = true;
          }
        }
      },
      beforeUnmount() {
        const b = bound.get(this);
        if (!b) return;
        b.state[b.key] = b.page ? this.p : Object.fromEntries(b.list.split(" ").map(k => [k, this[k]]));
        bound.delete(this);
      }
    });
  }
  // 消耗一次性操作参数时，保留当前访问的返回来源和滚动位置。
  function replaceHash(hash) {
    history.replaceState(history.state, "", hash);
    if (current && current.key === history.state?.zbVisit) current.hash = location.hash;
  }
  const api = { visit, install, replaceHash, drill:false };
  return api;
})();
