/* 根组件。导航由 nav.js 的集中配置生成：一级菜单 = 业务线（≤6 条，各带一行副标题），子页面是页面上方的页签；岗位只做过滤，增强能力可在项目设置里隐藏。 */

// ---------------------------------------------------------------------------- 加载与出错状态（S-1，各页面复用）
// 用法：<load-state :loading="!d && !err" :error="err" @retry="load"></load-state>
// - error：api() 抛出的 Error（带 status / offline）或一句话；有 error 时显示可读原因和“重试”，优先于 loading；
//   不写 @retry 时“重试”重新载入整个应用；
// - loading：显示“加载中”（text 可改写）；两者都没有时渲染默认插槽，可以包住页面内容，也可以只放在 v-else 分支里；
// - compact：嵌在卡片、列表、展开区里的小号样式。
function errText(e) {
  if (!e) return "";
  if (typeof e === "string") return e;
  if (e.offline) return "信号不好，没连上服务器。网络恢复后点“重试”。";
  if (e.status >= 500) return `服务器暂时出错（${e.status}），稍后点“重试”。`;
  return e.message || "没有加载出来";
}
const LoadState = {
  props: { loading: Boolean, error: null, text: String, title: String, compact: Boolean, onRetry: Function },
  template: `<div v-if="error" :class="['es', 'ls-err', {'es-c': compact}]" role="alert"><div class="es-t" v-if="!compact">{{ title || '没有加载出来' }}</div>
      <div class="es-r">{{ reason }}</div>
      <div class="es-a"><button type="button" :class="['btn', 'primary', {sm: compact}]" @click="retry">重试</button></div></div>
    <div v-else-if="loading" :class="['ls-load', compact ? 'tiny muted' : 'empty']" role="status">{{ text || '加载中' }}</div>
    <slot v-else></slot>`,
  computed: { reason() { return errText(this.error); } },
  methods: { retry() { if (this.onRetry) this.onRetry(); else location.reload(); } },
};

