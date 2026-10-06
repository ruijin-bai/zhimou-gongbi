/* 领导项目总览 / 全屏展示：只看数据与现状，不操作。每分钟自动刷新。 */
const Cockpit = {
  components: { BarChart },
  template: `<div :class="['cockpit', full ? 'full' : '']" v-if="d">
  <div class="cp-head"><div><div class="cp-eyebrow">项目总览 · {{ d.kpis.day }}<span v-if="d.kpis.p6"> · P6 数据日期 {{ d.kpis.p6.data_date }}</span>
      <span v-if="sim" class="chip yellow" style="margin-left:8px">仿真数据</span></div><h1>{{ d.project.name }}</h1></div>
    <div class="row"><button class="btn sm" @click="toggleFull">{{ full ? '退出全屏' : '全屏展示' }}</button></div></div>

  <div class="cp-kpis">
    <div :class="['cp-kpi', ms ? probClass(ms.on_time_prob) : '']"><div class="cp-k-l">下一关键节点 · 按期概率</div><template v-if="ms"><div class="cp-k-name">{{ ms.name }}</div>
      <div class="cp-k-v">{{ probText(ms.on_time_prob) }}</div><div class="cp-k-s">P6 {{ ms.p6_date }} · 预测 {{ ms.forecast }}</div></template><div v-else class="cp-k-v">—</div></div>
    <div class="cp-kpi"><div class="cp-k-l">上周产值</div><div class="cp-k-v">{{ money(d.kpis.output.week, '') }}</div>
      <div class="cp-k-s">计划 {{ money(d.kpis.output.week_planned, '') }} · 前一周 {{ money(d.kpis.output.prev_week, '') }} {{ d.currency }}</div></div>
    <div class="cp-kpi"><div class="cp-k-l">今日现场记录（人）</div><div class="cp-k-v">{{ d.kpis.logs.done }}<small>/ {{ d.kpis.logs.expected }}</small></div>
      <div class="cp-k-s">随手记 {{ d.kpis.logs.notes_today }} 条</div></div>
    <div class="cp-kpi"><div class="cp-k-l">上周确认（人）</div><div class="cp-k-v">{{ d.kpis.weeks.last }}<small>/ {{ d.kpis.weeks.expected }}</small></div>
      <div class="cp-k-s">技术员确认后自动回填进度</div></div></div>

  <div class="cp-sec">进度 · 质量 · 安全</div>
  <div class="cp-signals">
    <div :class="['cp-signal', d.kpis.alerts.red ? 'red' : '']"><div class="cp-sig-ic"><ic n="trend"></ic></div><div><div class="cp-sig-n">进度</div><div class="cp-sig-v">{{ d.kpis.alerts.red }}</div>
      <div class="cp-sig-l">关键路径红色预警<span v-if="d.kpis.alerts.orange"> · 橙色 {{ d.kpis.alerts.orange }}</span></div></div></div>
    <div :class="['cp-signal', d.kpis.quality.overdue ? 'red' : '']"><div class="cp-sig-ic"><ic n="search"></ic></div><div><div class="cp-sig-n">质量</div><div class="cp-sig-v">{{ d.kpis.quality.open }}</div>
      <div class="cp-sig-l">未闭环问题 · 超期 {{ d.kpis.quality.overdue }} · 待执行质控提醒 {{ d.kpis.quality.reminders }}</div></div></div>
    <div :class="['cp-signal', d.kpis.safety.high ? 'red' : '']"><div class="cp-sig-ic"><ic n="helmet"></ic></div><div><div class="cp-sig-n">安全</div><div class="cp-sig-v">{{ d.kpis.safety.open }}</div>
      <div class="cp-sig-l">未闭环隐患 · 高风险 {{ d.kpis.safety.high }} · 超期 {{ d.kpis.safety.overdue }} · 累计闭环 {{ d.kpis.safety.resolved }}</div></div></div></div>

  <div class="grid g2 stack mt2">
    <div class="card"><h2><ic n="compass"></ic>今日要点（简报）</h2>
      <template v-if="d.brief"><div><b>{{ d.brief.headline }}</b></div>
        <div class="brief-item" v-for="(it, i) in d.brief.items" :key="i"><span :class="['lv-dot', it.level]"></span>
          <div class="grow small"><b>[{{ it.area }}] {{ it.title }}</b><div class="muted">{{ it.detail }} → {{ it.action }}</div></div></div></template>
      <div class="muted small" v-else>今日简报暂未生成</div></div>
    <div class="card scroll-x"><h2>关键节点</h2><table class="t"><thead><tr><th>节点</th><th>P6</th><th>预测</th><th>P80</th><th>按期概率</th></tr></thead>
      <tbody><tr v-for="m in d.milestones" :key="m.code"><td>{{ m.name }}</td><td class="nowrap">{{ m.p6_date }}</td><td class="nowrap">{{ m.forecast }}</td><td class="nowrap">{{ m.p80 }}</td>
        <td><span :class="['chip', probClass(m.on_time_prob)]">{{ probText(m.on_time_prob) }}</span></td></tr>
        <tr v-if="!d.milestones.length"><td colspan="5" class="muted">暂无预测</td></tr></tbody></table></div></div>

  <div class="card scroll-x mt2" v-if="comps.length"><div class="row between"><h2>分包单位一览</h2></div>
    <table class="t"><thead><tr><th>单位</th><th class="right">今日记录</th><th class="right">安全未闭环</th><th class="right">超期</th><th class="right">受影响预警</th></tr></thead>
      <tbody><tr v-for="c in comps" :key="c.company"><td><b>{{ c.company }}</b></td><td class="right">{{ c.record_today }}/{{ c.techs }}</td><td class="right">{{ c.safety_open }}</td>
        <td class="right"><span :class="['chip', c.safety_overdue ? 'red' : '']">{{ c.safety_overdue }}</span></td><td class="right">{{ c.alerts }}</td></tr></tbody></table></div>

  <div class="card mt2"><div class="row between"><h2>周产值（近16周）</h2><span class="tiny muted">单位：{{ d.currency }}</span></div>
    <bar-chart :items="bars" :height="full ? 220 : 170" :dark="full" :fmt="v => money(v, d.currency)"></bar-chart></div>
</div><div v-else class="cockpit empty">加载中…</div>`,
  data: () => ({ d: null, comps: [], full: false, t: null }),
  computed: {
    ms() { return this.d.kpis.milestone; },
    sim() { return !!(this.d.project && JSON.parse(this.d.project.config_json || "{}").simulation); },
    bars() { const n = this.d.output_series.length; return this.d.output_series.map((w, i) => ({ label: w.week.slice(5), value: w.record_actual ?? w.system, target: w.planned, muted: i === n - 1, name: i === n - 1 ? "本周至今" : "实际" })); },
  },
  async mounted() { await this.load(); this.t = setInterval(() => this.load(), 60000); },
  unmounted() { clearInterval(this.t); if (document.fullscreenElement) document.exitFullscreen().catch(() => null); },
  methods: {
    go, homeOf, money, probText, probClass,
    async load() { this.d = await GET("/api/cockpit"); this.comps = await GET("/api/companies"); },
    toggleFull() {
      this.full = !this.full;
      try { if (this.full) document.documentElement.requestFullscreen(); else if (document.fullscreenElement) document.exitFullscreen(); } catch (_) { /* 不支持全屏时仍可用 */ }
    },
  },
};
