/* 根组件与按角色归集的导航。 */
/* 导航按“功能入口 + 业务分区”两级组织：侧栏只放分区，分区内的页面以顶部标签切换。
   分区项形如 [键, 图标, 名称, [页面路由…]]；点击进入上次停留的页面。 */
const TAB_LABEL = {
  progress: ["📈", "进度"], quality: ["🔍", "质量"], safety: ["🦺", "安全"],
  logs: ["📋", "分包日志"], output: ["💰", "产值"], reports: ["📄", "报表"],
  week: ["✅", "本周确认"], tasks: ["📌", "待办"], ledger: ["📒", "隐患台账"],
  gate: ["check-circle", "放行清单"], qrcodes: ["camera", "扫码上报"], chase: ["clock", "催办台"], meetings: ["edit", "例会行动项"], sites: ["database", "部位档案"], conceal: ["clipboard", "隐蔽验收"], tickets: ["layers", "材料与砼"],
  users: ["👥", "账号与权限"], settings: ["⚙️", "项目与规则"], audit: ["📜", "AI与审计"], agents: ["🤖", "应用成效"], aimgr: ["🧮", "模型与额度"],
};
// 侧栏按“看的 → 现场 → 管的 → 跟的 → 沉淀的”排序，每组之间有分隔；同类页面收进分区，用顶部标签切换，侧栏不超过 8 项。
const PM = (...extra) => ["pm", "🗂️", "项目管理", ["progress", "quality", "safety", ...extra]];   // 专业管控
const OPS = ["ops", "🚩", "督办", ["chase", "meetings"]];                                          // 逾期提醒与例会行动项的闭环跟进
const DATA = (...tabs) => ["data", "🗄️", "数据沉淀", [...tabs, "sites", "conceal", "tickets"]];                          // 产出沉淀与部位归档
const TAIL = { items: [["notices", "🔔", "消息"], ["settings", "⚙️", "设置"]] };
const NAV = {
  tech: [{ items: [["home", "🎙️", "随手记"], ["todo", "✅", "确认与待办", ["week", "tasks"]], ["logs", "📋", "记录"], ["circle", "📣", "现场圈"]] }],
  sub_safety: [{ items: [["shome", "🦺", "今日安全"], ["circle", "📣", "现场圈"], ["ledger", "📒", "隐患台账"], ["notices", "🔔", "消息"]] }],
  manager: [
    { items: [["work", "🧭", "AI 首页"], ["cockpit", "🖥️", "项目总览"], ["circle", "📣", "现场圈"]] },
    { items: [PM("gate", "qrcodes"), OPS, DATA("output", "reports")] },
    TAIL,
  ],
  eng_sup: [
    { items: [["eng", "🧭", "AI 首页"], ["cockpit", "🖥️", "项目总览"], ["circle", "📣", "现场圈"]] },
    { items: [PM("gate"), OPS, DATA("logs", "output", "reports")] },
    TAIL,
  ],
  safety_sup: [
    { items: [["sdash", "🧭", "AI 首页"], ["cockpit", "🖥️", "项目总览"], ["circle", "📣", "现场圈"]] },
    { items: [["safemgr", "🦺", "安全管理", ["safety", "qrcodes", "sites", "conceal"]], OPS] },
    TAIL,
  ],
  leader: [
    { items: [["cockpit", "🖥️", "项目总览"], ["circle", "📣", "现场圈"]] },
    { items: [["pm", "🗂️", "项目管理", ["progress", "gate"]], DATA("output", "reports")] },
  ],
  admin: [
    { items: [["sysh", "🛡️", "系统概况"]] },
    { title: "系统", items: [["sys", "🛠️", "系统管理", ["users", "settings"]], ["ai", "🤖", "AI 治理", ["aimgr", "audit", "agents"]]] },
    { title: "", items: [["notices", "🔔", "消息"]] },
  ],
};
const MOBILE_TABS = { tech: ["home", "todo", "logs", "circle"], sub_safety: ["shome", "circle", "ledger", "notices"], leader: ["cockpit", "circle", "pm", "data"],
  eng_sup: ["eng", "cockpit", "circle", "pm", "data", "notices"], safety_sup: ["sdash", "cockpit", "safemgr", "circle", "notices", "settings"], manager: ["work", "cockpit", "circle", "pm", "data", "notices"],
  admin: ["sysh", "sys", "ai", "notices"] };

EXT.applyNav(NAV, MOBILE_TABS);

