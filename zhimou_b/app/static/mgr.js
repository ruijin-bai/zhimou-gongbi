/* 项目部（电脑端）：工作台只放“要我决定的事”，其余按 现场 / 进度 / 产值 / 报表 / 智能体 归集。 */

const Workbench = {
  components: { SimBanner },
  template: `<div v-if="q"><sim-banner></sim-banner>
  <div class="row between wrap mb"><h1>工作台</h1><span class="small muted">{{ q.kpis.day }}<span v-if="q.kpis.p6"> · P6 数据日期 {{ q.kpis.p6.data_date }}</span></span></div>
  <div class="ai-box mb"><div class="row between"><span class="hd">🧭 简报Agent · 今日要点</span>
      <button class="btn ghost sm" :disabled="briefing" @click="makeBrief">{{ briefing ? '生成中…' : (brief ? '刷新' : '生成今日简报') }}</button></div>
    <template v-if="brief"><b>{{ brief.headline }}</b>
      <div class="brief-item" v-for="(it, i) in brief.items" :key="i"><span :class="['lv-dot', it.level]"></span>
        <div class="grow small"><b>[{{ it.area }}] {{ it.title }}</b> {{ it.detail }} <span class="muted">→ {{ it.action }}</span></div></div></template>
    <div class="small muted" v-else>尚未生成今日简报</div></div>
  <div class="grid g4">
    <div class="kpi"><div class="v">{{ q.kpis.logs.done }}/{{ q.kpis.logs.expected }}</div><div class="l">今日有现场记录 · 随手记 {{ q.kpis.logs.notes_today }} 条<span v-if="q.missing.length"> · 未记：{{ q.missing.map(m => m.name).join('、') }}</span></div></div>
    <div class="kpi"><div class="v">{{ q.kpis.weeks.last }}/{{ q.kpis.weeks.expected }}</div><div class="l">上周进度已确认 · 待审核 {{ q.kpis.pending_review }}（低风险 {{ q.low_risk_logs.length }}）</div>
      <button class="btn sm primary mt" v-if="q.low_risk_logs.length && !isLeader()" @click="batch">一键通过低风险</button></div>
    <div :class="['kpi', q.kpis.alerts.red ? 'red' : '']"><div class="v">{{ q.kpis.alerts.red }}</div><div class="l">关键路径红色预警</div></div>
    <div :class="['kpi', q.kpis.safety.high ? 'red' : '']"><div class="v">{{ q.kpis.safety.open }}</div><div class="l">未闭环隐患 · 高风险 {{ q.kpis.safety.high }} · 超期 {{ q.kpis.safety.overdue }}</div></div>
  </div>
  <div class="grid g2 stack mt">
    <div class="card"><h2>待我决策 <span class="muted small">{{ q.decisions.length }}</span></h2>
      <div class="queue-item" v-for="d in q.decisions" :key="d.type + d.id" @click="open(d.link)">
        <span :class="['lv-dot', d.level]"></span><div class="grow"><div class="small"><span class="chip">{{ d.agent }}</span> <b>{{ d.title }}</b></div>
          <div class="tiny muted">{{ d.detail }}<span v-if="d.suggest"> · 建议：{{ d.suggest }}</span></div></div></div>
      <div class="empty small" v-if="!q.decisions.length">没有待决策事项</div></div>
    <div class="col">
      <div class="card" v-if="q.kpis.milestone"><h2>下一关键节点</h2>
        <div class="row"><div class="grow"><b>{{ q.kpis.milestone.name }}</b><div class="small muted">P6 {{ q.kpis.milestone.p6_date }} · 预测 {{ q.kpis.milestone.forecast }} · P80 {{ q.kpis.milestone.p80 }}</div></div>
          <div class="right"><div class="hero-num" style="font-size:30px">{{ probText(q.kpis.milestone.on_time_prob) }}</div><span :class="['chip', probClass(q.kpis.milestone.on_time_prob)]">按期概率</span></div></div></div>
      <div class="card"><h2>需人工看的周确认 <span class="muted small">{{ q.review_logs.length }}</span></h2>
        <div class="readrow" v-for="r in q.review_logs" :key="r.id" style="cursor:pointer" @click="go('log', {id: r.id})">
          <span :class="['chip', r.risk === 'high' ? 'red' : r.risk === 'medium' ? 'orange' : '']">{{ {high: '高风险', medium: '待核实'}[r.risk] || '预审中' }}</span>
          {{ r.period === 'week' ? r.log_date.slice(5) + '~' + r.period_end.slice(5) : r.log_date }} {{ r.author }} <span class="tiny muted">{{ r.summary }}</span></div>
        <div class="empty small" v-if="!q.review_logs.length">无</div></div>
    </div></div></div><div v-else class="empty">加载中…</div>`,
  data: () => ({ q: null, brief: null, briefing: false }),
  async mounted() { this.load(); },
  methods: {
    go, isLeader, probText, probClass,
    async load() { this.q = await GET("/api/queue"); const c = await GET("/api/cockpit"); this.brief = c.brief; },
    open(link) { const [n, qs] = link.split("?"); const [, id] = (qs || "").split("="); go(n, id ? { id } : {}); },
    async makeBrief() { this.briefing = true; try { this.brief = await POST("/api/brief"); } catch (e) { toast(e.message, true); } finally { this.briefing = false; } },
    async batch() { const r = await POST("/api/logs/batch-approve", { ids: this.q.low_risk_logs }); toast(`已通过 ${r.approved} 份`); this.load(); },
  },
};

