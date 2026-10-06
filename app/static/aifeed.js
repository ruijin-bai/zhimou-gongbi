/* AI 产出流：各岗位首页顶部——AI 今天替你做了什么 + 要你确认的事（每条带依据与确认/驳回）。 */

/* 来历：一条 AI 产出怎么来的——依据、哪次 AI 运行、谁在何时处理。全部取自已有记录，缺的环节写“无记录”。 */
const AiTrace = {
  props: ["t", "err"],
  template: `<div class="ai-trace tiny" role="region" aria-label="AI 产出来历">
    <div class="muted" v-if="err">{{ err }}</div><div class="muted" v-else-if="!t">加载中…</div>
    <template v-else>
      <div class="row wrap"><span class="chip">{{ t.detector }}</span><span class="chip" :class="{blue: t.run && !t.run.mock}" v-if="t.run">{{ t.run.mock ? '离线模拟（非真实模型）' : t.run.model }}</span><span class="muted" v-else>无 AI 运行记录</span></div>
      <div class="muted" v-if="t.run">{{ t.run.agent || t.run.kind }} · 提示词 {{ t.run.prompt_version }} · {{ t.run.latency_ms != null ? t.run.latency_ms + ' ms · ' : '' }}{{ fmtDT(t.run.at) }}<template v-if="!t.run.ok"> · 本次调用失败</template></div>
      <div class="mt"><b>依据</b></div>
      <ul class="tr-basis"><li v-for="(b, n) in t.basis" :key="n">{{ b }}</li></ul>
      <div class="mt"><b>处理过程</b><span class="muted">（当前：{{ t.status_name }}）</span></div>
      <ol class="tr-steps"><li v-for="(s, n) in t.steps" :key="n"><span class="muted">{{ s.at ? fmtDT(s.at) : '—' }}</span> {{ s.who }}<template v-if="s.role_name && s.role_name !== s.who">（{{ s.role_name }}）</template>：{{ s.what }}<template v-if="s.note"> —— {{ s.note }}</template></li></ol>
      <div class="muted" v-if="!t.human">尚无人工确认或驳回记录。</div>
    </template></div>`,
  methods: { fmtDT },
};

/* 岗位首页的一条 AI 流，自上而下：简报（头条）→ 待确认/待拍板 → AI 提醒流 → 智能体今日处理（底部一行）。
   - 简报取今日简报（≤5 条）；
   - 待确认：AI 起草 + 依据，由责任人采纳/驳回（来历可展开）；
   - AI 提醒流：各扩展模块通过 EXT.feed(首页, provider) 提供统一格式条目 {agent, level, title, basis, actions, at}，在这里合并排序；
   - 没有内容的块整块不显示（不占位）。 */
