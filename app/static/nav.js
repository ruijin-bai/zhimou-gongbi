/* 导航的唯一配置：业务线 → 子页面。岗位只做过滤（roles），增强能力只做显隐（feat，见项目设置里的“增强能力”）。
   - 一级菜单 = 业务线（顶部 6 条以内，每条一行副标题）；子页面在页面上方用页签切换（hubbar）；
   - 底部（系统管理/更多功能/消息）不占 6 个一级位；
   - 同一件事一个入口：不放与首页待办重复的页（整改与质控）、过场页（问工笔、例会、个人设置），这些路由仍可直达；
   - 路由不变：旧链接（书签、通知里的链接）照常直达；某增强能力被隐藏时只是不出现在导航里，页面本身仍可打开；
   - 扩展模块要新增入口：EXT.nav(角色或角色数组, {k, route, label, short, icon, line, feat?, after?})（见 core.js），不再各自成为一级菜单；
   - 图标一律用 icons.js 的线条图标名。 */
const NAV_LINES = [
  { k: "desk", name: "智能工作台", icon: "dashboard", as: { tech: ["随手记", "mic"], sub_safety: ["今日安全", "helmet"], admin: ["系统概况", "dashboard"] } },
  // 这条线只剩现场圈的岗位，线名直接叫“现场圈”
  { k: "site", name: "现场记录", icon: "edit", as: { sub_safety: ["现场圈", "megaphone"], manager: ["现场圈", "megaphone"], safety_sup: ["现场圈", "megaphone"] } },
  { k: "prog", name: "进度与产值", icon: "trend", as: { manager: ["进度", "trend"] } },   // 项目经理只看进度，不看产值
  { k: "qs", name: "安全质量", icon: "shield" },
  // 提问的唯一入口是港湾岗位页面顶部的统一输入框，这条线不再放“问工笔”
  { k: "rep", name: "报表与档案", icon: "file", as: { manager: ["工笔文书", "file"], leader: ["工笔文书", "file"] } },
  { k: "ai", name: "智能体与成效", icon: "bot", as: { admin: ["AI 治理", "bot"], manager: ["智能应用", "bot"] } },
  // 以下在侧栏底部，不计入 6 个一级菜单
  { k: "more", name: "更多功能", icon: "layers", bottom: true },
  { k: "sys", name: "系统管理", icon: "wrench", bottom: true },
  { k: "msg", name: "消息", icon: "bell", bottom: true },
];

const _HB = ["manager", "eng_sup", "safety_sup"];            // 港湾管理岗
const _ALL = ["tech", "sub_safety", "manager", "eng_sup", "safety_sup", "leader", "admin"];
const _CIRCLE = ["tech", "sub_safety", "manager", "eng_sup", "safety_sup"];