// 现场：日志审核 / 安全 / 质量
const ReviewList = {
  template: `<div><div class="row wrap mb"><div class="seg"><button :class="{on: period === 'week'}" @click="period = 'week'; load()">周确认</button><button :class="{on: period === 'day'}" @click="period = 'day'; load()">每日日志</button></div>
    <div class="seg"><button v-for="s in tabs" :key="s[0]" :class="{on: status === s[0]}" @click="status = s[0]; load()">{{ s[1] }}</button></div>
    <button class="btn sm primary" v-if="lowIds.length && isMgr()" @click="batch">一键通过低风险 {{ lowIds.length }} 份</button></div>
  <div class="card scroll-x" style="padding:0"><table class="t"><thead><tr><th>{{ period === 'week' ? '周期' : '日期' }}</th><th>技术员</th><th>审核Agent</th><th>概述</th><th>照片</th><th>用时</th><th>状态</th></tr></thead>
    <tbody><tr v-for="l in items" :key="l.id" class="click" @click="go('log', {id: l.id})"><td class="nowrap">{{ l.period === 'week' ? l.log_date.slice(5) + '~' + l.period_end.slice(5) : l.log_date }}<span v-if="l.auto" class="tiny muted"> AI整理</span></td><td class="nowrap">{{ l.author }}</td>
      <td class="nowrap"><span :class="['chip', {low: 'green', medium: 'orange', high: 'red'}[l.dq_risk] || '']">{{ {low: '低风险', medium: '待核实', high: '高风险'}[l.dq_risk] || '—' }}</span>
        <span class="tiny muted" v-if="l.dq_score !== null"> {{ l.dq_score }}分</span></td>
      <td>{{ l.summary || '（未生成）' }}<div class="tiny muted" v-if="l.dq_summary">{{ l.dq_summary }}</div></td><td>{{ l.photos }}</td>
      <td class="nowrap">{{ l.edit_seconds ? (l.edit_seconds / 60).toFixed(1) + '分' : '—' }}</td><td><span :class="['chip', STATUS_CHIP[l.status]]">{{ STATUS[l.status] }}</span></td></tr>
      <tr v-if="!items.length"><td colspan="7" class="empty">暂无</td></tr></tbody></table></div></div>`,
  data: () => ({ items: [], status: "submitted", period: "week", STATUS, STATUS_CHIP }),
  created() { if (((store.me.project || {}).config || {}).cadence === "day") this.period = "day"; },
  computed: { tabs: () => [["submitted", "待审核"], ["approved", "已审核"], ["returned", "已退回"], ["", "全部"]], lowIds() { return this.items.filter((l) => l.status === "submitted" && l.dq_risk === "low").map((l) => l.id); } },
  mounted() { this.load(); },
  methods: { go, isMgr, async load() { this.items = await GET(`/api/logs?status=${this.status}&period=${this.period}`); },
    async batch() { const r = await POST("/api/logs/batch-approve", { ids: this.lowIds }); toast(`已通过 ${r.approved} 份`); this.load(); } },
};

