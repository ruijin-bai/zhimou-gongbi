/* x_subprofile：分包综合履约画像（2026-10-08 增补能力 9）。“现场”线安全、质量之后的一个页签，给工程主管、安全主管、项目经理。
   每家分包一张卡：近 30 天安全、质量、进度预警、联系单（工程主管另有周确认按时率；项目经理不看日志填报）；
   数字由系统统计，AI 只写一段评价并经数字核对。不排名、不打分、不写罚款。 */
const SubProfilePage = {
  template: `<div><page-head title="分包履约画像" purpose="每家分包近 30 天的安全、质量、进度和联系单情况，供管理参考，不排名"></page-head>
    <load-state class="mb" v-if="!d || err" :loading="!d && !err" :error="err" @retry="load"></load-state>
    <template v-if="d"><div class="sp-grid" v-if="d.items.length"><div class="card sp-card" v-for="p in d.items" :key="p.company">
        <div class="row between"><h2>{{ p.company }}</h2><span class="tiny muted">技术员 {{ p.techs }} 人 · {{ p.since.slice(5) }} ~ {{ p.until.slice(5) }}</span></div>
        <div class="sp-eval"><span class="chip blue" v-if="p.eval.source === 'ai'">AI 评价 · 数字已核对</span><span class="chip" v-else-if="p.eval.source === 'mock'">离线模拟模型</span><span class="chip" v-else>系统统计</span> {{ p.eval.text }}</div>
        <div class="tiny muted" v-if="p.eval.note">{{ p.eval.note }}</div>
        <table class="t mt"><tbody>
          <tr><td>安全隐患</td><td>{{ p.safety.n }} 项<span class="muted">（高风险 {{ p.safety.high }}）</span></td><td>闭环 {{ p.safety.closed }} · 平均 {{ dd(p.safety.avg_days) }}</td><td :class="{red: p.safety.overdue}">超期 {{ p.safety.overdue }}</td></tr>
          <tr><td>质量问题</td><td>{{ p.quality.n }} 项</td><td>闭环 {{ p.quality.closed }} · 平均 {{ dd(p.quality.avg_days) }}</td><td :class="{red: p.quality.overdue}">超期 {{ p.quality.overdue }}</td></tr>
          <tr><td>进度预警</td><td>{{ p.progress.alerts }} 条<span class="muted">（红 {{ p.progress.red }}）</span></td><td>负责作业 {{ p.progress.acts }} 项</td><td>属实 {{ p.progress.confirmed }}</td></tr>
          <tr><td>工作联系单</td><td>{{ p.letters.n }} 份</td><td>24 小时内签收 {{ p.letters.acked_24h }}{{ p.letters.rate === null ? '' : '（' + p.letters.rate + '%）' }}</td><td :class="{red: p.letters.overdue}">超期未回复 {{ p.letters.overdue }}</td></tr>
          <tr v-if="p.logs"><td>周确认</td><td>{{ p.logs.weeks }} 份</td><td>按时 {{ p.logs.on_time }}{{ p.logs.rate === null ? '' : '（' + p.logs.rate + '%）' }}</td><td></td></tr>
        </tbody></table></div></div>
      <div class="card" v-else><empty-state compact reason="还没有标注所属分包单位的账号，无法按单位统计。请系统管理员在账号里填写“所属分包单位”。"></empty-state></div>
      <div class="tiny muted mt">数字取自系统已确认的隐患、质量问题、进度预警和联系单；AI 只写评价，数字逐个与统计核对，不过则显示系统统计句。</div></template></div>`,
  data: () => ({ d: null, err: null }),
  mounted() { this.load(); },
  methods: {
    dd(v) { return v === null || v === undefined ? "—" : v + " 天"; },
    async load() { this.err = null; try { this.d = await GET("/api/sub-profiles"); } catch (e) { this.err = e; } },
  },
};
EXT.route("subs", SubProfilePage);
EXT.nav(["eng_sup", "safety_sup", "manager"], { k: "subs", route: "subs", label: "分包履约画像", short: "履约画像", icon: "users", line: "site", after: "quality" });
