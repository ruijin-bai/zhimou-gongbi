/* 各岗位首页 = 一张统一待办队列（后端 GET /api/todo 汇总，前端只负责展示与就地处理）。
   - TodoHome：电脑端岗位首页（工程主管/安全主管/项目经理）= 页头 + 概览条 + 待办表 + 右侧“需要关注”（≤3 条，来自简报Agent）+ 一行边界说明；
   - TodoMobile：手机端岗位（技术员/分包安全员）= 同一接口的卡片样式（状态标签、期限、“还缺：xxx”、一个主按钮），嵌在各自首页的固定顺序里；
   - 候选隐患是待办来源之一（唯一展示位）：展开后沿用 CandidateBox 就地【确认并派单】【修改后确认】【不采纳】，不跳页；
   - 预警采纳/误报、整改闭环/退回、催办、提醒补报、认领扫码等都就地调用既有接口，完成后条目自动消失。
   领导（只读）和系统管理员（不参与业务决策）没有“要我办”的待办，保留各自的总览页。 */

// hash 路由串（如 finding?id=3、gate?open=A1020）→ 跳转
function todoGo(route) {
  if (!route) return;
  const [name, qs] = route.split("?"), params = {};
  (qs || "").split("&").filter(Boolean).forEach((p) => { const [k, v] = p.split("="); params[k] = decodeURIComponent(v || ""); });
  go(name, params);
}
const TODO_TONE = { red: "red", orange: "orange", blue: "blue", green: "green", gray: "" };
const fmtDue = (it) => (it.due ? it.due.slice(5) : "—");

// 展开区：候选 → CandidateBox；整改待复核 → 前后照片与 AI 复核；来历 → AiTrace（表格行与卡片共用）
const TodoBody = {
  components: { CandidateBox, AiTrace },
  props: { it: Object, open: Boolean, traceOpen: Boolean, trace: Object, terr: String },
  emits: ["changed"],
  template: `<div class="todo-body">
    <candidate-box v-if="it.inline === 'candidate' && open" :f="it.finding" @changed="$emit('changed')"></candidate-box>
    <div v-if="it.inline === 'review' && open" class="pair todo-pair">
      <div><div class="tiny muted">发现时</div><img v-if="it.detail.before" :src="'/api/media/' + it.detail.before + '/thumb'" alt="发现时" @click="store.viewer = '/api/media/' + it.detail.before + '/file'"></div>
      <div><div class="tiny muted">整改后</div><img v-if="it.detail.after" :src="'/api/media/' + it.detail.after + '/thumb'" alt="整改后" @click="store.viewer = '/api/media/' + it.detail.after + '/file'"><div class="ph" v-else>无照片</div></div>
      <div class="grow small" v-if="it.detail.verify">AI 复核：<b>{{ it.detail.verify.resolved === true ? '已消除' : it.detail.verify.resolved === false ? '未消除' : '待人工' }}</b>
        <span class="muted">{{ it.detail.verify.reason }}</span><div v-if="it.detail.assignee" class="tiny muted">责任人 {{ it.detail.assignee }}</div></div></div>
    <ai-trace v-if="traceOpen" :t="trace" :err="terr"></ai-trace></div>`,
  data: () => ({ store }),
};