const FindingBoard = {
  props: ["agent"],
  template: `<div><div class="row wrap mb"><div class="seg"><button v-for="s in tabs" :key="s[0]" :class="{on: status === s[0]}" @click="status = s[0]; load()">{{ s[1] }}</button></div>
    <button class="btn sm" v-if="agent === 'safety' && isMgr()" @click="rescan">重新识别未完成照片</button>
    <button class="btn sm" v-if="agent === 'quality' && isMgr()" @click="qc">生成质控提醒</button>
    <span class="tiny muted">{{ desc }}</span></div>
  <div class="grid g3"><div class="card" v-for="f in items" :key="f.id" style="cursor:pointer" @click="go('finding', {id: f.id})">
    <div class="task"><img v-if="f.ref_type === 'media'" :src="'/api/media/' + f.ref_id + '/thumb'"><div class="grow">
      <div class="row wrap"><span :class="['chip', LEVEL_F[f.level]]">{{ f.level_name }}</span><span class="chip">{{ f.status_name }}</span>
        <span class="tiny" :style="{color: f.overdue ? 'var(--red)' : ''}">{{ f.overdue ? '超期' : '' }} {{ f.due_date || '' }}</span></div>
      <div class="small mt"><b>{{ f.title }}</b></div><div class="tiny muted">{{ f.assignee || '未指派' }} · {{ f.kind === 'reported' ? '日志上报' : f.kind === 'qc_reminder' ? '质控提醒' : 'AI 发现' }}</div></div></div></div></div>
  <div class="empty card" v-if="!items.length">暂无</div></div>`,
  data: () => ({ items: [], status: "active", LEVEL_F }),
  computed: { tabs: () => [["active", "待处理"], ["resolved", "已闭环"], ["dismissed", "已忽略"], ["", "全部"]],
    desc() { return this.agent === "safety" ? "安全Agent：照片隐患识别 → 派单 → 整改照片复核闭环" : "质量Agent：按工序生成质控点，开工前提醒；日志质量问题并轨跟踪"; } },
  mounted() { this.load(); },
  methods: {
    go, isMgr,
    async load() { this.items = await GET(`/api/findings?agent=${this.agent}&status=${this.status}`); },
    async rescan() { const r = await POST("/api/safety/rescan"); toast(`识别 ${r.scanned} 张，新增隐患 ${r.created.length}`); this.load(); },
    async qc() { const r = await POST("/api/quality/reminders"); toast(`新增质控提醒 ${r.created} 条`); this.load(); },
  },
};

const SiteHub = {
  components: { ReviewList, FindingBoard },
  template: `<div><div class="row between wrap mb"><h1>现场</h1><div class="seg">
    <button v-for="t in tabs" :key="t[0]" :class="{on: tab === t[0]}" @click="setTab(t[0])">{{ t[1] }}</button></div></div>
    <review-list v-if="tab === 'logs'"></review-list><finding-board v-else :agent="tab" :key="tab"></finding-board></div>`,
  data: () => ({ tab: "logs" }),
  computed: { tabs: () => [["logs", "🧾 日志审核"], ["safety", "🦺 安全"], ["quality", "🔍 质量"]] },
  created() { this.tab = store.route.params.tab || "logs"; },
  methods: { setTab(t) { this.tab = t; history.replaceState(null, "", `#/site?tab=${t}`); } },
};

