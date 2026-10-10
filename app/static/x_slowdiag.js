/* x_slowdiag：预警详情里的“慢在哪”（2026-10-08 增补能力 4）。
   程序先按近 14 天挂接该作业的日志统计停工、设备、材料、人员、天气、图纸、待验收信号（天数 + 日志编号），
   进度智能体只写一句归因，日志编号与数字逐一核对，不过或模型不可用显示系统统计句。
   10-10 改版：zb-card；来源标签按实际来源写（AI / 离线模拟模型 / 系统统计）；不露 L123 这类内部编号，链接写“日志 N”；手机上表格改为卡片行。 */
const SlowDiag = {
  template: `<section class="zb-card rp-sec rp-sd" v-if="d"><div class="zb-ch"><ic n="search"></ic><h2>慢在哪</h2>
      <span :class="['zb-src', {ai: d.source === 'ai' && !mock}]">{{ d.source === 'ai' ? (mock ? '离线模拟模型 · 已核对' : 'AI 归因 · 已核对') : d.source === 'mock' ? '离线模拟模型' : '系统统计' }}</span>
      <span class="tiny muted">近 14 天 {{ d.logs }} 份相关日志</span></div>
    <div class="sd-lead" v-html="cite(d.text)"></div>
    <div class="tiny muted" v-if="d.note">{{ d.note }}</div>
    <table class="t mt rp-sd-t" v-if="d.signals.length"><thead><tr><th>原因类别</th><th class="right">出现天数</th><th>日志</th><th>摘录</th></tr></thead>
      <tbody><tr v-for="s in d.signals" :key="s.type"><td data-l="原因"><b>{{ s.name }}</b></td><td class="right" data-l="出现天数">{{ s.days }} 天</td>
        <td class="small" data-l="日志"><a v-for="(i, k) in s.refs" :key="i" class="sd-ref" @click="go('log', {id: i})">日志 {{ k + 1 }}</a></td>
        <td class="small muted" data-l="摘录">{{ s.samples.map((x) => x.date.slice(5) + ' ' + x.text).join('；') }}</td></tr></tbody></table>
    <div class="tiny muted mt" v-if="d.avg_labor !== null || d.avg_machinery !== null">同期日均：人员 {{ d.avg_labor === null ? '未记' : d.avg_labor + ' 人' }} · 机械 {{ d.avg_machinery === null ? '未记' : d.avg_machinery + ' 台' }}</div></section>`,
  data: () => ({ d: null }),
  computed: { mock: () => !!(store.me && store.me.ai && store.me.ai.provider === "mock") },
  async mounted() {
    const id = store.route && store.route.params && store.route.params.id;
    if (!id || !["manager", "eng_sup", "leader"].includes(store.me.user.role)) return;
    try { this.d = await GET(`/api/alerts/${id}/slow-diag`, { quiet: true }); } catch (_) { this.d = null; }
  },
  methods: {
    go,
    cite(t) { return String(t || "").replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c])).replace(/\[L(\d+)\]/g, '<span class="rv-cite">日志</span>'); },
  },
};
EXT.slot("bottom:alert", SlowDiag, { id: "slowdiag" });
