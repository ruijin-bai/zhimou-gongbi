/* x_docs：工笔文书（工笔文书方案 2026-10-08，用户定名“工笔文书”）。
   - 工笔文书按用途分四个同级分区（RJ 10-10）：报表（日报、周报、月报 + 英文周报 / 月报）| 函件 | 例会 | 分析；
     GongbiHome 是一个分区的页面（页签选类型，起草与版本 + 可引用事实）；中文周报 / 月报仍走原来的周月报流程；
   - GongbiPanel：同一套步骤 AI 起草 → 人工核对（数字核对标注）→ 确认（致分包文书 = 确认下发）→ 导出 Word；确认后冻结，再起草即新版本；
   - LettersPage（#/letters）：致分包文书的接收与销项：分包签收、进度类书面回复；工程主管接受或退回；
   - 系统不对外发送任何文书：通知函发出后由人在索赔证据页登记“已发出”。 */
if (typeof STEP_FLOWS !== "undefined") STEP_FLOWS.gongbi = ["AI 起草", "人工核对", "确认", "导出 Word"];
if (typeof PAGE_HEADS !== "undefined") {
  PAGE_HEADS.letters = ["致分包文书", "项目部下发的工作联系单和函件：签收、回复、销项"];
}

const GB_ESC = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const GB_SHORT = { week: "周报", month: "月报", weekly_en: "英文周报", monthly_en: "英文月报", notice_of_claim: "索赔意向通知函", delay_brief: "延误分析简报",
  work_contact: "工作联系单", letter_to_sub: "致分包函" };

// 工笔文书按用途分四个同级分区（RJ 10-10）：报表（定期汇报）| 函件（发给具体单位）| 例会（会议闭环）| 分析（专题复盘）；每种文书只属于一个分区。
// 分区名即文书类型的 group（ai/docs_registry.py 等处的类型定义）；GB_TAB 给路由用（类型清单是异步取的，导航要同步判断）。
const GB_CATS = { en: "报表", letter: "函件", meet: "例会", ana: "分析" };
const GB_TAB = { weekly_en: "en", monthly_en: "en", notice_of_claim: "letter", work_contact: "letter", letter_to_sub: "letter", precontrol_notice: "letter", docdebt_notice: "letter",
  meeting_pack: "meet", three_week_plan: "meet", delay_brief: "ana", monthly_review: "ana" };
const gbTabOf = (kind) => GB_TAB[kind] || "";

// 一个分区的页面：页头 | 分区内的文书类型页签 | 起草与版本 + 可引用事实。
// 函件区另有“签收与回复”（工程主管、安全主管跟踪下发的致分包文书），例会区另有“行动项核对”（上次例会行动项闭环），都是本分区的同级页签，不另设入口。
// 数字只取既有接口：类型 /api/gongbi/types、各类已有份数 /api/gongbi/docs、台账数 /api/cockpit 与 /api/alerts、例会 /api/meetings/review；拿不到的块不显示，不补零。
const GongbiHome = {
  props: { cat: { type: String, default: "letter" }, start: String, only: String },   // only：报表里的英文周报 / 英文月报各占一个分页，只列这一种
  template: `<div class="gb-home rd-fx">
    <page-head v-if="cat === 'en'" page="rpt" :title="cur ? cur.zh : undefined"></page-head><page-head v-else-if="cat === 'meet'" page="gb_meet"></page-head>
    <page-head v-else-if="cat === 'ana'" page="gb_ana"></page-head><page-head v-else page="gb_letter"></page-head>
    <load-state compact v-if="err || !loaded" :loading="!loaded" :error="err" @retry="load"></load-state>
    <template v-else-if="segs.length">
      <div class="seg rpt-seg gb-seg" role="tablist" :aria-label="catName + '类型'" v-if="segs.length > 1">
        <button v-for="s in segs" :key="s.k" role="tab" :aria-selected="s.k === kind ? 'true' : 'false'" :class="{on: s.k === kind}" @click="pickSeg(s.k)">{{ s.label }}<small class="gb-en-t" v-if="s.en">EN</small><span class="zb-n" v-if="cnt[s.k]" :title="'已有 ' + cnt[s.k] + ' 份（各版本分别计）'">{{ cnt[s.k] }}</span></button></div>
      <component v-if="extra" :is="extra.comp" :embed="true" :key="extra.k"></component>
      <div class="gb-cols" v-else-if="cur">
        <div class="gb-main"><gongbi-panel :kind="kind" :type="cur" :preset="preset" :recent="recent" :key="kind + ':' + pick" @changed="loadCounts" @open="open"></gongbi-panel></div>
        <gb-side :type="cur" :rules="rules" :cat="cat"></gb-side></div></template>
    <section class="zb-card" v-else><div class="zb-empty">当前岗位没有可查看的{{ catName }}。</div></section></div>`,
  data: () => ({ types: [], rules: [], kind: "", preset: null, cnt: {}, docs: [], pick: 0, loaded: false, err: null }),
  computed: {
    catName() { return GB_CATS[this.cat] || "文书"; },
    list() { return this.types.filter((t) => !t.legacy && t.group === this.catName && (!this.only || t.kind === this.only)); },
    cur() { return this.list.find((t) => t.kind === this.kind) || null; },
    extras() {
      const role = roleOf(), out = [];
      if (this.cat === "meet" && ["manager", "eng_sup", "safety_sup"].includes(role) && can("dispatch") && featOn("cmd") && typeof window.MeetingsPage !== "undefined") out.push({ k: "_actions", label: "行动项核对", comp: window.MeetingsPage });   // RJ 10-12：放到例会底稿、三周滚动计划之后，进例会先看到有内容的底稿
      // 收发文登记（RJ 10-11）：项目收发文清单，函件分区第一个页签
      if (this.cat === "letter" && ["manager", "eng_sup", "safety_sup", "leader"].includes(role) && window.DocRegister) out.push({ k: "_register", label: "收发文登记", comp: window.DocRegister, first: true });
      if (this.cat === "letter" && ["eng_sup", "safety_sup"].includes(role)) out.push({ k: "_letters", label: "签收与回复", comp: LettersPage });
      return out;
    },
    segs() {
      const ks = this.list.map((t) => ({ k: t.kind, label: GB_SHORT[t.kind] || t.zh, en: t.lang === "en" && this.cat !== "en" }));
      return this.extras.filter((x) => x.first).concat(ks, this.extras.filter((x) => !x.first));
    },
    extra() { return this.extras.find((x) => x.k === this.kind) || null; },
    // 空态里的最近文书：只列本分区的，按起草时间取 3 份，点开直达
    recent() {
      const name = (k) => (this.list.find((t) => t.kind === k) || {}).zh || GB_SHORT[k] || k;
      return this.docs.filter((x) => gbTabOf(x.kind) === this.cat).sort((a, b) => (a.created_at < b.created_at ? 1 : -1)).slice(0, 3)
        .map((x) => ({ key: "d" + x.id, title: x.title, type: name(x.kind), ok: x.status === "confirmed", okText: ["work_contact", "letter_to_sub", "precontrol_notice", "docdebt_notice"].includes(x.kind) ? "已下发" : "已确认",
          warn: x.warnings ? `${x.warnings} 处待核` : "", at: x.created_at, kind: x.kind, doc: x.id }));
    },
  },
  mounted() {
    const p = store.route.params || {};
    if (this.cat === "meet" && (p.id || p.actions) && this.extras.some(x => x.k === "_actions")) this.kind = "_actions";
    else if (this.cat === "letter" && (p.reg || p.assigned) && this.extras.some(x => x.k === "_register")) this.kind = "_register";
    else if (p.kind && gbTabOf(p.kind) === this.cat) { this.kind = p.kind; this.preset = { ref: p.ref || "", doc: p.doc || p.id || "" }; }
    else if (this.only || this.start) this.kind = this.only || this.start;
    this.load();
  },
  methods: {
    async load() {
      this.err = null;
      try {
        const r = await GET("/api/gongbi/types"); this.types = r.types || []; this.rules = r.rules || []; this.loaded = true;
        if (!this.cur && !this.extra) { this.kind = this.segs.length ? this.segs[0].k : ""; this.preset = null; }
        this.loadCounts();
      } catch (e) { this.err = e; }
    },
    loadCounts() {
      GET("/api/gongbi/docs", { quiet: true }).then((ds) => { const c = {}; ds.forEach((d) => { c[d.kind] = (c[d.kind] || 0) + 1; }); this.cnt = c; this.docs = ds; }).catch(() => { this.cnt = {}; this.docs = []; });
    },
    pickSeg(k) { this.kind = k; this.preset = null; },
    open(x) { this.kind = x.kind; this.preset = { ref: "", doc: String(x.doc) }; this.pick++; },
  },
};