// 进度：预测 / 预警 / P6
const Forecast = {
  template: `<div>
  <div class="row wrap mb" v-if="isMgr()"><button class="btn primary" :disabled="busy" @click="run">{{ busy ? '计算中…' : '重新预测' }}</button>
    <button class="btn ai" :disabled="rbusy || !f || f.none" @click="recover">{{ rbusy ? '进度Agent 思考中…' : 'AI 赶工方案（算法复算）' }}</button>
    <span class="tiny muted" v-if="f && !f.none">{{ f.method }} · {{ f.iterations }} 次模拟 · {{ f.calendar_note }} · {{ fmtDT(f.created_at) }}</span></div>
  <div class="empty card" v-if="!f || f.none">尚无预测。导入 P6 后点击“重新预测”。</div>
  <template v-else>
    <div class="grid g3"><div class="kpi"><div class="v" style="font-size:20px">{{ f.project_finish.forecast }}</div><div class="l">预测完工（确定性）</div></div>
      <div class="kpi"><div class="v" style="font-size:20px">{{ f.project_finish.p50 }}</div><div class="l">完工 P50</div></div>
      <div class="kpi"><div class="v" style="font-size:20px">{{ f.project_finish.p80 }}</div><div class="l">完工 P80（八成把握不晚于）</div></div></div>
    <div class="card mt scroll-x"><h2>关键节点按期概率</h2><table class="t"><thead><tr><th>节点</th><th>P6 日期</th><th>预测</th><th>P50</th><th>P80</th><th class="right">偏差</th><th>按期概率</th></tr></thead>
      <tbody><tr v-for="m in f.milestones" :key="m.code"><td><b>{{ m.code }}</b> {{ m.name }}</td><td>{{ m.p6_date }}</td><td>{{ m.forecast }}</td><td>{{ m.p50 }}</td><td>{{ m.p80 }}</td>
        <td class="right">{{ m.slip_days > 0 ? '+' + fmtN(m.slip_days) + '天' : fmtN(m.slip_days) }}</td>
        <td><span :class="['chip', probClass(m.on_time_prob)]">{{ probText(m.on_time_prob) }}</span></td></tr></tbody></table></div>
    <div class="ai-box mt" v-if="rec && !rec.none"><div class="hd">进度Agent · 赶工方案（交融提出，系统按 CPM 复算效果）</div>
      <b>{{ rec.diagnosis }}</b>
      <div class="small mt" v-for="(m, i) in rec.verified.measures" :key="i">{{ i + 1 }}. <b>{{ m.activity_code }}</b> {{ m.action }}（工期×{{ m.duration_factor }}；代价：{{ m.cost }}；风险：{{ m.risk }}）
        <span class="chip green" v-for="(g, c) in m.gain" :key="c" v-show="g > 0">{{ c }} 提前 {{ fmtN(g) }} 天</span></div>
      <div class="small mt">组合效果：<span v-for="t in rec.verified.targets" :key="t.code" class="chip blue" style="margin-right:4px">{{ t.name }} {{ t.base }} → {{ t.after }}（{{ t.gain_days > 0 ? '提前' + fmtN(t.gain_days) + '天' : '无改善' }}）</span></div>
      <div class="tiny muted mt">{{ rec.note }}</div></div>
    <div class="grid g2 stack mt">
      <div class="card scroll-x"><h2>预测关键路径</h2><table class="t"><thead><tr><th>作业</th><th>预测完成</th><th class="right">偏差</th><th>工期依据</th></tr></thead>
        <tbody><tr v-for="c in f.critical_path.slice(0, 15)" :key="c.code"><td><b>{{ c.code }}</b> {{ c.name }}</td><td class="nowrap">{{ c.forecast_finish }}</td>
          <td class="right">{{ c.slip_days > 0 ? '+' + fmtN(c.slip_days) : fmtN(c.slip_days) }}</td><td class="tiny muted">{{ c.basis }}</td></tr></tbody></table></div>
      <div class="card"><h2>工效偏低的进行中作业</h2>
        <div class="readrow" v-for="s in f.slow_activities" :key="s.code"><b>{{ s.code }}</b> {{ s.name }} <span class="chip orange">慢于计划 {{ fmtN((s.productivity_factor - 1) * 100) }}%</span> <span class="tiny muted">{{ s.basis }}</span></div>
        <div class="empty small" v-if="!f.slow_activities.length">无</div></div></div>
  </template></div>`,
  data: () => ({ f: null, rec: null, busy: false, rbusy: false }),
  async mounted() { this.f = await GET("/api/schedule/forecast"); this.rec = await GET("/api/schedule/recovery"); },
  methods: {
    isMgr, fmtN, fmtDT, probText, probClass,
    async run() { this.busy = true; try { await POST("/api/schedule/forecast", {}); this.f = await GET("/api/schedule/forecast"); } catch (e) { toast(e.message, true); } finally { this.busy = false; } },
    async recover() { this.rbusy = true; try { this.rec = await POST("/api/schedule/recovery"); } catch (e) { toast(e.message, true); } finally { this.rbusy = false; } },
  },
};