// k 唯一；route/params 是点击后去的页面（同一路由的多个页签用 tab/dflt 区分）；alias 是同属本页的其它路由（详情页等，用于高亮）；short 用于一级菜单的副标题；as 按岗位改页签名称；feat 对应一个增强能力开关
const NAV_PAGES = [
  // ---- 智能工作台（D10 起管理岗首页统一一个名字；2026-10-08 用户定为“智能工作台”，页头写岗位，如“工程主管 · 智能工作台”）
  { k: "home", route: "home", alias: ["snap"], label: "随手记与待办", short: "随手记 · 待办", icon: "mic", line: "desk", roles: ["tech"] },
  { k: "shome", route: "shome", label: "今日安全", short: "随手拍 · 待整改", icon: "helmet", line: "desk", roles: ["sub_safety"] },
  { k: "work", route: "work", label: "智能工作台", short: "待办 · AI 要点", icon: "dashboard", line: "desk", roles: ["manager"] },
  { k: "eng", route: "eng", label: "智能工作台", short: "待办 · AI 要点", icon: "dashboard", line: "desk", roles: ["eng_sup"] },
  { k: "sdash", route: "sdash", label: "智能工作台", short: "待办 · AI 要点", icon: "dashboard", line: "desk", roles: ["safety_sup"] },
  { k: "sysh", route: "sysh", label: "系统概况", short: "概况", icon: "dashboard", line: "desk", roles: ["admin"] },
  { k: "cockpit", route: "cockpit", label: "项目总览", short: "总览", icon: "monitor", line: "desk", roles: ["leader"] },   // 领导的首页；港湾岗位看各自首页
  // ---- 现场记录
  { k: "logs", route: "logs", alias: ["log", "manual"], label: "施工日志", short: "日志", icon: "clipboard", line: "site", roles: ["tech", "eng_sup"], as: { eng_sup: "分包日志" } },
  { k: "week", route: "week", alias: ["capture"], label: "周确认", short: "周确认", icon: "check-circle", line: "site", roles: ["tech"] },
  { k: "circle", route: "circle", label: "现场圈", short: "现场圈", icon: "megaphone", line: "site", roles: _CIRCLE },
  // ---- 进度与产值
  { k: "progress", route: "progress", params: { tab: "forecast" }, tab: "forecast", dflt: true, label: "预测与赶工", short: "进度", icon: "trend", line: "prog", roles: ["manager", "eng_sup", "leader"] },
  { k: "alerts", route: "progress", params: { tab: "alerts" }, tab: "alerts", alias: ["alert"], label: "预警", short: "预警", icon: "octagon", line: "prog", roles: ["manager", "eng_sup", "leader"] },
  { k: "plan", route: "progress", params: { tab: "plan" }, tab: "plan", label: "P6 计划", short: "", icon: "calendar", line: "prog", roles: ["eng_sup"] },
  { k: "output", route: "output", label: "产值", short: "产值", icon: "cash", line: "prog", roles: ["eng_sup", "leader"] },
  { k: "gate", route: "gate", label: "放行清单", short: "放行", icon: "check-circle", line: "prog", roles: ["eng_sup"], feat: "gate" },
  // ---- 安全质量（技术员的整改与质控在首页“我的待办”里，不再单列）
  { k: "ledger", route: "ledger", label: "隐患台账", short: "台账", icon: "book", line: "qs", roles: ["sub_safety"] },
  { k: "safety", route: "safety", label: "安全", short: "安全", icon: "helmet", line: "qs", roles: _HB },
  { k: "quality", route: "quality", label: "质量", short: "质量", icon: "search", line: "qs", roles: ["manager", "eng_sup"] },
  { k: "qrcodes", route: "qrcodes", label: "现场扫码", short: "扫码", icon: "camera", line: "qs", roles: ["sub_safety", "safety_sup"], feat: "qr" },
  { k: "conceal", route: "conceal", label: "隐蔽验收", short: "验收", icon: "clipboard", line: "qs", roles: ["tech", "eng_sup"], feat: "conceal" },
  { k: "tickets", route: "tickets", label: "材料与砼", short: "材料", icon: "brick", line: "qs", roles: ["tech", "eng_sup"], feat: "tickets" },
  // ---- 报表与档案
  { k: "reports", route: "reports", alias: ["report"], label: "工笔文书", short: "工笔文书", icon: "file", line: "rep", roles: ["manager", "eng_sup", "safety_sup", "leader"] },
  { k: "sites", route: "sites", alias: ["claims"], label: "部位档案与索赔", short: "档案 · 索赔", icon: "database", line: "rep", roles: ["eng_sup"], feat: "archive" },
  // ---- 智能体与成效
  { k: "aimgr", route: "aimgr", label: "模型与额度", short: "额度", icon: "calculator", line: "ai", roles: ["admin"] },
  { k: "audit", route: "audit", label: "AI 与审计", short: "审计", icon: "file", line: "ai", roles: ["admin"] },
  { k: "agents", route: "agents", params: { tab: "agents" }, tab: "agents", dflt: true, tabs: ["ask"], label: "智能应用", short: "智能体", icon: "bot", line: "ai", roles: ["manager", "eng_sup", "admin"] },
  { k: "metrics", route: "agents", params: { tab: "metrics" }, tab: "metrics", label: "应用成效", short: "成效", icon: "chart", line: "ai", roles: ["eng_sup", "admin"] },   // 项目经理只看进度、质量、安全：应用成效不给
  // ---- 底部：更多功能 / 系统管理 / 消息
  // 问工笔（agents?tab=ask）、指挥与例会（meetings）、个人设置（settings）路由保留可直达，但不进任何岗位导航：
  // 提问只走港湾岗位页面顶部的统一输入框；例会行动项已在待办里体现
  { k: "chase", route: "chase", label: "催办台", short: "催办", icon: "clock", line: "more", roles: ["eng_sup"], feat: "nudge" },
  { k: "users", route: "users", label: "账号与权限", short: "账号", icon: "users", line: "sys", roles: ["admin"] },
  { k: "settings", route: "settings", label: "项目与规则", short: "规则", icon: "sliders", line: "sys", roles: ["admin"] },
  { k: "notices", route: "notices", label: "消息", short: "", icon: "bell", line: "msg", roles: _ALL },
];