// 例会分区（#/meetings，原“例会行动项”页的地址不变）：x_cmd.js 注册路由时若有本组件就用它
const MeetHub = { components: { GongbiHome }, template: `<gongbi-home cat="meet"></gongbi-home>` };

// 右栏：可引用事实（当前台账数，不是文书里冻结的数）、例会行动项、相关资料、起草规则。链接只给本岗位能打开的页面；
// 已确认进度预警、质量/安全台账在“可引用事实”数字卡上已有入口（带筛选），相关资料不再重复列（验收 I4）
const GB_SRC = {
  period: [["预测与赶工", "progress", { tab: "forecast" }], ["质量台账", "quality"], ["安全台账", "safety"]],
  event: [["部位档案与索赔证据", "claims"], ["预测与赶工", "progress", { tab: "forecast" }]],
  sub: [["质量台账", "quality"], ["安全台账", "safety"], ["开工条件", "gate"]],
};
const GbSide = {
  props: { type: Object, rules: Array, cat: String },
  template: `<aside class="gb-side">
    <section :class="['zb-card', 'gb-facts', {shut: shut('f')}]"><div class="zb-ch" @click="tog('f')"><ic n="database"></ic><h2>可引用事实</h2><span class="grow"></span>
        <i class="zb-sys">按台账</i><span class="tiny muted" v-if="day">{{ day.slice(5) }}</span></div>
      <div class="zb-body"><div class="gb-fx" v-if="cp"><button v-for="f in facts" :key="f.k" type="button" :class="['gb-f', f.tone]" :disabled="!f.can" @click="go(f.route, f.params)">
          <span class="gb-fl">{{ f.label }}<small>{{ f.sub }}</small></span><b>{{ f.v }}</b><ic n="chevron" v-if="f.can"></ic></button></div>
        <div class="zb-empty" v-else-if="cpErr">台账数暂时取不到。</div><div class="zb-empty" v-else>读取中…</div>
        <div class="tiny muted gb-fn">当前台账数；起草时系统按所选周期或对象重新取数，冻结在文书里。<help-tip v-if="rules && rules.length" caption="起草规则" label="起草规则"><ul class="gb-rules"><li v-for="r in rules" :key="r">{{ r }}</li></ul></help-tip></div></div></section>
    <section :class="['zb-card', {shut: shut('m')}]" v-if="mt && cat !== 'meet'"><div class="zb-ch" @click="tog('m')"><ic n="users"></ic><h2>例会行动项</h2><span class="grow"></span>
        <span class="tiny muted" v-if="mt.meeting">上次 {{ mt.meeting.date.slice(5) }}</span></div>
      <div class="zb-body gb-mtl"><div class="gb-mt" v-if="mt.stats && mt.stats.total">已确认 <b>{{ mt.stats.total }}</b> 项：已完成 {{ mt.stats.done }}，未完成 {{ mt.stats.open }}<template v-if="mt.stats.overdue">，<span class="gb-red">超期 {{ mt.stats.overdue }}</span></template></div>
        <div class="gb-mt muted" v-else>{{ mt.message || '上次例会没有已确认的行动项' }}</div><a class="gb-mtgo" @click="go('meetings')">去例会核对 <ic n="chevron"></ic></a></div></section>
    <section :class="['zb-card', {shut: shut('s')}]" v-if="links.length"><div class="zb-ch" @click="tog('s')"><ic n="folder"></ic><h2>相关资料</h2><span class="grow"></span></div>
      <div class="zb-body gb-lns"><a class="gb-ln" v-for="l in links" :key="l[0]" @click="go(l[1], l[2] || {})"><ic n="file"></ic><span>{{ l[0] }}</span><ic n="chevron"></ic></a></div></section>
</aside>`,
  data: () => ({ cp: null, cpErr: false, alerts: null, mt: null, narrow: window.matchMedia("(max-width: 640px)").matches, opened: {} }),
  computed: {
    day() { return this.cp && this.cp.kpis ? this.cp.kpis.day : ""; },
    facts() {
      const k = (this.cp && this.cp.kpis) || {}, q = k.quality || {}, s = k.safety || {}, a = { red: 0, orange: 0, yellow: 0, all: 0 };
      for (const x of this.alerts || []) { a[x.level] = (a[x.level] || 0) + 1; a.all++; }
      return [
        { k: "p", label: "已确认进度预警", v: this.alerts ? a.all : "—", tone: a.red ? "red" : "", route: "progress", params: { tab: "alerts", status: "confirmed" },
          sub: this.alerts ? `其中红 ${a.red}` + (a.orange ? ` · 橙 ${a.orange}` : "") + (a.yellow ? ` · 黄 ${a.yellow}` : "") : "未取到" },
        { k: "q", label: "质量问题未闭环", v: q.open == null ? "—" : q.open, tone: q.overdue ? "red" : q.open === 0 ? "green" : "", route: "quality", params: {}, sub: q.overdue ? `超期 ${q.overdue}` : "当前台账" },
        { k: "s", label: "安全隐患未闭环", v: s.open == null ? "—" : s.open, tone: s.overdue ? "orange" : s.open === 0 ? "green" : "", route: "safety", params: {}, sub: `高风险 ${s.high || 0} · 超期 ${s.overdue || 0}` },
      ].map((f) => ({ ...f, can: this.can(f.route, f.params) }));
    },
    links() {
      const r = this.type ? this.type.ref : "", key = ["week", "month"].includes(r) ? "period" : r === "event" ? "event" : "sub";
      const out = (GB_SRC[key] || []).slice();
      if (["week", "month"].includes(r)) out.push([r === "week" ? "中文周报" : "中文月报", "rpt", { seg: r }]);
      return out.filter((l) => this.can(l[1], l[2] || {}));
    },
  },
  mounted() {
    Promise.all([GET("/api/cockpit", { quiet: true }), GET("/api/alerts?status=confirmed", { quiet: true }).catch(() => null)])
      .then(([cp, al]) => { this.cp = cp; this.alerts = al; }).catch(() => { this.cpErr = true; });
    if (["manager", "eng_sup"].includes(roleOf()) && featOn("cmd")) GET("/api/meetings/review", { quiet: true }).then((r) => { this.mt = r; }).catch(() => { this.mt = null; });
  },
  methods: {
    go,
    can(route, params = {}) { return !!navMatch(roleOf(), route, params); },
    // 手机上辅助块默认收起，点标题展开；电脑端始终展开
    shut(k) { return this.narrow && !this.opened[k]; },
    tog(k) { if (this.narrow) this.opened = { ...this.opened, [k]: !this.opened[k] }; },
  },
};

