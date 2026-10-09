/* x_docs：工笔文书（工笔文书方案 2026-10-08，用户定名“工笔文书”）。
   - DocTypes：工笔文书页顶部的文书类型条（周报 / 月报仍走原来的周月报流程，其余类型走本文件的 GongbiPanel）；
   - GongbiPanel：同一套步骤 AI 起草 → 人工核对（数字核对标注）→ 确认（致分包文书 = 确认下发）→ 导出 Word；确认后冻结，再起草即新版本；
   - LettersPage（#/letters）：致分包文书的接收与销项：分包签收、进度类书面回复；工程主管接受或退回；
   - 系统不对外发送任何文书：通知函发出后由人在索赔证据页登记“已发出”。 */
if (typeof STEP_FLOWS !== "undefined") STEP_FLOWS.gongbi = ["AI 起草", "人工核对", "确认", "导出 Word"];
if (typeof PAGE_HEADS !== "undefined") {
  PAGE_HEADS.reports = ["工笔文书", "数字取自系统，AI 起草各类文书，人核对确认"];
  PAGE_HEADS.letters = ["致分包文书", "项目部下发的工作联系单和函件：签收、回复、销项"];
}

const GB_ESC = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const DocTypes = {
  props: { modelValue: String, types: Array },
  emits: ["update:modelValue"],
  template: `<div class="gb-types" role="tablist" v-if="groups.length"><div class="gb-grp" v-for="g in groups" :key="g.name"><span class="gb-gn">{{ g.name }}</span>
      <button v-for="t in g.items" :key="t.kind" role="tab" :aria-selected="t.kind === modelValue" :class="['gb-t', {on: t.kind === modelValue}]" @click="$emit('update:modelValue', t.kind)">
        <span>{{ t.short }}</span><small v-if="t.lang === 'en'">EN</small></button></div></div>`,
  computed: {
    groups() {
      const out = [];
      (this.types || []).forEach((t) => {
        let g = out.find((x) => x.name === t.group);
        if (!g) out.push((g = { name: t.group, items: [] }));
        g.items.push({ ...t, short: GB_SHORT[t.kind] || t.zh });
      });
      return out;
    },
  },
};
const GB_SHORT = { week: "周报", month: "月报", weekly_en: "英文周报", monthly_en: "英文月报", notice_of_claim: "索赔意向通知函", delay_brief: "延误分析简报",
  work_contact: "工作联系单", letter_to_sub: "致分包函" };