const Root = {
  components: { ExtSlot, WatermarkCamera, WatermarkSheet, CircleFeed, AskBar, Login, LogEditor, TechHome, TechLog, TaskList, FindingDetail, LogList, Workbench, QualityHub, SafetyHub, ProgressHub,
    AlertDetail, OutputPage, Reports, ReportView, AgentsHub, Settings, Notices, Cockpit, TodayLog, SafeHome, LedgerPage, EngHome, SafetyDash, SysHome, UsersPage, AuditPage },
  template: `<div>
  <login v-if="!store.me && store.route.name === 'login'"></login>
  <div v-else-if="store.me" class="shell" :data-role="store.me.user.role">
    <aside class="side"><div class="logo">智眸·工笔<small>{{ store.me.project ? store.me.project.name : '' }}</small></div>
      <nav><template v-for="(g, gi) in groups" :key="gi"><div class="grp" v-if="g.title">{{ g.title }}</div><div class="sep" v-else-if="gi"></div>
        <a v-for="n in g.items" :key="n[0]" :class="{on: isOn(n)}" @click="enter(n)"><ic :n="n[1]"></ic>{{ n[2] }}
          <span class="badge-dot" v-if="n[0] === 'notices' && store.me.unread">{{ store.me.unread }}</span></a></template></nav>
      <div class="foot"><div class="whoami"><span class="av">{{ store.me.user.name.slice(0, 1) }}</span><div><b>{{ store.me.user.name }}</b><div class="tiny">{{ roleName }}<span v-if="store.me.user.company"> · {{ store.me.user.company }}</span></div></div></div>
        <select v-if="store.me.projects.length > 1" class="in" style="margin:6px 0;background:#132f4c;color:#cfdbe8;border-color:#24476b" :value="store.me.project.id" @change="switchProject($event.target.value)">
          <option v-for="p in store.me.projects" :key="p.id" :value="p.id">{{ p.name }}</option></select>
        <span v-if="store.me.ai.provider === 'mock'" style="color:#ffb74d">离线模拟模型</span><span v-else>交融大模型 {{ store.me.ai.ready ? '已连接' : '未就绪' }}</span><br>
        <a style="color:#8fa6bf" @click="logout">退出登录</a></div></aside>
    <div class="grow" style="min-width:0">
      <div class="topbar"><span class="t">智眸·工笔 <span class="tiny" style="opacity:.7">{{ roleName }}</span></span><a style="color:#cfdbe8" class="small" @click="logout">退出</a></div>
      <div class="askrow" v-if="showAsk"><ask-bar></ask-bar><ext-slot name="askbar"></ext-slot></div>
      <div class="hubbar" v-if="hub"><a v-for="k in hub[3]" :key="k" :class="{on: active === k}" @click="go(k)"><ic :n="TAB_LABEL[k][0]"></ic>{{ TAB_LABEL[k][1] }}</a></div>
      <main :class="['main', r.name === 'cockpit' ? 'wide' : '']" :key="routeKey">
        <ext-slot :name="'top:' + r.name"></ext-slot>
        <circle-feed v-if="r.name === 'circle'"></circle-feed>
        <safe-home v-else-if="r.name === 'shome'"></safe-home>
        <ledger-page v-else-if="r.name === 'ledger'"></ledger-page>
        <eng-home v-else-if="r.name === 'eng'"></eng-home>
        <safety-dash v-else-if="r.name === 'sdash'"></safety-dash>
        <sys-home v-else-if="r.name === 'sysh'"></sys-home>
        <users-page v-else-if="r.name === 'users'"></users-page>
        <audit-page v-else-if="r.name === 'audit'"></audit-page>
        <tech-home v-else-if="r.name === 'home' || r.name === 'snap'"></tech-home>
        <tech-log v-else-if="r.name === 'capture' || r.name === 'week'"></tech-log>
        <task-list v-else-if="r.name === 'tasks'"></task-list>
        <today-log v-else-if="r.name === 'manual'" mode="manual"></today-log>
        <component :is="logView" v-else-if="r.name === 'log'" :id="r.params.id"></component>
        <log-list v-else-if="r.name === 'logs'"></log-list>
        <finding-detail v-else-if="r.name === 'finding'" :id="r.params.id"></finding-detail>
        <workbench v-else-if="r.name === 'work'"></workbench>
        <cockpit v-else-if="r.name === 'cockpit'"></cockpit>
        <quality-hub v-else-if="r.name === 'quality'"></quality-hub>
        <safety-hub v-else-if="r.name === 'safety'"></safety-hub>
        <progress-hub v-else-if="r.name === 'progress'"></progress-hub>
        <alert-detail v-else-if="r.name === 'alert'" :id="r.params.id"></alert-detail>
        <output-page v-else-if="r.name === 'output'"></output-page>
        <reports v-else-if="r.name === 'reports'"></reports>
        <report-view v-else-if="r.name === 'report'" :id="r.params.id"></report-view>
        <agents-hub v-else-if="r.name === 'agents'"></agents-hub>
        <settings v-else-if="r.name === 'settings'"></settings>
        <notices v-else-if="r.name === 'notices'"></notices>
        <component :is="extView" v-else-if="extView"></component>
        <div v-else class="empty">页面不存在</div>
        <ext-slot :name="'bottom:' + r.name"></ext-slot>
      </main></div>
    <nav class="tabbar"><a v-for="n in tabs" :key="n[0]" :class="{on: isOn(n)}" @click="enter(n)"><span class="i"><ic :n="n[1]"></ic></span>{{ n[2] }}</a></nav>
  </div>
  <div v-if="store.toast" :class="['toast', store.toast.err ? 'err' : '']">{{ store.toast.msg }}</div>
  <div class="viewer" v-if="store.viewer" @click="store.viewer = null"><img :src="store.viewer"></div>
  <watermark-camera v-if="store.cam && store.cam.mode !== 'sheet'"></watermark-camera><watermark-sheet v-if="store.cam && store.cam.mode === 'sheet'"></watermark-sheet><ext-slot name="global"></ext-slot></div>`,
  data: () => ({ store, TAB_LABEL }),
  computed: {
    r() { return store.route; },
    extView() { return EXT.routes[store.route.name]; },
    role() { return store.me ? store.me.user.role : ""; },  // 退出登录瞬间 store.me 为空，根组件仍会重算一次
    groups() { return NAV[this.role] || []; },
    hub() { const h = this.groups.flatMap((g) => g.items).find((n) => n[3] && n[3].includes(this.active)); return h && h[3].length > 1 ? h : null; },
    tabs() { const all = this.groups.flatMap((g) => g.items); return (MOBILE_TABS[this.role] || []).map((k) => all.find((n) => n[0] === k)).filter(Boolean); },
    routeKey() { return store.route.name + JSON.stringify(store.route.params); },
    logView() { return isTech() ? "tech-log" : "log-editor"; },
    active() {
      const n = store.route.name, sub = isSubOrg();
      return { log: isTech() ? "logs" : can("log_review") ? "logs" : "quality", manual: "logs", alert: "progress", report: "reports", finding: sub ? "ledger" : store.findingAgent === "quality" ? "quality" : "safety", capture: "week", snap: "home" }[n] || EXT.aliases[n] || n;
    },
    roleName() { return store.me.user.role_name || store.me.user.role; },
    // 问工笔对话页自带输入框，顶部不再重复放一个
    showAsk() { return !isSubOrg() && this.role !== "admin" && this.r.name !== "cockpit" && !(this.r.name === "agents" && this.r.params.tab === "ask"); },
  },
  watch: { active(a) { const h = this.groups.flatMap((g) => g.items).find((n) => n[3] && n[3].includes(a)); if (h) lsSet("zb_hub_" + h[0], a); } },
  methods: {
    go,
    isOn(n) { return this.active === n[0] || !!(n[3] && n[3].includes(this.active)); },
    enter(n) { if (!n[3]) return go(n[0]); const last = lsGet("zb_hub_" + n[0], null); go(n[3].includes(last) ? last : n[3][0]); },
    async logout() { await POST("/api/logout"); store.me = null; try { sessionStorage.setItem("zb_no_auto", "1"); } catch (_) { /* 忽略 */ } go("login"); },
    async switchProject(id) { await PUT("/api/me/project", { project_id: +id }); await loadMe(); go(homeOf()); location.reload(); },
  },
};

(async function boot() {
  parseRoute();
  try { await loadMe(); } catch (_) { store.me = null; }
  if (!store.me) go("login");
  else if (!store.route.name || store.route.name === "login") go(homeOf());
  const app = createApp(Root);
  app.component("template-editor", TemplateEditor);
  app.component("ic", Ic);
  app.component("trust-tag", TrustTag);
  app.component("trust-split", TrustSplit);
  app.component("log-progress-trust", LogProgressTrust);
  app.mount("#app");
})();