const GongbiPanel = {
  props: { kind: String, type: Object, preset: Object, recent: Array },
  emits: ["changed", "open"],
  template: `<div class="gb">
    <section class="zb-card gb-head"><div class="zb-ch"><ic n="file"></ic><h2>{{ type.zh }}</h2><span class="chip blue" v-if="type.outward">对外</span><span class="chip" v-if="type.lang === 'en'">English</span></div>
      <div class="gb-intro"><span v-if="type.lang === 'en'" class="gb-en">{{ type.name }}</span>{{ type.intro }}</div>
      <div class="gb-make" v-if="type.can_draft">
        <label class="gb-ref" v-if="refKind === 'week' || refKind === 'month'"><ic n="calendar"></ic>{{ refKind === 'week' ? '报告周' : '报告月' }}包含日期 <input type="date" class="in" v-model="ref" :disabled="busy" @input="draftErr=''"></label>
        <select class="in gb-sel" v-else v-model="ref" :disabled="busy||refBusy||!!refErr" :aria-label="refHint"><option value="">{{ refHint }}</option><option v-for="o in refs" :key="o.key" :value="o.key">{{ o.label }} · {{ o.notice }}</option></select>
        <button class="btn primary ai" :disabled="busy || refBusy || !!refErr || !ref" @click="make"><ic n="sparkles"></ic>{{ busy ? '起草中 ' + sec + 's' : 'AI 起草' }}</button></div>
      <div class="tiny muted" v-else>{{ roNote }}</div>
      <div v-if="draftErr" role="alert" class="banner warn">{{draftErr}}</div>
      <template v-if="type.can_draft && !['week','month'].includes(refKind)">
        <div class="tiny muted mt" v-if="refBusy" role="status">正在读取可引用记录…</div>
        <div class="banner warn" v-else-if="refErr" role="alert">{{refErr}} <button class="btn sm" @click="fetchRefs">重新读取对象</button></div>
        <div v-else-if="!refs.length" class="xs-result mt">{{noRefs}} <button class="btn sm" @click="fetchRefs">重新核对</button></div>
      </template></section>
    <load-state compact v-if="err || !loaded" :loading="!loaded" :error="err" @retry="load"></load-state>
    <template v-else-if="items.length">
      <section class="zb-card gb-vers"><div class="zb-ch"><ic n="clipboard"></ic><h2>{{ type.can_draft ? '已起草' : '可查看' }}</h2><span class="zb-n">{{ shown.length }}</span>
        <select v-if="months.length" v-model="month" class="in" style="width:auto;margin-left:auto" aria-label="复盘月份" @change="selectDoc(null)">
          <option value="">全部月份</option><option v-for="m in months" :key="m" :value="m">{{m}}</option>
        </select></div>
        <zb-paged :key="month" :items="shown" :size="VERS" unit="份" :fit="false"><template #default="{ item: d }"><button type="button" :class="['gb-v', {on: d.id === sel}]" :aria-current="d.id === sel ? 'true' : null" @click="selectDoc(d.id)">
          <span class="gb-vt">{{ periodTitle(d) }}</span>
          <span class="gb-vc"><span :class="['chip', d.status === 'confirmed' ? 'green' : '']">{{ d.status === 'confirmed' ? (sub ? '已下发' : '已确认') : '草稿' }}</span><span class="chip">第 {{ d.version }} 版</span>
            <span :class="['chip', d.warnings ? 'orange' : d.fallback ? '' : 'green']" :title="d.fallback ? 'AI 稿有 ' + d.fallback + ' 个栏目数字对不上，已换成规则版文字' : ''">核对 · {{ d.warnings ? d.warnings + ' 处待核' : d.fallback ? d.fallback + ' 栏换规则版' : '通过' }}</span></span>
          <span class="gb-vm">{{ d.source === 'ai' ? 'AI 起草' : '规则版文字' }} · {{ fmtDT(d.created_at) }}</span></button></template></zb-paged></section>
      <zb-drawer wide v-if="sel && reading" :title="selTitle" @close="if(!$refs.draft || $refs.draft.mayClose()) closeDoc();"><div class="gb-detail gb-read"><gongbi-doc ref="draft" @discard="reading=false" :id="sel" :key="sel" :indicators="indicators" @changed="load"></gongbi-doc></div></zb-drawer></template>
    <section class="zb-card gb-none" v-else><span class="gb-none-ic"><ic n="edit"></ic></span><b>{{ type.can_draft ? '尚未起草' : '暂无可查看的文书' }}</b><p>{{ emptyReason }}</p>
      <div class="gb-recent" v-if="recent && recent.length"><div class="gb-rh">最近文书</div>
        <button v-for="x in recent" :key="x.key" type="button" class="gb-rr" @click="$emit('open', x)"><ic n="file"></ic><span class="gb-rt"><b>{{ x.title }}</b><small>{{ x.type }} · {{ fmtDT(x.at) }}</small></span>
          <span class="gb-vc"><span :class="['chip', x.ok ? 'green' : '']">{{ x.ok ? x.okText : '草稿' }}</span><span class="chip orange" v-if="x.warn">{{ x.warn }}</span></span><ic n="chevron"></ic></button></div></section></div>`,
  // 一屏化（验收 I15）：选中的文书在右侧宽抽屉里阅读、核对、确认，不再接在列表下方把整页拉长
  data: () => ({ items: [], month:"", refs: [], refBusy:false,refErr:"",draftErr:"", ref: "", busy: false, sec: 0, loaded: false, err: null, sel: null, reading: false, VERS: 4 }),
  computed: {
    months() { return this.kind==="monthly_review" && roleOf()==="leader" ? [...new Set(this.items.map(d=>d.period_start?.slice(0,7)).filter(Boolean))].sort().reverse() : []; },
    shown() { return this.month ? this.items.filter(d=>d.period_start?.startsWith(this.month)) : this.items; },
    indicators() { return this.items.find(d=>d.id===this.sel)?.indicators; },
    selTitle() { const d = this.items.find((x) => x.id === this.sel); return d ? this.periodTitle(d) : "文书"; },
    refKind() { return this.type.ref; },
    noRefs(){
      if(this.refKind==="event")return "还没有可引用的延误事件。先到索赔证据核对施工日志中的问题记录。";
      if(this.refKind==="company")return "暂未查到可发函的分包单位。请核对近期已确认问题及责任单位。";
      if(this.refKind==="source")return "暂无可用记录。请先核对隐患、质量问题或属实预警。";
      return "暂无符合条件的记录。";
    },
    sub() { return ["work_contact","letter_to_sub","precontrol_notice","docdebt_notice"].includes(this.kind); },
    refHint() { return { event: "选择延误事件（按通知时效排序）", source: "选择已确认的隐患、质量问题或属实预警", company: "选择分包单位与问题类别" }[this.refKind] || "选择对象"; },
    roNote() {
      if (roleOf() === "leader") return "只读：只列已确认的文书。";
      return this.type.can_confirm ? "当前岗位不起草此类文书，可确认已起草的版本。" : "当前岗位只读。";
    },
    emptyReason() {
      if (!this.type.can_draft) return roleOf() === "leader" ? `还没有已确认的${this.type.zh}。` : `还没有${this.type.zh}，由负责岗位起草后在这里查看。`;
      return `先选择${this.refKind === "week" || this.refKind === "month" ? "周期" : "对象"}，再点“AI 起草”。数字由系统填写，AI 只组织文字；起草后人工核对、确认。`;
    },
  },
  mounted() { this.reset(); },
  methods: {
    fmtDT,
    periodTitle(d) { return d.kind==="monthly_review" && d.period_start ? d.period_start.slice(0,7)+" · "+d.title : d.title; },
    selectDoc(id) {
      this.sel=id; this.reading=!!id;
      if(this.months.length) {
        const url="#/reports?kind=monthly_review"+(this.month?"&month="+encodeURIComponent(this.month):"")+(id?"&doc="+id:"");
        history.replaceState(history.state,"",url);
      }
    },
    closeDoc() { if(this.months.length) this.selectDoc(null); else this.reading=false; },
    reset() {
      this.month = ""; this.items = []; this.sel = null; this.loaded = false;
      // 默认日期：英文周报报上一个完整周（取上周日）；例会底稿、三周滚动计划看本周往后，月度类取昨天
      if (this.refKind === "week" || this.refKind === "month") { const d = new Date(today()); d.setDate(d.getDate() - (this.kind === "weekly_en" ? d.getDay() || 7 : 1)); this.ref = d.toISOString().slice(0, 10); }
      else this.ref = (this.preset && this.preset.ref) || "";
      this.load();
      if (this.type.can_draft && !["week", "month"].includes(this.refKind)) this.fetchRefs();
    },
    async fetchRefs(){
      if(this.refBusy)return;
      this.refErr="";this.refBusy=true;
      try{
        this.refs=await GET("/api/gongbi/refs?kind="+this.kind);
        if(this.ref && !this.refs.some(o=>o.key===this.ref))this.ref="";
      }catch(e){this.refErr=e.message;}
      finally{this.refBusy=false;}
    },
    async load() {
      this.err = null;
      try {
        this.items = await GET("/api/gongbi/docs?kind=" + this.kind); this.loaded = true;
        const want = this.preset && this.preset.doc ? Number(this.preset.doc) : null;
        const month = store.route.params?.month;
        if(this.months.includes(month) && (!want || this.items.some(d=>d.id===want && d.period_start?.startsWith(month))))this.month=month;
        if (want && this.items.some((d) => d.id === want)) { this.sel = want; this.reading = true; }
        else if (want) { this.sel = null; this.reading = false; toast("所选文书已移除或不可见，请核对文书版本", true); }
        else if (!this.items.some((d) => d.id === this.sel)) this.sel = this.items.length ? this.items[0].id : null;
      } catch (e) { this.err = e; }
    },
    async make() {
      if(this.busy||this.refBusy||this.refErr||!this.ref)return;
      this.draftErr="";
      this.busy = true; this.sec = 0; const t = setInterval(() => this.sec++, 1000);
      try { const d = await POST("/api/gongbi/docs", { kind: this.kind, ref: this.ref }); toast(d.note ? "已起草：" + d.note : "已起草，请人工核对"); await this.load(); this.sel = d.id; this.reading = true; this.$emit("changed"); }
      catch (e) { this.draftErr=e.message; } finally { clearInterval(t); this.busy = false; }
    },
  },
};

