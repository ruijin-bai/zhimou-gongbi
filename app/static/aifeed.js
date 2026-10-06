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
      if (window.innerWidth <= 760) return this.cmdr ? "问数、派单，或粘贴纪要" : "问工笔：上周滞后原因";   // 手机窄条里放不下长提示，单行显示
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