const GongbiPanel = {
  props: { kind: String, type: Object, preset: Object },
  template: `<div class="gb">
    <div class="card gb-bar"><div class="gb-intro"><b>{{ type.name }}</b><span class="chip blue" v-if="type.outward">对外</span><span class="chip" v-if="type.lang === 'en'">English</span>
        <div class="small muted">{{ type.intro }}</div></div>
      <div class="gb-make" v-if="type.can_draft">
        <label class="small" v-if="refKind === 'week' || refKind === 'month'">包含日期 <input type="date" class="in" v-model="ref"></label>
        <select class="in gb-sel" v-else v-model="ref"><option value="">{{ refHint }}</option><option v-for="o in refs" :key="o.key" :value="o.key">{{ o.label }} · {{ o.notice }}</option></select>
        <button class="btn primary ai" :disabled="busy || !ref" @click="make"><ic n="sparkles"></ic>{{ busy ? '起草中 ' + sec + 's' : 'AI 起草' }}</button></div>
      <div class="tiny muted" v-else>当前岗位只读{{ type.can_confirm ? '，可确认已起草的文书' : '' }}</div></div>
    <load-state class="mb" compact v-if="err || !loaded" :loading="!loaded" :error="err" @retry="load"></load-state>
    <div class="rp-split" v-if="items.length"><div class="card rp-list"><div v-for="d in items" :key="d.id" :class="['rp-li', {on: d.id === sel}]" role="button" tabindex="0" @click="sel = d.id" @keyup.enter="sel = d.id">
        <b>{{ d.title }}</b>
        <div class="row wrap rp-chips"><span :class="['chip', d.status === 'confirmed' ? 'green' : '']">{{ d.status === 'confirmed' ? (sub ? '已下发' : '已确认') : '草稿' }}</span><span class="chip">第 {{ d.version }} 版</span>
          <span :class="['chip', d.warnings ? 'orange' : 'green']">核对 · {{ d.warnings ? d.warnings + ' 处待核' : '通过' }}</span></div>
        <div class="tiny muted">{{ d.source === 'ai' ? 'AI 起草' : '规则版文字' }} · {{ fmtDT(d.created_at) }}</div></div></div>
      <div class="rp-detail"><gongbi-doc :id="sel" :key="sel" @changed="load"></gongbi-doc></div></div>
    <div class="card" v-else-if="loaded"><empty-state compact :reason="emptyReason"></empty-state></div></div>`,
  data: () => ({ items: [], refs: [], ref: "", busy: false, sec: 0, loaded: false, err: null, sel: null }),
  computed: {
    refKind() { return this.type.ref; },
    sub() { return this.kind === "work_contact" || this.kind === "letter_to_sub"; },
    refHint() { return { event: "选择延误事件（按通知时效排序）", source: "选择已确认的隐患、质量问题或属实预警", company: "选择分包单位与问题类别" }[this.refKind] || "选择对象"; },
    emptyReason() {
      return this.type.can_draft ? `还没有起草过${this.type.zh}。先选择${this.refKind === "week" || this.refKind === "month" ? "周期" : "对象"}，再点“AI 起草”；数字由系统填写，AI 只组织文字。`
        : `还没有${this.type.zh}。`;
    },
  },
  watch: { kind() { this.reset(); } },
  mounted() { this.reset(); },
  methods: {
    fmtDT,
    reset() {
      this.items = []; this.sel = null; this.loaded = false;
      if (this.refKind === "week" || this.refKind === "month") { const d = new Date(today()); d.setDate(d.getDate() - 1); this.ref = d.toISOString().slice(0, 10); }
      else this.ref = (this.preset && this.preset.ref) || "";
      this.load();
      if (this.type.can_draft && !["week", "month"].includes(this.refKind)) GET("/api/gongbi/refs?kind=" + this.kind).then((r) => (this.refs = r)).catch(() => (this.refs = []));
    },
    async load() {
      this.err = null;
      try {
        this.items = await GET("/api/gongbi/docs?kind=" + this.kind); this.loaded = true;
        const want = this.preset && this.preset.doc ? Number(this.preset.doc) : null;
        if (want && this.items.some((d) => d.id === want)) this.sel = want;
        else if (!this.items.some((d) => d.id === this.sel)) this.sel = this.items.length ? this.items[0].id : null;
      } catch (e) { this.err = e; }
    },
    async make() {
      this.busy = true; this.sec = 0; const t = setInterval(() => this.sec++, 1000);
      try { const d = await POST("/api/gongbi/docs", { kind: this.kind, ref: this.ref }); toast(d.note ? "已起草：" + d.note : "已起草，请人工核对"); await this.load(); this.sel = d.id; }
      catch (e) { toast(e.message, true); } finally { clearInterval(t); this.busy = false; }
    },
  },
};

