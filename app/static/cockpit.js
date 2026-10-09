/* 领导项目总览 / 全屏展示：只看数据与现状，不操作。每分钟自动刷新。
   简报结论已失效、改由系统按当前事实生成时（source === 'system'），结论行标“系统按当前事实生成”并写明原因（AC-3.5）。 */
const Cockpit = {
  template: `<div :class="['cockpit', full ? 'full' : '']" v-if="d">
  <section :class="full ? 'cp-head' : 'home-hero cp-hero'"><div :class="full ? '' : 'hero-img'"><span class="hero-demo" v-if="!full" title="装饰图，不是本项目现场照片">示意图</span>
  <page-head page="cockpit"><template #meta>{{ d.project.name }} · {{ d.kpis.day }}<template v-if="d.kpis.p6"> · P6 数据日期 {{ d.kpis.p6.data_date }}</template></template>
    <template #actions><button class="btn sm" @click="toggleFull"><ic n="layers"></ic>{{ full ? '退出全屏' : '全屏展示' }}</button></template></page-head></div></section>

  <div class="cp-signals">
    <div :class="['cp-signal', d.kpis.alerts.red ? 'red' : '']"><div class="cp-sig-n"><ic n="trend"></ic>进度</div><div class="cp-sig-v">{{ d.kpis.alerts.red }}</div>
      <div class="cp-sig-l">关键路径红色预警<span v-if="d.kpis.alerts.orange"> · 橙色 {{ d.kpis.alerts.orange }}</span></div></div>
    <div :class="['cp-signal', d.kpis.quality.overdue ? 'red' : '']"><div class="cp-sig-n"><ic n="search"></ic>质量</div><div class="cp-sig-v">{{ d.kpis.quality.open }}</div>
      <div class="cp-sig-l">未闭环问题 · 超期 {{ d.kpis.quality.overdue }} · 待执行质控提醒 {{ d.kpis.quality.reminders }}</div></div>
    <div :class="['cp-signal', d.kpis.safety.high ? 'red' : '']"><div class="cp-sig-n"><ic n="helmet"></ic>安全</div><div class="cp-sig-v">{{ d.kpis.safety.open }}</div>
      <div class="cp-sig-l">未闭环隐患 · 高风险 {{ d.kpis.safety.high }} · 超期 {{ d.kpis.safety.overdue }} · 累计闭环 {{ d.kpis.safety.resolved }}</div></div></div>

  <div :class="['cp-lower', showOutput ? 'two' : '']">
    <div class="card cp-axes" v-if="d.milestones.length && !full"><h2>关键节点 · 按期概率</h2>
      <div class="cp-axis" v-for="m in d.milestones" :key="m.code"><div class="fc-mh"><div><b>{{ m.short_name || m.name }}</b><div class="tiny muted">P6 {{ m.p6_date }} · 预测 {{ m.forecast }}</div></div>
          <div :class="['fc-prob', probClass(m.on_time_prob)]" :title="m.prob_text"><b>{{ m.prob_label || probText(m.on_time_prob) }}</b><span>{{ m.prob_detail || '按期概率' }}</span></div></div>
        <div class="fc-axis" v-if="m.p50 && m.p80"><div class="fc-bar"></div><div class="fc-band" :style="band(m)"></div><div class="fc-p6" :style="{left: at(m, m.p6_date)}"></div><div class="fc-dot" :style="{left: at(m, m.forecast)}"></div>
          <span class="fc-lb t" :style="{left: at(m, m.p6_date)}"><b>P6 计划</b> {{ m.p6_date.slice(5) }}</span><span class="fc-lb b" :style="{left: at(m, m.p50)}">P50 {{ m.p50.slice(5) }}</span><span class="fc-lb b" :style="{left: at(m, m.p80)}">P80 {{ m.p80.slice(5) }}</span></div></div></div>
    <div class="card scroll-x" v-else><h2>关键节点 · 按期概率</h2><table class="t cp-ms"><thead><tr><th>节点</th><th>P6 计划</th><th>预测</th><th>P80</th><th class="right">按期概率</th></tr></thead>
      <tbody><tr v-for="m in d.milestones" :key="m.code"><td><b>{{ m.short_name || m.name }}</b></td><td class="nowrap">{{ m.p6_date }}</td><td class="nowrap">{{ m.forecast }}</td><td class="nowrap">{{ m.p80 }}</td>
        <td class="right"><span :class="['chip', probClass(m.on_time_prob)]" :title="m.prob_text">{{ m.prob_label || probText(m.on_time_prob) }}</span>
          <div class="tiny muted" v-if="m.prob_detail">{{ m.prob_detail }}</div></td></tr>
        <tr v-if="!d.milestones.length"><td colspan="5"><empty-state compact reason="还没有预测。需要项目部先导入 P6 计划并运行预测。"></empty-state></td></tr></tbody></table></div>
    <div class="card cp-out" v-if="showOutput"><h2>上周产值</h2><div class="cp-k-v">{{ money(d.kpis.output.week, '') }}<small>{{ d.currency }}</small></div>
      <div class="cp-k-s">计划 {{ money(d.kpis.output.week_planned, '') }} · 前一周 {{ money(d.kpis.output.prev_week, '') }}</div>
      <div class="cp-k-s" v-if="d.kpis.output.week_source === 'system'"><trust-split :self="d.kpis.output.week_self" :approved="d.kpis.output.week_approved" :fmt="(v) => money(v, '')"></trust-split></div></div></div>

  <div class="card mt2" v-if="showBrief"><h2><ic n="compass"></ic>今日要点（简报）</h2>
    <template v-if="d.brief"><div class="cp-brief-h"><span class="chip" v-if="d.brief.source === 'system'">系统按当前事实生成</span> {{ d.brief.headline }}</div>
      <div class="tiny muted" v-if="d.brief.source === 'system' && d.brief.note">{{ d.brief.note }}</div>
      <div class="brief-item" v-for="(it, i) in d.brief.items" :key="i"><span :class="['lv-dot', it.level]"></span>
        <div class="grow small"><b>[{{ it.area }}] {{ it.title }}</b><div class="muted">{{ it.detail }} → {{ it.action }}</div></div></div></template>
    <div class="cp-empty" v-else><span class="cp-empty-i"><ic n="file"></ic></span>今日简报暂未生成。简报只写进度、质量、安全。</div></div>

  <div class="card scroll-x mt2" v-if="comps.length && showComps"><div class="row between"><h2>分包单位一览</h2></div>
    <table class="t"><thead><tr><th>单位</th><th class="right">安全未闭环</th><th class="right">超期</th><th class="right">受影响预警</th></tr></thead>
      <tbody><tr v-for="c in comps" :key="c.company"><td><b>{{ c.company }}</b></td><td class="right"><span class="cp-hb"><i :style="{width: bar(c.safety_open)}"></i></span>{{ c.safety_open }}</td>
        <td class="right"><span class="cp-hb red" v-if="c.safety_overdue"><i :style="{width: bar(c.safety_overdue)}"></i></span><span :class="['chip', c.safety_overdue ? 'red' : '']">{{ c.safety_overdue }}</span></td><td class="right">{{ c.alerts }}</td></tr></tbody></table></div>
  <ai-note v-if="showBrief" page="cockpit"></ai-note>
</div><div v-else class="cockpit empty">加载中…</div>`,
  data: () => ({ d: null, comps: [], full: false, t: null }),
  computed: {
    // 项目经理、安全主管只关注进度/质量/安全，不看产值；领导与工程主管保留
    // 简报、关键节点表在各岗位的 AI 首页/进度页已有完整版；总览只给没有 AI 首页的领导（大屏展示用），避免同一内容出现两次
    showBrief() { return roleOf() === "leader"; },
    // 工程主管首页已有同一张分包单位一览表，总览不再放第二份
    showComps() { return roleOf() !== "eng_sup"; },
    showOutput() { return ["leader", "eng_sup"].includes(roleOf()); },
  },
  async mounted() { await this.load(); this.t = setInterval(() => this.load(), 60000); },
  unmounted() { clearInterval(this.t); if (document.fullscreenElement) document.exitFullscreen().catch(() => null); },
  methods: {
    go, homeOf, money, probText, probClass,
    // 节点时间刻度（与进度页同一画法）：取 P6/预测/P50/P80 的最早到最晚，两头各留一周
    span(m) { const ds = [m.p6_date, m.forecast, m.p50, m.p80].filter(Boolean).map((s) => Date.parse(s)); return [Math.min(...ds) - 7 * 864e5, Math.max(...ds) + 7 * 864e5]; },
    at(m, s) { const [lo, hi] = this.span(m); return ((Date.parse(s) - lo) / (hi - lo) * 100).toFixed(2) + "%"; },
    band(m) { const a = parseFloat(this.at(m, m.p50)), b = parseFloat(this.at(m, m.p80)); return { left: a + "%", width: Math.max(b - a, 1) + "%" }; },
    // 分包单位横条：按本表最大值等比例，只是辅助看大小，数字照写
    bar(v) { const mx = Math.max(1, ...this.comps.map((c) => Math.max(c.safety_open || 0, c.safety_overdue || 0))); return Math.round((v || 0) / mx * 100) + "%"; },
    async load() { this.d = await GET("/api/cockpit"); this.comps = await GET("/api/companies"); },
    toggleFull() {
      this.full = !this.full;
      try { if (this.full) document.documentElement.requestFullscreen(); else if (document.fullscreenElement) document.exitFullscreen(); } catch (_) { /* 不支持全屏时仍可用 */ }
    },
  },
};
