/* 领导驾驶舱 / 大屏：只看数据与现状，不操作。每分钟自动刷新。 */
const Cockpit = {
  components: { BarChart },
  template: `<div :class="['cockpit', full ? 'full' : '']" v-if="d">
  <div class="row between wrap mb"><div><h1>{{ d.project.name }}</h1><div class="small muted">项目驾驶舱 · {{ d.kpis.day }}<span v-if="d.kpis.p6"> · P6 数据日期 {{ d.kpis.p6.data_date }}</span>
      <span v-if="sim" class="chip yellow" style="margin-left:6px">仿真数据</span></div></div>
    <div class="row"><button class="btn sm" @click="toggleFull">{{ full ? '退出大屏' : '大屏' }}</button><button class="btn sm" v-if="!full" @click="go(isTech() ? 'home' : 'work')">返回</button></div></div>
  <div class="grid g4">
    <div class="kpi"><div class="l">下一关键节点</div><template v-if="ms"><div class="small" style="margin-top:4px">{{ ms.name }}</div>
      <div class="hero-num">{{ probText(ms.on_time_prob) }}</div><div class="small muted">按期概率 · P6 {{ ms.p6_date }} · 预测 {{ ms.forecast }}</div></template><div v-else class="hero-num">—</div></div>
    <div class="kpi"><div class="l">上周产值</div><div class="hero-num">{{ money(d.kpis.output.week, '') }}</div>
      <div class="small muted">计划 {{ money(d.kpis.output.week_planned, '') }} · 前一周 {{ money(d.kpis.output.prev_week, '') }} {{ d.currency }}</div></div>
    <div class="kpi"><div class="l">安全隐患（未闭环 / 高风险）</div><div class="hero-num">{{ d.kpis.safety.open }}<span class="small"> / {{ d.kpis.safety.high }}</span></div>
      <div class="small muted">超期 {{ d.kpis.safety.overdue }} · 累计闭环 {{ d.kpis.safety.resolved }}</div></div>
    <div class="kpi"><div class="l">今日现场记录（人）</div><div class="hero-num">{{ d.kpis.logs.done }}<span class="small"> / {{ d.kpis.logs.expected }}</span></div>
      <div class="small muted">随手记 {{ d.kpis.logs.notes_today }} 条 · 上周确认 {{ d.kpis.weeks.last }}/{{ d.kpis.weeks.expected }} · 红色预警 {{ d.kpis.alerts.red }}</div></div></div>
  <div class="grid g2 stack mt">
    <div class="card"><h2>🧭 今日要点（简报Agent）</h2>
      <template v-if="d.brief"><div class="mt"><b>{{ d.brief.headline }}</b></div>
        <div class="brief-item" v-for="(it, i) in d.brief.items" :key="i"><span :class="['lv-dot', it.level]"></span>
          <div class="grow small"><b>[{{ it.area }}] {{ it.title }}</b><div class="muted">{{ it.detail }} → {{ it.action }}</div></div></div></template>
      <div class="muted small mt" v-else>今日简报尚未生成</div></div>
    <div class="card"><h2>关键节点</h2><table class="t"><thead><tr><th>节点</th><th>P6</th><th>预测</th><th>P80</th><th>按期概率</th></tr></thead>
      <tbody><tr v-for="m in d.milestones" :key="m.code"><td>{{ m.name }}</td><td class="nowrap">{{ m.p6_date }}</td><td class="nowrap">{{ m.forecast }}</td><td class="nowrap">{{ m.p80 }}</td>
        <td><span :class="['chip', probClass(m.on_time_prob)]">{{ probText(m.on_time_prob) }}</span></td></tr>
        <tr v-if="!d.milestones.length"><td colspan="5" class="muted">尚无预测</td></tr></tbody></table></div></div>
  <div class="card mt"><div class="row between"><h2>周产值（近16周）</h2><span class="tiny muted">柱：实际 · 横线：计划 · {{ d.currency }}</span></div>
    <bar-chart :items="bars" :height="full ? 220 : 170" dark :fmt="v => money(v, d.currency)"></bar-chart></div>
</div><div v-else class="cockpit empty">加载中…</div>`,
  data: () => ({ d: null, full: false, t: null }),
  computed: {
    ms() { return this.d.kpis.milestone; },
    sim() { return !!(this.d.project && JSON.parse(this.d.project.config_json || "{}").simulation); },
    bars() { const n = this.d.output_series.length; return this.d.output_series.map((w, i) => ({ label: w.week.slice(5), value: w.record_actual ?? w.system, target: w.planned, muted: i === n - 1, name: i === n - 1 ? "本周至今" : "实际" })); },
  },
  async mounted() { await this.load(); this.t = setInterval(() => this.load(), 60000); },
  unmounted() { clearInterval(this.t); if (document.fullscreenElement) document.exitFullscreen().catch(() => null); },
  methods: {
    go, isTech, money, probText, probClass,
    async load() { this.d = await GET("/api/cockpit"); },
    toggleFull() {
      this.full = !this.full;
      try { if (this.full) document.documentElement.requestFullscreen(); else if (document.fullscreenElement) document.exitFullscreen(); } catch (_) { /* 不支持全屏时仍可用 */ }
    },
  },
};
