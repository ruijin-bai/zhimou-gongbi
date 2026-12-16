// 问答内的现场工效与资源比选。只提供试算参数，所有结论均从服务端重查和复算。
const ResourceLens = {
  props: ["answer", "busy"],
  emits: ["ask", "open"],
  data() {
    const d = this.answer.resource, p = d.quote?.params || {};
    return { d, filter: "", group: "", limit: 5, editing: d.mode === "quote" && !d.quote,
      f: { code: "", unit: "", qty: "", people: "", machines: "", labor: "", machine: "", days: "", currency: "元", budget: "", ...p } };
  },
  computed: {
    quote() { return this.d.quote; },
    win() { return this.d.windows; },
    filtered() {
      const term = this.filter.trim().toLowerCase().replace(/(\d+)\s*号/g, "$1#");
      const site = /^\d+#(?:墩|台|段|楼)?$/.test(term);
      return this.d.rows.filter(r => (!this.group || this.group === r.team) &&
        [r.code, r.name, r.section, r.unit].some(s => {
          const value = (s || "").toLowerCase().replace(/(\d+)\s*号/g, "$1#");
          return site ? new RegExp("(^|[^0-9])" + term).test(value) : value.includes(term);
        }));
    },
    summary() {
      if (this.d.warning) return this.d.warning;
      if (this.quote) return this.answer.answer.split("\n").slice(0, 2).join(" ");
      const top = this.d.rows.filter(r => r.most && r.lowest);
      if (top.length) return top[0].team + " · " + top[0].code + " 在同作业同单位的 " + top[0].peers + " 支队伍中，人日投入最多，人日产出最低（含并列）。";
      if (!this.d.rows.length) return this.answer.answer.split("\n").pop();
      if (this.d.mode === "quote") return "选择作业和计量单位，填写可调人机上限和日单价。";
      return this.d.rows.some(r => r.peers) ? "同作业同单位分别比较，投入与产出变化需结合工序和班次核实。" : "没有可横向比较的同作业同单位分包组合，单列各期投入和产出。";
    },
  },
  methods: {
    edit(r) {
      if (r) this.f = { code:r.code, unit:r.unit, qty:"", people:"", machines:"", labor:"", machine:"", days:"", currency:"元", budget:"" };
      this.editing = true;
      this.$nextTick(() => { this.$refs.form?.scrollIntoView({block:"nearest"}); this.$refs.target?.focus({preventScroll:true}); });
    },
    solve() {
      const f = this.f;
      this.$emit("ask", "资源比选 " + f.code.trim() + "，目标" + f.qty + f.unit.trim() + "，限" + f.days +
        "天，每天最多" + f.people + "人" + f.machines + "台，人工" + f.labor + f.currency + "/人天，机械" + f.machine +
        f.currency + "/台天" + (f.budget !== "" && f.budget != null ? "，预算" + f.budget + f.currency : "") + (f.conservative ? "，按样本低值" : ""));
    },
    metric(d, k) { return d && d[k] != null ? Number(d[k].toFixed(4)).toLocaleString("zh-CN",{maximumFractionDigits:4}) : "—"; },
    cost(s) { return Number(s).toLocaleString("zh-CN",{maximumFractionDigits:2}) + " " + this.fmtCurrency(); },
    fmtCurrency() { return this.quote.params.currency; },
  },
  template: `<div class="rs-lens">
  <div class="rs-line"><strong>{{ d.mode === 'quote' ? '资源比选' : '分包投入与产出' }}</strong>
    <small class="muted">进度智能体 · {{ d.source }}</small></div>
  <div class="small muted">{{ win[1][0] }} 至 {{ win[1][1] }}　对照 {{ win[0][0] }} 至 {{ win[0][1] }}<span v-if="d.batch">　计划批次 {{ d.batch }}</span></div>
  <p class="rs-head">{{ summary }}</p>
  <div class="small" v-if="d.focus">建议先查　{{ d.focus }}</div>
  <template v-if="!quote">
    <div class="rs-line rs-filter" v-if="d.rows.length">
      <select class="in" aria-label="筛选分包" v-model="group"><option value="">全部分包</option><option v-for="t in [...new Set(d.rows.map(r => r.team))]" :key="t">{{ t }}</option></select>
      <input class="in" v-model="filter" placeholder="筛选区段、工序或作业编号" aria-label="筛选区段、工序或作业编号">
      <small class="muted">{{ filtered.length }} 组</small></div>
    <article v-for="(r,i) in filtered.slice(0,limit)" :key="[r.team,r.code,r.unit,i].join('|')" class="rs-item">
      <div class="rs-line"><b>{{ r.team }} · {{ r.name }} <span class="muted">{{ r.code }}</span></b>
        <button type="button" class="btn sm" @click="edit(r)">按此作业比选</button></div>
      <div class="small muted">{{ r.section }} · {{ r.unit }}　{{ r.peers ? '同组 ' + r.peers + ' 支队伍' : '无横向排名' }}<span v-if="r.most"> · 人日投入最多</span><span v-if="r.lowest"> · 人日产出最低</span></div>
      <div class="rs-stats"><div v-for="m in [['核定量','approved'],['人日','people'],['台日','machines'],['产出 / 人日','rate']]" :key="m[1]">
        <small class="muted">{{ m[0] }}</small><b>{{ metric(r.now,m[1]) }}</b><small class="muted">前期 {{ metric(r.old,m[1]) }}</small>
      </div></div>
      <div class="small"><span v-if="r.now.reported != null">另有自报 {{ r.now.reported }}{{ r.unit }}　</span>{{ r.now.date }} 累计完成 {{ r.now.pct == null ? '待核' : r.now.pct + '%' }} · 同日计划 {{ r.now.plan == null ? '待核' : r.now.plan + '%' }}<span v-if="r.now.gap != null"> · 偏差 {{ r.now.gap }} 个百分点</span></div>
      <div class="rs-flags" v-if="r.flags.length">{{ r.flags.join(' · ') }}</div>
      <div class="small" v-if="r.now.reasons.length">未计工效　{{ r.now.reasons.join('、') }}</div>
      <details><summary>核对两期依据</summary>
        <div v-for="(w,j) in [r.now,r.old]" :key="j" class="rs-source small">
          <b>{{ j ? '前期' : '本期' }}</b>　
          <template v-if="w">{{ w.date }} · <span v-if="w.approved != null">核定 {{ w.approved }}{{ r.unit }} · </span><span v-if="w.reported != null">自报 {{ w.reported }}{{ r.unit }} · </span>完成率 {{ w.pct == null ? '待核' : w.pct + '%' }} · 计划 {{ w.plan == null ? '待核' : w.plan + '%' }}
          <div>{{ w.reasons.join('、') || '核定量 ÷ 同源人日，共 ' + w.days + ' 个记录日' }}</div>
          <button v-for="v in w.refs" :key="v" type="button" class="ref" @click="$emit('open','L'+v)">L{{ v }}</button></template>
          <template v-else>无同口径依据</template></div>
      </details></article>
    <button v-if="filtered.length > limit" class="btn sm" @click="limit += 10">继续展开</button>
    <div v-if="d.total > d.rows.length" class="small muted">共 {{ d.total }} 组，显示前 {{ d.rows.length }} 组。提问加“分包=名称”或“区段=名称”可缩小范围。</div>
    <div class="small muted" v-if="d.skipped && Object.keys(d.skipped).length">项目同期未计入　<span v-for="(n,k) in d.skipped" :key="k">{{ k }} {{ n }} 条　</span></div>
    <p class="small muted">工效只计可核对的核定量和专属投入。完成率沿用填报值，计划取现行批次同日值，不按数量推算。— 表示无法确认。</p>
    <button v-if="!editing" class="btn sm" @click="edit()">填写资源比选条件</button>
  </template>
  <template v-else>
    <div class="small muted"><template v-if="quote.profiles">人机上限内 {{ quote.eligible }} / {{ quote.profiles }} 种配置</template><template v-else>缺少可比配置，暂不估算成本</template> · 人工 {{ cost(quote.params.labor) }}/人天 · 机械 {{ cost(quote.params.machine) }}/台天</div>
    <article class="rs-item" v-for="item in quote.alternatives" :key="item.labels[0]">
      <div class="rs-line"><b>{{ item.labels.join(' / ') }}</b><strong>{{ cost(item.cost) }}</strong></div>
      <div>{{ item.team }} · {{ item.equipment }} · {{ item.days }} 天 · 预计产出 {{ item.volume }}{{ quote.params.unit }}</div>
      <div class="small" v-for="(s,i) in item.steps" :key="i">{{ s.people }} 人 {{ s.machines }} 台 × {{ s.days }} 天，{{ quote.params.conservative ? "样本低值" : "日产中位数" }} {{ s.rate }}{{ quote.params.unit }}（{{ s.days_seen }} 天样本）</div>
      <div class="small muted">人工 {{ item.people_days }} 人日，{{ cost(item.labor_cost) }}　机械 {{ item.machine_days }} 台日，{{ cost(item.machine_cost) }}</div>
      <div :class="item.low < Number(quote.params.qty) ? 'rs-flags' : 'small'">按样本低值 {{ item.low }}{{ quote.params.unit }}，{{ item.low < Number(quote.params.qty) ? '低于目标' : '达到目标' }}</div>
      <details><summary>查看配置依据</summary><div v-for="(s,i) in item.steps" :key="i" class="rs-source">
      <button type="button" v-for="v in s.refs" :key="v" class="ref" @click="$emit('open','L'+v)">L{{v}}</button></div></details>
    </article>
    <p class="rs-head" v-if="quote.loss">每天上限少 1 台，{{ quote.loss.cost ? '最低直接费 ' + cost(quote.loss.cost) : '原约束下无可行方案' }}。</p>
    <p class="small muted">按同一分包、同一机型的最多两种整日配置组合，统一人工和机械单价。按记录日估算，不含调遣和停工损耗。请核实可调资源，结果不改变原计划。</p>
    <div class="row wrap" v-if="!editing">
      <button class="btn sm" @click="edit()">调整条件重算</button>
      <button class="btn sm" :disabled="busy" @click="f = {...quote.params, conservative:!quote.params.conservative}; solve()">{{ quote.params.conservative ? '按中位数重算' : '按样本低值重算' }}</button>
    </div>
  </template>
  <form ref="form" v-if="editing" class="rs-item" @submit.prevent="solve">
    <div class="rs-line"><b>资源比选条件</b><button type="button" class="btn sm" @click="editing=false">收起</button></div>
    <div class="rs-fields">
      <label>作业编号<input required maxlength="50" class="in" v-model="f.code"></label>
      <label>计量单位<input required maxlength="12" class="in" v-model="f.unit"></label>
      <label>目标工程量<input required ref="target" type="number" min="0.000001" step="0.000001" class="in" v-model="f.qty"></label>
      <label>工作日上限<input required type="number" min="1" max="60" class="in" v-model="f.days"></label>
      <label>每天最多人数<input required type="number" min="1" max="99999" class="in" v-model="f.people"></label>
      <label>每天最多台数<input required type="number" min="0" max="99999" class="in" v-model="f.machines"></label>
      <label>人工单价 / 人天<input required type="number" min="0.01" step="0.01" class="in" v-model="f.labor"></label>
      <label>机械单价 / 台天<input required type="number" :min="Number(f.machines) ? 0.01 : 0" step="0.01" class="in" v-model="f.machine"></label>
      <label>币种<select class="in" v-model="f.currency"><option>元</option><option>USD</option><option>NGN</option><option>CNY</option></select></label>
      <label>预算上限（可选）<input type="number" min="0" step="0.01" class="in" v-model="f.budget"></label>
    </div>
    <label><input type="checkbox" v-model="f.conservative"> 按样本低值测算</label>
    <div class="rs-line"><small class="muted">按最近两个完整自然周的核定样本试算，所有单价由你提供。</small>
    <button type="submit" class="btn primary" :disabled="busy">比较可行方案</button></div>
  </form>
  </div>`,
};
