/* AI 候选隐患的“确认/不采纳”区：安全智能体从照片识别出的隐患先是“候选·待确认”，由本单位安全员或安全主管（及项目经理）在原处决定。
   【确认并派单】一次完成确认+指派+期限；【修改后确认】可改等级/类别/描述/措施；【不采纳】必须写原因。确认前不进台账、不通知整改人。
   f：隐患（列表项或详情均可，字段 id/title/level/level_name/assignee_id/body{category,desc,measure,scene}/ref_type/ref_id）。 */
const CandidateBox = {
  props: { f: { type: Object, required: true }, thumb: { type: Boolean, default: true } },
  emits: ["changed"],
  template: `<div class="cand-box">
    <div class="row wrap" style="align-items:flex-start;flex-wrap:nowrap" v-if="thumb && f.ref_type === 'media'">
      <img class="cand-thumb" :src="'/api/media/' + f.ref_id + '/thumb'" alt="识别所依据的照片" @click="store.viewer = '/api/media/' + f.ref_id + '/file'">
      <div class="grow">
        <div class="tiny muted">AI 依据：<template v-if="b.category">{{ b.category }} · </template>{{ b.desc || f.title }}<template v-if="b.scene">（场景：{{ b.scene }}）</template></div>
        <div class="tiny" v-if="b.measure">AI 建议措施：{{ b.measure }}</div></div></div>
    <template v-else><div class="tiny muted">AI 依据：<template v-if="b.category">{{ b.category }} · </template>{{ b.desc || f.title }}<template v-if="b.scene">（场景：{{ b.scene }}）</template></div>
      <div class="tiny" v-if="b.measure">AI 建议措施：{{ b.measure }}</div></template>
    <div class="tiny muted">确认前不计入台账、不通知整改人。</div>
    <div class="tiny muted mt" v-if="!canDecide">待本单位安全员或安全主管确认。</div>
    <template v-else>
      <div class="row wrap mt" v-if="!mode">
        <button class="btn primary sm" :disabled="busy" @click="start('confirm')">确认并派单</button>
        <button class="btn sm" :disabled="busy" @click="start('edit')">修改后确认</button>
        <button class="btn sm" :disabled="busy" @click="dismiss">不采纳</button></div>
      <div class="cand-form mt" v-else>
        <div class="grid g2" v-if="mode === 'edit'">
          <label class="tiny muted">风险等级<select class="in" v-model="e.level"><option value="high">高</option><option value="medium">中</option><option value="low">低</option></select></label>
          <label class="tiny muted">类别<input class="in" v-model="e.category" maxlength="40"></label>
          <label class="tiny muted" style="grid-column:1/-1">描述<input class="in" v-model="e.desc" maxlength="200"></label>
          <label class="tiny muted" style="grid-column:1/-1">整改措施<input class="in" v-model="e.measure" maxlength="200"></label></div>
        <div class="grid g2 mt">
          <label class="tiny muted">责任人<select class="in" v-model="assignee"><option :value="0">{{ f.assignee_id ? '保持原责任人' : '暂不指派' }}</option>
            <option v-for="a in people" :key="a.id" :value="a.id">{{ a.name }}（{{ a.company }} · {{ a.role_name }}）</option></select></label>
          <label class="tiny muted">整改期限<input class="in" type="date" v-model="due" :min="today()"></label></div>
        <div class="tiny muted">期限不填则按风险等级默认（高：当天，中：2 天，低：6 天，从确认当天算起）。</div>
        <div class="row wrap mt"><button class="btn primary sm" :disabled="busy" @click="submit">{{ busy ? '提交中' : (mode === 'edit' ? '修改并确认' : '确认并派单') }}</button>
          <button class="btn ghost sm" :disabled="busy" @click="mode = ''">取消</button></div></div></template></div>`,
  data() { return { mode: "", busy: false, people: [], assignee: 0, due: "", e: {}, store }; },
  computed: {
    b() { return this.f.body || this.f; },
    canDecide() { return can("site_safety") || roleOf() === "sub_safety"; },
  },
  methods: {
    today,
    async start(mode) {
      this.mode = mode; this.e = { level: this.f.level, category: this.b.category || "", desc: this.b.desc || "", measure: this.b.measure || "" };
      try { this.people = await (CandidateBox._p || (CandidateBox._p = GET("/api/assignees"))); } catch (e) { CandidateBox._p = null; toast(e.message, true); }
    },
    async submit() {
      const body = { assignee_id: this.assignee || null, due_date: this.due || null };
      if (this.mode === "edit") for (const k of ["level", "category", "desc", "measure"]) { const o = k === "level" ? this.f.level : (this.b[k] || ""); if ((this.e[k] || "") !== o) body[k] = this.e[k]; }
      this.busy = true;
      try { await POST(`/api/findings/${this.f.id}/confirm`, body); toast(this.assignee && this.assignee !== store.me.user.id ? "已确认并派单，已通知责任人" : "已确认并派单"); this.$emit("changed"); }
      catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
    async dismiss() {
      const reason = prompt("不采纳原因（必填，用于改进安全智能体）："); if (reason === null) return;
      if (!reason.trim()) { toast("请填写不采纳原因", true); return; }
      this.busy = true;
      try { await POST(`/api/findings/${this.f.id}/dismiss`, { reason }); toast("已不采纳"); this.$emit("changed"); }
      catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
  },
};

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
      <div class="grow"><div class="small"><span class="chip">{{ i.agent }}</span><span class="chip orange" v-if="i.type === 'candidate'">候选·待确认</span> <b>{{ i.title }}</b></div>
        <div class="tiny muted" v-if="i.detail && i.type !== 'candidate'">依据：{{ i.detail }}</div>
        <div class="tiny" v-if="i.suggest && i.type !== 'candidate'">AI 建议：{{ i.suggest }}</div>
        <candidate-box v-if="i.type === 'candidate'" :f="i" @changed="load"></candidate-box>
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
  components: { AiTrace, CandidateBox },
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
      try { this.traces = { ...this.traces, [k]: await GET(`/api/ai/trace?type=${i.type === "candidate" ? "finding" : i.type}&id=${i.id}`) }; }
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

// 统一 AI 输入框：全站常驻在港湾侧岗位页面顶部，只有这一个输入入口。
//   提问/问数 → 问工笔（进入问数页自动发送，回答带出处）；指令 → x_cmd.js 的动作卡（须点“确认执行”才生效）；
//   纪要 → x_cmd.js 的纪要整理（行动项逐条确认）。意图由 /api/ai/intent 判断（规则优先，拿不准再问轻量模型），
//   仍不确定时列出可点选的意图让人选，绝不猜着执行。右侧小切换可手动指定（自动/问/指令/纪要）。
// 聚焦且为空时下拉示例问题：按岗位和项目里真实存在的数据出题（/api/ask/suggest），没有数据就不出。
// 指令/纪要的面板由 x_cmd.js 通过 EXT.slot("askbar") 渲染，经 AI_INPUT.req 接收请求。
const AI_INPUT = reactive({ req: null, seq: 0, commander: () => false });

const INTENT_HINT = { ask: "查数据、问原因，回答附出处", cmd: "生成派单/催办动作卡，确认后才执行", minutes: "整理成纪要和行动项，逐条确认后记入" };

const AskBar = {
  components: { VoiceButton },
  template: `<div class="askbar"><div class="ask-wrap"><div class="ask-pill"><span class="ask-ic"><ic n="sparkles"></ic></span>
    <textarea ref="in" class="ask-in" rows="1" v-model="q" maxlength="12000" @input="grow" @keydown.enter="onEnter" @focus="show = true" @blur="hide" @keyup.esc="esc"
      :placeholder="ph" aria-label="问工笔、下指令或记纪要"></textarea>
    <select class="ask-mode" v-if="cmdr" v-model="mode" title="输入类型：默认由 AI 判断，也可手动指定" aria-label="输入类型">
      <option value="auto">自动</option><option value="ask">问</option><option value="cmd">指令</option><option value="minutes">纪要</option></select>
    <voice-button @text="onVoice"></voice-button>
    <button class="ask-go" :disabled="!q.trim() || busy" @click="send()" aria-label="发送"><ic n="arrow-up"></ic></button></div>
    <div class="ask-sug" v-if="show && !q.trim() && items.length" role="listbox" aria-label="示例问题">
      <div class="tiny muted ask-sug-h">试试问</div>
      <button class="ask-sug-i" v-for="s in items" :key="s.q" role="option" @mousedown.prevent="pick(s.q)"><span>{{ s.q }}</span><small class="muted">{{ s.why }}</small></button></div>
    <div class="ask-sug ask-choice" v-if="choice" role="listbox" aria-label="请选择意图">
      <div class="tiny muted ask-sug-h">{{ choice.reason }}，这句话想做什么？</div>
      <button class="ask-sug-i" v-for="o in choice.options" :key="o.intent" role="option" @mousedown.prevent="send(o.intent)"><span>{{ o.label }}</span><small class="muted">{{ hint(o.intent) }}</small></button>
      <button class="ask-sug-i" @mousedown.prevent="choice = null"><span class="muted">取消，继续编辑</span></button></div></div></div>`,
  data: () => ({ q: "", show: false, items: [], loaded: false, mode: "auto", busy: false, choice: null }),
  computed: {
    cmdr() { return !!AI_INPUT.commander(); },
    ph() {
      if (!this.cmdr) return "问工笔：上周关键作业滞后原因";
      return { auto: "问数、派单催办，或粘贴会议纪要", ask: "问工笔：上周关键作业滞后原因", cmd: "指令：3#墩钢筋整改派给乙分包李工，明日下班前", minutes: "粘贴或口述例会内容，整理为纪要和行动项" }[this.mode];
    },
  },
  watch: { q() { this.choice = null; } },
  async mounted() {
    try { this.items = (await GET("/api/ask/suggest")).items || []; } catch (e) { this.items = []; }
    this.loaded = true;
  },
  methods: {
    hint: (i) => INTENT_HINT[i] || "",
    hide() { setTimeout(() => { this.show = false; }, 120); },
    esc() { this.show = false; this.choice = null; },
    grow() { const el = this.$refs.in; if (!el) return; el.style.height = "auto"; el.style.height = Math.min(el.scrollHeight, 150) + "px"; },
    pick(q) { this.q = q; this.show = false; this.send("ask"); },
    onEnter(e) { if (e.shiftKey || e.isComposing) return; e.preventDefault(); this.send(); },
    onVoice(t) { this.q = (this.q ? this.q + "\n" : "") + t; this.$nextTick(() => { this.grow(); this.send(); }); },
    async send(force) {
      const t = this.q.trim(); if (!t || this.busy) return;
      this.choice = null; this.show = false;
      let intent = force || (this.cmdr && this.mode !== "auto" ? this.mode : "");
      if (!intent) {
        if (!this.cmdr) intent = "ask";
        else {
          this.busy = true;
          try { const r = await POST("/api/ai/intent", { text: t }); if (r.confident) intent = r.intent; else { this.choice = r; return; } }
          catch (e) { toast(e.message, true); return; } finally { this.busy = false; }
        }
      }
      this.dispatch(this.cmdr ? intent : "ask", t);
    },
    dispatch(intent, t) {
      this.q = ""; this.mode = "auto"; this.$nextTick(this.grow);
      if (intent === "ask") go("agents", { tab: "ask", q: t });
      else AI_INPUT.req = { kind: intent, text: t, key: ++AI_INPUT.seq };
    },
  },
};
