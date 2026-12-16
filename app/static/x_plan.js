/* x_plan.js：计划体检页（#/planck）。挂在“进度与产值”线“预警”页签之后，项目经理、工程主管可见。
   - 体检：DCMA 14 点检查的结果（系统算）+ 计划体检智能体的诊断与建议（AI 写，数字以检查结果为准）；
   - 两期对比：当前与上一期 P6 更新的计划/实际日期变化；
   - 计划工效对实测工效：两期之间完成%增量 × 作业数量 ÷ 工作日，对比 P6 工效 UDF；
   - 控制节点倒计时与雨季提示在“预测与赶工”页（mgr.js Forecast），这里不重复；不涉及产值。 */

const PK_LEVEL = { bad: ["未通过", "red"], warn: ["需关注", "orange"], ok: ["通过", "green"] };
const pkSign = (d) => (d === null || d === undefined ? "—" : d > 0 ? `+${d}` : `${d}`);

// 节点倒查只读本批 P6。作业以编码唯一识别，点击后沿下一跳展开一条可复核的关系链。
const PlanTrace = {
  props: { health: Object },
  emits: ["refresh"],
  template: `<section class="zb-card rp-sec pk-sec pk-trace zb-nofill">
    <load-state v-if="err || !res" compact :loading="!err" :error="err" @retry="retry"></load-state>
    <div v-else-if="res.none" class="zb-empty">{{ res.reason }}</div>
    <template v-else>
      <div class="pk-pick">
        <label>里程碑 <select aria-label="选择里程碑" :value="res.target.code" @change="load($event.target.value)">
          <option v-for="m in res.nodes" :key="m.code" :value="m.code" :title="m.code + ' · ' + m.name">{{ m.short_name || m.name }}　{{ m.date || '日期待核' }}{{ m.done ? ' · 已完成' : '' }}</option>
        </select></label>
        <span class="small muted">#{{res.import_id}} · 数据日期 {{ res.data_date }}</span>
        <button class="btn sm" @click="gantt(res.target.code)">看节点横道图</button>
        <button v-if="!res.target.done && res.rows.length" class="btn sm" @click="go('agents',{tab:'ask',plan_batch:res.import_id,q:res.target.code + ' 节点怎么保住？'})">问工笔怎么保节点</button>
        <help-tip label="倒查范围" text="逐层追溯已导入的紧前关系，同一作业只计一次。详情展示一条经过关系数最少的路径。关键标记取自当前计划，关系可达不代表控制该节点，延期天数需另行复算。"></help-tip>
        <div class="seg"><button v-for="n in [7,14,21]" :key="n" :class="{on: days === n}" @click="load(res.target.code,n)">未来 {{ n }} 天</button></div>
      </div>
      <div class="pk-context small"><span>节点{{ res.target.done ? '实际' : '计划' }}日期 <b>{{ res.target.date || '待核' }}</b></span>
        <span>总浮时 <b>{{ floatText(res.target) }}</b></span>
        <details v-if="res.target.checks.length" class="pk-na"><summary>节点核查 {{ res.target.checks.length }} 处</summary>
          <div v-for="(t,i) in res.target.checks" :key="i">{{ t.title }}　{{ t.note || rule(t.key) }}</div></details>
        <span class="muted">依赖关系仅供追溯，节点工期需另行复算。</span></div>
      <div v-if="res.warnings.length" class="banner warn">{{ res.warnings.join('') }}</div>
      <div v-if="res.cycle.length" class="banner warn">发现循环关系，先核对逻辑。示例 {{ res.cycle.map(r => r.short_name || r.name).join(' → ') }}</div>
      <div v-if="res.reason" class="zb-empty">{{ res.reason }}</div>
      <template v-else>
        <div class="pk-filters">
          <button v-for="f in filters" :key="f.id" :class="{on: filter === f.id}" :aria-pressed="filter === f.id" @click="filter=f.id; checkKey=''">{{ f.label }} <b>{{ f.n }}</b></button>
          <select v-if="filter === 'check'" v-model="checkKey" aria-label="按检查项筛选">
            <option value="">全部检查项</option>
            <option v-for="t in checkTypes" :key="t.key" :value="t.key">{{ t.title }} · {{ t.n }} 项作业</option>
          </select>
          <input type="search" aria-label="查找前置作业" placeholder="搜索作业或分部" v-model.trim="query">
        </div>
        <div class="tiny muted pk-explain">{{ explanation }}<template v-if="res.show_gate">开工条件取自 {{ res.today }} 的清单{{ res.gate_truncated ? '，仅关联清单已展示的作业' : '' }}。</template></div>
        <div class="pk-total"><span role="status">当前 {{shown.length}} 项 / 全部 {{res.rows.length}} 项前置作业</span>
          <button class="btn sm ghost" v-if="filter!=='all' || query || checkKey" @click="filter='all';query=checkKey=''">清除筛选</button></div>
        <div class="pk-scroll" v-fit="180" :key="filter + query + checkKey">
          <table class="pk-network"><thead><tr><th>前置作业</th><th>计划开始</th><th>计划完成</th><th>总浮时</th><th>核查线索</th><th></th></tr></thead>
          <tbody><tr v-for="r in shown" :key="r.code">
            <td><div class="pk-job"><act-name :c="r.code" :n="r.name" :s="r.short_name"></act-name>
              <span v-if="r.done" class="chip green">已完成</span><span v-else-if="r.critical" class="chip red">关键</span>
              <span class="chip blue" v-if="r.edge.succ_code === res.target.code">直接紧前</span></div>
              <small class="muted">{{ r.wbs_path || '未分 WBS' }}</small></td>
            <td data-l="计划开始">{{ r.start || '—' }}</td><td data-l="计划完成">{{ r.finish || '—' }}</td><td data-l="总浮时" :class="{'pk-late': r.total_float_d < 0}">{{ floatText(r) }}</td>
            <td><div v-if="r.gate" :class="{'pk-late': r.gate.blocked}">{{ gateText(r.gate) }}</div>
              <div v-if="r.checks.length" :title="notes(r)">{{ (r.checks.find(t => t.key === checkKey) || r.checks[0]).title }}{{ r.checks.length > 1 ? '等 ' + r.checks.length + ' 处' : '' }}</div>
              <span v-else-if="!r.gate" class="muted">{{ r.done ? '已记录实际日期' : r.act_start ? '核对剩余工作' : r.past || r.follow ? '核对开工情况' : '—' }}</span></td>
            <td><button type="button" class="zb-link" @click="cur=r">查关系<ic n="chevron"></ic></button></td>
          </tr></tbody></table>
          <div v-if="!shown.length" class="zb-empty">当前筛选下没有匹配的前置作业。</div>
        </div>
      </template>
      <zb-drawer v-if="cur" title="作业与节点的关系" @close="cur=null">
        <h3><act-name :c="cur.code" :n="cur.name" :s="cur.short_name"></act-name></h3>
        <div class="small muted">{{ cur.wbs_path }} · 数据日期 {{ res.data_date }}</div>
        <div class="pk-context small">实际开始 {{ cur.act_start || '—' }}　实际完成 {{ cur.act_finish || '—' }}　总浮时 {{ floatText(cur) }}</div>
        <template v-if="cur.gate"><h4>今日开工条件</h4><p class="small">{{ gateText(cur.gate) }}　{{ cur.gate.labels.join('、') }}</p>
          <button type="button" class="btn sm" @click="go('gate',{open:cur.code,batch:res.import_id,days})">核对开工条件</button></template>
        <h4 v-if="cur.checks.length">本批计划核查线索</h4>
        <div v-for="(t,i) in cur.checks" :key="i" class="readrow"><b>{{ t.title }}</b><div class="small">{{ t.note || rule(t.key) }}</div></div>
        <button class="btn sm" @click="gantt(cur.code)">看横道图与现场依据</button>
        <h4>到里程碑的一条关系链</h4>
        <ol class="pk-path"><li v-for="a in path" :key="a.code"><act-name :c="a.code" :n="a.name" :s="a.short_name"></act-name>
          <div v-if="a.edge" class="tiny muted">{{ relText(a.edge) }}</div></li></ol>
        <p class="tiny muted">按关系条数选取示例，时距沿用导入换算。判断对节点工期的影响还需结合日历、浮时和其他并行线路。</p>
      </zb-drawer>
    </template></section>`,
  data: () => ({ res: null, err: null, cur: null, requested: "", requestSeq: 0, days: 14, filter: "all", query: "", checkKey: "" }),
  computed: {
    filters() {
      return [["all", "全部前置", () => true], ["follow", "近期跟进", r => r.follow], ["past", "应开待核", r => r.past],
        ["critical", "未完关键", r => !r.done && r.critical], ["check", "体检涉及", r => r.checks.length],
        ["direct", "直接紧前", r => r.edge.succ_code === this.res.target.code]]
        .map(([id, label, match]) => ({id, label, match, n: this.res.rows.filter(match).length}));
    },
    explanation() {
      if (this.filter === "past") return "已过本批计划开始日且没有实际日期，需向现场核实。";
      if (this.filter === "check") return "包括未超全项目阈值的核查线索，同一作业在每个检查项下只计一次。";
      return "近期跟进包括本批在施和 " + this.res.today + " 至 " + this.res.through + " 拟开工的作业。";
    },
    checkTypes() {
      return this.health.checks.map(t => ({key:t.key, title:t.title,
        n:this.res.rows.filter(r => r.checks.some(c => c.key === t.key)).length})).filter(t => t.n);
    },
    shown() {
      const {match} = this.filters.find(f => f.id === this.filter);
      return this.res.rows.filter(r => match(r) && (!this.checkKey || r.checks.some(c => c.key === this.checkKey))
        && (!this.query || [r.code,r.name,r.short_name,r.wbs_path].join(" ").toLowerCase().includes(this.query.toLowerCase())));
    },
    path() {
      const byCode = new Map([...this.res.rows, ...this.res.nodes.filter(m => m.code === this.res.target.code)].map(r => [r.code,r]));
      const result = [];
      for (let r = this.cur; r && result.length < byCode.size; r = r.edge && byCode.get(r.edge.succ_code)) result.push(r);
      return result;
    },
  },
  mounted() {
    const p = typeof store !== "undefined" && store.route?.params || {};
    if (p.node && String(p.batch) !== String(this.health.import_id)) {
      toast("计划已换版，先核对本批次的里程碑", true);
      this.err = {status:409,message:"链接所指计划已换版，请在 P6 计划查看原批次。"};
    } else this.load(p.node || "", [7,14,21].includes(+p.days) ? +p.days : 14);
  },
  methods: {
    go,
    gantt(code) {
      const node = this.res.target.code, batch = this.res.import_id;
      history.replaceState(history.state, "", "#/planck?node=" + encodeURIComponent(node) + "&batch=" + batch + "&days=" + this.days);
      go("progress",{tab:"plan",import_id:batch,code,node,days:this.days});
    },
    floatText: r => r.total_float_d == null ? "—" : r.total_float_d + " 天",
    notes: r => r.checks.map(t => t.title + " " + t.note).join("\n"),
    rule(key) { return this.health.checks.find(c => c.key === key)?.rule || ""; },
    relText(e) {
      const name = {FS:"完成后开始",SS:"开始接开始",FF:"完成接完成",SF:"开始接完成"}[e.kind];
      return "↓ " + e.kind + " " + (name || "") + (e.lag_d ? " " + pkSign(e.lag_d) + " 天" : "");
    },
    gateText(g) {
      return [g.blocked && "受阻 " + g.blocked + " 项", g.missing && "缺 " + g.missing + " 项", g.unknown && "待核 " + g.unknown + " 项"].filter(Boolean).join(" · ") || "条件已具备";
    },
    retry() { if (this.err?.status === 409 && store.route.params.node) go("planck",{view:"trace"}); else if (this.err?.status === 409) this.$emit("refresh"); else this.load(this.requested); },
    async load(code = "", days = this.days) {
      const seq = ++this.requestSeq; this.requested = code;
      this.res = this.err = this.cur = null;
      this.filter = "all"; this.query = this.checkKey = ""; this.days = days;
      try { const data = await GET("/api/plan/trace?" + new URLSearchParams({import_id:this.health.import_id,code,days}), {noQueue:true}); if (seq === this.requestSeq) this.res = data; }
      catch (e) { if (seq === this.requestSeq) this.err = e; }
    },
  },
};

