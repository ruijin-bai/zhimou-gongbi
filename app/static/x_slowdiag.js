/* x_slowdiag：预警详情里的“慢在哪”（2026-10-08 增补能力 4）。
   程序先按近 14 天挂接该作业的日志统计停工、设备、材料、人员、天气、图纸、待验收信号（天数 + 日志编号），
   进度智能体只写一句归因，日志编号与数字逐一核对，不过或模型不可用显示系统统计句。 */
const SlowDiag = {
  template: `<div class="card" v-if="d"><div class="row between"><h2><ic n="search"></ic> 慢在哪</h2><span class="tiny muted">近 14 天 {{ d.logs }} 份相关日志</span></div>
    <div class="sd-lead"><span class="chip blue" v-if="d.source === 'ai'">AI 归因 · 已核对</span><span class="chip" v-else-if="d.source === 'mock'">离线模拟模型</span><span class="chip" v-else>系统统计</span> <span v-html="cite(d.text)"></span></div>
    <div class="tiny muted" v-if="d.note">{{ d.note }}</div>
    <table class="t mt" v-if="d.signals.length"><thead><tr><th>原因类别</th><th class="right">出现天数</th><th>日志</th><th>摘录</th></tr></thead>
      <tbody><tr v-for="s in d.signals" :key="s.type"><td>{{ s.name }}</td><td class="right">{{ s.days }}</td>
        <td class="small"><a v-for="i in s.refs" :key="i" class="sd-ref" @click="go('log', {id: i})">L{{ i }}</a></td>
        <td class="small muted">{{ s.samples.map((x) => x.date.slice(5) + ' ' + x.text).join('；') }}</td></tr></tbody></table>
    <div class="tiny muted mt" v-if="d.avg_labor !== null || d.avg_machinery !== null">同期日均：人员 {{ d.avg_labor === null ? '未记' : d.avg_labor + ' 人' }} · 机械 {{ d.avg_machinery === null ? '未记' : d.avg_machinery + ' 台' }}</div></div>`,
  data: () => ({ d: null }),
  async mounted() {
    const id = store.route && store.route.params && store.route.params.id;
    if (!id || !["manager", "eng_sup", "leader"].includes(store.me.user.role)) return;
    try { this.d = await GET(`/api/alerts/${id}/slow-diag`, { quiet: true }); } catch (_) { this.d = null; }
  },
  methods: {
    go,
    cite(t) { return String(t || "").replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c])).replace(/\[L(\d+)\]/g, '<span class="rv-cite">L$1</span>'); },
  },
};
EXT.slot("bottom:alert", SlowDiag, { id: "slowdiag" });