const ProgressHub = {
  components: { Forecast, Alerts, Plan },
  template: `<div><div class="row between wrap mb"><h1>进度</h1><div class="seg">
    <button v-for="t in tabs" :key="t[0]" :class="{on: tab === t[0]}" @click="setTab(t[0])">{{ t[1] }}</button></div></div>
    <forecast v-if="tab === 'forecast'"></forecast><alerts v-else-if="tab === 'alerts'"></alerts><plan v-else></plan></div>`,
  data: () => ({ tab: "forecast" }),
  computed: { tabs: () => [["forecast", "📈 预测与赶工"], ["alerts", "🚨 预警"], ["plan", "📅 P6 计划"]] },
  created() { this.tab = store.route.params.tab || "forecast"; },
  methods: { setTab(t) { this.tab = t; history.replaceState(null, "", `#/progress?tab=${t}`); } },
};

// 产值
const OutputPage = {
  components: { BarChart, SimBanner },
  template: `<div v-if="o"><sim-banner></sim-banner><div class="row between wrap mb"><h1>产值</h1>
    <button class="btn ai" v-if="isMgr()" :disabled="abusy" @click="analyze">{{ abusy ? '产值Agent 分析中…' : 'AI 产值分析' }}</button></div>
  <div class="grid g3">
    <div class="kpi"><div class="v">{{ money(last.value, o.currency) }}</div><div class="l">上周产值（{{ last.src }}）</div></div>
    <div class="kpi"><div class="v">{{ money(o.month_forecast.forecast, o.currency) }}</div><div class="l">月末预测 · {{ o.month_forecast.note }}</div></div>
    <div class="kpi"><div class="v">{{ o.maps_confirmed }}</div><div class="l">已确认清单映射（待确认 {{ o.maps_suggested }}）</div></div></div>
  <div class="card mt"><div class="row between"><h2>近16周产值</h2><span class="tiny muted">柱：实际（有周记录用记录，否则用日志×单价统计）；黑线：计划</span></div>
    <bar-chart :items="bars" :height="180" :fmt="v => money(v, o.currency)"></bar-chart></div>
  <div class="ai-box mt" v-if="o.analysis"><div class="hd">产值Agent 分析 · {{ fmtDT(o.analysis.at) }}</div><b>{{ o.analysis.summary }}</b>
    <div class="small mt" v-if="o.analysis.drivers.length">主要作业：{{ o.analysis.drivers.join('；') }}</div>
    <div class="small" v-for="(a, i) in o.analysis.actions" :key="i">建议{{ i + 1 }}：{{ a }}</div></div>
  <div class="card mt" v-if="isMgr()"><h2>数据接入（一次性，技术员无需选清单）</h2>
    <div class="row wrap"><label class="btn">导入工程量清单<input type="file" accept=".xlsx" hidden @change="imp('boq', $event)"></label>
      <label class="btn">导入周产值记录<input type="file" accept=".xlsx" hidden @change="imp('records', $event)"></label>
      <button class="btn ai" :disabled="mbusy" @click="suggest">{{ mbusy ? 'AI 匹配中…' : 'AI 匹配 P6作业↔清单' }}</button>
      <button class="btn primary" v-if="suggested.length" @click="setMap(suggested.map(m => m.id), 'confirmed')">全部确认 {{ suggested.length }} 条</button></div>
    <div class="tiny muted mt">清单只用于给 P6 作业提供单价。产值=日志确认工程量×映射系数×单价（内部统计，不等同业主计量）。清单 {{ o.boq_items }} 项。</div>
    <div class="scroll-x mt" v-if="maps.length"><table class="t"><thead><tr><th>P6 作业</th><th>清单子目</th><th>单位</th><th class="right">单价</th><th>AI 理由</th><th>状态</th><th></th></tr></thead>
      <tbody><tr v-for="m in maps" :key="m.id"><td><b>{{ m.activity_code }}</b> {{ m.activity_name }}</td><td>{{ m.boq_code }} {{ m.boq_name }}</td><td>{{ m.unit }}</td>
        <td class="right">{{ fmtN(m.unit_price, 2) }}</td><td class="tiny muted">{{ m.reason }}</td>
        <td><span :class="['chip', m.status === 'confirmed' ? 'green' : m.status === 'rejected' ? 'red' : 'orange']">{{ {confirmed: '已确认', suggested: '待确认', rejected: '已否决'}[m.status] }}</span></td>
        <td class="nowrap"><button class="btn ghost sm" v-if="m.status !== 'confirmed'" @click="setMap([m.id], 'confirmed')">确认</button>
          <button class="btn ghost sm" v-if="m.status !== 'rejected'" @click="setMap([m.id], 'rejected')">否决</button></td></tr></tbody></table></div></div></div>
  <div v-else class="empty">加载中…</div>`,
  data: () => ({ o: null, maps: [], abusy: false, mbusy: false }),
  computed: {
    bars() { return this.o.series.map((w) => ({ label: w.week.slice(5), value: w.record_actual ?? w.system, target: w.planned, muted: w.record_actual === null && w.system !== null, name: w.record_actual !== null ? "记录实际" : "系统统计" })); },
    last() { const w = this.o.series[this.o.series.length - 2] || {}; return { value: w.record_actual ?? w.system, src: w.record_actual !== null && w.record_actual !== undefined ? "周记录" : "系统统计" }; },
    suggested() { return this.maps.filter((m) => m.status === "suggested"); },
  },
  mounted() { this.load(); },
  methods: {
    isMgr, money, fmtN, fmtDT,
    async load() { this.o = await GET("/api/output/overview"); this.maps = await GET("/api/output/maps"); },
    async imp(kind, ev) { const f = ev.target.files[0]; ev.target.value = ""; if (!f) return; const fd = new FormData(); fd.append("file", f);
      try { const r = await POST(`/api/output/${kind}`, fd); toast(`已导入 ${r.items ?? r.rows} 条`); this.load(); } catch (e) { toast(e.message, true); } },
    async suggest() { this.mbusy = true; try { const r = await POST("/api/output/map/suggest"); toast(`AI 建议 ${r.suggested} 条映射`); this.load(); } catch (e) { toast(e.message, true); } finally { this.mbusy = false; } },
    async setMap(ids, status) { await POST("/api/output/maps", { ids, status }); this.load(); },
    async analyze() { this.abusy = true; try { await POST("/api/output/analyze"); this.load(); } catch (e) { toast(e.message, true); } finally { this.abusy = false; } },
  },
};