// 增强能力是否启用：没写的一律视为启用（与后端 services/features.py 同一口径）
function featOn(k) {
  const f = store.me && store.me.project && store.me.project.features;
  return !(f && f[k] === false);
}

function _navPages() {
  const out = NAV_PAGES.slice();
  for (const p of EXT.navPages) {
    let i = p.after ? out.findIndex((x) => x.k === p.after) : -1;
    out.splice(i >= 0 ? i + 1 : out.length, 0, p);
  }
  return out;
}

// 某岗位能看到的全部页面（不看开关），标签按岗位取 as
function navRolePages(role) {
  return _navPages().filter((p) => p.roles.includes(role) || p.roles.includes("*")).map((p) => ({ ...p, label: (p.as && p.as[role]) || p.label }));
}

// 构建某岗位的导航：{ top: [业务线…], bottom: [业务线…] }；keep 为当前页的 k：即使它所属能力被隐藏，也留在页签里不让界面跳走
function buildNav(role, flags = {}, keep = "") {
  const pages = navRolePages(role).filter((p) => !p.feat || flags[p.feat] !== false || p.k === keep);
  const lines = [];
  for (const l of NAV_LINES) {
    const ps = pages.filter((p) => p.line === l.k);
    if (!ps.length) continue;
    const o = (l.as && l.as[role]) || [];
    lines.push({ k: l.k, name: o[0] || l.name, icon: o[1] || l.icon, bottom: !!l.bottom, pages: ps,
      sub: ps.map((p) => p.short).filter(Boolean).slice(0, 4).join(" · "), title: ps.map((p) => p.label).join(" · ") });
  }
  return { top: lines.filter((l) => !l.bottom), bottom: lines.filter((l) => l.bottom) };
}

// 当前路由属于哪个页面（取该岗位的页面，不看开关）。详情页归属沿用原有规则：日志详情 → 日志/质量；隐患详情 → 台账/首页待办/安全/质量
function navMatch(role, name, params = {}, ctx = {}) {
  const pages = navRolePages(role);
  // 同一路由下的页签页（如进度的 预测/预警/P6 计划）按 params.tab 区分；没写 tab 的路由取标了 dflt 的那个；tabs 是归属本页的其它页签（如从智能体卡片点进的提问）；alias（详情页等）直接归属
  const by = (route) => pages.find((p) => (p.alias || []).includes(route) || (p.route === route && (!p.tab || params.tab === p.tab || (p.dflt && !params.tab) || (p.tabs || []).includes(params.tab)) && (!p.notTab || params.tab !== p.notTab)));
  let want = [name, EXT.aliases[name]].filter(Boolean);
  if (name === "log") want = ["logs", "quality"];
  else if (name === "finding") want = role === "tech" ? ["home"] : role === "sub_safety" ? ["ledger"] : [ctx.findingAgent === "quality" ? "quality" : "safety"];
  for (const w of want) { const p = by(w); if (p) return p; }
  return null;
}