// 全局兜底：页面里没接住的报错（加载失败、渲染出错）不再白屏或一直“加载中”，在页面顶部给出原因和“重试”（重新打开本页）；
// 按钮点击里的报错只弹提示，不占页面；401 已由 api() 转到登录页，不再提示。换页即清掉。
const PAGE = reactive({ err: null, n: 0 });
function pageError(e, onClick = false) {
  if (!e || e.status === 401 || !store.me) return;
  console.error(e);
  if (onClick) toast(errText(e), true);
  else PAGE.err = errText(e) || "页面出错";
}
function installErrorHandling(app) {
  // 生产版 Vue 的 info 是错误类型链接：#runtime-5 / #runtime-6 为原生 / 组件事件处理函数
  app.config.errorHandler = (err, _vm, info) => pageError(err, /#runtime-[56]$/.test(String(info || "")));
  window.addEventListener("unhandledrejection", (ev) => { if (ev.reason && ev.reason.status !== 401) { ev.preventDefault(); pageError(ev.reason); } });
}
watch(() => store.route, () => { PAGE.err = null; });

// 项目经理只关注进度、质量、安全，不看日志与周确认（F-14）：这些页面即使直达也不打开，日志详情（周报引用、现场圈链接）仍可看，字段由后端裁剪。
// 催办台（chase）也不进：项目经理只拍板（D7、AC-6.7），地址栏直接输入 #/chase 同样拦下，后端催办台接口对项目经理返回 403（D-7）
// 其他岗位的首页（工程主管、安全主管、技术员、分包安全员、管理员）：项目经理手输地址也不打开（验收 D6）
const PM_OTHER_HOMES = ["eng", "sdash", "home", "shome", "sysh"];
const PM_OFF_ROUTES = ["logs", "week", "capture", "manual", "chase", ...PM_OTHER_HOMES];
function sideMiniSaved() { try { return localStorage.getItem("zb-side-mini") === "1"; } catch (_) { return false; } }
const pmOutOfScope = (role, name) => role === "manager" && PM_OFF_ROUTES.includes(name);
const pmOutReason = (name) => PM_OTHER_HOMES.includes(name) ? "这是其他岗位的工作台；你的首页是智能管理台，进度、质量、安全都在那里。"
  : name === "chase" ? "超期事项的逐级催办由工程主管、安全主管跟进；升级到你的事项在智能管理台的待办里。"
  : "施工日志与周确认由工程主管跟进；智能管理台可以看进度、质量、安全。";

// 报表（RJ 10-09）：日报（施工日志）、周报、月报合在“工笔文书 · 报表”一页，上方切换。各分页沿用原地址，书签与通知里的链接照常打开：
// 日报 #/logs；技术员的周报就是周进度确认 #/week（#/capture）；其他岗位的周报 / 月报 #/rpt?seg=week|month，旧的 #/reports?kind=week|month 也打开这里。
// 项目经理不看日志（AGENTS.md），领导、安全主管不审日志：这三个岗位只有周报、月报。
function rptSegs(role) {
  const out = [];
  if (role === "tech" || role === "eng_sup") out.push({ k: "day", label: "日报", route: "logs", params: {} });
  out.push(role === "tech" ? { k: "week", label: "周进度确认", route: "week", params: {} } : { k: "week", label: "周报", route: "rpt", params: { seg: "week" } });
  if (role !== "tech") out.push({ k: "month", label: "月报", route: "rpt", params: { seg: "month" } });
  // 英文周报 / 月报也是定期汇报，与周报、月报同级归“报表”（RJ 10-10 工笔文书分四区）；技术员、系统管理员没有
  if (["manager", "eng_sup", "safety_sup", "leader"].includes(role)) out.push({ k: "weekly_en", label: "英文周报", route: "rpt", params: { seg: "weekly_en" } }, { k: "monthly_en", label: "英文月报", route: "rpt", params: { seg: "monthly_en" } });
  return out;
}
function isRptRoute(role, r) {
  return r.name === "rpt" || r.name === "logs" || (role === "tech" && (r.name === "week" || r.name === "capture")) || (r.name === "reports" && (RPT_KINDS.includes(r.params.kind) || gbTab(r.params.kind) === "en"));
}
const ReportHub = {
  components: { LogList, TechLog, Reports },
  template: `<div class="rpt-hub"><div class="seg rpt-seg" role="tablist" aria-label="报表类型" v-if="segs.length > 1">
      <button v-for="s in segs" :key="s.k" role="tab" :aria-selected="s.k === seg ? 'true' : 'false'" :class="{on: s.k === seg}" @click="go(s.route, s.params, true)">{{ s.label }}</button></div>
    <log-list v-if="seg === 'day'"></log-list><tech-log v-else-if="seg === 'week' && tech"></tech-log><reports v-else-if="en" cat="en" :only="seg" :key="seg"></reports><reports v-else :fixed="seg" :key="seg"></reports></div>`,
  computed: {
    tech() { return roleOf() === "tech"; },
    en() { return gbTab(this.seg) === "en"; },
    segs() { return rptSegs(roleOf()); },
    seg() {
      const r = store.route, ks = this.segs.map((s) => s.k);
      const want = r.name === "logs" ? "day" : r.name === "week" || r.name === "capture" ? "week" : r.name === "reports" ? r.params.kind : r.params.seg;
      return ks.includes(want) ? want : ks[0];
    },
  },
  methods: { go },
};

// 只从当前岗位实际可见的导航展开查找，不公开隐藏模块或越权操作。
function taskLinks(nav, role) {
  const links = [], hints = {
    eng:"审核 预审 待办", sdash:"派单 复核 待办 调查任务", work:"待办 预警 协调",
    home:"记录 拍照 整改 待办", shome:"拍照 整改 派单 待办", circle:"动态 照片",
    quality:"质控 问题 整改", safety:"隐患 复核 闭环 台账", tickets:"小票 票据", gate:"放行 缺项",
    plan:"横道图 作业 XER", alerts:"滞后 延误", agents:"提问 问工笔", output:"周产值 计划 完成率",
    drive:"资料 下载 归档", users:"角色 密码", aimgr:"模型 Key 配置", notices:"通知 未读", letter:"收发文登记 联系单",
    subs:"履约 分包单位", ana:"延误 复盘", meetings:"纪要 例会底稿"
  };
  for (const l of [...nav.top,...nav.bottom]) for (const p of l.pages) {
    const add = (label, route, params, words = "") => links.push({label, route, params, group:l.name, icon:p.icon, words});
    if (p.k === "rpt") {
      for (const seg of rptSegs(role)) add(seg.k === "day" ? "施工日志" : role === "tech" ? "周进度确认" : seg.label, seg.route, seg.params,
        "报表 " + seg.label + (seg.k === "week" && role === "tech" ? " 周报 周确认" : "") + (seg.k === "day" && role === "eng_sup" ? " 日志审核" : ""));
      if (role === "tech" && !isLocalUser()) add("导入 Excel 生产日报", "xlsx", {}, "xlsx 日志");
      continue;
    }
    add(p.label, p.route, p.params, hints[p.k]);
    if (p.k === "alerts" && role === "eng_sup") add("历史回测", "backtest", {}, "多期 P6 预警 命中 漏报");
    if (p.k === "planck") {
      add("节点倒查", "planck", {view:"trace"}, "里程碑 紧前作业 关键路径");
      add("两期对比", "planck", {view:"cmp"}, "计划变化 P6");
      add("工效对比", "planck", {view:"prod"}, "分包 人机 资源");
    }
    if (p.k === "conceal") add("验收缺资料扫描", "conceal", {tab:"gaps"}, "隐蔽");
    if (p.k === "meetings" && ["manager","eng_sup"].includes(role) && featOn("cmd")) add("例会行动项核对","meetings",{actions:"1"});
    if (p.k === "audit") {
      add("AI 调用记录","audit",{tab:"ai"},"模型");
      add("AI 调用失败记录","audit",{tab:"ai",failed:"1"},"排查");
    }
    if (p.k === "circle") add("讨论组","circle",{view:"talk"},"讨论 交流");
    if (p.k === "tickets") {
      add("浇筑与试块","tickets",{tab:"pours"},"混凝土 试验");
      add("材料批次","tickets",{tab:"batches"},"批次");
      add("材料预警","tickets",{tab:"alerts"},"风险");
    }
    if (p.k === "quality") {
      add("质量超期问题","quality",{only:"qualityLate"},"整改");
      add("待执行质控提醒","quality",{only:"reminders"},"提醒");
    }
    if (["ledger","safety"].includes(p.k)) add("超期隐患",p.route,{only:"overdue"},"安全 整改");

  }
  return links;
}

const Root = {
  components: { ExtSlot, WatermarkCamera, WatermarkSheet, CircleFeed, AskBar, Login, LogEditor, TechHome, TechLog, TaskList, FindingDetail, LogList, Workbench, QualityHub, SafetyHub, ProgressHub,
    AlertDetail, OutputPage, Reports, ReportView, AgentsHub, Settings, Notices, Cockpit, TodayLog, ReportHub, SafeHome, LedgerPage, EngHome, SafetyDash, SysHome, UsersPage, AuditPage },
  template: `<div>
  <login v-if="!store.me && store.route.name === 'login'"></login>
  <div v-else-if="store.me" class="shell" :data-role="store.me.user.role">
    <aside :class="['side', {mini: sideMini}]"><div class="logo"><img class="logo-mk" src="/static/brand/logo-eye.png" alt=""><div class="logo-tx"><b>智眸·工笔</b><small>施工现场 AI 助手</small></div>
        <button type="button" class="side-tog" :title="sideMini ? '展开侧栏' : '收起侧栏'" :aria-label="sideMini ? '展开侧栏' : '收起侧栏'" :aria-expanded="!sideMini" @click="togSide"><ic :n="sideMini ? 'menu' : 'chevron'"></ic></button></div>
      <nav class="navlines" aria-label="业务导航" @keydown.esc="expanded = ''">
        <div class="line-choice" v-for="l in [...nav.top, ...sideBottom]" :key="l.k" :class="{'has-pages':l.pages.length > 1 && !sideMini}">
          <div class="sep" v-if="nav.top.length && l.k === sideBottom[0]?.k"></div>
          <a :class="['nl', {on: isOnLine(l)}]" :title="l.title" role="button" tabindex="0" @keydown.enter.prevent="enterLine(l)" @click="enterLine(l)"><ic :n="l.icon"></ic>
            <span class="nl-t"><b>{{ l.name }}</b><small v-if="l.sub !== l.name">{{ l.sub }}</small></span></a>
          <button type="button" class="line-toggle" v-if="l.pages.length > 1 && !sideMini" :aria-expanded="expanded === l.k" :aria-label="(expanded === l.k ? '收起' : '展开') + l.name" @click="expanded = expanded === l.k ? '' : l.k"><ic n="chevron"></ic></button>
          <div v-if="expanded === l.k && !sideMini" class="line-options">
            <button type="button" v-for="p in l.pages" :key="p.k" :class="{on: p.k === curPage?.k}" @click="goPage(p)">{{ p.label }}</button>
          </div>
        </div></nav>
      <div class="foot"><div class="whoami"><span class="av">{{ store.me.user.name.slice(0, 1) }}</span><div><b>{{ store.me.user.name }}</b><div class="tiny">{{ roleName }}<span v-if="store.me.user.company"> · {{ store.me.user.company }}</span></div></div></div>
        <select v-if="store.me.projects.length > 1" class="in" style="margin:6px 0;background:#132f4c;color:#cfdbe8;border-color:#24476b" :value="store.me.project.id" @change="switchProject($event.target.value)">
          <option v-for="p in store.me.projects" :key="p.id" :value="p.id">{{ p.name }}</option></select>
        <div class="foot-row"><span v-if="store.me.ai.provider === 'mock'" class="ai-stat warn"><i class="dot"></i>离线模拟模型</span><span v-else :class="['ai-stat', store.me.ai.ready ? 'ok' : 'warn']"><i class="dot"></i>{{ store.me.ai.label || 'AI' }} {{ store.me.ai.provider === 'disabled' ? '' : (store.me.ai.ready ? '已配置' : '未就绪') }}</span>
        <span class="foot-acts"><a class="foot-out" @click="openPw">修改密码</a><a class="foot-out" @click="logout">退出登录</a></span></div></div>
      <div class="side-culture"><span class="side-org">中国港湾 CHEC</span>包容 诚信 创新 奉献</div></aside>
    <div class="grow" style="min-width:0">
      <div class="hdr"><div class="hdr-proj"><ic n="building"></ic><select v-if="store.me.projects.length > 1" :value="store.me.project.id" @change="switchProject($event.target.value)"><option v-for="p in store.me.projects" :key="p.id" :value="p.id">{{ p.name }}</option></select><span v-else>{{ store.me.project ? store.me.project.name : '' }}</span><span class="sim-tag" v-if="sim" title="仿真演示数据，不计入应用成效">仿真演示</span></div>
        <div class="hdr-ask" v-if="showAsk && desk"><ask-bar></ask-bar></div><span class="grow" v-else></span>
        <template v-if="role === 'admin'"><span class="hdr-date"><ic n="calendar"></ic>{{ today }}</span>
        <span v-if="store.me.ai.provider === 'mock'" class="ai-stat warn"><i class="dot"></i>离线模拟模型</span><span v-else :class="['ai-stat', store.me.ai.ready ? 'ok' : 'warn']"><i class="dot"></i>{{ store.me.ai.label || 'AI' }} {{ store.me.ai.provider === 'disabled' ? '' : (store.me.ai.ready ? '已配置' : '未就绪') }}</span></template>
        <help-tip v-if="orphanNote" class="hdr-note" :text="orphanNote" label="本页说明"></help-tip>
        <button type="button" class="find-task" title="找功能" @click="openFinder"><ic n="search"></ic><span>找功能</span><kbd>Ctrl K</kbd></button>
        <a class="hdr-bell" role="button" tabindex="0" @keydown.enter.prevent="go('notices', {}, true)" title="消息" @click="go('notices', {}, true)"><ic n="bell"></ic><span class="badge-dot" v-if="store.me.unread">{{ store.me.unread }}</span></a>
        <div class="hdr-me" tabindex="0" role="button" aria-label="账号菜单" :aria-expanded="meMenu" @keydown.enter.self.prevent="meMenu = !meMenu" @keydown.esc="meMenu = false" @focusout="!$event.currentTarget.contains($event.relatedTarget) && (meMenu=false)" @click="meMenu = !meMenu" @mouseleave="meMenu = false"><span class="av">{{ store.me.user.name.slice(0, 1) }}</span><div><b>{{ store.me.user.name }}</b><small>{{ roleName }}<template v-if="store.me.user.company"> · {{ store.me.user.company }}</template></small></div><ic n="chevron-down"></ic>
          <div class="hdr-menu" v-if="meMenu" @click.stop="meMenu = false"><a role="button" tabindex="0" @keydown.enter.prevent="openPw" @click="openPw">修改密码</a><a role="button" tabindex="0" @keydown.enter.prevent="logout" @click="logout">退出登录</a></div></div></div>
      <div :class="['topbar', {'tb-hero': role === 'tech' || role === 'sub_safety'}]"><span class="t"><img class="logo-mk" src="/static/brand/logo-eye.png" alt="">智眸·工笔 <span class="tiny" style="opacity:.7">{{ roleName }}</span><span class="sim-mini" v-if="sim">仿真</span></span><help-tip v-if="orphanNote" class="hdr-note" :text="orphanNote" label="本页说明"></help-tip><button v-if="compactAsk" type="button" class="tb-ic ask-toggle" aria-label="提问、下指令" :aria-expanded="mobileAsk" @click="toggleAsk"><ic n="sparkles"></ic></button><button type="button" class="tb-ic find-task" aria-label="找功能" @click="openFinder"><ic n="search"></ic></button><a class="tb-ic" title="消息" @click="go('notices', {}, true)"><ic n="bell"></ic><span class="badge-dot" v-if="store.me.unread">{{ store.me.unread }}</span></a>
        <a v-if="!overflow.length" class="tb-ic" :title="sheetName" @click="sheet = true"><ic :n="sheetLines.length ? 'menu' : 'user'"></ic></a>
        <div class="tb-sub" v-if="role === 'tech' || role === 'sub_safety'">{{ store.me.user.name }} · {{ store.me.user.company || '本单位' }} · {{ role === 'tech' ? (store.me.user.wbs_scope || '全部工点') : '只看本单位' }}</div></div>
      <div class="askrow" v-if="showAsk" ref="askRow"><ask-bar v-if="!desk" v-show="!compactAsk || mobileAsk"></ask-bar><ext-slot name="askbar"></ext-slot></div>
      <div class="askrow" v-else-if="askAction"><ext-slot name="askbar"></ext-slot></div>
      <div class="hubbar" ref="pageTabs" v-if="hubPages.length > 1" :class="{'tab-open':tabsOpen, 'tab-many': hubPages.length > 3}" @keydown.esc="tabsOpen=false"><a v-for="p in hubPages" :key="p.k" :class="{on: curPage && curPage.k === p.k}" role="button" tabindex="0" @keydown.enter.prevent="goPage(p)" @click="goPage(p)" :aria-current="curPage?.k === p.k ? 'page' : null"><ic :n="p.icon"></ic>{{ p.label }}</a>
        <button v-if="!desk && hubPages.length > 3" type="button" class="tab-unfold" :aria-expanded="tabsOpen" :aria-label="(tabsOpen ? '收起' : '展开') + curLine.name + '全部页面'" @click="toggleTabs"><ic n="chevron-down"></ic></button></div>
      <main :data-page="curPage?.k || r.name" :aria-label="curPage?.label || curLine?.name" :class="['main', r.name === 'cockpit' ? 'wide' : '']" :key="routeKey">
        <button v-if="store.fromPage" class="flow-back" type="button" @click="returnToList"><ic n="chevron"></ic>返回{{ store.fromPage }}</button>
        <div class="page-err" v-if="page.err"><load-state compact :error="page.err" @retry="retryPage"></load-state></div>
        <ext-slot :name="'top:' + r.name" v-if="!outOfScope"></ext-slot>
        <empty-state v-if="outOfScope" title="不在项目经理的查看范围" :reason="outReason" :action="{ label: '回首页', route: homeRoute }"></empty-state>
        <circle-feed v-else-if="r.name === 'circle'"></circle-feed>
        <safe-home v-else-if="r.name === 'shome'"></safe-home>
        <ledger-page v-else-if="r.name === 'ledger'"></ledger-page>
        <eng-home v-else-if="r.name === 'eng'"></eng-home>
        <safety-dash v-else-if="r.name === 'sdash'"></safety-dash>
        <sys-home v-else-if="r.name === 'sysh'"></sys-home>
        <users-page v-else-if="r.name === 'users'"></users-page>
        <audit-page v-else-if="r.name === 'audit'"></audit-page>
        <tech-home v-else-if="r.name === 'home' || r.name === 'snap'"></tech-home>
        <report-hub v-else-if="r.name === 'rpt' || isRpt"></report-hub>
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
        <ext-slot :name="'bottom:' + r.name" v-if="!outOfScope"></ext-slot>
        <!-- 页脚说明行已撤（RJ 10-10）：仿真标记在顶栏项目名旁，AI 与口径说明并进页头或顶栏的“?”，模型状态只给系统管理员看（顶栏） -->
      </main></div>
    <zb-drawer v-if="findingTask" title="找功能" @close="findingTask = false">
      <div class="task-query"><input type="search" class="in" ref="query" placeholder="输入功能或业务名称" aria-label="查找本岗位功能" v-model.trim="keyword" @keydown.enter.prevent="!$event.isComposing && matches.length === 1 && pickTask(matches[0])">
      <div class="tiny muted" role="status">{{ roleName }} · {{ matches.length }} 个入口</div></div>
      <template v-for="(t,i) in matches" :key="t.group + t.label">
        <h3 class="task-group" v-if="!keyword && (!i || matches[i-1].group !== t.group)">{{ t.group }}</h3>
        <button type="button" class="task-result" @click="pickTask(t)">
        <ic :n="t.icon"></ic><b>{{ t.label }}</b><small v-if="keyword && t.label !== t.group">{{ t.group }}</small><ic n="chevron"></ic></button></template>
      <p class="small muted" v-if="!matches.length">本岗位没有匹配的入口。可缩短关键词或<button type="button" class="zb-link" @click="keyword = ''">查看全部</button></p>
    </zb-drawer>
    <nav class="tabbar"><a v-for="l in tabLines" :key="l.k" :class="{on: isOnLine(l)}" role="button" tabindex="0" @keydown.enter.prevent="enterLine(l)" @click="enterLine(l)"><span class="i"><ic :n="l.icon"></ic></span>{{ l.name }}</a>
      <a v-if="overflow.length" :class="{on: overflow.some(isOnLine)}" @click="sheet = true"><span class="i"><ic n="menu"></ic></span>更多</a></nav>
    <div class="sheet-bg" v-if="sheet" @click.self="sheet = false"><div class="sheet"><div class="row between"><b>{{ sheetName }}</b><a class="small" @click="sheet = false">关闭</a></div>
      <div class="sh-line" v-if="store.me.project">
        <select v-if="store.me.projects.length > 1" class="in" aria-label="切换项目" :value="store.me.project.id" @change="switchProject($event.target.value)"><option v-for="p in store.me.projects" :key="p.id" :value="p.id">{{ p.name }}</option></select>
        <b v-else>{{ store.me.project.name }}</b></div>
      <div class="sh-line small muted">{{ store.me.user.name }} · {{ roleName }}<span v-if="store.me.user.company"> · {{ store.me.user.company }}</span></div>
      <div class="sh-line" v-for="l in sheetLines" :key="l.k"><div class="sh-t" v-if="l.pages.length > 1 || l.pages[0].label !== l.name"><ic :n="l.icon"></ic>{{ l.name }}</div>
        <div class="sh-pages"><a v-for="p in l.pages" :key="p.k" :class="{on: curPage && curPage.k === p.k}" role="button" tabindex="0" @keydown.enter.prevent="goPage(p)" @click="goPage(p)"><ic :n="p.icon"></ic>{{ p.label }}<span class="badge-dot" v-if="p.k === 'notices' && store.me.unread">{{ store.me.unread }}</span></a></div></div>
      <div class="sh-line row" style="gap:18px"><a class="small muted" @click="openPw">修改密码</a><a class="small muted" @click="logout">退出登录</a></div></div></div>
    <work-edit v-if="pw" title="修改密码" ok="确认修改" subtitle="保存后，请在其他设备重新登录" :ready="!!pw.old && pw.new.length>=6" :error="pw.error" :busy="pw.busy" @save="savePw" @changed="pw.error=''" @close="pw=null">
      <div class="field"><label class="f">原密码</label><input required class="in" type="password" v-model="pw.old" autocomplete="current-password"></div>
      <div class="field"><label class="f">新密码</label><input required class="in" type="password" v-model="pw.new" minlength="6" placeholder="至少 6 位" autocomplete="new-password">
      <small class="edit-sub" v-if="pw.new.length>0 && pw.new.length<6">还需输入 {{6-pw.new.length}} 位</small></div>
    </work-edit>
  </div>
  <div v-if="store.toast" :role="store.toast.err ? 'alert' : 'status'" :class="['toast', store.toast.err ? 'err' : '']">{{ store.toast.msg }}</div>
  <work-decision v-if="store.decision" :task="store.decision"></work-decision>
  <evidence-viewer v-if="store.viewer" :source="store.viewer"></evidence-viewer>
  <watermark-camera v-if="store.cam && store.cam.mode !== 'sheet'"></watermark-camera><watermark-sheet v-if="store.cam && store.cam.mode === 'sheet'"></watermark-sheet><ext-slot name="global"></ext-slot></div>`,
  data: () => ({ store, mobileAsk:false, tabsOpen:false, expanded:"", findingTask: false, keyword: "", sheet: false, pw: null, page: PAGE, meMenu: false, desk: window.matchMedia("(min-width: 861px)").matches, sideMini: sideMiniSaved() }),
  // 电脑端统一输入框放在顶栏中间（09_V8），手机端仍在顶栏下面一行；同一时刻只渲染一个，输入状态不分叉
  mounted() { this.mqDesk = window.matchMedia("(min-width: 861px)"); this.onDesk = (e) => { this.desk = e.matches; }; this.mqDesk.addEventListener("change", this.onDesk);
    this.shortcuts = (e) => {
      if (!store.me || this.r.name === "login" || e.defaultPrevented || e.isComposing || e.altKey || e.shiftKey || e.repeat) return;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k" && !document.querySelector('[role="dialog"], .modal, .sheet-bg, .mask')) {
        e.preventDefault(); this.openFinder();
      }
    };
    window.addEventListener("keydown", this.shortcuts);
  },
  unmounted() { window.removeEventListener("keydown", this.shortcuts); this.mqDesk.removeEventListener("change", this.onDesk); },
  computed: {
    r() { return store.route; },
    extView() { return EXT.routes[store.route.name]; },
    role() { return store.me ? store.me.user.role : ""; },  // 退出登录瞬间 store.me 为空，根组件仍会重算一次
    featKey() { return JSON.stringify(store.me && store.me.project ? store.me.project.features : null); },
    // 当前页（取岗位的页面，不看开关）与导航：当前页所属能力即使被隐藏也留在页签里，不让界面跳走
    curPage() { return navMatch(this.role, store.route.name, store.route.params, { findingAgent: store.findingAgent }); },
    nav() { void this.featKey; return buildNav(this.role, (store.me && store.me.project && store.me.project.features) || {}, this.curPage ? this.curPage.k : ""); },
    matches() {
      const q = this.keyword.toLowerCase(), links = taskLinks(this.nav, this.role);
      if (!q) return links;
      const words = q.split(/\s+/);
      // 例如“产值”也是上级栏目名的一部分。功能名优先，其次为别名，最后才是栏目。
      const rank = (t) => {
        const label = [t.label, window.zbI18n?.tr(t.label)].join(" ").toLowerCase();
        const alias = t.words.toLowerCase(), group = t.group.toLowerCase();
        if (t.label.toLowerCase() === q) return 0;
        return words.reduce((n,w) => n + (label.includes(w) ? 1 : alias.includes(w) ? 2 : group.includes(w) ? 3 : Infinity), 0);
      };
      return links.map(t => ({t, score:rank(t)})).filter(x => Number.isFinite(x.score)).sort((a,b) => a.score - b.score).map(x => x.t);
    },
    curLine() { const p = this.curPage; return p ? [...this.nav.top, ...this.nav.bottom].find((l) => l.pages.some((x) => x.k === p.k)) || null : null; },
    hubPages() { return this.curLine ? this.curLine.pages : []; },
    // 手机底栏：业务线 ≤5 条全部放；超过则前 4 条 + “更多”。顶栏菜单里放底部功能与溢出的业务线
    tabLines() { const t = this.nav.top; return t.length > 5 ? t.slice(0, 4) : t; },
    overflow() { const t = this.nav.top; return t.length > 5 ? t.slice(4) : []; },
    sideBottom() { return this.nav.bottom.filter(l => l.k !== "msg"); },
    sheetLines() { return [...this.overflow, ...this.sideBottom]; },
    // 一线岗位（技术员、安全员）的菜单里只有修改密码与退出登录：叫“我的”，不叫“全部功能”（U-09）
    sheetName() { return this.sheetLines.length ? "全部功能" : "我的"; },
    routeKey() { return store.route.name + JSON.stringify(store.route.params) + (PAGE.n ? "#" + PAGE.n : ""); },   // PAGE.n：出错后“重试”重新打开本页
    outOfScope() { return pmOutOfScope(this.role, this.r.name); },
    isRpt() { return isRptRoute(this.role, this.r); },
    outReason() { return pmOutReason(this.r.name); },
    homeRoute() { return homeOf(); },
    logView() { return isTech() ? "tech-log" : "log-editor"; },
    roleName() { return store.me.user.role_name || store.me.user.role; },
    sim() { return isSim(); },
    // 没有页头的页面（各岗位首页等）的 <ai-note> 说明：放在顶栏一个“?”里，不占正文行高
    orphanNote() { const d = typeof demoDay === "function" ? demoDay() : null; return d && d.heads.length ? "" : PAGE_NOTE.list.map((x) => x.text).filter(Boolean).join(" "); },
    today() { const t = store.me && store.me.today; const d = t ? new Date(t + "T00:00:00") : new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")} 周${"日一二三四五六"[d.getDay()]}`; },
    // 问工笔对话页自带输入框，顶部不再重复放一个
    compactAsk() { return !this.desk && this.showAsk && this.curLine?.k !== "desk"; },
    showAsk() { return !isSubOrg() && this.role !== "admin" && !(this.r.name === "agents" && this.r.params.tab !== "metrics"); },
    askAction() { return this.r.name === "agents" && AI_INPUT.req && AI_INPUT.commander(); },
  },
  watch: { curPage(p) { if (p) lsSet(this.lineKey(p.line), p.k); }, "store.route"(r) {
    this.tabsOpen = false; this.mobileAsk = false; this.sheet = false; this.expanded = ""; this.findingTask = false; this.meMenu = false;
    if (r.name !== "login") window.scrollTo(0, 0);
    this.$nextTick(this.centerTab);
  } },
  methods: {
    centerTab() {
      const bar = this.$refs.pageTabs, tab = bar?.querySelector("a.on");
      if (tab) bar.scrollLeft += tab.getBoundingClientRect().left - bar.getBoundingClientRect().left - (bar.clientWidth - tab.offsetWidth)/2;
    },
    toggleTabs() {
      this.tabsOpen = !this.tabsOpen;
      if (!this.tabsOpen) this.$nextTick(this.centerTab);
    },
    toggleAsk() {
      this.mobileAsk = !this.mobileAsk;
      if (this.mobileAsk) this.$nextTick(() => this.$refs.askRow?.querySelector(".ask-in")?.focus());
    },
    // 电脑端侧栏可收起成图标栏（RJ 10-11），记在本机浏览器里，下次打开保持；收起后各页重新铺满
    openFinder() { this.keyword = ""; this.findingTask = true; this.$nextTick(() => this.$nextTick(() => this.$refs.query?.focus())); },
    pickTask(t) {
      this.findingTask = false;
      this.goPage(t);
      window.scrollTo(0,0);
    },
    togSide() { this.sideMini = !this.sideMini; try { localStorage.setItem("zb-side-mini", this.sideMini ? "1" : ""); } catch (_) { /* 无痕模式：只本次有效 */ }
      if (typeof fitSchedule === "function") setTimeout(fitSchedule, 220); },
    go,
    retryPage() { PAGE.err = null; PAGE.n++; },
    isOnLine(l) { return !!this.curLine && this.curLine.k === l.k; },
    returnToList() { history.back(); },
    lineKey(line) { return ["zb_line", store.me?.user?.id, store.me?.project?.id, this.role, line].join("_"); },
    goPage(p) { if (this.tabsOpen) this.toggleTabs(); this.sheet = false; this.expanded = ""; go(p.route, p.params || {}, true); },
    // 点一级菜单：进入该业务线上次停留的页面，没有则第一个页面
    enterLine(l) { if (l.k === "desk") return this.goPage(l.pages[0]); const preferred = l.k === "site" ? {sub_safety:"ledger", safety_sup:"safety", eng_sup:"quality"}[this.role] : null; const last = lsGet(this.lineKey(l.k), preferred); this.goPage(l.pages.find((p) => p.k === last) || l.pages[0]); },
    // 修改密码就地弹窗（侧栏底部与手机顶栏菜单共用），不再进设置页
    openPw() { this.sheet = false; this.pw = { old: "", new: "", busy: false }; },
    async savePw() {
      const f = this.pw; if (!f || f.busy) return;
      if (!f.old) return toast("请输入原密码", true);
      if ((f.new || "").length < 6) return toast("新密码至少 6 位", true);
      f.busy = true;
      try { await PUT("/api/me/password", { old: f.old, new: f.new }); this.pw = null; toast("密码已修改"); }
      catch (e) { f.error=e.message; f.busy = false; }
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
  app.config.globalProperties.recordText = recordText;
  if (window.zbFlow) window.zbFlow.install(app);
  installErrorHandling(app);
  app.component("work-edit", WorkEdit);
  app.component("work-decision", WorkDecision);
app.component("evidence-viewer", EvidenceViewer);
app.component("load-state", LoadState);
  app.component("template-editor", TemplateEditor);
  app.component("ic", Ic);
  app.component("kpi10", Kpi10);   // 周报十项指标（mgr.js），产值页与周报视图共用
  app.component("page-head", PageHead);
  app.component("field-review", FieldReview);
  app.component("field-evidence", FieldEvidence);
app.component("field-dossier", FieldDossier);
  app.component("field-queue", FieldQueue);
  app.component("field-incoming", FieldIncoming);
  app.component("ev-photo", EvPhoto);   // 现场证据照片：4:3 完整显示、缺文件占位、点开原图（x_ui.js）
  app.component("help-tip", HelpTip);
  app.component("empty-state", EmptyState);
  app.component("ai-note", AiNote);
  app.component("sim-badge", SimBadge);
  app.component("trust-tag", TrustTag);
  app.component("act-name", ActName);
  app.component("trust-split", TrustSplit);
  app.component("log-progress-trust", LogProgressTrust);
  app.component("zb-drawer", ZbDrawer);   // 全站一屏化共享件（x_ui.js）：抽屉、正文截断、前 N 条 + 查看全部、面板内滚动
  app.component("zb-clamp", ZbClamp);
  app.component("zb-more", ZbMore);
  app.component("zb-paged", ZbPaged);
  app.directive("fit", FitDirective);
  app.mount("#app");
})();