const GongbiDoc = {
  props: { id: Number, indicators: Object },
  emits: ["changed","discard"],
  template: `<div v-if="d" class="rv rv-embed gb-doc">
    <nav class="gb-save" aria-label="文书操作">
      <template v-if="leaving">
        <b>放弃未保存的修改？</b><button class="btn" @click="abandon">放弃修改</button>
        <button class="btn primary" ref="stay" @click="leaving=false">继续编辑</button>
      </template>
      <template v-else-if="stale">
        <b>文书已更新</b>
        <button type="button" class="btn sm primary" :disabled="saving" @click="compareDraft">{{saving?'读取中…':latest?'核对差异':'读取最新稿'}}</button>
      </template>
      <template v-else>
        <a class="btn sm" v-if="!modified && !saving" :href="docxUrl" @click.prevent="downloadDoc" :aria-busy="exporting"><ic n="download"></ic>{{exporting?'导出中…':'导出 Word'}}</a>
        <span class="small muted" v-if="modified" role="status">有修改 · 保存后可导出</span>
        <span v-else-if="!d.can_edit" class="chip">{{d.status==='confirmed'?'已确认':'只读'}}</span>
        <span class="grow"></span>
        <button v-if="d.can_edit" class="btn sm" :class="{primary:modified}" @click="save(false)" :disabled="saving">{{saving?'保存中…':'保存'}}</button>
        <button v-if="d.can_edit && d.can_confirm && !modified && left" class="btn sm" @click="jumpCheck">待核实 {{left}} 处</button>
        <button v-else-if="d.can_edit && d.can_confirm && !modified" class="btn primary sm" :disabled="saving" @click="save(true)">{{confirmLabel}}</button>
      </template>
      <div class="gb-error" v-if="saveError && !leaving" role="alert">{{saveError}}</div>
    </nav>
    <section class="gb-compare" v-if="latest" ref="comparison" tabindex="-1" :inert="leaving||null">
      <h2>{{latest.can_edit?'核对两份修改':'已有确认稿'}}</h2>
      <p>{{latest.can_edit?'不同栏目会保留各自的修改。两边都改了同一栏时，请选择保留哪一份。':'文书已冻结。可先复制本地文字，再打开确认稿。'}}</p>
      <article v-for="x in changes" :key="x.key">
        <b>{{x.title}}</b>
        <div class="gb-choices">
          <label v-for="side in ['theirs','mine']" :key="side" :class="{chosen:latest.can_edit&&choices[x.key]===side}">
            <span><input v-if="latest.can_edit&&x.conflict" type="radio" :name="'cmp-'+x.key" :value="side" v-model="choices[x.key]">
              {{side==='mine'?'我的内容':'最新稿'}}<small v-if="latest.can_edit && !x.conflict && choices[x.key]===side"> · 保留</small></span>
            <span>{{x[side] || '（空）'}}</span></label>
        </div>
      </article>
      <p v-if="!changes.length">两份正文相同，请以最新状态为准。</p>
      <button type="button" class="btn primary" :disabled="latest.can_edit && changes.some(x=>!choices[x.key])" @click="mergeDraft">{{latest.can_edit?'合并到编辑区':'打开确认稿'}}</button>
      <p v-if="latest.can_edit">合并只更新编辑区。核对后再保存和确认。</p>
    </section>
    <div :inert="saving||leaving||stale||null">
    <div class="muted small mb">第 {{ d.version }} 版<template v-if="d.revision_of">（修订自上一版）</template> · {{ d.source === 'ai' ? 'AI 起草' : '规则版文字' }}<template v-if="d.logs"> · 依据日志 {{ d.logs }} 份</template>
      <template v-if="d.period_start"> · {{ d.period_start }}<template v-if="d.period_end && d.period_end !== d.period_start"> ～ {{ d.period_end }}</template></template></div>
    <section class="banner info" v-if="indicators" aria-label="复盘指标对照">
      <b>截至 {{d.period_end}} · 已确认底稿</b>
      <div v-if="indicators.values.some(Boolean)">当期闭环 {{indicators.values[0]}} 项 · 当期新增未结 {{indicators.values[1]}} 项 · 预警已处理 {{indicators.values[2]}} 条</div>
      <div v-else>本期未见可统计记录，覆盖情况待核。</div>
      <div v-for="(label,key) in {mom:'环比',yoy:'同比'}" :key="key">{{ label }}<template v-if="indicators[key]">（{{indicators[key].period}} 第 {{indicators[key].version}} 版）闭环 {{delta(indicators[key].delta[0])}} 项，新增未结 {{delta(indicators[key].delta[1])}} 项，预警处理 {{delta(indicators[key].delta[2])}} 条</template><template v-else>不可比</template></div>
      <small>仅与同口径的完整月确认稿比较数量。缺期、月中稿或无统计记录时不计算差值。</small>
    </section>
    <div class="banner info" v-if="d.note">{{ d.note }}</div>
    <div class="banner warn" v-if="d.notice">本稿通知期限 <b>{{ d.notice.deadline }}</b>（知悉日 {{ d.notice.aware_date }}，{{ d.notice.days }} 天，{{ d.notice.clause }}），起草时为{{ d.notice.status_name }}。
      系统不对外发送。<template v-if="canRegister">发出后请到 <a @click="go('claims')">索赔证据</a> 登记“已发出”。</template><template v-else>实际发出情况由项目部核实。</template>是否构成索赔事件以商务和合同部门判断为准。</div>
    <div class="banner info" v-if="sub && d.letter">已下发 · {{ d.letter.status_name }}<template v-if="d.letter.acked_at"> · 签收于 {{ fmtDT(d.letter.acked_at) }}</template><template v-if="!onLetters"> · <a @click="go('letters', {id: d.letter.id})">查看签收与回复</a></template></div>
    <div class="banner info" v-else-if="sub && d.status !== 'confirmed'">致：{{ d.company }}。{{ kind === 'letter_to_sub' ? '项目经理确认后才算正式下发，抄送该单位全部账号' : '签发人确认后下发到分包账号的待办和消息' }}；系统不对外发送，需要纸质版请导出 Word 盖章。</div>
    <div ref="issues" class="banner warn gb-issues" v-if="checks.length && d.status !== 'confirmed'">人工核对：以下内容未在系统事实中找到或不符合口径，请核实或改掉<template v-if="d.can_confirm">；逐条勾选“已核实”后才能确认</template>：
      <span v-for="n in checks" :key="n.field + n.number + n.issue" class="gb-ck"><button type="button" class="zb-link" v-if="d.can_edit" @click="section(n.field)">{{secTitle(n.field)}}{{n.number?'「'+n.number+'」':''}} <ic n="chevron"></ic></button><b v-else>{{ secTitle(n.field) }}「{{ n.number }}」</b><small>{{ n.issue }}</small>
        <label class="tiny" v-if="d.can_confirm"> <input type="checkbox" v-model="ok[n.field + n.number + n.issue]">已核实</label></span></div>
    <div class="card" v-for="sec in d.template.sections" :key="sec.key" :data-section="sec.key">
      <div class="row between"><h2>{{ sec.title }}</h2><span class="tiny muted" :class="{'gb-over':(nar[sec.key]||'').length>sec.max_chars}" v-if="sec.type === 'narrative' && d.can_edit">{{ (nar[sec.key] || '').length }}/{{ sec.max_chars }}</span></div>
      <template v-if="d.can_edit"><div class="tiny muted mb">写作要求：{{ sec.instruction }}<template v-if="d.fallback.includes(sec.key)"> · <b>本栏 AI 稿数字与系统事实对不上，已换成规则版文字</b></template></div>
        <textarea v-if="sec.type === 'narrative'" class="in" :rows="sec.max_chars > 400 ? 5 : 3" v-model="nar[sec.key]" :aria-label="sec.title" @input="saveError='';ok={}"></textarea>
        <textarea v-else class="in" rows="2" v-model="lists[sec.key]" :aria-label="sec.title" @input="saveError='';ok={}" placeholder="每行一条"></textarea>
        <div class="tiny muted" :class="{'gb-over':listItems(sec.key).length>sec.max_items}" v-if="sec.type==='list'">共 {{listItems(sec.key).length}} / {{sec.max_items}} 条</div></template>
      <template v-else><p class="rv-p" v-if="sec.type === 'narrative'" v-html="prose(sec.key, nar[sec.key])"></p>
        <ol class="rv-ol" v-else-if="listItems(sec.key).length"><li v-for="(x, i) in listItems(sec.key)" :key="i">{{ x }}</li></ol><p class="muted small" v-else>无</p></template>
      <div class="scroll-x mt" v-if="d.tables[sec.key] && d.tables[sec.key].rows.length"><zb-paged tag="table" cls="t rv-t" :items="d.tables[sec.key].rows" :size="10" :m-size="6" unit="行" :fit="false">
        <template #head><thead><tr><th v-for="h in d.tables[sec.key].headers" :key="h">{{ h }}</th></tr></thead></template>
        <template #default="{ item: row }"><tr><td v-for="(c, j) in row" :key="j" :data-l="d.tables[sec.key].headers[j]">{{ c }}</td></tr></template></zb-paged></div></div>
    <div class="tiny muted gb-foot"><help-tip caption="数字与文字从哪来" text="表格数字由系统直接填写；文字由当前大模型起草，数字逐个与系统事实核对，核对不过的栏目退回规则版文字。确认后冻结，再次起草即为新版本。"></help-tip></div></div></div>
    <load-state v-else loading :error="err" @retry="load"></load-state>`,
  data: () => ({ d: null, err: null, nar: {}, lists: {}, ok: {}, saving:false, exporting:false, leaving:false, original:"", saveError:"", stale:false,latest:null,choices:{},changes:[] }),
  computed: {
    modified(){return !!this.d?.can_edit && this.original!==JSON.stringify([this.nar,this.lists])},
    docxUrl() { return "/api/gongbi/docs/" + this.d.id + "/docx?expected_revision=" + encodeURIComponent(this.d.edit_revision); },
    kind() { return this.d.kind; },
    sub() { return ["work_contact","letter_to_sub","precontrol_notice","docdebt_notice"].includes(this.kind); },
    onLetters() { return store.route.name === "letters"; },   // 在致分包文书页里不再放指回本页的链接
    canRegister() { return ["manager","eng_sup","safety_sup"].includes(roleOf()); },
    checks() { return this.d.check || []; },
    left() { return this.d.status === "confirmed" ? 0 : this.checks.filter((n) => !this.ok[n.field + n.number + n.issue]).length; },
    step() { return this.d.status === "confirmed" ? 3 : this.checks.length ? 1 : 2; },
    confirmLabel() { return this.kind === "letter_to_sub" ? "项目经理确认下发" : this.sub ? "确认下发" : "确认"; },
  },
  mounted() {
    this.load();
    this.before=e=>{if(this.modified){e.preventDefault();e.returnValue=""}};
    window.addEventListener("beforeunload",this.before);
  },
  beforeUnmount(){window.removeEventListener("beforeunload",this.before)},
  methods: {
    go, fmtDT,
    delta(n) { return n > 0 ? "+" + n : String(n); },
    async downloadDoc() {
      if (this.modified || this.saving || this.exporting) return;
      this.exporting = true;
      this.saveError = "";
      const doc = this.d;
      try {
        const response = await GET(this.docxUrl, {raw:true, noQueue:true});
        if (!response.ok) {
          const problem = await response.json().catch(()=>({}));
          if (this.d !== doc) return;
          if (response.status === 409) this.stale = true;
          this.saveError = problem.detail || "导出失败，请核对文书和权限";
          return;
        }
        const file = await response.blob();
        if (this.d !== doc || this.modified || !this.$el?.isConnected) return;
        if (!file.size) throw new Error();
        const encoded = response.headers.get("content-disposition")?.match(/filename\*=utf-8''([^;]+)/i);
        const link = document.createElement("a");
        link.href = URL.createObjectURL(file);
        link.download = encoded ? decodeURIComponent(encoded[1]) : doc.title + ".docx";
        document.body.appendChild(link); link.click(); link.remove();
        setTimeout(()=>URL.revokeObjectURL(link.href),60000);
      } catch (_) {
        if (this.d === doc) this.saveError = "文书未下载，请检查网络后重试导出 Word。";
      } finally { this.exporting = false; }
    },
    mayClose(){
      if(this.saving)return false;
      if(!this.modified && !Object.values(this.ok).some(Boolean))return true;
      this.leaving=!this.leaving;
      if(this.leaving)this.$nextTick(()=>this.$refs.stay?.focus());
      return false;
    },
    abandon(){this.$emit("discard")},
    jumpCheck(){
      const el=this.$refs.issues?.querySelector("input:not(:checked)") || this.$refs.issues;
      el?.scrollIntoView({block:"center"});el?.focus({preventScroll:true});
    },
    section(key){
      const box=Array.from(this.$el.querySelectorAll("[data-section]")).find(a=>a.dataset.section===key)?.querySelector("textarea");
      box?.scrollIntoView({block:"center"}); box?.focus({preventScroll:true});
    },
    async load() { this.err = null; try { this.apply(await GET("/api/gongbi/docs/" + this.id)); } catch (e) { this.err = e; } },
    async compareDraft(){
      if(this.saving)return;
      if(!this.latest){
        this.saving=true;
        try{
          const latest=await GET("/api/gongbi/docs/"+this.id);
          const lines=[],choices={};
          for(const sec of this.d.template.sections){
            const k=sec.key,list=sec.type==="list",read=d=>list?(d.narrative[k]||[]).join("\n"):d.narrative[k]||"";
            const mine=(list?this.lists:this.nar)[k],base=read(this.d),theirs=read(latest);
            if(mine===theirs)continue;
            const conflict=base!==theirs&&base!==mine;
            lines.push({key:k,list,title:sec.title,mine,theirs,conflict});
            if(!conflict)choices[k]=mine===base?"theirs":"mine";
          }
          this.latest=latest;this.changes=lines;this.choices=choices;this.saveError="";
        }catch(e){this.saveError=e.message;return;}
        finally{this.saving=false;}
      }
      this.$nextTick(()=>{const el=this.$refs.comparison;el?.scrollIntoView({block:"start"});el?.focus({preventScroll:true});});
    },
    async mergeDraft(){
      const {latest,changes,choices}=this;
      if(!latest || (latest.can_edit && changes.some(x=>!choices[x.key])))return;
      if(!latest.can_edit && this.modified && await decideAt({title:"打开已确认稿？",subject:this.d.title,
        help:"本地修改将被替换。请先复制需要保留的文字。",ok:"打开确认稿",confirmOnly:true})===null)return;
      this.apply(latest);
      if(latest.can_edit)for(const x of changes)if(choices[x.key]==="mine")
        (x.list?this.lists:this.nar)[x.key]=x.mine;
      toast(this.modified?"已合并，请核对后保存":"已载入最新稿，请重新核对");
      this.$nextTick(()=>this.$el.querySelector(".gb-save")?.scrollIntoView({block:"start"}));
    },
    apply(d) {
      this.stale=false;this.latest=null;this.choices={};this.changes=[];
      this.d = d; this.nar = {}; this.lists = {}; this.ok = {};
      d.template.sections.forEach((s) => { if (s.type === "list") this.lists[s.key] = (d.narrative[s.key] || []).join("\n"); else this.nar[s.key] = d.narrative[s.key] || ""; });
      this.original=JSON.stringify([this.nar,this.lists]);this.saveError="";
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
      if(this.saving || this.stale || this.leaving || (confirm && (this.modified || this.left)))return;
      const first=this.d.template.sections.find(s=>s.type==="narrative");
      if(first && !this.nar[first.key]?.trim()){this.saveError="请填写「"+first.title+"」";this.section(first.key);return}
      const extra=this.d.template.sections.find(s=>s.type==="list"&&this.listItems(s.key).length>s.max_items);
      if(extra){this.saveError="「"+extra.title+"」最多 "+extra.max_items+" 条，请合并后再保存";this.section(extra.key);return}
      const narrative = { ...this.nar };
      Object.entries(this.lists).forEach(([k, v]) => (narrative[k] = v.split("\n").filter((x) => x.trim())));
      if(confirm && await decideAt({
        title:this.sub?"确认并下发这份文书？":"确认这份文书？",subject:this.d.title+" · 第 "+this.d.version+" 版",
        help:this.sub?"将发到"+(this.d.company||"对应分包单位")+"的系统待办和消息，不对外发送。确认后本版冻结。":"确认后本版冻结，后续修改需另起新版本。",
        confirmOnly:true,ok:this.sub?"确认下发":"确认定稿"})===null)return;
      const verified = confirm ? this.checks.filter((n) => this.ok[n.field + n.number + n.issue]).map((n) => ({ field: n.field, number: n.number, issue: n.issue })) : [];
      this.saving=true;this.saveError="";
      try { this.apply(await PUT("/api/gongbi/docs/" + this.id, { narrative, confirm, verified, expected_revision:this.d.edit_revision })); toast(confirm ? (this.sub ? "已确认下发" : "已确认") : "已保存"); this.$emit("changed"); }
      catch (e) {
        this.saveError=e.message;
        if(e.status===409){this.stale=true;this.saving=false;await this.compareDraft();}
      }finally{this.saving=false}
    },
  },
};
GongbiPanel.components = { GongbiDoc };
GongbiHome.components = { GongbiPanel, GbSide };