const PlanCheckPage = {
  components: {PlanTrace},
  template: `<div class="pk"><page-head page="planck"></page-head>
  <load-state class="mb" v-if="err || !h" :loading="!h" :error="err" @retry="load"></load-state>
  <empty-state v-else-if="h.none" reason="还没有导入 P6 计划。导入 XER 后，这里会体检计划逻辑、约束、浮时和工效。" :action="can('plan_import') ? {label: '去导入 P6 计划', route: 'progress?tab=plan'} : null"></empty-state>
  <template v-else>
    <div class="zb-kpis n4 rp-kpis">
      <div :class="['zb-kpi', 'rp-static', h.summary.bad ? 'red' : 'green']"><span class="zb-kpi-ic"><ic n="x"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">未通过</span>
        <b class="zb-kpi-v">{{ h.summary.bad }}<small> 项</small></b><span class="zb-kpi-s">{{ h.summary.bad ? '先整理这些计划问题' : '没有未通过的检查' }}</span></span></div>
      <div :class="['zb-kpi', 'rp-static', h.summary.warn ? 'orange' : '']"><span class="zb-kpi-ic"><ic n="alert"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">需关注</span>
        <b class="zb-kpi-v">{{ h.summary.warn }}<small> 项</small></b><span class="zb-kpi-s">接近阈值</span></span></div>
      <div class="zb-kpi rp-static green"><span class="zb-kpi-ic"><ic n="check-circle"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">通过</span>
        <b class="zb-kpi-v">{{ h.summary.ok }}<small> 项</small></b><span class="zb-kpi-s">共 {{ h.checks.length }} 项 · 未判定 {{ h.summary.na }} 项</span></span></div>
      <div class="zb-kpi rp-static pk-kpi-pl"><span class="zb-kpi-ic"><ic n="calendar"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">本期计划</span>
        <b class="zb-kpi-v" :title="h.file + ' · ' + h.relations + ' 条关系 · 数据日期 ' + (h.data_date || '未知')">{{ h.activities }}<small> 项作业</small></b><span class="zb-kpi-s" :title="h.file">{{ h.relations }} 条关系 · 数据 {{ h.data_date ? h.data_date.slice(5) : '未知' }}</span></span></div></div>
    <div class="rp-bar pk-tabs"><div class="seg" role="tablist"><button v-for="t in VIEWS" :key="t[0]" role="tab" :aria-selected="view === t[0]" :class="{on: view === t[0]}" @click="view = t[0]">{{ t[1] }}</button></div>
      <span class="tiny muted rp-cur">{{ h.file }}</span><span class="grow"></span>
      <button class="btn primary ai sm pk-diag" v-if="view === 'health' && can('progress_ops')" :disabled="abusy" @click="runAgent" :title="h.agent ? '重新让计划体检智能体诊断' : '让计划体检智能体诊断'"><ic n="sparkles"></ic>{{ abusy ? '诊断中' : (h.agent ? '重新诊断' : 'AI 诊断') }}</button></div>
    <section class="zb-card rp-sec pk-sec" v-if="view === 'health'"><div class="zb-ch"><ic n="clipboard"></ic><h2>计划体检</h2><help-tip text="按分部核对逻辑、约束、浮时和工效。每行显示该分部命中数和全项目命中数。点详情查看规则和依据。"></help-tip>
        <span class="zb-src">系统按 P6 导入数据计算</span><help-tip label="检查方法" :text="h.method"></help-tip></div>
      <details class="pk-na small"><summary>核对 {{h.checks.length}} 项依据 · 关系去重 {{h.duplicate_relations}} 条</summary>
        <div class="muted">{{h.method}} 未纳入关系 {{ h.unknown_relations == null ? '待核' : h.unknown_relations + h.unresolved_relations + ' 条' }}。</div>
        <div class="pk-check-item" v-for="c in h.checks" :key="c.key">
          <b>{{c.title}}</b>　{{c.unavailable || lv(c)[0] + ' · ' + c.count + ' / ' + c.total}}<br>{{c.rule}}
        </div>
      </details>
      <details v-if="h.summary.na" class="pk-na small"><summary>未判定 {{ h.summary.na }} 项 · 查看原因</summary>
        <div v-for="c in h.checks.filter(x => x.level === 'na')" :key="c.key">{{ c.title }}　<span class="muted">{{ c.unavailable }}</span></div></details>
      <div class="ai-box pk-agent" v-if="h.agent"><div class="hd">计划体检智能体 · {{ srcText(h.agent.source) }} · {{ fmtDT(h.agent.created_at) }}</div>
        <zb-clamp :text="h.agent.diagnosis" :lines="2" title="计划体检智能体 · 诊断与建议" more="诊断与建议"><template #full><b>{{ h.agent.diagnosis }}</b>
          <ol class="pk-adv"><li v-for="(a, i) in h.agent.advice" :key="i"><span class="chip blue">{{ a.title }}</span> {{ a.text }}</li></ol>
          <div class="tiny muted">{{ h.agent.note }}</div></template></zb-clamp></div>
      <div class="fc-wbs-b pk-list"><template v-for="g in wbsGroups" :key="g.name">
        <div class="fc-wr g zb-fold" @click="tf(g.name)"><span class="fc-wn"><ic n="chevron" :class="['zb-car', {rot: !fold[g.name]}]"></ic><ic n="folder"></ic><b>{{ g.name }}</b><small>{{ g.rows.length }} 项检查有问题 · 涉及 {{ g.n }} 处</small></span><span class="pk-gh">问题作业分布</span><span></span><span class="fc-wd"></span></div>
        <div class="fc-wr" v-for="r in (fold[g.name] ? [] : g.rows)" :key="g.name + r.c.key"><span class="fc-wn"><span :class="['chip', 'pk-lc', lv(r.c)[1]]">{{ lv(r.c)[0] }}</span><b class="pk-t" :title="r.c.rule">{{ r.c.title }}</b></span>
          <span :class="['fc-wbar', 'pk-bar', 'lv-' + r.c.level]"><i :style="{ width: Math.max(2, Math.round(r.w.count * 100 / g.max)) + '%' }"></i></span>
          <span :class="['fc-wp', 'pk-n', 'lv-' + r.c.level]" :title="'本分部 ' + r.w.count + ' 项，全项目 ' + r.c.count + ' 项'">{{ r.w.count }}<small> / {{ r.c.count }}</small></span>
          <span class="fc-wd"><button type="button" class="zb-link" @click="cur = r.c; curW = r.w">详情<ic n="chevron"></ic></button></span></div></template>
        <div class="fc-wr g pk-okrow" v-if="okChecks.length"><span class="fc-wn"><ic n="check-circle"></ic><b>通过的检查</b><small :title="okChecks.map((c) => c.title).join('、')">{{ okChecks.length }} 项：{{ okChecks.map((c) => c.title).join('、') }}</small></span><span></span><span></span><span class="fc-wd"></span></div></div>
    <zb-drawer v-if="cur" :title="cur.title + (curW ? ' · ' + curW.name : '')" @close="cur = null; curW = null"><template v-for="c in [cur]" :key="c.key">
      <div class="pk-d-h"><span :class="['chip', lv(c)[1]]">{{ lv(c)[0] }}</span><b>{{ curW ? curW.count : c.count }}</b><span class="muted">项<template v-if="curW">（全项目 {{ c.count }}<template v-if="c.total"> / {{ c.total }}</template>）</template></span></div>
      <p class="small">{{ c.why }}</p><p class="tiny muted">判定：{{ c.rule }}</p>
      <template v-for="lf in leafGroups" :key="lf.name"><div class="pk-lf"><ic n="folder"></ic>{{ lf.name || '（分部本级）' }}<small>{{ lf.items.length }}</small></div>
        <div class="readrow pk-lfi" v-for="(s,j) in lf.items" :key="j"><b><act-name :c="s.code" :n="s.name"></act-name></b> <span class="tiny muted" v-if="s.note">{{ s.note }}</span>
          <button class="zb-link" @click="go('progress',{tab:'plan',import_id:h.import_id,code:s.code})">查紧前与现场依据</button></div></template>
      <div class="tiny muted" v-if="curW && curW.count > curW.items.length">另有 {{ curW.count - curW.items.length }} 项，可在“P6 计划”页按代码搜索。</div></template></zb-drawer></section>

    <plan-trace v-else-if="view === 'trace'" :health="h" :key="h.import_id" @refresh="load"></plan-trace>
    <section class="zb-card rp-sec pk-sec" v-else-if="view === 'cmp'"><div class="zb-ch"><ic n="layers"></ic><h2>两期对比</h2><help-tip text="把这一期 P6 更新和上一期逐项对比：完工日、节点日期、开工完工数量、关键作业和作业增减各变了多少。“+N 天”表示比上一期推迟，“−N 天”表示提前。"></help-tip><span class="tiny muted" v-if="cmp && cmp.previous">{{ cmp.previous.data_date }} → {{ cmp.current.data_date }}</span>
        <help-tip v-if="cmp && !cmp.none && cmp.note" label="对比口径" :text="cmp.note"></help-tip></div>
      <load-state compact v-if="!cmp" :loading="!cmpErr" :error="cmpErr" @retry="loadSection('cmp')"></load-state>
      <div class="zb-empty" v-else-if="cmp.none">{{ cmp.reason || '没有可对比的上一期。' }}</div>
      <template v-else>
        <div class="pk-revisions small">
          <div><b>#{{cmp.previous.id}} → #{{cmp.current.id}}　{{cmp.same_date ? '同日修订' : cmp.date_reversed ? '数据日期回退' : '前后两版'}}</b>　日期变化请核对排程与实绩，可达节点需另算工期影响。</div>
          <details v-if="movedMs.length" open><summary>节点日期变化 {{movedMs.length}} 项 · 查看依据</summary>
            <div v-for="m in movedMs" :key="m.code" class="pk-edge">
              <span>{{m.name}}　{{m.before || '未知'}} → {{m.after || '未知'}}　{{m.days == null ? '不可比较' : pkSign(m.days)+' 天'}}</span>
              <span>P6 目标 {{m.target_before || '未知'}} → {{m.target_after || '未知'}}</span>
              <span>{{m.basis}}</span>
              <button class="zb-link" @click="go('planck',{node:m.code,batch:cmp.current.id})">倒查节点紧前</button>
            </div>
          </details>
          <details v-if="cmp.logic_changes.length" open><summary>关系变更 {{cmp.logic_changes.length}} 组 · 删除看原版，新增看现版</summary>
            <div v-for="(e,i) in cmp.logic_changes" :key="i" class="pk-edge">
              <span>{{e.action === 'added' ? '新增' : '移除'}} ×{{e.count}}　{{e.pred_code}} {{e.pred_name}} → {{e.succ_code}} {{e.succ_name}}　{{e.kind}} {{pkSign(e.lag_d)}} 天</span>
              <span v-if="e.nodes.length">可达节点 <button v-for="m in e.nodes" :key="m.code" class="zb-link" @click="go('progress',{tab:'plan',import_id:e.import_id,code:m.code})">{{m.name}} #{{e.import_id}}</button></span>
              <span v-else>未追到可达节点</span>
              <button class="zb-link" @click="go('progress',{tab:'plan',import_id:e.import_id,code:e.succ_code})">核对本版关系</button>
            </div>
          </details>
          <details v-if="cmp.identity_changes.length" open><summary>同码身份变化 {{cmp.identity_changes.length}} 项 · 不比较作业实绩</summary>
            <div v-for="x in cmp.identity_changes" :key="x.code">{{x.code}}　{{x.before}} → {{x.after}}</div>
          </details>
        </div>
        <div class="pk-kpis rp-k5"><div><div class="l">P6 完工</div><div class="v">{{ cmp.project_finish.after || '—' }}</div><div :class="['tiny', cmp.project_finish.days > 0 ? 'pk-late' : 'muted']">较上期 {{ pkSign(cmp.project_finish.days) }} 天</div></div>
          <div><div class="l">本期开工 / 完工</div><div class="v">{{ cmp.counts.started }} / {{ cmp.counts.finished }}</div><div class="tiny muted">项作业</div></div>
          <div><div class="l">完成日推迟</div><div class="v">{{ cmp.counts.slipped }}</div><div class="tiny muted">提前 {{ cmp.counts.gained }} 项</div></div>
          <div><div class="l">关键作业</div><div class="v">{{ cmp.counts.critical_after }}</div><div class="tiny muted">新进入 {{ cmp.counts.critical_new }} 项</div></div>
          <div><div class="l">作业增减</div><div class="v">+{{ cmp.counts.added }} / −{{ cmp.counts.removed }}</div><div class="tiny muted">关系 {{ cmp.counts.relations_before }} → {{ cmp.counts.relations_after }}</div></div></div>
        <div class="fc-wbs-b pk-list pk-cl"><template v-for="g in cmpGroups" :key="'c' + g.name">
          <div class="fc-wr g zb-fold" @click="tf('c' + g.name)"><span class="fc-wn"><ic n="chevron" :class="['zb-car', {rot: !fold['c' + g.name]}]"></ic><ic n="folder"></ic><b>{{ g.name }}</b><small>{{ g.items.length }} 项有变化<template v-if="g.late"> · 推迟 {{ g.late }}</template></small></span><span class="pk-gh">上期 → 本期</span><span></span><span class="fc-wd"></span></div>
          <div class="fc-wr" v-for="r in (fold['c' + g.name] ? [] : g.items)" :key="r.code"><span class="fc-wn"><span class="chip red pk-lc" v-if="r.critical">关键</span><span class="chip blue pk-lc" v-if="r.milestone">节点</span><act-name :c="r.code" :n="r.name"></act-name><small v-if="zbWbs(r.wbs_path).leaf" :title="r.wbs_path">{{ zbWbs(r.wbs_path).leaf }}</small>
              <span class="chip green pk-lc" v-if="r.finished">本期完工</span><span class="chip blue pk-lc" v-else-if="r.started">本期开工</span></span>
            <span class="pk-note">{{ r.before || '—' }} → {{ r.after || '—' }}</span>
            <span :class="['fc-wp', r.days > 0 ? 'pk-late' : r.days < 0 ? 'pk-early' : '']">{{ r.days ? pkSign(r.days) + ' 天' : '—' }}</span><span class="fc-wd"></span></div></template>
          <div class="zb-empty" v-if="!cmpGroups.length">可比作业未发现日期变化。</div></div></template></section>

    <section class="zb-card rp-sec pk-sec" v-else><div class="zb-ch"><ic n="hourglass"></ic><h2>计划工效对实测工效</h2><help-tip text="系数＝计划工效 ÷ 实测工效。×1.00 表示和计划一样快；×1.25 表示实际比计划慢，同样的量要多用约 25% 的时间（橙色）；小于 1 表示比计划快（绿色）。"></help-tip><span class="tiny muted" v-if="pr && pr.previous">{{ pr.previous.data_date }} → {{ pr.current.data_date }}</span>
        <help-tip v-if="pr && !pr.none" label="计算方法" :text="pr.method + '。未比较：无工效或数量 ' + pr.skipped.no_prod + ' 项，单位对不上 ' + pr.skipped.unit + ' 项。'"></help-tip></div>
      <load-state compact v-if="!pr" :loading="!prErr" :error="prErr" @retry="loadSection('pr')"></load-state>
      <div class="zb-empty" v-else-if="pr.none">{{ pr.reason }}</div>
      <template v-else>
        <div class="tiny muted">不参与计算　缺完成率或身份、类型不可比 {{pr.skipped.incomparable}} 项 · 缺可用日历 {{pr.skipped.no_calendar}} 项</div>
        <div class="fc-wbs-b pk-list pk-pl" v-if="pr.rows.length"><template v-for="g in prGroups" :key="'p' + g.name">
          <div class="fc-wr g zb-fold" @click="tf('p' + g.name)"><span class="fc-wn"><ic n="chevron" :class="['zb-car', {rot: !fold['p' + g.name]}]"></ic><ic n="folder"></ic><b>{{ g.name }}</b><small>{{ g.items.length }} 项作业<template v-if="g.slow"> · 偏慢 {{ g.slow }}</template></small></span><span class="pk-gh">计划 / 实测工效</span><span class="pk-gh r">系数</span><span class="pk-gh r">期间完成</span></div>
          <div class="fc-wr" v-for="r in (fold['p' + g.name] ? [] : g.items)" :key="r.code"><span class="fc-wn"><span v-if="r.critical" class="chip red pk-lc">关键</span><act-name :c="r.code" :n="r.name" :s="r.short_name"></act-name><small v-if="zbWbs(r.wbs_path).leaf" :title="r.wbs_path">{{ zbWbs(r.wbs_path).leaf }}</small></span>
            <span class="pk-note" :title="'数量 ' + r.qty_text + ' · 完成 ' + fmtN(r.pct_before) + '% → ' + fmtN(r.pct_after) + '% · ' + fmtN(r.workdays) + ' 个工作日'">{{ fmtN(r.plan_rate) }} / {{ fmtN(r.actual_rate) }} {{ r.unit }}/天</span>
            <span class="r"><span :class="['chip', r.level === 'slow' ? 'orange' : r.level === 'fast' ? 'green' : '']">{{ r.factor === null ? '—' : '×' + fmtN(r.factor, 2) }}</span></span>
            <span class="fc-wp">{{ fmtN(r.qty_done) }}<small> {{ r.unit }}</small></span></div></template></div>
        <div class="zb-empty" v-else>两期之间没有可比的作业（需要完成%有增量、且有数量与计划工效）。</div></template></section>
  </template>
  <ai-note page="planck"></ai-note></div>`,
  // 一屏化（10-10）：体检 / 两期对比 / 工效对比改为页内页签（不再三张卡上下堆叠）；长列表在面板内滚动；方法与口径说明收进小问号；智能体诊断截两行、全文进抽屉
  data: () => ({ h: null, cmp: null, pr: null, cmpErr: null, prErr: null, seq: 0, err: null, abusy: false, cur: null, curW: null, fold: {}, view: typeof store !== "undefined" && store.route?.params?.node ? "trace" :
      (typeof store !== "undefined" && ["trace","prod","cmp"].includes(store.route?.params?.view) ? store.route.params.view : "health"),
    VIEWS: [["health", "计划体检"], ["trace", "节点倒查"], ["cmp", "两期对比"], ["prod", "工效对比"]] }),
  computed: {
    // 计划体检（RJ 10-11）：按分部（WBS 一级工程）分组——每个分部下列出有问题的检查项和该分部里的问题作业数，“详情”按分项列作业；样式沿用预测页“里程碑节点偏差情况”
    okChecks() { return this.h.checks.filter((c) => c.level === "ok"); },
    wbsGroups() {
      const m = new Map(), o = { bad: 0, warn: 1 };
      for (const c of this.h.checks) {
        if (c.level === "ok" || c.level === "na" || !c.count) continue;
        for (const w of c.by_wbs || []) { if (!m.has(w.name)) m.set(w.name, { name: w.name, rows: [], n: 0 }); const g = m.get(w.name); g.rows.push({ c, w }); g.n += w.count; }
      }
      return [...m.values()].map((g) => ({ ...g, max: Math.max(...g.rows.map((r) => r.w.count)), rows: g.rows.sort((x, y) => (o[x.c.level] - o[y.c.level]) || y.w.count - x.w.count) }))
        .sort((a, b) => b.n - a.n);
    },
    leafGroups() {
      const src = this.curW ? this.curW.items : (this.cur ? this.cur.sample : []), m = new Map();
      for (const x of src) { const k = x.leaf || ""; if (!m.has(k)) m.set(k, { name: k, items: [] }); m.get(k).items.push(x); }
      return [...m.values()];
    },
    cmpGroups() { return this.cmp && this.cmp.changes ? zbByWbs(this.cmp.changes, (r) => r.wbs_path).map((g) => ({ ...g, late: g.items.filter((r) => r.days > 0).length })) : []; },
    prGroups() { return this.pr && this.pr.rows ? zbByWbs(this.pr.rows, (r) => r.wbs_path).map((g) => ({ ...g, slow: g.items.filter((r) => r.level === "slow").length,
      items: g.items.slice().sort((x, y) => (y.factor || 0) - (x.factor || 0)) })) : []; },
    movedMs() { return this.cmp && this.cmp.milestones ? this.cmp.milestones.filter((m) => m.basis) : []; },
  },
  mounted() { this.load(); },
  methods: {
    go, can, fmtN, fmtDT, pkSign, zbWbs,
    lv(c) { return PK_LEVEL[c.level] || ["", ""]; },
    srcText: (s) => (s === "ai" && store.me.ai && store.me.ai.provider === "mock" ? "离线模拟模型" : s === "ai" ? "AI 撰写" : s === "mock" ? "离线模拟模型" : s ? "系统模板" : "来源未标注"),   // 只有真 AI 才写 AI
    tf(k) { this.fold = { ...this.fold, [k]: !this.fold[k] }; },
    async load() {
      const seq = ++this.seq;
      this.err = this.h = this.cmp = this.pr = this.cur = this.curW = null;
      try {
        const data = await GET("/api/plan/health");
        if (seq !== this.seq) return;
        this.h = data;
        if (!data.none) await Promise.all([this.loadSection("cmp"), this.loadSection("pr")]);
      } catch (e) { if (seq === this.seq) this.err = e; }
    },
    // 对比、工效分别加载，单个来源失败不妨碍核查节点。
    async loadSection(key) {
      const seq = this.seq;
      this[key + "Err"] = null;
      try {
        const data = await GET(key === "cmp" ? "/api/plan/compare" : "/api/plan/productivity");
        if (seq !== this.seq) return;
        if (data.current && data.current.id !== this.h.import_id) {
          this.err = {message:"计划已换版，请刷新后核对。"}; return;
        }
        this[key] = data;
        if (key === "cmp") {
          const f = { ...this.fold };
          this.cmpGroups.slice(1).forEach((g) => { f["c" + g.name] = true; }); this.fold = f;
        }
      } catch (e) { if (seq === this.seq) this[key + "Err"] = e; }
    },
    async runAgent() {
      this.abusy = true;
      try {
        const a = await POST("/api/plan/health/agent");
        if (a.import_id === this.h.import_id) this.h = { ...this.h, agent: a };
        else await this.load();
      } catch (e) { toast(e.message, true); } finally { this.abusy = false; }
    },
  },
};

// 雨季月份压成区间：["2026-10","2027-05","2027-06"] → "2026-10、2027-05～06"
function pkMonths(ms) {
  const out = [];
  let a = null, b = null;
  const next = (m) => { const [y, mo] = m.split("-").map(Number); return mo === 12 ? `${y + 1}-01` : `${y}-${String(mo + 1).padStart(2, "0")}`; };
  for (const m of ms) {
    if (b && next(b) === m) { b = m; continue; }
    if (a) out.push(a === b ? a : `${a}～${b.slice(0, 4) === a.slice(0, 4) ? b.slice(5) : b}`);
    a = b = m;
  }
  if (a) out.push(a === b ? a : `${a}～${b.slice(0, 4) === a.slice(0, 4) ? b.slice(5) : b}`);
  return out.join("、");
}

EXT.route("planck", PlanCheckPage);
EXT.nav(["manager", "eng_sup"], { k: "planck", route: "planck", label: "计划体检", short: "体检", icon: "clipboard", line: "prog", after: "plan" });   // 进度第二个：计划 → 体检 → 预警（RJ 10-09）
