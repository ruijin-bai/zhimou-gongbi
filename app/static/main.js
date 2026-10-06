/* 根组件。导航由 nav.js 的集中配置生成：一级菜单 = 业务线（≤6 条，各带一行副标题），子页面是页面上方的页签；岗位只做过滤，增强能力可在项目设置里隐藏。 */

const Root = {
  components: { ExtSlot, WatermarkCamera, WatermarkSheet, CircleFeed, AskBar, Login, LogEditor, TechHome, TechLog, TaskList, FindingDetail, LogList, Workbench, QualityHub, SafetyHub, ProgressHub,
    AlertDetail, OutputPage, Reports, ReportView, AgentsHub, Settings, Notices, Cockpit, TodayLog, SafeHome, LedgerPage, EngHome, SafetyDash, SysHome, UsersPage, AuditPage },
  template: `<div>
  <login v-if="!store.me && store.route.name === 'login'"></login>
  <div v-else-if="store.me" class="shell" :data-role="store.me.user.role">
    <aside class="side"><div class="logo"><b>智眸·工笔</b><small>{{ store.me.project ? store.me.project.name : '' }}</small><sim-badge v-if="sim" class="side-sim"></sim-badge></div>
      <nav class="navlines"><a v-for="l in nav.top" :key="l.k" :class="['nl', {on: isOnLine(l)}]" :title="l.title" @click="enterLine(l)"><ic :n="l.icon"></ic>
          <span class="nl-t"><b>{{ l.name }}</b><small>{{ l.sub }}</small></span></a>
        <div class="sep" v-if="nav.top.length && nav.bottom.length"></div>
        <a v-for="l in nav.bottom" :key="l.k" :class="['nl', 'bt', {on: isOnLine(l)}]" :title="l.title" @click="enterLine(l)"><ic :n="l.icon"></ic>
          <span class="nl-t"><b>{{ l.name }}</b><small v-if="l.pages.length > 1">{{ l.sub }}</small></span>
          <span class="badge-dot" v-if="l.k === 'msg' && store.me.unread">{{ store.me.unread }}</span></a></nav>
      <div class="foot"><div class="whoami"><span class="av">{{ store.me.user.name.slice(0, 1) }}</span><div><b>{{ store.me.user.name }}</b><div class="tiny">{{ roleName }}<span v-if="store.me.user.company"> · {{ store.me.user.company }}</span></div></div></div>
        <select v-if="store.me.projects.length > 1" class="in" style="margin:6px 0;background:#132f4c;color:#cfdbe8;border-color:#24476b" :value="store.me.project.id" @change="switchProject($event.target.value)">
          <option v-for="p in store.me.projects" :key="p.id" :value="p.id">{{ p.name }}</option></select>
        <div class="foot-row"><span v-if="store.me.ai.provider === 'mock'" class="ai-stat warn"><i class="dot"></i>离线模拟模型</span><span v-else :class="['ai-stat', store.me.ai.ready ? 'ok' : 'warn']"><i class="dot"></i>交融大模型 {{ store.me.ai.ready ? '已连接' : '未就绪' }}</span>
        <span class="foot-acts"><a class="foot-out" @click="openPw">修改密码</a><a class="foot-out" @click="logout">退出登录</a></span></div></div></aside>
    <div class="grow" style="min-width:0">
      <div class="topbar"><span class="t">智眸·工笔 <span class="tiny" style="opacity:.7">{{ roleName }}</span><span class="sim-mini" v-if="sim">仿真</span></span><a class="tb-ic" title="消息" @click="go('notices')"><ic n="bell"></ic><span class="badge-dot" v-if="store.me.unread">{{ store.me.unread }}</span></a>
        <a class="tb-ic" title="更多" @click="sheet = true"><ic n="menu"></ic></a><a style="color:#cfdbe8" class="small" @click="logout">退出</a></div>
      <div class="askrow" v-if="showAsk"><ask-bar></ask-bar><ext-slot name="askbar"></ext-slot></div>
      <div class="hubbar" v-if="hubPages.length > 1"><a v-for="p in hubPages" :key="p.k" :class="{on: curPage && curPage.k === p.k}" @click="goPage(p)"><ic :n="p.icon"></ic>{{ p.label }}</a></div>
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
    <nav class="tabbar"><a v-for="l in tabLines" :key="l.k" :class="{on: isOnLine(l)}" @click="enterLine(l)"><span class="i"><ic :n="l.icon"></ic></span>{{ l.name }}</a>
      <a v-if="overflow.length" :class="{on: overflow.some(isOnLine)}" @click="sheet = true"><span class="i"><ic n="menu"></ic></span>更多</a></nav>
    <div class="sheet-bg" v-if="sheet" @click.self="sheet = false"><div class="sheet"><div class="row between"><b>全部功能</b><a class="small" @click="sheet = false">关闭</a></div>
      <div class="sh-line" v-for="l in sheetLines" :key="l.k"><div class="sh-t" v-if="l.pages.length > 1 || l.pages[0].label !== l.name"><ic :n="l.icon"></ic>{{ l.name }}</div>
        <div class="sh-pages"><a v-for="p in l.pages" :key="p.k" :class="{on: curPage && curPage.k === p.k}" @click="goPage(p)"><ic :n="p.icon"></ic>{{ p.label }}<span class="badge-dot" v-if="p.k === 'notices' && store.me.unread">{{ store.me.unread }}</span></a></div></div>
      <div class="sh-line row" style="gap:18px"><a class="small muted" @click="openPw">修改密码</a><a class="small muted" @click="logout">退出登录</a></div></div></div>
    <div class="modal-bg" v-if="pw" @click.self="pw = null"><div class="modal pw-dlg"><h2>修改密码</h2>
      <label class="f">原密码</label><input class="in" type="password" v-model="pw.old" autocomplete="current-password">
      <label class="f mt">新密码</label><input class="in" type="password" v-model="pw.new" placeholder="至少 6 位" autocomplete="new-password" @keyup.enter="savePw">
      <div class="row mt" style="justify-content:flex-end;gap:8px"><button class="btn" @click="pw = null">取消</button><button class="btn primary" :disabled="pw.busy" @click="savePw">确认修改</button></div></div></div>
  </div>
  <div v-if="store.toast" :class="['toast', store.toast.err ? 'err' : '']">{{ store.toast.msg }}</div>
  <div class="viewer" v-if="store.viewer" @click="store.viewer = null"><img :src="store.viewer"></div>
  <watermark-camera v-if="store.cam && store.cam.mode !== 'sheet'"></watermark-camera><watermark-sheet v-if="store.cam && store.cam.mode === 'sheet'"></watermark-sheet><ext-slot name="global"></ext-slot></div>`,
  data: () => ({ store, sheet: false, pw: null }),
  computed: {
    r() { return store.route; },
    extView() { return EXT.routes[store.route.name]; },
    role() { return store.me ? store.me.user.role : ""; },  // 退出登录瞬间 store.me 为空，根组件仍会重算一次
    featKey() { return JSON.stringify(store.me && store.me.project ? store.me.project.features : null); },
    // 当前页（取岗位的页面，不看开关）与导航：当前页所属能力即使被隐藏也留在页签里，不让界面跳走
    curPage() { return navMatch(this.role, store.route.name, store.route.params, { findingAgent: store.findingAgent }); },
    nav() { void this.featKey; return buildNav(this.role, (store.me && store.me.project && store.me.project.features) || {}, this.curPage ? this.curPage.k : ""); },
    curLine() { const p = this.curPage; return p ? [...this.nav.top, ...this.nav.bottom].find((l) => l.pages.some((x) => x.k === p.k)) || null : null; },
    hubPages() { return this.curLine ? this.curLine.pages : []; },
    // 手机底栏：业务线 ≤5 条全部放；超过则前 4 条 + “更多”。顶栏菜单里放底部功能与溢出的业务线
    tabLines() { const t = this.nav.top; return t.length > 5 ? t.slice(0, 4) : t; },
    overflow() { const t = this.nav.top; return t.length > 5 ? t.slice(4) : []; },
    sheetLines() { return [...this.overflow, ...this.nav.bottom.filter((l) => l.k !== "msg" || this.overflow.length)]; },
    routeKey() { return store.route.name + JSON.stringify(store.route.params); },
    logView() { return isTech() ? "tech-log" : "log-editor"; },
    roleName() { return store.me.user.role_name || store.me.user.role; },
    sim() { return isSim(); },
    // 问工笔对话页自带输入框，顶部不再重复放一个
    showAsk() { return !isSubOrg() && this.role !== "admin" && this.r.name !== "cockpit" && !(this.r.name === "agents" && this.r.params.tab === "ask"); },
  },
  watch: { curPage(p) { if (p) lsSet("zb_line_" + p.line, p.k); }, "store.route.name"() { this.sheet = false; } },
  methods: {
    go,
    isOnLine(l) { return !!this.curLine && this.curLine.k === l.k; },
    goPage(p) { this.sheet = false; go(p.route, p.params || {}); },
    // 点一级菜单：进入该业务线上次停留的页面，没有则第一个页面
    enterLine(l) { const last = lsGet("zb_line_" + l.k, null); this.goPage(l.pages.find((p) => p.k === last) || l.pages[0]); },
    // 修改密码就地弹窗（侧栏底部与手机顶栏菜单共用），不再进设置页
    openPw() { this.sheet = false; this.pw = { old: "", new: "", busy: false }; },
    async savePw() {
      const f = this.pw; if (!f || f.busy) return;
      if (!f.old) return toast("请输入原密码", true);
      if ((f.new || "").length < 6) return toast("新密码至少 6 位", true);
      f.busy = true;
      try { await PUT("/api/me/password", { old: f.old, new: f.new }); this.pw = null; toast("密码已修改"); }
      catch (e) { toast(e.message, true); f.busy = false; }
    },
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
  app.component("page-head", PageHead);
  app.component("empty-state", EmptyState);
  app.component("ai-note", AiNote);
  app.component("sim-badge", SimBadge);
  app.component("trust-tag", TrustTag);
  app.component("trust-split", TrustSplit);
  app.component("log-progress-trust", LogProgressTrust);
  app.mount("#app");
})();