// 一条待办：电脑端是表格行（+展开行），手机端是卡片
const TodoItem = {
  components: { TodoBody },
  props: { it: { type: Object, required: true }, cards: Boolean, no: Number },
  emits: ["changed"],
  template: `<template v-if="cards">
    <div :class="['todo-card', it.overdue ? 'over' : '']">
      <div class="row wrap"><span :class="['chip', tone]">{{ it.status }}</span><span class="chip">{{ it.module_name }}</span><div class="grow"></div>
        <span :class="['tiny', it.overdue ? 'tc-over' : 'muted']" v-if="it.due">{{ it.overdue ? '已超期 ' : '期限 ' }}{{ it.due }}</span></div>
      <div class="row mt" style="align-items:flex-start;flex-wrap:nowrap"><img class="todo-thumb" v-if="it.thumb" :src="'/api/media/' + it.thumb + '/thumb'" alt="" @click="store.viewer = '/api/media/' + it.thumb + '/file'">
        <div class="grow"><div class="small"><b>{{ it.title }}</b></div><div class="tiny muted">{{ it.reason }}</div></div></div>
      <div class="row wrap mt todo-acts"><button class="btn primary sm" v-if="primary" :disabled="busy" @click="main">{{ busy ? '处理中' : it.action_label }}<template v-if="expandable"> {{ open ? '▴' : '▾' }}</template></button>
        <button v-for="(q, i) in it.quick" :key="i" :class="['btn', 'sm', q.primary && !primary ? 'primary' : '']" :disabled="busy" @click="runQuick(q)">{{ q.label }}</button>
        <button class="btn ghost sm" v-if="it.trace" @click="toggleTrace">{{ traceOpen ? '收起来历' : '来历' }}</button>
        <button class="btn ghost sm" v-if="it.action_route && !primary" @click="todoGo(it.action_route)">详情</button></div>
      <todo-body v-if="open || traceOpen" :it="it" :open="open" :trace-open="traceOpen" :trace="trace" :terr="terr" @changed="$emit('changed')"></todo-body></div></template>
    <template v-else>
    <tr :class="['todo-row', it.overdue ? 'over' : '']">
      <td class="tc-no">{{ no }}</td>
      <td class="tc-title"><div class="row" style="align-items:flex-start;flex-wrap:nowrap"><img class="todo-thumb sm" v-if="it.thumb" :src="'/api/media/' + it.thumb + '/thumb'" alt="" @click="store.viewer = '/api/media/' + it.thumb + '/file'">
        <b>{{ it.title }}</b></div></td>
      <td class="tc-reason small muted">{{ it.reason }}</td>
      <td><span class="chip">{{ it.module_name }}</span></td>
      <td><span :class="['chip', tone]">{{ it.status }}</span></td>
      <td :class="['tc-due', it.overdue ? 'tc-over' : '']"><template v-if="it.due">{{ it.overdue ? '已超期 ' : '' }}{{ fmtDue(it) }}</template><template v-else>—</template></td>
      <td class="tc-act"><div class="row wrap" style="gap:6px">
        <button class="btn primary sm" v-if="primary" :disabled="busy" @click="main">{{ busy ? '处理中' : it.action_label }}<template v-if="expandable"> {{ open ? '▴' : '▾' }}</template></button>
        <button v-for="(q, i) in it.quick" :key="i" :class="['btn', 'sm', q.primary && !primary ? 'primary' : '']" :disabled="busy" @click="runQuick(q)">{{ q.label }}</button>
        <button class="btn ghost sm" v-if="it.trace" @click="toggleTrace">{{ traceOpen ? '收起来历' : '来历' }}</button>
        <a class="small" v-if="it.action_route && !primary" @click="todoGo(it.action_route)">详情</a></div></td></tr>
    <tr class="todo-xr" v-if="open || traceOpen"><td></td><td colspan="6"><todo-body :it="it" :open="open" :trace-open="traceOpen" :trace="trace" :terr="terr" @changed="$emit('changed')"></todo-body></td></tr></template>`,
  data() { return { open: false, traceOpen: false, busy: false, trace: null, terr: "", store }; },
  computed: {
    tone() { return TODO_TONE[this.it.tone] || ""; },
    expandable() { return ["candidate", "review"].includes(this.it.inline); },
    // 有就地操作的条目：主按钮是“展开处理”或“拍整改照片”；没有就地操作的：主按钮直达处理页面
    primary() { return !!this.it.action_label && (["candidate", "rectify", "review"].includes(this.it.inline) || (!this.it.quick.length && !!this.it.action_route)); },
  },
  methods: {
    todoGo, fmtDue,
    main() {
      if (this.it.inline === "rectify") return this.rectify();
      if (this.expandable) { this.open = !this.open; return; }
      todoGo(this.it.action_route);
    },
    async toggleTrace() {
      this.traceOpen = !this.traceOpen;
      if (!this.traceOpen || this.trace || !this.it.trace) return;
      try { this.trace = await GET(`/api/ai/trace?type=${this.it.trace.type}&id=${this.it.trace.id}`); } catch (e) { this.terr = e.message; }
    },
    async runQuick(q) {
      let body = q.api && !Array.isArray(q.api) ? { ...(q.api.body || {}) } : undefined;
      if (q.prompt) {
        const t = prompt(q.prompt.text); if (t === null) return;
        if (q.prompt.required && !t.trim()) { toast("请填写原因", true); return; }
        body = { ...(body || {}), [q.prompt.field]: t };
      }
      if (q.confirm && !confirm(q.confirm)) return;
      this.busy = true;
      try {
        const calls = Array.isArray(q.api) ? q.api : [q.api];
        for (const a of calls) {
          const r = await api(a.method || "POST", a.url, Array.isArray(q.api) ? a.body : body);
          if (r && r.ok === false) throw new Error(r.error || "未成功，请稍后重试");
        }
        toast(q.done || "已完成"); this.$emit("changed");
      } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
    async rectify() {
      const [file] = await takePhotos({ multi: false }); if (!file) return;
      this.busy = true;
      try {
        const fd = new FormData(); fd.append("purpose", "rectify"); addPhotos(fd, [file]); const [m] = await POST("/api/media", fd);
        await POST("/api/findings/" + this.it.finding.id + "/rectify", { media_id: m.id }); toast("整改照片已提交复核"); this.$emit("changed");
      } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
  },
};

// 待办表 / 卡片：页签（全部/现场/进度/安全/质量/报表）带计数，“今日到期”“已超期”筛选，搜索；期限优先排序与超期置顶由后端完成
const TodoBoard = {
  components: { TodoItem },
  props: { d: { type: Object, required: true }, cards: Boolean },
  emits: ["changed"],
  template: `<section :class="['todo-board', cards ? 'as-cards' : '']" id="todo-board">
    <div class="todo-bar"><div class="todo-tabs" role="tablist"><button v-for="m in d.modules" :key="m.key" role="tab" :aria-selected="tab === m.key" :class="{on: tab === m.key, zero: !d.tabs[m.key]}" @click="tab = m.key">{{ m.name }}<b>{{ d.tabs[m.key] }}</b></button></div>
      <div class="todo-tools row wrap" v-if="d.items.length > 3">
        <button :class="['tfilter', {on: f === 'today'}]" @click="setFilter('today')">今日到期 {{ d.today_due }}</button>
        <button :class="['tfilter', {on: f === 'urgent'}]" @click="setFilter('urgent')">超期/高风险 {{ urgentN }}</button>
        <input class="in tsearch" v-model.trim="q" placeholder="搜索事项" aria-label="搜索待办"></div></div>
    <div class="todo-empty card" v-if="!d.items.length"><b>{{ d.empty ? d.empty.title : '暂无待办' }}</b><div class="small muted mt" v-if="d.empty">{{ d.empty.hint }}</div>
      <div class="row wrap mt" v-if="d.empty"><button v-for="(a, i) in d.empty.actions" :key="i" :class="['btn', i ? '' : 'primary']" @click="emptyGo(a)">{{ a.label }}</button></div></div>
    <div class="todo-empty card small muted" v-else-if="!rows.length">没有符合条件的事项。<a @click="reset">清除筛选</a></div>
    <div class="scroll-x" v-else-if="!cards"><table class="t todo-t"><thead><tr><th class="tc-no">序号</th><th>事项</th><th>办理原因</th><th>所属模块</th><th>状态</th><th>期限</th><th>下一步</th></tr></thead>
      <tbody><todo-item v-for="(it, n) in shown" :key="it.id" :it="it" :no="n + 1" @changed="$emit('changed')"></todo-item></tbody></table></div>
    <div v-else class="todo-cards-list"><todo-item v-for="it in shown" :key="it.id" :it="it" :cards="true" @changed="$emit('changed')"></todo-item></div>
    <div class="row mt" v-if="rows.length > LIMIT"><a class="small" @click="all = !all">{{ all ? '收起' : '显示全部 ' + rows.length + ' 项' }}</a></div></section>`,
  data: () => ({ tab: "all", f: "", q: "", all: false, LIMIT: 12 }),
  computed: {
    urgentN() { return this.d.items.filter((i) => i.overdue || i.tone === "red").length; },
    rows() {
      const q = this.q.toLowerCase();
      return this.d.items.filter((i) => (this.tab === "all" || i.module === this.tab) && (!this.f || (this.f === "today" ? i.due === this.d.day : (i.overdue || i.tone === "red")))
        && (!q || (i.title + " " + i.reason).toLowerCase().includes(q)));
    },
    shown() { return this.all ? this.rows : this.rows.slice(0, this.cards ? 8 : this.LIMIT); },
  },
  methods: {
    setFilter(f) { this.f = this.f === f ? "" : f; this.tab = "all"; },
    reset() { this.tab = "all"; this.f = ""; this.q = ""; },
    emptyGo(a) {
      if (a.route) return todoGo(a.route);
      const el = document.getElementById("todo-focus-" + a.focus);
      if (el) { el.scrollIntoView({ behavior: "smooth", block: "center" }); if (el.focus) setTimeout(() => el.focus(), 250); }
    },
  },
};

// 概览条：4 个关键数，可点击（筛选待办 / 跳转）
const TodoStrip = {
  props: { d: Object },
  emits: ["filter"],
  template: `<div class="ov-strip"><component :is="o.route || o.filter ? 'button' : 'div'" v-for="(o, i) in d.overview" :key="i" :class="['ov-stat', o.tone || '', {link: o.route || o.filter}]" @click="pick(o)">
    <div class="v">{{ o.value }}</div><div class="l">{{ o.label }}</div><div class="tiny muted" v-if="o.sub">{{ o.sub }}</div></component></div>`,
  methods: { pick(o) { if (o.route) todoGo(o.route); else if (o.filter) this.$emit("filter", o.filter); } },
};

// 需要关注：简报Agent 的前 3 条（只含进度、质量、安全）+ 催办/钉住的问数（扩展提供）+ 智能体今日处理一行
const TodoAttention = {
  props: { d: Object, home: String },
  emits: ["changed"],
  template: `<aside class="attn card"><div class="row between"><h2><ic n="compass"></ic>需要关注</h2>
      <button class="btn ghost sm" :disabled="briefing" @click="makeBrief">{{ briefing ? '生成中' : (a.missing ? '生成今日简报' : '刷新') }}</button></div>
    <template v-if="a.enabled && !a.missing"><div class="small" v-if="a.headline"><b>{{ a.headline }}</b></div>
      <div class="attn-item" v-for="(it, i) in a.items" :key="i"><span :class="['lv-dot', it.level]"></span>
        <div class="grow small"><b>[{{ it.area }}] {{ it.title }}</b> <span class="muted">{{ it.detail }}</span><div class="tiny">→ {{ it.action }}<a v-if="it.locate" class="attn-loc" @click="todoGo(it.locate)">定位</a></div></div></div>
      <div class="tiny muted" v-if="!a.items.length">简报里没有需要关注的事项。</div>
      <div class="tiny muted mt" v-if="a.at">简报生成于 {{ fmtDT(a.at) }}</div></template>
    <div class="small muted" v-else-if="a.missing">今日简报还没有生成。简报只汇总进度、质量、安全，生成后取前 3 条显示在这里。</div>
    <details class="attn-more mt" v-if="extra.length"><summary class="small">催办与钉住的问数 <span class="muted">{{ extra.length }}</span></summary>
      <div class="attn-item" v-for="(it, n) in extra" :key="n + it.title"><span :class="['lv-dot', it.level]"></span>
        <div class="grow small"><span class="chip">{{ it.agent }}</span> <b>{{ it.title }}</b><div class="tiny muted" v-if="it.basis">{{ it.basis }}</div>
          <div class="row wrap mt" v-if="it.actions && it.actions.length"><button v-for="(x, m) in it.actions" :key="m" :class="['btn', 'sm', m ? 'ghost' : '']" :disabled="busy" @click="act(x)">{{ x.label }}</button></div></div></div></details>
    <div class="attn-did tiny muted mt"><template v-if="d.did.length"><ic n="bot"></ic>智能体今日处理：<span v-for="(x, i) in d.did" :key="x.key" :title="x.did">{{ x.name }} {{ x.ok }} 次<template v-if="x.runs > x.ok">（失败 {{ x.runs - x.ok }}）</template><template v-if="i < d.did.length - 1">　</template></span>　</template>
      <a @click="go('agents')">智能体与成效 →</a></div></aside>`,
  data: () => ({ briefing: false, extra: [], busy: false }),
  computed: { a() { return this.d.attention; } },
  mounted() { this.loadExtra(); this.stop = watch(() => NUDGE.ver.n, () => this.loadExtra()); },
  unmounted() { if (this.stop) this.stop(); },
  methods: {
    go, todoGo, fmtDT,
    async loadExtra() { try { this.extra = await EXT.collect(this.home); } catch (_) { this.extra = []; } },
    async makeBrief() { this.briefing = true; try { await POST("/api/brief"); this.$emit("changed"); } catch (e) { toast(e.message, true); } finally { this.briefing = false; } },
    // 扩展提醒条目的动作：直达目标页，或就地调用接口完成后刷新
    async act(a) {
      if (a.route) return go(a.route, a.params || {});
      if (!a.api || (a.confirm && !confirm(a.confirm))) return;
      this.busy = true;
      try {
        const r = await api(a.api.method || "POST", a.api.url, a.api.body);
        if (r && r.ok === false) toast("未成功：" + (r.error || "请稍后重试"), true); else toast(a.done || "已完成");
        await this.loadExtra();
      } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
  },
};

const todoLoad = {
  async load() { try { this.d = await GET("/api/todo"); this.err = ""; } catch (e) { if (!this.d) this.err = e.message; } },
};

// 电脑端岗位首页：页头 → 概览条 → 待办表 | 需要关注 → 边界说明；home 取 EXT.feed 的首页键（work / eng / sdash）
const TodoHome = {
  components: { SimBanner, TodoBoard, TodoStrip, TodoAttention },
  props: { title: String, home: String },
  template: `<div class="todo-home" v-if="d"><sim-banner></sim-banner>
    <div class="row between wrap home-head"><div><h1>{{ title }}</h1>
      <div class="small muted">先办理待办，再关注异常<template v-if="d.p6"> · P6 数据日期 {{ d.p6.data_date }}<span class="tc-over" v-if="d.p6.stale_days > 7">（距今 {{ d.p6.stale_days }} 天，请更新后重新导入）</span></template>
        <template v-else-if="d.role !== 'safety_sup'"> · <a @click="go('progress', {tab: 'plan'})">未导入 P6 计划，去导入</a></template></div></div>
      <div class="row wrap"><slot name="actions"></slot></div></div>
    <todo-strip :d="d" @filter="f => $refs.board.setFilter(f)"></todo-strip>
    <div class="todo-layout"><todo-board ref="board" :d="d" @changed="load"></todo-board><todo-attention :d="d" :home="home" @changed="load"></todo-attention></div>
    <div class="tiny muted todo-boundary">{{ d.boundary }}</div></div><div v-else-if="err" class="empty">{{ err }}</div><div v-else class="empty">加载中</div>`,
  data: () => ({ d: null, err: "" }),
  mounted() { this.load(); this.onVis = () => { if (document.visibilityState === "visible") this.load(); }; document.addEventListener("visibilitychange", this.onVis); },
  unmounted() { document.removeEventListener("visibilitychange", this.onVis); },
  methods: { go, load: todoLoad.load },
};

// 手机端岗位：同一接口的卡片列表（技术员、分包安全员），顺序与各自首页固定顺序一致；strip=true 时带 4 个概览数
const TodoMobile = {
  components: { TodoBoard, TodoStrip },
  props: { strip: Boolean, title: { type: String, default: "我的待办" } },
  emits: ["loaded"],
  template: `<div class="todo-mobile" v-if="d"><div class="row between"><h2 class="todo-h">{{ title }}<span class="chip orange" v-if="d.total">{{ d.total }} 项</span></h2><span class="tiny tc-over" v-if="d.overdue">已超期 {{ d.overdue }} 项</span></div>
    <todo-strip v-if="strip" :d="d" @filter="f => $refs.board.setFilter(f)"></todo-strip>
    <todo-board ref="board" :d="d" :cards="true" @changed="changed"></todo-board></div>`,
  data: () => ({ d: null, err: "" }),
  mounted() { this.load(); this.onSync = () => this.load(); window.addEventListener("zb-quick-synced", this.onSync); },
  unmounted() { window.removeEventListener("zb-quick-synced", this.onSync); },
  methods: { load: todoLoad.load, changed() { this.load(); this.$emit("loaded"); } },
};