const GongbiDoc = {
  props: { id: Number },
  emits: ["changed"],
  template: `<div v-if="d" class="rv rv-embed gb-doc"><page-head page="report" :title="d.title" purpose="" steps="gongbi" :current="step">
      <template #actions><a class="btn" :href="'/api/gongbi/docs/' + d.id + '/docx'"><ic n="download"></ic>导出 Word</a>
        <template v-if="d.can_edit"><button class="btn" @click="save(false)">保存</button>
          <button class="btn primary" v-if="d.can_confirm" :disabled="left > 0" :title="left > 0 ? '还有 ' + left + ' 处没核实' : null" @click="save(true)">{{ confirmLabel }}</button></template></template></page-head>
    <div class="muted small mb">第 {{ d.version }} 版<template v-if="d.revision_of">（修订自上一版）</template> · {{ d.source === 'ai' ? 'AI 起草' : '规则版文字' }}<template v-if="d.logs"> · 依据日志 {{ d.logs }} 份</template>
      <template v-if="d.period_start"> · {{ d.period_start }}<template v-if="d.period_end && d.period_end !== d.period_start"> ～ {{ d.period_end }}</template></template></div>
    <div class="banner info" v-if="d.note">{{ d.note }}</div>
    <div class="banner warn" v-if="d.notice">通知期限 <b>{{ d.notice.deadline }}</b>（知悉日 {{ d.notice.aware_date }}，{{ d.notice.days }} 天，{{ d.notice.clause }}），当前：{{ d.notice.status_name }}。
      系统不对外发送；发出后请到 <a @click="go('claims')">索赔证据</a> 登记“已发出”。是否构成索赔事件以商务和合同部门判断为准。</div>
    <div class="banner info" v-if="sub && d.letter">已下发 · {{ d.letter.status_name }}<template v-if="d.letter.acked_at"> · 签收于 {{ fmtDT(d.letter.acked_at) }}</template> · <a @click="go('letters', {id: d.letter.id})">查看签收与回复</a></div>
    <div class="banner info" v-else-if="sub && d.status !== 'confirmed'">致：{{ d.company }}。{{ kind === 'letter_to_sub' ? '项目经理确认后才算正式下发，抄送该单位全部账号' : '签发人确认后下发到分包账号的待办和消息' }}；系统不对外发送，需要纸质版请导出 Word 盖章。</div>
    <div class="banner warn" v-if="checks.length && d.status !== 'confirmed'">人工核对：以下内容未在系统事实中找到或不符合口径，请核实或改掉<template v-if="d.can_confirm">；逐条勾选“已核实”后才能确认</template>：
      <span v-for="n in checks" :key="n.field + n.number + n.issue" class="nowrap gb-ck"><b>{{ secTitle(n.field) }}「{{ n.number }}」</b><small>{{ n.issue }}</small>
        <label class="tiny" v-if="d.can_confirm"> <input type="checkbox" v-model="ok[n.field + n.number + n.issue]">已核实</label></span></div>
    <div class="card" v-for="sec in d.template.sections" :key="sec.key">
      <div class="row between"><h2>{{ sec.title }}</h2><span class="tiny muted" v-if="sec.type === 'narrative' && d.can_edit">{{ (nar[sec.key] || '').length }}/{{ sec.max_chars }}</span></div>
      <template v-if="d.can_edit"><div class="tiny muted mb">写作要求：{{ sec.instruction }}<template v-if="d.fallback.includes(sec.key)"> · <b>本栏 AI 稿数字核对未通过，已换成规则版</b></template></div>
        <textarea v-if="sec.type === 'narrative'" class="in" :rows="sec.max_chars > 400 ? 5 : 3" v-model="nar[sec.key]"></textarea>
        <textarea v-else class="in" rows="2" v-model="lists[sec.key]" placeholder="每行一条"></textarea></template>
      <template v-else><p class="rv-p" v-if="sec.type === 'narrative'" v-html="prose(sec.key, nar[sec.key])"></p>
        <ol class="rv-ol" v-else-if="listItems(sec.key).length"><li v-for="(x, i) in listItems(sec.key)" :key="i">{{ x }}</li></ol><p class="muted small" v-else>无</p></template>
      <div class="scroll-x mt" v-if="d.tables[sec.key] && d.tables[sec.key].rows.length"><table class="t"><thead><tr><th v-for="h in d.tables[sec.key].headers" :key="h">{{ h }}</th></tr></thead>
        <tbody><tr v-for="(row, i) in d.tables[sec.key].rows" :key="i"><td v-for="(c, j) in row" :key="j">{{ c }}</td></tr></tbody></table></div></div>
    <div class="tiny muted gb-foot"><help-tip caption="数字与文字从哪来" text="表格数字由系统直接填写；文字由交融大模型起草，数字逐个与系统事实核对，核对不过的栏目退回规则版文字。确认后冻结，再次起草即为新版本。"></help-tip></div></div>
    <load-state v-else loading :error="err" @retry="load"></load-state>`,
  data: () => ({ d: null, err: null, nar: {}, lists: {}, ok: {} }),
  computed: {
    kind() { return this.d.kind; },
    sub() { return this.kind === "work_contact" || this.kind === "letter_to_sub"; },
    checks() { return this.d.check || []; },
    left() { return this.d.status === "confirmed" ? 0 : this.checks.filter((n) => !this.ok[n.field + n.number + n.issue]).length; },
    step() { return this.d.status === "confirmed" ? 3 : this.checks.length ? 1 : 2; },
    confirmLabel() { return this.kind === "letter_to_sub" ? "项目经理确认下发" : this.sub ? "确认下发" : "确认"; },
  },
  mounted() { this.load(); },
  methods: {
    go, fmtDT,
    async load() { this.err = null; try { this.apply(await GET("/api/gongbi/docs/" + this.id)); } catch (e) { this.err = e; } },
    apply(d) {
      this.d = d; this.nar = {}; this.lists = {}; this.ok = {};
      d.template.sections.forEach((s) => { if (s.type === "list") this.lists[s.key] = (d.narrative[s.key] || []).join("\n"); else this.nar[s.key] = d.narrative[s.key] || ""; });
    },
    secTitle(k) { const s = this.d.template.sections.find((x) => x.key === k); return s ? s.title.replace(/^[一二三四五六七八九十\d.]+[、.]\s*/, "") : k; },
    listItems(k) { return (this.lists[k] || "").split("\n").filter((x) => x.trim()); },
    prose(key, text) {
      let h = GB_ESC(text).replace(/\n/g, "<br>");
      h = h.replace(/\[([A-Z]{1,2}\d+)\]/g, '<span class="rv-cite">$1</span>');
      for (const n of this.checks.filter((x) => x.field === key && x.number)) {
        const t = GB_ESC(n.number).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        h = h.replace(new RegExp(t), '<mark class="rv-guard" title="' + GB_ESC(n.issue) + '">$&</mark>');
      }
      return h;
    },
    async save(confirm) {
      const narrative = { ...this.nar };
      Object.entries(this.lists).forEach(([k, v]) => (narrative[k] = v.split("\n").filter((x) => x.trim())));
      if (confirm && !window.confirm(this.sub ? "确认后文书冻结，并下发到分包账号的待办和消息（系统不对外发送）。继续？" : "确认后文书冻结，不能再改；需要修改请重新起草新版本。继续？")) return;
      try { this.apply(await PUT("/api/gongbi/docs/" + this.id, { narrative, confirm })); toast(confirm ? (this.sub ? "已确认下发" : "已确认") : "已保存"); this.$emit("changed"); }
      catch (e) { toast(e.message, true); }
    },
  },
};
GongbiPanel.components = { GongbiDoc };