const AiFeed = {
  props: { home: { type: String, default: "" } },
  template: `<div class="ai-feed mb">
  <div class="ai-box af-brief" v-if="brief || briefLoaded">
    <div class="row between wrap"><span class="hd"><ic n="compass"></ic>简报 · 今日要点<span class="muted tiny" v-if="brief && brief.created_at"> {{ fmtDT(brief.created_at) }}</span></span>
      <button class="btn ghost sm" :disabled="briefing" @click="makeBrief">{{ briefing ? '生成中' : (brief ? '刷新' : '生成今日简报') }}</button></div>
    <template v-if="brief"><b>{{ brief.headline }}</b>
      <div class="brief-item" v-for="(it, i) in (brief.items || []).slice(0, 5)" :key="i"><span :class="['lv-dot', it.level]"></span>
        <div class="grow small"><b>[{{ it.area }}] {{ it.title }}</b> {{ it.detail }} <span class="muted">→ {{ it.action }}</span></div></div></template></div>

  <div class="card mt" v-if="d && d.todo.length"><div class="row between"><h2>待确认事项<span class="muted small">{{ d.todo.length }}</span></h2><span class="tiny muted">AI 起草并附依据，由责任人决定；驳回须填写原因。</span></div>
    <div class="queue-item feed-item" v-for="i in d.todo" :key="i.type + i.id">
      <span :class="['lv-dot', i.level]"></span>
      <div class="grow"><div class="small"><span class="chip">{{ i.agent }}</span> <b>{{ i.title }}</b></div>
        <div class="tiny muted" v-if="i.detail">依据：{{ i.detail }}</div>
        <div class="tiny" v-if="i.suggest">AI 建议：{{ i.suggest }}</div>
        <div class="row wrap mt">
          <template v-if="i.type === 'alert' && can('progress_ops')"><button class="btn primary sm" :disabled="busy" @click="alertDo(i, 'confirmed')">采纳预警</button><button class="btn sm" :disabled="busy" @click="alertDo(i, 'false_alarm')">误报</button></template>
          <template v-else-if="i.type === 'finding' && i.status === 'rectifying' && canFinding(i)"><button class="btn primary sm" :disabled="busy" @click="findDo(i, 'resolved')">确认闭环</button><button class="btn sm" :disabled="busy" @click="findDo(i, 'open')">退回重改</button></template>
          <template v-else-if="i.type === 'finding' && canFinding(i)"><button class="btn sm" :disabled="busy" @click="findDo(i, 'dismissed')">驳回</button></template>
          <button class="btn sm" @click="open(i.link)">查看处置</button>
          <button class="btn ghost sm" :aria-expanded="isOpen(i)" @click="toggle(i)">{{ isOpen(i) ? '收起来历' : '来历' }}</button></div>
        <ai-trace v-if="isOpen(i)" :t="traces[key(i)]" :err="errs[key(i)]"></ai-trace></div></div></div>

  <div class="card mt af-stream" v-if="items.length"><div class="row between"><h2><ic n="bell"></ic>AI 提醒<span class="muted small">{{ items.length }}</span></h2><span class="tiny muted">按紧急程度排序；依据来自系统记录。</span></div>
    <div class="queue-item feed-item" v-for="(it, n) in shownItems" :key="n + it.title">
      <span :class="['lv-dot', it.level]"></span>
      <div class="grow"><div class="small"><span class="chip">{{ it.agent }}</span> <b>{{ it.title }}</b><span class="tiny muted" v-if="it.at"> · {{ fmtDT(it.at) }}</span></div>
        <div class="tiny muted" v-if="it.basis">依据：{{ it.basis }}</div>
        <div class="row wrap mt" v-if="it.actions && it.actions.length"><button v-for="(a, m) in it.actions" :key="m" :class="['btn', 'sm', m === 0 ? '' : 'ghost']" :disabled="busy" @click="act(a)">{{ a.label }}</button></div></div></div>
    <div class="row mt" v-if="items.length > LIMIT"><a class="small" @click="all = !all">{{ all ? '收起' : '展开全部 ' + items.length + ' 条' }}</a></div></div>

  <div class="af-did tiny muted row wrap" v-if="d">
    <span class="hd" v-if="d.did.length"><ic n="bot"></ic>智能体今日处理</span>
    <span class="did" v-for="a in d.did" :key="a.key" :title="a.did">{{ a.name.replace('Agent', '') }} · {{ a.did }} {{ a.ok }} 次<template v-if="a.runs > a.ok">（失败 {{ a.runs - a.ok }}）</template></span>
    <a class="small" @click="go('agents')">智能体与成效 →</a></div></div>`,
  components: { AiTrace },
  data: () => ({ d: null, brief: null, briefLoaded: false, briefing: false, items: [], all: false, busy: false, opened: {}, traces: {}, errs: {}, LIMIT: 5 }),
  computed: { shownItems() { return this.all ? this.items : this.items.slice(0, this.LIMIT); } },
  mounted() { this.load(); },
  methods: {
    go, can, fmtDT,
    key(i) { return i.type + ":" + i.id; },
    isOpen(i) { return !!this.opened[this.key(i)]; },
    async toggle(i) {
      const k = this.key(i);
      this.opened = { ...this.opened, [k]: !this.opened[k] };
      if (!this.opened[k] || this.traces[k]) return;
      try { this.traces = { ...this.traces, [k]: await GET(`/api/ai/trace?type=${i.type}&id=${i.id}`) }; }
      catch (e) { this.errs = { ...this.errs, [k]: e.message }; }
    },
    // 三块各自加载，互不等待：哪块先到先显示
    load() { this.loadFeed(); this.loadBrief(); this.loadItems(); },
    async loadFeed() { try { this.d = await GET("/api/ai/feed"); } catch (_) { this.d = null; } this.traces = {}; this.errs = {}; },
    async loadBrief() { try { this.brief = (await GET("/api/cockpit")).brief; } catch (_) { this.brief = null; } this.briefLoaded = true; },
    async loadItems() { this.items = await EXT.collect(this.home); },
    async makeBrief() { this.briefing = true; try { this.brief = await POST("/api/brief"); } catch (e) { toast(e.message, true); } finally { this.briefing = false; } },
    open(link) { const [n, qs] = link.split("?"); const [, id] = (qs || "").split("="); go(n, id ? { id } : {}); },
    canFinding(i) { return can(i.agent_key === "safety" ? "site_safety" : "site_quality"); },
    // 提醒流条目的动作：直达目标页，或就地调用接口完成后刷新本流
    async act(a) {
      if (a.route) return go(a.route, a.params || {});
      if (!a.api || (a.confirm && !confirm(a.confirm))) return;
      this.busy = true;
      try {
        const r = await api(a.api.method || "POST", a.api.url, a.api.body);
        if (r && r.ok === false) toast("未成功：" + (r.error || "请稍后重试"), true); else toast(a.done || "已完成");
        await this.loadItems();
      } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
    async run(fn, msg) {
      this.busy = true;
      try { await fn(); toast(msg); await this.load(); } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
    async alertDo(i, status) {
      let note = "";
      if (status === "false_alarm") { note = prompt("误报原因：") || ""; if (!note.trim()) return; }
      await this.run(() => POST(`/api/alerts/${i.id}/feedback`, { status, note }), status === "confirmed" ? "已采纳" : "已标记误报");
    },
    async findDo(i, status) {
      let note = "";
      if (status === "dismissed") { note = prompt("驳回原因：") || ""; if (!note.trim()) return; }
      await this.run(() => POST(`/api/findings/${i.id}/status`, { status, note }), status === "resolved" ? "已闭环" : status === "open" ? "已退回" : "已驳回");
    },
  },
};

// 全站常驻“问工笔”：港湾侧岗位在任何页面顶部都能直接提问，进入问数页自动发送
// 聚焦时下拉示例问题：按岗位和项目里真实存在的数据出题（/api/ask/suggest），没有数据就不出
const AskBar = {
  template: `<div class="askbar"><div class="ask-wrap"><div class="ask-pill"><span class="ask-ic"><ic n="sparkles"></ic></span>
    <input class="ask-in" v-model="q" @keyup.enter="send" @focus="show = true" @blur="hide" @keyup.esc="show = false" placeholder="问工笔：上周关键作业滞后原因" aria-label="问工笔">
    <button class="ask-go" :disabled="!q.trim()" @click="send" aria-label="提问"><ic n="arrow-up"></ic></button></div>
    <div class="ask-sug" v-if="show && !q.trim() && items.length" role="listbox" aria-label="示例问题">
      <div class="tiny muted ask-sug-h">试试问</div>
      <button class="ask-sug-i" v-for="s in items" :key="s.q" role="option" @mousedown.prevent="pick(s.q)"><span>{{ s.q }}</span><small class="muted">{{ s.why }}</small></button></div></div></div>`,
  data: () => ({ q: "", show: false, items: [], loaded: false }),
  async mounted() {
    try { this.items = (await GET("/api/ask/suggest")).items || []; } catch (e) { this.items = []; }
    this.loaded = true;
  },
  methods: {
    hide() { setTimeout(() => { this.show = false; }, 120); },
    pick(q) { this.q = q; this.show = false; this.send(); },
    send() { const q = this.q.trim(); if (!q) return; this.q = ""; this.show = false; go("agents", { tab: "ask", q }); },
  },
};
