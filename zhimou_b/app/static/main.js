/* 根组件与按角色归集的导航。 */
const NAV = {
  tech: [{ items: [["home", "🎙️", "随手记"], ["week", "✅", "本周确认"], ["snap", "🦺", "随手拍"], ["tasks", "📌", "待办"], ["logs", "📋", "记录"]] }],
  leader: [{ items: [["cockpit", "🖥️", "驾驶舱"], ["progress", "📈", "进度"], ["output", "💰", "产值"], ["reports", "📄", "报表"], ["agents", "🤖", "智能体"]] }],
  manager: [
    { items: [["work", "🧭", "工作台"], ["cockpit", "🖥️", "驾驶舱"]] },
    { title: "业务", items: [["site", "🏗️", "现场"], ["progress", "📈", "进度"], ["output", "💰", "产值"], ["reports", "📄", "报表"]] },
    { title: "智能", items: [["agents", "🤖", "智能体"]] },
    { title: "", items: [["notices", "🔔", "消息"], ["settings", "⚙️", "设置"]] },
  ],
};
const MOBILE_TABS = { tech: ["home", "week", "snap", "tasks", "logs"], leader: ["cockpit", "progress", "output", "reports", "agents"], manager: ["work", "site", "progress", "output", "agents"] };

const Root = {
  components: { Login, LogEditor, TechHome, TechLog, SafetySnap, TaskList, FindingDetail, LogList, Workbench, SiteHub, ProgressHub,
    AlertDetail, OutputPage, Reports, ReportView, AgentsHub, Settings, Notices, Cockpit, TodayLog },
  template: `<div>
  <login v-if="!store.me && store.route.name === 'login'"></login>
  <div v-else-if="store.me" class="shell">
    <aside class="side"><div class="logo">智眸·工笔<small>{{ store.me.project ? store.me.project.name : '' }}</small></div>
      <nav><template v-for="(g, gi) in groups" :key="gi"><div class="grp" v-if="g.title">{{ g.title }}</div>
        <a v-for="n in g.items" :key="n[0]" :class="{on: active === n[0]}" @click="go(n[0])"><span>{{ n[1] }}</span>{{ n[2] }}
          <span class="badge-dot" v-if="n[0] === 'notices' && store.me.unread">{{ store.me.unread }}</span></a></template></nav>
      <div class="foot">{{ store.me.user.name }} · {{ roleName }}<br>
        <select v-if="store.me.projects.length > 1" class="in" style="margin:6px 0;background:#132f4c;color:#cfdbe8;border-color:#24476b" :value="store.me.project.id" @change="switchProject($event.target.value)">
          <option v-for="p in store.me.projects" :key="p.id" :value="p.id">{{ p.name }}</option></select>
        <span v-if="store.me.ai.provider === 'mock'" style="color:#ffb74d">离线模拟模型</span><span v-else>交融大模型 {{ store.me.ai.ready ? '已连接' : '未就绪' }}</span><br>
        <a style="color:#8fa6bf" @click="logout">退出登录</a></div></aside>
    <div class="grow" style="min-width:0">
      <div class="topbar"><span class="t">智眸·工笔 <span class="tiny" style="opacity:.7">{{ store.me.project ? store.me.project.name : '' }}</span></span><a style="color:#cfdbe8" class="small" @click="logout">退出</a></div>
      <main :class="['main', r.name === 'cockpit' ? 'wide' : '']" :key="routeKey">
        <tech-home v-if="r.name === 'home'"></tech-home>
        <tech-log v-else-if="r.name === 'capture' || r.name === 'week'"></tech-log>
        <safety-snap v-else-if="r.name === 'snap'"></safety-snap>
        <task-list v-else-if="r.name === 'tasks'"></task-list>
        <today-log v-else-if="r.name === 'manual'" mode="manual"></today-log>
        <component :is="logView" v-else-if="r.name === 'log'" :id="r.params.id"></component>
        <log-list v-else-if="r.name === 'logs'"></log-list>
        <finding-detail v-else-if="r.name === 'finding'" :id="r.params.id"></finding-detail>
        <workbench v-else-if="r.name === 'work'"></workbench>
        <cockpit v-else-if="r.name === 'cockpit'"></cockpit>
        <site-hub v-else-if="r.name === 'site'"></site-hub>
        <progress-hub v-else-if="r.name === 'progress'"></progress-hub>
        <alert-detail v-else-if="r.name === 'alert'" :id="r.params.id"></alert-detail>
        <output-page v-else-if="r.name === 'output'"></output-page>
        <reports v-else-if="r.name === 'reports'"></reports>
        <report-view v-else-if="r.name === 'report'" :id="r.params.id"></report-view>
        <agents-hub v-else-if="r.name === 'agents'"></agents-hub>
        <settings v-else-if="r.name === 'settings'"></settings>
        <notices v-else-if="r.name === 'notices'"></notices>
        <div v-else class="empty">页面不存在</div>
      </main></div>
    <nav class="tabbar"><a v-for="n in tabs" :key="n[0]" :class="{on: active === n[0]}" @click="go(n[0])"><span class="i">{{ n[1] }}</span>{{ n[2] }}</a></nav>
  </div>
  <div v-if="store.toast" :class="['toast', store.toast.err ? 'err' : '']">{{ store.toast.msg }}</div>
  <div class="viewer" v-if="store.viewer" @click="store.viewer = null"><img :src="store.viewer"></div></div>`,
  data: () => ({ store }),
  computed: {
    r() { return store.route; },
    role() { const r = store.me.user.role; return r === "admin" ? "manager" : r; },
    groups() { return NAV[this.role]; },
    tabs() { const all = this.groups.flatMap((g) => g.items); return MOBILE_TABS[this.role].map((k) => all.find((n) => n[0] === k)).filter(Boolean); },
    routeKey() { return store.route.name + JSON.stringify(store.route.params); },
    logView() { return isTech() ? "tech-log" : "log-editor"; },
    active() { const n = store.route.name; return { log: isTech() ? "logs" : "site", manual: "logs", alert: "progress", report: "reports", finding: isTech() ? "tasks" : "site" }[n] || n; },
    roleName() { return { tech: "技术员", manager: "项目部", admin: "管理员", leader: "领导" }[store.me.user.role]; },
  },
  methods: {
    go,
    async logout() { await POST("/api/logout"); store.me = null; try { sessionStorage.setItem("zb_no_auto", "1"); } catch (_) { /* 忽略 */ } go("login"); },
    async switchProject(id) { await PUT("/api/me/project", { project_id: +id }); await loadMe(); go(homeOf()); location.reload(); },
  },
};

function homeOf() { const r = store.me.user.role; return r === "tech" ? "home" : r === "leader" ? "cockpit" : "work"; }

(async function boot() {
  parseRoute();
  try { await loadMe(); } catch (_) { store.me = null; }
  if (!store.me) go("login");
  else if (!store.route.name || store.route.name === "login") go(homeOf());
  const app = createApp(Root);
  app.component("template-editor", TemplateEditor);
  app.mount("#app");
})();