// ---------------------------------------------------------------------------- 致分包文书：接收与销项
const LettersPage = {
  components: { GongbiDoc },
  template: `<div class="xs"><page-head page="letters" :title="isSub ? '项目部来函' : ''"></page-head>
    <load-state class="mb" compact v-if="err || !loaded" :loading="!loaded" :error="err" @retry="load"></load-state>
    <div class="gb-letters" v-if="items.length"><div class="card rp-list"><div v-for="x in items" :key="x.id" :class="['rp-li', {on: x.id === sel}]" role="button" tabindex="0" @click="pick(x.id)" @keyup.enter="pick(x.id)">
        <b>{{ x.title }}</b><div class="row wrap rp-chips"><span :class="['chip', tone(x)]">{{ x.status_name }}</span><span class="chip">{{ x.area_name }}</span><span class="chip red" v-if="x.overdue">已超期</span></div>
        <div class="tiny muted">{{ x.company }} · 下发 {{ fmtDT(x.issued_at) }}<template v-if="x.due_date"> · 期限 {{ x.due_date }}</template></div></div></div>
      <div v-if="v" class="gb-lv">
        <div class="card gb-act"><div class="row between wrap"><div><b>{{ v.area_name }}类 · {{ v.status_name }}</b><div class="small muted">致 {{ v.company }}：{{ v.to.join('、') }}<template v-if="v.cc"> · 抄送 {{ v.cc }} 个账号</template>
              <template v-if="v.due_date"> · 期限 {{ v.due_date }}</template></div></div>
            <div class="row wrap"><button class="btn primary" v-if="v.can_ack" @click="ack">签收</button>
              <a class="btn" v-if="v.src_type === 'finding' && v.area !== 'progress'" @click="go('finding', {id: v.src_id})">去整改单上传整改照片</a></div></div>
          <div class="gb-reply" v-if="v.reply_text"><div class="small"><b>分包回复</b> · {{ fmtDT(v.reply_at) }} · 预计完成 {{ v.reply_date }}</div><p>{{ v.reply_text }}</p></div>
          <div class="banner warn" v-if="v.return_reason && v.status === 'returned'">回复被退回：{{ v.return_reason }}</div>
          <div class="gb-form" v-if="v.can_reply"><div class="small mb"><b>书面回复</b>：赶工措施及预计完成日期</div>
            <textarea class="in" rows="3" v-model.trim="reply" placeholder="例如：增加一台旋挖钻，两班作业"></textarea>
            <div class="row wrap mt"><label class="small">预计完成 <input type="date" class="in" v-model="finish"></label><button class="btn primary" :disabled="!reply || !finish" @click="send">提交回复</button></div></div>
          <div class="gb-form" v-if="v.can_review"><div class="small mb">接受回复只代表收到措施，<b>不改任何进度数据</b>；预警是否解除仍由 P6 和日志计算决定。</div>
            <div class="row wrap"><button class="btn primary" @click="review(true)">接受回复（销项）</button><input class="in" style="max-width:260px" v-model.trim="reason" placeholder="退回原因（退回时必填）"><button class="btn" :disabled="!reason" @click="review(false)">退回</button></div></div>
          <div class="tiny muted mt" v-if="v.area !== 'progress' && v.status !== 'closed'">安全、质量类按整改单的整改复核闭环，整改单闭环后本联系单自动销项。</div></div>
        <gongbi-doc :id="v.doc.id" :key="v.doc.id" v-if="!isSub"></gongbi-doc>
        <div v-else class="card gb-read"><h2>{{ v.doc.title }}</h2><div v-for="sec in v.doc.template.sections" :key="sec.key" class="gb-rs"><b>{{ sec.title }}</b>
          <p v-if="sec.type === 'narrative'">{{ v.doc.narrative[sec.key] }}</p><ol v-else><li v-for="(x, i) in v.doc.narrative[sec.key] || []" :key="i">{{ x }}</li></ol>
          <div class="scroll-x" v-if="v.doc.tables[sec.key] && v.doc.tables[sec.key].rows.length"><table class="t"><thead><tr><th v-for="h in v.doc.tables[sec.key].headers" :key="h">{{ h }}</th></tr></thead>
            <tbody><tr v-for="(row, i) in v.doc.tables[sec.key].rows" :key="i"><td v-for="(c, j) in row" :key="j">{{ c }}</td></tr></tbody></table></div></div></div></div></div>
    <div class="card" v-else-if="loaded"><empty-state compact :reason="(isSub ? '暂无项目部来函' : '暂无致分包文书') + '。项目部下发工作联系单或函件后，会出现在这里和你的待办里。'"></empty-state></div></div>`,
  data: () => ({ items: [], sel: null, v: null, loaded: false, err: null, reply: "", finish: "", reason: "" }),
  computed: { isSub() { return ["tech", "sub_safety"].includes(roleOf()); } },
  mounted() { this.load(); },
  methods: {
    go, fmtDT,
    tone(x) { return { closed: "green", replied: "blue", returned: "orange", issued: "orange" }[x.status] || ""; },
    async load() {
      this.err = null;
      try {
        this.items = await GET("/api/gongbi/letters"); this.loaded = true;
        const want = Number(store.route.params.id || 0);
        this.pick(this.items.some((x) => x.id === want) ? want : this.sel && this.items.some((x) => x.id === this.sel) ? this.sel : this.items.length ? this.items[0].id : null);
      } catch (e) { this.err = e; }
    },
    async pick(id) { this.sel = id; this.v = null; this.reply = ""; this.reason = ""; if (id) { try { this.v = await GET("/api/gongbi/letters/" + id); } catch (e) { toast(e.message, true); } } },
    async act(fn, msg) { try { this.v = await fn(); toast(msg); this.items = await GET("/api/gongbi/letters"); } catch (e) { toast(e.message, true); } },
    ack() { return this.act(() => POST(`/api/gongbi/letters/${this.sel}/ack`), "已签收"); },
    send() { return this.act(() => POST(`/api/gongbi/letters/${this.sel}/reply`, { text: this.reply, finish_date: this.finish }), "已提交回复"); },
    review(accept) { return this.act(() => POST(`/api/gongbi/letters/${this.sel}/review`, { accept, reason: this.reason }), accept ? "已接受，联系单销项" : "已退回"); },
  },
};

EXT.route("letters", LettersPage);
