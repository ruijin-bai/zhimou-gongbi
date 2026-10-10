/* 项目经理 · 智能管理台（RJ 10-10 采用 09_V8 设计稿）。
   按“态势 → 重点与行动 → 进度/质量/安全 → 依据与文书”排：页头 → 关键数 → 管理简报 | 待我处理 → 进度与关键节点 | 质量态势 | 安全变化 → 工笔文书 | 现场动态。
   - 只用既有接口（/api/todo、/api/cockpit、/api/alerts、/api/reports、/api/gongbi/types、/api/feed），不新增统计口径，不硬编码设计稿里的示例数字；
   - 简报标签按真实来源：AI 生成并通过核对才写“AI按当前事实整理”，系统模板、事实变化后系统重拼、没有简报都如实标出；
   - 待我处理复用 todo.js 的 TodoItem 行（就地办理、来历、赶工决定），完整的安全、质量、预警列表仍在各自页面，这里只放摘要与直达；
   - 累计内部产值卡只在产值接口对本岗位开放时出现（项目经理只读产值由产值线程放开），拿不到就不显示，不补零；
   - 现场照片 4:3 完整显示（contain），点开看原图。 */
const PM_AREAS = [["进度", "trend", "progress?tab=alerts"], ["质量", "shield", "quality"], ["安全", "helmet", "safety"]];
const PM_BRIEF_LABEL = { ai: "AI按当前事实整理", template: "AI 文字未通过核对，改用系统模板", system: "系统按当前事实生成" };
const pmWan = (v) => (v == null ? "—" : (Math.round(v / 1000) / 10).toLocaleString("zh-CN"));   // 原值 → “万”，一位小数