// 智能体中心
const AgentsCenter = {
  template: `<div v-if="d"><h1 class="mb">智能体</h1>
  <div class="card"><h2>AI 渗透率</h2><div class="grid g3">
    <div v-for="(v, k) in d.penetration" :key="k" class="kpi"><div class="v">{{ v.rate === null ? '—' : pct(v.rate) }}</div><div class="l">{{ k }}（{{ v.ai }}/{{ v.n }}）</div></div></div>
    <div class="tiny muted mt">{{ d.definition }}</div></div>
  <div class="grid g3 mt"><div class="card agent-card" v-for="a in d.agents" :key="a.key">
    <div class="row"><span class="ic">{{ a.icon }}</span><div class="grow"><b>{{ a.name }}</b><div class="tiny muted">牵引模块：{{ a.module }}</div></div></div>
    <div class="small mt">{{ a.duty }}</div>
    <div class="tiny muted mt">输入：{{ a.inputs }}<br>输出：{{ a.outputs }}</div>
    <div class="row wrap mt small"><span class="chip blue">调用 {{ a.runs }}</span><span class="chip green" v-if="a.runs">成功 {{ pct(a.ok / a.runs) }}</span>
      <span class="chip" v-if="a.avg_latency_s !== null">均 {{ a.avg_latency_s }}s</span>
      <span class="chip orange" v-if="a.findings.open">待处理 {{ a.findings.open }}</span><span class="chip" v-if="a.findings.resolved">闭环 {{ a.findings.resolved }}</span>
      <span class="chip" v-if="a.dismiss_rate !== null">误报率 {{ pct(a.dismiss_rate) }}</span></div>
    <div class="tiny muted mt" v-if="a.last">最近运行 {{ fmtDT(a.last) }}</div></div></div></div><div v-else class="empty">加载中…</div>`,
  data: () => ({ d: null }),
  async mounted() { this.d = await GET("/api/agents"); },
  methods: { pct, fmtDT },
};