// ---------------------------------------------------------------------------- 致分包文书：接收与销项
const LettersPage = {
  components: { GongbiDoc, DocRegister: window.DocRegister || { template: "<span></span>" } },
  props: { embed: Boolean, readOnly: Boolean },   // embed：函件分区里的“签收与回复”页签，不再出页头
  template: `<div class="xs rd-fx"><page-head page="letters" :title="isSub ? '总经部来文' : ''" v-if="!embed"></page-head>
    <doc-register v-if="isSub && !embed"></doc-register>
    <load-state class="mb" compact v-if="err || !loaded" :loading="!loaded" :error="err" @retry="load"></load-state>
    <div :class="['gb-letters',{'letter-reading':reading && v && visible}]" v-if="items.length"><div class="zb-card rp-list rd-rpl"><div class="zb-ch rd-rpl-h"><ic n="send"></ic><h2>{{ isSub ? '来文' : '已下发' }}</h2><span class="zb-n">{{ items.length }}</span><span class="grow"></span><span class="zb-src" v-if="openN">未销项 {{ openN }}</span></div><div class="work-letter-filter">
          <div class="work-search"><ic n="search"></ic><input type="search" v-model="term" aria-label="查找函件" placeholder="查函件标题、单位或编号"></div>
          <select v-model="filter" class="in" aria-label="按办理状态查看"><option value="">全部状态</option><option v-for="opt in states" :key="opt" :value="opt">{{opt}}</option></select>
        </div>
        <div v-if="!filtered.length" class="zb-empty">没有匹配的函件。<button type="button" class="zb-link" @click="term=filter=''">清除</button></div>
        <zb-paged :items="filtered" :size="8" :m-size="5" unit="份" cls="rd-rpl-b"><template #default="{ item: x }"><div :class="['rp-li', {on: x.id === sel}]" role="button" tabindex="0" @click="readLetter(x.id)" @keyup.enter="readLetter(x.id)">
        <b><span class="work-number">#{{ x.id }}</span> {{ x.title }}</b><div class="row wrap rp-chips"><span :class="['chip', tone(x)]">{{ x.status_name }}</span><span class="chip">{{ x.area_name }}</span><span class="chip red" v-if="x.overdue">已超期</span></div>
        <div class="tiny muted">{{ x.company }} · 下发 {{ fmtDT(x.issued_at) }}<template v-if="x.due_date"> · 期限 {{ x.due_date }}</template></div></div></template></zb-paged></div>
      <div v-if="v && visible" class="gb-lv">
        <button type="button" class="work-inbox" @click="reading=false">‹　{{isSub?'返回来文':'返回签收与回复'}}　·　{{openN}} 份未销项</button>
        <div class="zb-card gb-act zb-nofill">
          <div v-if="readOnly" class="small muted">签收与回复 · 只读</div><h3 class="work-subject"><span class="work-number">#{{v.id}}</span> {{v.doc.title}}</h3>
          <div class="small muted" v-if="readOnly">发文单位　{{v.doc.project_title || '项目部'}} · {{fmtDT(v.issued_at)}}</div>
          <div class="row between wrap"><div><b>{{ v.area_name }}类 · {{ v.status_name }}</b><div class="small muted">致 {{ v.company }}：{{ v.to.join('、') }}<template v-if="v.cc"> · 抄送 {{ v.cc }} 个账号</template>
              <template v-if="v.due_date"> · 期限 {{ v.due_date }}</template></div></div>
            <div class="row wrap"><button class="btn primary" v-if="!readOnly && v.can_ack" :disabled="acting" @click="ack">{{ acting ? '签收中' : '签收' }}</button>
              <a class="btn" v-if="v.can_open_finding && v.area !== 'progress'" @click="go('finding', {id: v.src_id})">{{ isSub && ['open','rejected'].includes(v.finding?.status) ? (v.area==='safety'?'去整改单上传整改照片':'去提交质量整改') : '查看原整改单' }}</a></div></div>
          <div v-if="v.company_feedback" class="work-next">
            <b>{{ v.copy_only ? '本函抄送查阅' : v.status==='closed' ? '回复已接受' : v.status==='replied' ? '已回复，待主管核对' : (v.area==='safety'?'安全主管':'工程主管')+'核对书面回复' }}</b>
            <p>主送人签收后回复整改措施和预防安排。函件销项后，现场整改单仍须逐项复核。</p>
            <details v-if="v.problems?.length" open>
              <summary>原函所列整改单 · 当前可查 {{v.problems.length}} 项</summary>
              <div v-for="x in v.problems" :key="x.id" class="row wrap mt">
                <button v-if="!readOnly && !v.copy_only" type="button" class="btn sm" @click="go('finding',{id:x.id})">查看 {{x.ref}}</button>
                <span v-else>{{x.ref}}</span><b>{{x.label}}</b><span>{{x.title}}</span>
              </div>
            </details>
          </div>
          <div v-else-if="follow" class="mt">
            <p v-if="v.status==='closed'" class="small muted">{{ debt ? '办理结论见上方状态，复试和验收结果以原件为准。' : '主管已核对反馈，开工条件以现场核验为准。' }}</p>
            <p v-else class="small muted">{{ debt ? '签收后在原验收单或材料批次补齐，资料齐备后自动更新。确无需办理时才提交书面说明。' : '签收后反馈交底和措施落实情况，由安全主管核对。' }}</p>
            <div v-for="x in v.outstanding" class="row wrap mt">
              <button v-if="!readOnly && x.route && featOn(x.route)" class="btn sm" @click="go(x.route, {...x.params,letter:v.id})">{{ x.label }} ›</button>
              <span v-else class="small muted">{{ x.label }}</span>
            </div>
            <button v-if="debt && isSub && !readOnly && v.can_reply && drivePage" type="button" class="btn sm mt" :disabled="acting" @click="receiptOpen=true">查看质量管理文件夹</button>
          </div>
          <div class="gb-reply" v-if="v.reply_text"><div class="small"><b>分包回复</b> · {{ fmtDT(v.reply_at) }} · {{ follow ? '登记日期' : '预计完成' }} {{ v.reply_date }}</div><p>{{ v.reply_text }}</p>
            <a v-if="v.latest_receipt?.id" :href="'/api/drive/files/'+v.latest_receipt.id" class="btn sm" style="white-space:normal;overflow-wrap:anywhere">下载本轮凭证 #{{v.latest_receipt.id}} · {{v.latest_receipt.name}}</a>
            <span v-else-if="v.latest_receipt?.unavailable" class="small muted">凭证已撤下或当前无权查阅</span>
          </div>
          <details v-if="v.history?.length>1" class="mt">
            <summary>办理记录 · {{v.history.length}} 条</summary>
            <p v-for="entry in v.history" :key="entry.id" class="small mt" style="overflow-wrap:anywhere">
              <b>{{ {reply:'提交',return:'退回',accept:'销函'}[entry.action] }}</b> · {{fmtDT(entry.created_at)}} · {{entry.text}}
              <a v-if="entry.receipt?.id" :href="'/api/drive/files/'+entry.receipt.id"> 下载凭证 #{{entry.receipt.id}}</a>
              <span v-else-if="entry.receipt?.unavailable"> 凭证已撤下或不可见</span>
            </p>
          </details>
          <div class="banner warn" v-if="v.return_reason && v.status === 'returned'">回复被退回：{{ v.return_reason }}</div>
          <div class="work-next" v-if="v.src_type==='finding' && v.status!=='closed' && !v.can_open_finding">
            <b>{{v.finding ? '当前账号无权打开原整改单' : '原整改单不可用'}}</b>
            <p>请联系发文人核对责任人及派单范围。签收只记录收件，不替代整改。</p>
          </div>
          <div v-if="actionError && !docOpen" class="cc-feedback" role="alert">{{actionError}}</div>
          <div class="gb-form" v-if="!readOnly && v.can_reply"><div class="small mb"><b>{{ v.company_feedback ? '整改与预防措施' : debt ? '无需办理的书面说明' : follow ? '反馈落实情况' : '书面回复' }}</b>{{ follow ? '' : ' · 赶工措施及预计完成日期' }}</div>
            <label v-if="v.company_feedback" class="small">本轮凭证（选填，取自本单位{{v.area==='safety'?'安全环保':'质量管理'}}文件夹）
              <select class="in mb" style="width:100%;min-width:0" v-model="receiptId" aria-label="本轮凭证" :disabled="acting">
                <option :value="null">不附文件</option>
                <option v-for="x in v.receipts" :key="x.id" :value="x.id">#{{x.id}} · {{x.name}} · {{fmtDT(x.created_at)}}</option>
              </select>
            </label>
            <button v-if="v.company_feedback && drivePage" type="button" class="btn sm mb" :disabled="acting" @click="receiptOpen=true">去文件夹补交凭证</button>
            <zb-drawer v-if="receiptOpen" wide title="本单位项目文件夹" @close="closeReceipt">
              <component :is="drivePage" ref="receiptDrive" :fixed-folder="v.area==='safety'?'06':'05'" :pick-receipt="!!v.company_feedback" @receipt="chooseReceipt"></component>
            </zb-drawer>
            <textarea class="in" rows="3" v-model.trim="reply" maxlength="600" aria-label="书面回复" :placeholder="v.company_feedback?'请写明整改措施、责任人和防止再次发生的安排':debt ? '请说明不适用原因与核定依据' : follow ? '请写明交底时间、落实的措施和凭证编号' : '例如增加一台旋挖钻，两班作业'"></textarea>
            <div class="row wrap mt"><small class="muted">{{reply.length}} / 600 · 至少 4 字</small><label v-if="!follow" class="small">预计完成 <input type="date" class="in" v-model="finish"></label><button class="btn primary" :disabled="acting || reply.length<4 || (!follow && !finish)" @click="send">提交回复</button></div></div>
          <div class="gb-form" v-if="!readOnly && v.can_review"><div class="small mb" v-if="follow">{{ v.company_feedback?'核对整改措施和预防安排。接受只结束本函，相关整改单保持原状态。':debt ? '接受说明只结束本通知，验收与复试原始记录保留。' : '核对交底和预控措施，接受回复不会改变开工条件。' }}</div>
            <div class="small mb" v-else>接受回复只代表收到措施，<b>不改任何进度数据</b>；预警是否解除仍由 P6 和日志计算决定。</div>
            <div class="row wrap"><button class="btn primary" :disabled="acting" @click="review(true)">接受回复（销项）</button><input class="in" style="max-width:260px" maxlength="300" v-model.trim="reason" placeholder="退回原因（退回时必填）"><button class="btn" :disabled="acting || !reason" @click="review(false)">退回</button></div></div>
          <div class="tiny muted mt" v-if="v.src_type === 'finding' && v.can_open_finding && v.status !== 'closed'">安全、质量类按整改单的整改复核闭环，整改单闭环后本联系单自动销项。</div></div>
        <div class="zb-card gb-act zb-nofill"><button class="btn" type="button" @click="docOpen = true"><ic n="file"></ic>{{ isSub ? '查看来文全文' : '查看文书正文' }}</button><span class="tiny muted" v-if="v.acked_at"> {{fmtDT(v.acked_at)}} 签收</span></div>
        <zb-drawer wide v-if="!isSub && !readOnly && docOpen" :title="v.doc.title" @close="if(!$refs.draft || $refs.draft.mayClose()) docOpen=false;"><div class="gb-detail gb-read"><gongbi-doc ref="draft" @discard="docOpen=false" :id="v.doc.id" :key="v.doc.id"></gongbi-doc></div></zb-drawer>
        <zb-drawer wide v-if="(isSub || readOnly) && docOpen" :title="v.doc.title" @close="docOpen = false">
          <template #foot v-if="!readOnly && v.can_ack"><span v-if="actionError" role="alert" class="cc-feedback">{{actionError}}</span><button class="btn primary" :disabled="acting" @click="ack">签收</button></template>
          <div class="gb-read"><div v-for="sec in v.doc.template.sections" :key="sec.key" class="gb-rs"><b>{{ sec.title }}</b>
          <p v-if="sec.type === 'narrative'">{{ v.doc.narrative[sec.key] }}</p><ol v-else><li v-for="(x, i) in v.doc.narrative[sec.key] || []" :key="i">{{ x }}</li></ol>
          <div class="scroll-x" v-if="v.doc.tables[sec.key] && v.doc.tables[sec.key].rows.length"><zb-paged tag="table" cls="t rv-t" :items="v.doc.tables[sec.key].rows" :size="10" :m-size="5" unit="行" :fit="false">
            <template #head><thead><tr><th v-for="h in v.doc.tables[sec.key].headers" :key="h">{{ h }}</th></tr></thead></template>
            <template #default="{ item: row }"><tr><td v-for="(c, j) in row" :key="j" :data-l="v.doc.tables[sec.key].headers[j]" :class="{nw: String(c).length <= 12}">{{ c }}</td></tr></template></zb-paged></div></div></div></zb-drawer></div>
      <div class="zb-card zb-empty" v-else-if="pickError" role="alert">{{pickError}} <button class="zb-link" @click="pick(sel)">重新读取</button></div>
      <div class="zb-card zb-empty" v-else-if="v && !visible">打开筛选结果中的一份函件查看。<button class="zb-link" @click="filter=term=''">回到 #{{v.id}}</button></div>
      </div>
    <section class="zb-card" v-else-if="loaded"><div class="zb-ch"><ic n="send"></ic><h2>{{ isSub ? '来文' : '已下发' }}</h2><span class="zb-n">0</span></div>
      <div class="zb-empty"><empty-state compact :reason="readOnly ? '当前项目暂无可查阅的已下发函件。' : (isSub ? '暂无总经部来文' : '暂无致分包文书') + '。项目部下发工作联系单或函件后，会出现在这里和你的待办里。'"></empty-state></div></section></div>`,
  data: () => ({ items: [], sel: null, v: null, loaded: false, err: null, acting: false, reading:!!store.route.params.id,letterSeq: 0, actionError:"",term:"",filter:"",pickError:"",receiptId:null,receiptOpen:false,reply: "", finish: "", reason: "", docOpen: false }),
  computed: {
    drivePage() { return EXT.routes.drive; },
    filtered(){const q=this.term.trim().toLowerCase();return this.items.filter(x=>(!this.filter||x.status_name===this.filter)&&
      (!q||[x.title,x.company,"#"+x.id].join(" ").toLowerCase().includes(q)));},
    states(){return [...new Set(this.items.map(x=>x.status_name))];},
    visible(){return this.filtered.some(x=>x.id===this.sel);},
    debt(){return this.v?.src_type==="docdebt_check";},
    follow(){return this.v?.company_feedback || this.debt || this.v?.src_type==="precontrol_check";},
    isSub() { return ["tech", "sub_safety"].includes(roleOf()); }, openN() { return this.items.filter((x) => x.status !== "closed").length; } },
  mounted() { this.load(); },
  methods: {
    go, fmtDT, featOn: key=>featOn(key),
    closeReceipt() {
      if (this.$refs.receiptDrive?.busy) return toast("正在上传，请稍候");
      this.receiptOpen = false;
    },
    async chooseReceipt(id) {
      if (this.acting || !this.receiptOpen || !this.v?.can_reply) return;
      this.receiptOpen = false;
      this.acting = true;
      this.actionError = "";
      this.receiptId = null;
      try {
        const current = await GET("/api/gongbi/letters/" + this.sel);
        if (current.revision !== this.v.revision || !current.can_reply)
          throw new Error("函件已更新，请重新打开来文核对");
        this.v.receipts = current.receipts;
        if (!current.receipts.some(x=>x.id===id)) throw new Error("凭证已撤下或不可见，请重新选择");
        this.receiptId = id;
      } catch (e) {
        this.actionError = "未选中凭证 #" + id + "。" + e.message + "，请复查文件夹。";
      } finally { this.acting = false; }
    },
    tone(x) { return { closed: "green", replied: "blue", returned: "orange", issued: "orange" }[x.status] || ""; },
    async load() {
      this.err = null;
      try {
        this.items = await GET("/api/gongbi/letters"); this.loaded = true;
        const want = Number(store.route.params.id || 0);
        if (store.route.params.id && !this.items.some((x) => x.id === want)) {
          this.pick(null); toast("所选函件已移除或不可见，请核对来文编号", true); return;
        }
        this.pick(want || (this.items.some((x) => x.id === this.sel) ? this.sel : this.items[0]?.id || null));
      } catch (e) { this.err = e; }
    },
    async readLetter(id){
      await this.pick(id); if(this.v?.id===id){this.reading=true;this.$nextTick(()=>this.$el.querySelector(".work-inbox")?.focus({preventScroll:true}));}
    },
    async pick(id) {
      if (this.acting || this.receiptOpen || (id === this.sel && this.v)) return;
      if (this.sel && (this.reply.trim() || this.reason.trim() || this.finish || this.receiptId) && await decideAt({title:"放弃当前输入并切换函件？",subject:this.v?.doc.title,help:"已输入的回复或退回原因还没有提交。",confirmOnly:true,ok:"放弃并切换"})===null) return;
      const seq = ++this.letterSeq;this.pickError=this.actionError="";
      this.sel = id; this.v = null; this.docOpen = false; this.receiptId=null; this.reply = ""; this.reason = ""; this.finish = "";
      if (!id) return;
      try {
        const data = await GET("/api/gongbi/letters/" + id);
        if (seq === this.letterSeq) this.v = data;
      } catch (e) { if (seq === this.letterSeq) this.pickError=e.message||"暂时无法读取"; }
    },
    async act(fn, msg) {
      if (this.acting || !this.v) return;
      this.actionError="";this.acting = true;
      try {
        this.v = await fn();this.docOpen=false;this.filter="";toast(msg); this.receiptId=null; this.reply = this.reason = this.finish = "";
        try { this.items = await GET("/api/gongbi/letters"); }
        catch (_) { toast(msg + "，列表未刷新，请重新打开来文", true); }
      } catch (e) { this.actionError=e.message; } finally { this.acting = false; }
    },
    ack() { return this.act(() => POST(`/api/gongbi/letters/${this.sel}/ack`), "已签收"); },
    send() { return this.act(() => POST(`/api/gongbi/letters/${this.sel}/reply`, { text: this.reply, finish_date: this.finish, expected_revision:this.v.revision, receipt_id:this.receiptId }), "已提交回复"); },
    async review(accept) {
      if(this.acting || !this.v)return;
      const target=this.v;
      if(accept && await decideAt({title:"接受回复并销项？",subject:this.v.doc.title,
        help:this.v.company_feedback?"只结束本函，现场整改单仍需逐项复核。":this.follow?"请核对落实情况和凭证。只结束这份通知。":"只确认收到措施，进度实绩不变。",
        confirmOnly:true,ok:"接受并销项"})===null)return;
      if(this.v!==target || this.sel!==target.id)return;
      return this.act(() => POST(`/api/gongbi/letters/${this.sel}/review`, { accept, reason: this.reason, expected_revision:target.revision }), accept ? "已接受，联系单销项" : "已退回"); },
  },
};

// #/letters：分包岗位（技术员、分包安全员）是“项目部来函”；工程主管、安全主管落到函件分区的“签收与回复”页签（通知里的链接照常打开）
const LettersRoute = {
  components: { LettersPage, GongbiHome },
  template: `<letters-page v-if="sub || tracking" :read-only="tracking"></letters-page><gongbi-home v-else cat="letter" start="_letters"></gongbi-home>`,
  computed: { sub() { return ["tech", "sub_safety"].includes(roleOf()); }, tracking(){return ["manager","leader"].includes(roleOf()) && !!store.route.params.id;} },
};
EXT.route("letters", LettersRoute);
