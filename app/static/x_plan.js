/* x_plan.js：计划体检页（#/planck）。挂在“进度与产值”线“预警”页签之后，项目经理、工程主管可见。
   - 体检：DCMA 14 点检查的结果（系统算）+ 计划体检智能体的诊断与建议（AI 写，数字以检查结果为准）；
   - 两期对比：当前与上一期 P6 更新的计划/实际日期变化；
   - 计划工效对实测工效：两期之间完成%增量 × 作业数量 ÷ 工作日，对比 P6 工效 UDF；
   - 控制节点倒计时与雨季提示在“预测与赶工”页（mgr.js Forecast），这里不重复；不涉及产值。 */

const PK_LEVEL = { bad: ["未通过", "red"], warn: ["需关注", "orange"], ok: ["通过", "green"] };
const pkSign = (d) => (d === null || d === undefined ? "—" : d > 0 ? `+${d}` : `${d}`);

const PlanCheckPage = {
  template: `<div class="pk"><page-head page="planck"></page-head>
  <load-state class="mb" v-if="err || !h" :loading="!h" :error="err" @retry="load"></load-state>
  <empty-state v-else-if="h.none" reason="还没有导入 P6 计划。导入 XER 后，这里会体检计划逻辑、约束、浮时和工效。" :action="can('progress_ops') ? {label: '去导入 P6 计划', route: 'progress?tab=plan'} : null"></empty-state>
  <template v-else>
    <div class="zb-kpis n4 rp-kpis">
      <div :class="['zb-kpi', 'rp-static', h.summary.bad ? 'red' : 'green']"><span class="zb-kpi-ic"><ic n="x"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">未通过</span>
        <b class="zb-kpi-v">{{ h.summary.bad }}<small> 项</small></b><span class="zb-kpi-s">{{ h.summary.bad ? '先整理这些计划问题' : '没有未通过的检查' }}</span></span></div>
      <div :class="['zb-kpi', 'rp-static', h.summary.warn ? 'orange' : '']"><span class="zb-kpi-ic"><ic n="alert"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">需关注</span>
        <b class="zb-kpi-v">{{ h.summary.warn }}<small> 项</small></b><span class="zb-kpi-s">接近阈值</span></span></div>
      <div class="zb-kpi rp-static green"><span class="zb-kpi-ic"><ic n="check-circle"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">通过</span>
        <b class="zb-kpi-v">{{ h.summary.ok }}<small> 项</small></b><span class="zb-kpi-s">共 {{ h.checks.length }} 项检查</span></span></div>
      <div class="zb-kpi rp-static pk-kpi-pl"><span class="zb-kpi-ic"><ic n="calendar"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">本期计划</span>
        <b class="zb-kpi-v" :title="h.file + ' · ' + h.relations + ' 条关系 · 数据日期 ' + (h.data_date || '未知')">{{ h.activities }}<small> 项作业</small></b><span class="zb-kpi-s" :title="h.file">{{ h.relations }} 条关系 · 数据 {{ h.data_date ? h.data_date.slice(5) : '未知' }}</span></span></div></div>
    <div class="rp-bar pk-tabs"><div class="seg" role="tablist"><button v-for="t in VIEWS" :key="t[0]" role="tab" :aria-selected="view === t[0]" :class="{on: view === t[0]}" @click="view = t[0]">{{ t[1] }}</button></div>
      <span class="tiny muted rp-cur">{{ h.file }}</span><span class="grow"></span>
      <button class="btn primary ai sm pk-diag" v-if="can('progress_ops')" :disabled="abusy" @click="runAgent" :title="h.agent ? '重新让计划体检智能体诊断' : '让计划体检智能体诊断'"><ic n="sparkles"></ic>{{ abusy ? '诊断中' : (h.agent ? '重新诊断' : 'AI 诊断') }}</button></div>
    <section class="zb-card rp-sec pk-sec" v-if="view === 'health'"><div class="zb-ch"><ic n="clipboard"></ic><h2>计划体检</h2><help-tip text="逐项检查 P6 计划本身是否合理：逻辑关系是否完整、约束和浮时是否异常、工效是否可信。每行的“数量 / 总数（百分比）”是有问题的作业占全部作业的比例，比例越高越该先整理计划。"></help-tip>
        <span class="zb-src">系统按 P6 导入数据计算</span><help-tip label="检查方法" :text="h.method"></help-tip></div>
      <div class="banner info" v-if="!h.has_ext">这一期是旧版导入，没有日历、约束和工效数据；用 XER 重新导入后，约束、工效类检查才完整。</div>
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
        <div class="readrow pk-lfi" v-for="s in lf.items" :key="s.code + (s.note || '')"><b><act-name :c="s.code" :n="s.name"></act-name></b> <span class="tiny muted" v-if="s.note">{{ s.note }}</span></div></template>
      <div class="tiny muted" v-if="curW && curW.count > curW.items.length">另有 {{ curW.count - curW.items.length }} 项，可在“P6 计划”页按代码搜索。</div></template></zb-drawer></section>

    <section class="zb-card rp-sec pk-sec" v-else-if="view === 'cmp'"><div class="zb-ch"><ic n="layers"></ic><h2>两期对比</h2><help-tip text="把这一期 P6 更新和上一期逐项对比：完工日、节点日期、开工完工数量、关键作业和作业增减各变了多少。“+N 天”表示比上一期推迟，“−N 天”表示提前。"></help-tip><span class="tiny muted" v-if="cmp && cmp.previous">{{ cmp.previous.data_date }} → {{ cmp.current.data_date }}</span>
        <help-tip v-if="cmp && !cmp.none && cmp.note" label="对比口径" :text="cmp.note"></help-tip></div>
      <load-state compact v-if="!cmp" :loading="true"></load-state>
      <div class="zb-empty" v-else-if="cmp.none">{{ cmp.reason || '没有可对比的上一期。' }}</div>
      <template v-else>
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
          <div class="zb-empty" v-if="!cmpGroups.length">两期之间没有日期变化的作业。</div></div></template></section>

    <section class="zb-card rp-sec pk-sec" v-else><div class="zb-ch"><ic n="hourglass"></ic><h2>计划工效对实测工效</h2><help-tip text="系数＝计划工效 ÷ 实测工效。×1.00 表示和计划一样快；×1.25 表示实际比计划慢，同样的量要多用约 25% 的时间（橙色）；小于 1 表示比计划快（绿色）。"></help-tip><span class="tiny muted" v-if="pr && pr.previous">{{ pr.previous.data_date }} → {{ pr.current.data_date }}</span>
        <help-tip v-if="pr && !pr.none" label="计算方法" :text="pr.method + '。未比较：无工效或数量 ' + pr.skipped.no_prod + ' 项，单位对不上 ' + pr.skipped.unit + ' 项。'"></help-tip></div>
      <load-state compact v-if="!pr" :loading="true"></load-state>
      <div class="zb-empty" v-else-if="pr.none">{{ pr.reason }}</div>
      <template v-else>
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
  data: () => ({ h: null, cmp: null, pr: null, err: null, abusy: false, cur: null, curW: null, fold: {}, view: "health",
    VIEWS: [["health", "计划体检"], ["cmp", "两期对比"], ["prod", "工效对比"]] }),
  computed: {
    // 计划体检（RJ 10-11）：按分部（WBS 一级工程）分组——每个分部下列出有问题的检查项和该分部里的问题作业数，“详情”按分项列作业；样式沿用预测页“里程碑节点偏差情况”
    okChecks() { return this.h.checks.filter((c) => c.level === "ok" || !c.count); },
    wbsGroups() {
      const m = new Map(), o = { bad: 0, warn: 1 };
      for (const c of this.h.checks) {
        if (c.level === "ok" || !c.count) continue;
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
    movedMs() { return this.cmp && this.cmp.milestones ? this.cmp.milestones.filter((m) => m.days).slice(0, 8) : []; },
  },
  mounted() { this.load(); },
  methods: {
    can, fmtN, fmtDT, pkSign, zbWbs,
    lv(c) { return PK_LEVEL[c.level] || ["", ""]; },
    srcText: (s) => (s === "ai" && store.me.ai && store.me.ai.provider === "mock" ? "离线模拟模型" : s === "ai" ? "AI 撰写" : s === "mock" ? "离线模拟模型" : s ? "系统模板" : "来源未标注"),   // 只有真 AI 才写 AI
    tf(k) { this.fold = { ...this.fold, [k]: !this.fold[k] }; },
    async load() {
      this.err = null;
      try {
        this.h = await GET("/api/plan/health");
        if (this.h.none) return;
        [this.cmp, this.pr] = await Promise.all([GET("/api/plan/compare"), GET("/api/plan/productivity")]);
        const f = { ...this.fold }; this.cmpGroups.slice(1).forEach((g) => { f["c" + g.name] = true; }); this.fold = f;   // 两期对比变化多：默认只展开第一个分部
      } catch (e) { this.err = e; }
    },
    async runAgent() {
      this.abusy = true;
      try { const a = await POST("/api/plan/health/agent"); this.h = { ...this.h, agent: a }; } catch (e) { toast(e.message, true); } finally { this.abusy = false; }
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