const PmHome = {
  components: { TodoItem },
  template: `<div class="pm-home">
    <section class="pm-hero"><div class="pm-hero-tx"><h1>{{ projName }}</h1><div class="pm-hero-sub">项目经理 · 智能管理台</div></div></section>
    <load-state class="mt" compact v-if="err && !d" :error="err" @retry="load"></load-state>
    <template v-if="d">
    <div :class="['pm-kpis', 'n' + kpis.length]">
      <button v-for="k in kpis" :key="k.k" :class="['pm-kpi', k.tone]" @click="todoGo(k.route)"><span class="pm-kpi-ic"><ic :n="k.icon"></ic></span>
        <span class="pm-kpi-b"><span class="pm-kpi-l">{{ k.label }}</span><b class="pm-kpi-v">{{ k.value }}<small v-if="k.unit">{{ k.unit }}</small></b><span class="pm-kpi-s">{{ k.sub }}</span></span><ic n="chevron" class="pm-kpi-go"></ic></button></div>

    <div class="pm-row pm-r2">
      <section class="pm-card pm-brief"><div class="pm-ch"><ic n="file"></ic><h2>管理简报</h2><span class="grow"></span>
          <span :class="['pm-src', brief && brief.source === 'ai' ? 'ai' : '']" :title="briefNote">{{ briefLabel }}</span>
          <button class="pm-link" :disabled="busy" @click="refresh"><ic n="refresh"></ic>{{ busy ? '生成中' : (brief ? '刷新' : '生成') }}</button></div>
        <div class="pm-brief-note tiny" v-if="brief && brief.source === 'system' && brief.note">{{ brief.note }}</div>
        <div class="pm-bl" v-for="a in briefRows" :key="a.area"><span :class="['pm-bl-ic', a.cls]"><ic :n="a.icon"></ic></span><b>{{ a.area }}：</b>
          <span class="pm-bl-t" :title="a.full">{{ a.text }}<em v-if="a.sys" class="pm-sys">统计</em></span></div>
        <div class="pm-basis"><span class="tiny muted">依据：</span><button v-for="b in basis" :key="b[0]" class="pm-chip" @click="todoGo(b[1])"><ic :n="b[2]"></ic>{{ b[0] }}</button></div></section>

      <section class="pm-card pm-todo"><div class="pm-ch"><ic n="clipboard"></ic><h2>待我处理</h2><span class="pm-n" v-if="d.items.length">{{ d.items.length }}</span></div>
        <div class="pm-todo-cards" v-if="d.items.length && narrow"><todo-item v-for="it in d.items" :key="it.id" :it="it" :cards="true" @changed="load"></todo-item></div>
        <div class="scroll-x" v-else-if="d.items.length"><table class="t todo-t pm-todo-t"><thead><tr><th>事项</th><th>状态与期限</th><th>下一步</th></tr></thead>
          <tbody><todo-item v-for="it in d.items" :key="it.id" :it="it" @changed="load"></todo-item></tbody></table></div>
        <div class="pm-empty" v-else>{{ d.empty && d.empty.title ? d.empty.title : '现在没有需要你拍板的事项' }}</div>
        <div class="pm-know" v-if="know.n">需要知道 {{ know.n }} 项：<a v-for="p in know.parts" :key="p.source" @click="todoGo(p.route)">{{ p.label }} {{ p.n }}</a></div></section>
    </div>

    <div class="pm-row pm-r3">
      <section class="pm-card pm-prog"><div class="pm-ch"><ic n="flag"></ic><h2>进度与关键节点</h2></div>
        <ol class="pm-ms" v-if="ms.length"><li v-for="m in ms" :key="m.code"><i></i><div><b>{{ m.short_name || m.name }}</b>
          <div class="pm-ms-d">计划 {{ m.p6_date || '—' }}</div>
          <div class="pm-ms-f tiny muted" v-if="m.forecast">预测 {{ m.forecast }} · 按期概率估计 {{ m.prob_text || m.prob_label }}</div></div></li></ol>
        <div class="pm-empty" v-else>还没有里程碑预测，导入 P6 计划并运行预测后显示。</div>
        <div class="pm-foot"><a @click="todoGo('progress?tab=alerts')">已确认进度预警 <b>{{ alertN.all }}</b> 项</a><span class="tiny muted" v-if="p6">P6 数据日期 {{ p6.data_date }}</span></div></section>

      <section class="pm-card pm-qual"><div class="pm-ch"><ic n="shield"></ic><h2>质量态势</h2><span class="grow"></span><span class="tiny muted">未闭环 {{ q.open || 0 }} 项</span></div>
        <div class="pm-q-zero" v-if="!q.open"><span class="pm-q-ok"><ic n="check-circle"></ic></span><b>当前台账暂无未闭环问题</b><span class="tiny muted">验收与整改详情在质量台账查询</span></div>
        <div class="pm-q-nums" v-else><div><b>{{ q.open }}</b><span>未闭环</span></div><div :class="{red: q.overdue}"><b>{{ q.overdue || 0 }}</b><span>超期</span></div><div><b>{{ q.reminders || 0 }}</b><span>待执行质控提醒</span></div></div>
        <div class="pm-foot c"><a @click="todoGo('quality')">查看质量台账 <ic n="chevron"></ic></a></div></section>

      <section class="pm-card pm-safe"><div class="pm-ch"><ic n="chart"></ic><h2>安全变化 · 近 7 天</h2><span class="grow"></span><span class="tiny muted">新增 {{ week.n }} 项 · 其中已闭环 {{ week.r }} 项</span></div>
        <svg class="pm-bars" viewBox="0 0 340 150" role="img" :aria-label="'近 7 天新增隐患 ' + week.n + ' 项，其中已闭环 ' + week.r + ' 项'">
          <g v-for="(t, i) in ticks" :key="'t' + i"><line x1="22" :x2="336" :y1="t.y" :y2="t.y" class="pm-grid"></line><text x="16" :y="t.y + 4" class="pm-ax" text-anchor="end">{{ t.v }}</text></g>
          <g v-for="(b, i) in bars" :key="b.day">
            <rect :x="b.x" :y="b.y1" width="14" :height="b.h1" class="pm-b1"></rect><rect :x="b.x + 16" :y="b.y2" width="14" :height="b.h2" class="pm-b2"></rect>
            <text :x="b.x + 7" :y="b.y1 - 4" class="pm-bv" text-anchor="middle" v-if="b.n">{{ b.n }}</text><text :x="b.x + 23" :y="b.y2 - 4" class="pm-bv" text-anchor="middle" v-if="b.r">{{ b.r }}</text>
            <text :x="b.x + 15" y="146" class="pm-ax" text-anchor="middle">{{ b.day.slice(5) }}</text></g></svg>
        <div class="pm-foot"><span class="pm-legend"><i class="b1"></i>新增<i class="b2"></i>其中已闭环</span><span class="tiny muted">来源：安全台账（已确认隐患）</span></div></section>
    </div>

    <div class="pm-row pm-r4">
      <section class="pm-card pm-docs"><div class="pm-ch"><ic n="file"></ic><h2>工笔文书</h2></div>
        <div class="pm-dg" v-for="g in docGroups" :key="g.name"><b>{{ g.name }}：</b><a v-for="t in g.items" :key="t.kind" @click="openDoc(t)">{{ t.short }}</a></div>
        <div class="pm-empty" v-if="!docGroups.length">文书类型加载中</div>
        <div class="pm-foot" v-if="lastRpt"><span class="tiny muted">最近：{{ lastRpt.kind === 'week' ? '周报' : '月报' }} {{ lastRpt.period_start.slice(5) }}～{{ lastRpt.period_end.slice(5) }}</span>
          <span :class="['chip', lastRpt.status === 'published' ? 'green' : '']">{{ lastRpt.status === 'published' ? '已发布' : '草稿' }}</span><a @click="todoGo('report?id=' + lastRpt.id)">打开</a></div></section>

      <section class="pm-card pm-site"><div class="pm-ch"><ic n="camera"></ic><h2>现场动态</h2><span class="grow"></span><a class="pm-link" @click="todoGo('circle')">进入现场圈 <ic n="chevron"></ic></a></div>
        <div class="pm-shots" v-if="shots.length"><figure v-for="p in shots" :key="p.key"><button type="button" class="pm-ph" @click="store.viewer = p.photo.url" :title="'查看原图：' + (p.place || p.text || '')"><img v-if="!p.broken" :src="p.photo.thumb" alt="" loading="lazy" @error="p.broken = true"><span v-else class="pm-ph-miss">照片文件不可用</span></button>
          <figcaption><b>{{ p.place || p.text || p.tag }}</b><small>{{ p.author }} · {{ p.when }}</small></figcaption></figure></div>
        <div class="pm-empty" v-else-if="shotsLoaded">还没有带照片的现场记录。</div></section>
    </div>
    <div class="pm-note tiny muted">{{ d.boundary }}<template v-if="out"> · 产值为内部产值统计（非计量认证）</template></div>
    </template></div>`,
  data: () => ({ narrow: window.matchMedia("(max-width: 700px)").matches, d: null, cp: null, alerts: [], out: null, rpts: [], types: [], shots: [], shotsLoaded: false, err: null, busy: false, store }),
  computed: {
    projName() { return store.me && store.me.project ? store.me.project.name : ""; },
    k() { return (this.cp && this.cp.kpis) || {}; },
    q() { return this.k.quality || {}; },
    s() { return this.k.safety || {}; },
    p6() { return this.k.p6 || (this.d && this.d.p6) || null; },
    alertN() { const n = { red: 0, orange: 0, yellow: 0, all: 0 }; for (const a of this.alerts) { n[a.level] = (n[a.level] || 0) + 1; n.all++; } return n; },
    kpis() {
      const a = this.alertN, out = [
        { k: "prog", label: "进度风险", icon: "alert", value: a.red, tone: a.red ? "red" : "", route: "progress?tab=alerts",
          sub: "已确认红色预警" + (a.orange || a.yellow ? ` · 橙 ${a.orange} · 黄 ${a.yellow}` : "") },
        { k: "qual", label: "质量未闭环", icon: "shield", value: this.q.open || 0, tone: this.q.overdue ? "red" : "green", route: "quality",
          sub: "当前台账" + (this.q.overdue ? ` · 超期 ${this.q.overdue}` : "") },
        { k: "safe", label: "安全未闭环", icon: "helmet", value: this.s.open || 0, tone: this.s.overdue ? "orange" : "", route: "safety",
          sub: `高风险 ${this.s.high || 0} · 超期 ${this.s.overdue || 0}` },
      ];
      const r = this.out && this.out.report;
      if (r && r.cumulative && r.cumulative.actual != null) {
        const cur = r.currency || this.out.currency || "";
        out.push({ k: "out", label: "累计内部产值", icon: "chart", value: pmWan(r.cumulative.actual), unit: " 万" + (cur ? " " + cur : ""), tone: "", route: "output",
          sub: (r.last_week && r.last_week.actual != null ? `上周 ${pmWan(r.last_week.actual)} 万 · ` : "") + (r.cumulative.src || "内部统计") });
      }
      return out;
    },
    brief() { return (this.cp && this.cp.brief) || null; },
    briefLabel() { return this.brief ? PM_BRIEF_LABEL[this.brief.source] || "今日简报" : "今日简报尚未生成"; },
    briefNote() { return this.brief ? (this.brief.created_at ? "生成于 " + fmtDT(this.brief.created_at) : "") : "点“生成”由简报Agent 按当前事实整理"; },
    // 进度、质量、安全各一行：取简报里该方面排第一的事项；简报没写到的方面用系统统计如实补一句（标“统计”），不当作 AI 结论
    briefRows() {
      const items = (this.brief && this.brief.items) || [];
      const cls = { 进度: "p", 质量: "q", 安全: "s" };
      return PM_AREAS.map(([area, icon]) => {
        const it = items.find((x) => x.area === area);
        if (it) { const text = it.action ? `${it.title}，${it.action}` : `${it.title}：${it.detail}`; return { area, icon, cls: cls[area], text, full: `${it.title}：${it.detail}${it.action ? "。建议：" + it.action : ""}` }; }
        return { area, icon, cls: cls[area], text: this.factLine(area), full: "", sys: true };
      });
    },
    basis() { return [["P6 预警", "progress?tab=alerts", "trend"], ["质量台账", "quality", "shield"], ["安全台账", "safety", "helmet"]]; },
    know() { return (this.d && this.d.know) || { n: 0, parts: [] }; },
    ms() { return ((this.cp && this.cp.milestones) || []).slice(0, 3); },
    // 近 7 天（含今天）每天新增的已确认安全隐患及其中现已闭环的；某天没有记录即 0（台账计数，不是缺数）
    week() {
      const day = this.k.day || today(), by = {};
      for (const r of (this.cp && this.cp.safety_trend) || []) by[r.day] = r;
      const days = [];
      for (let i = 6; i >= 0; i--) { const t = new Date(day + "T00:00:00"); t.setDate(t.getDate() - i); const ds = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`; days.push({ day: ds, n: (by[ds] || {}).n || 0, r: (by[ds] || {}).resolved || 0 }); }
      return { days, n: days.reduce((a, x) => a + x.n, 0), r: days.reduce((a, x) => a + x.r, 0), max: Math.max(1, ...days.map((x) => x.n)) };
    },
    ticks() { const m = this.week.max, step = m <= 5 ? 1 : Math.ceil(m / 5); const out = []; for (let v = 0; v <= m; v += step) out.push({ v, y: 128 - (v / m) * 108 }); return out; },
    bars() { const m = this.week.max; return this.week.days.map((x, i) => { const h1 = (x.n / m) * 108, h2 = (x.r / m) * 108; return { ...x, x: 30 + i * 44, h1, h2, y1: 128 - h1, y2: 128 - h2 }; }); },
    docGroups() {
      const out = [];
      for (const t of this.types) {
        const name = t.legacy ? "报表" : t.group;
        let g = out.find((x) => x.name === name);
        if (!g) out.push((g = { name, items: [] }));
        g.items.push({ ...t, short: (typeof GB_SHORT !== "undefined" && GB_SHORT[t.kind]) || t.zh || t.name });
      }
      return out;
    },
    lastRpt() { return this.rpts[0] || null; },
  },
  // 窄屏待办改卡片（同一 TodoItem 的卡片样式），不把电脑表格缩小
  mounted() { this.load(); this.loadSide(); this.mq = window.matchMedia("(max-width: 700px)"); this.onMq = (e) => { this.narrow = e.matches; }; this.mq.addEventListener("change", this.onMq); },
  unmounted() { this.mq.removeEventListener("change", this.onMq); },
  methods: {
    todoGo, fmtDT,
    factLine(area) {
      if (area === "进度") return this.alertN.all ? `已确认进度预警 ${this.alertN.all} 项（红 ${this.alertN.red}），详见预警页` : "暂无已确认的进度预警";
      if (area === "质量") return this.q.open ? `质量问题未闭环 ${this.q.open} 项${this.q.overdue ? `，其中超期 ${this.q.overdue} 项` : ""}` : "当前台账无未闭环质量问题";
      return this.s.open ? `安全隐患未闭环 ${this.s.open} 项，高风险 ${this.s.high || 0}，超期 ${this.s.overdue || 0}` : "当前台账无未闭环安全隐患";
    },
    async load() {
      try {
        const [d, cp, al] = await Promise.all([GET("/api/todo"), GET("/api/cockpit"), GET("/api/alerts?status=confirmed")]);
        this.d = d; this.cp = cp; this.alerts = al; this.err = null;
      } catch (e) { this.err = e; }
    },
    // 次要块各自加载，失败只影响本块
    async loadSide() {
      GET("/api/output/overview", { quiet: true }).then((o) => { this.out = o; }).catch(() => { this.out = null; });
      GET("/api/reports", { quiet: true }).then((r) => { this.rpts = r; }).catch(() => { this.rpts = []; });
      GET("/api/gongbi/types", { quiet: true }).then((r) => { this.types = r.types || []; }).catch(() => { this.types = []; });
      try {
        const f = await GET("/api/feed", { quiet: true });
        this.shots = (f.posts || []).filter((p) => p.photos && p.photos.length).slice(0, 2).map((p) => ({ key: p.key, photo: p.photos[0], text: p.text, tag: p.tag,
          place: p.geo && p.geo.place, author: p.author ? p.author.name : "", when: (p.time || "").slice(5, 10), broken: false }));
      } catch (_) { this.shots = []; }
      this.shotsLoaded = true;
    },
    openDoc(t) { if (t.kind === "week" || t.kind === "month") go("rpt", { seg: t.kind }); else go("reports", { kind: t.kind }); },
    async refresh() {
      if (this.busy) return;
      this.busy = true;
      try { await POST("/api/brief"); this.cp = await GET("/api/cockpit"); toast("简报已更新"); } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
  },
};