const AgentsHub = {
  components: { AgentsCenter, Ask, Metrics },
  template: `<div><div class="row between wrap mb"><span></span><div class="seg">
    <button v-for="t in tabs" :key="t[0]" :class="{on: tab === t[0]}" @click="setTab(t[0])">{{ t[1] }}</button></div></div>
    <agents-center v-if="tab === 'agents'"></agents-center><ask v-else-if="tab === 'ask'"></ask><metrics v-else></metrics></div>`,
  data: () => ({ tab: "agents" }),
  computed: { tabs: () => [["agents", "🤖 智能体"], ["ask", "💬 问数"], ["metrics", "📊 应用成效"]] },
  created() { this.tab = store.route.params.tab || "agents"; },
  methods: { setTab(t) { this.tab = t; history.replaceState(null, "", `#/agents?tab=${t}`); } },
};

// 报表模板编辑（设置页内）
const TemplateEditor = {
  template: `<div class="card"><div class="row between"><h2>周报/月报模板</h2><div class="seg"><button :class="{on: kind === 'week'}" @click="kind = 'week'; load()">周报</button><button :class="{on: kind === 'month'}" @click="kind = 'month'; load()">月报</button></div></div>
    <div class="tiny muted">报表Agent 严格按模板逐栏撰写：每栏的标题、写作要求、字数上限由此定义；表格数据由系统统计。</div>
    <div v-if="t"><div class="field mt"><label class="f">报告标题（{project} 替换为项目名）</label><input class="in" v-model="t.title"></div>
      <div class="card flat mt" v-for="(s, i) in t.sections" :key="s.key"><div class="row"><input class="in" style="max-width:260px" v-model="s.title">
        <span class="chip">{{ s.type === 'list' ? '列表' : '叙述' }}</span><span class="chip blue" v-if="s.table">附表：{{ tables[s.table] }}</span><div class="grow"></div>
        <label class="small" v-if="s.type === 'narrative'">字数≤ <input class="in" type="number" style="width:80px;display:inline-block" v-model.number="s.max_chars"></label>
        <button class="btn ghost sm" @click="t.sections.splice(i, 1)">删除</button></div>
        <textarea class="in mt" rows="2" v-model="s.instruction" placeholder="写作要求"></textarea></div>
      <div class="row mt"><button class="btn primary" @click="save">保存模板</button><button class="btn" @click="reset">恢复默认</button></div></div></div>`,
  data: () => ({ kind: "week", t: null, tables: { progress: "形象进度", milestones: "节点预测", output: "产值", safety: "安全隐患", issues: "问题清单", next: "下期计划" } }),
  mounted() { this.load(); },
  methods: {
    async load() { this.t = await GET(`/api/reports/template/${this.kind}`); },
    async save() { try { this.t = await PUT(`/api/reports/template/${this.kind}`, this.t); toast("模板已保存"); } catch (e) { toast(e.message, true); } },
    async reset() { if (!confirm("恢复默认模板？")) return; await DEL(`/api/reports/template/${this.kind}`); this.load(); },
  },
};
