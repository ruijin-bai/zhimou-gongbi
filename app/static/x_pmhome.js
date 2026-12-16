/* 项目经理 · 智能管理台（RJ 10-10 采用 09_V8 设计稿；同日收敛修订：1440×900 一屏、1366×768 优先关键数/简报/待办/三领域）。
   按“态势 → 简报 | 待我处理 → 进度/质量/安全 → 文书 | 现场”排，每块只放有限摘要，完整内容在详情页。
   - 只用既有接口（/api/todo、/api/cockpit、/api/alerts、/api/reports、/api/gongbi/types、/api/feed），不新增统计口径，不硬编码设计稿里的示例数字；
   - 简报标签按真实来源：AI 生成并通过核对才写“AI按当前事实整理”，系统模板、事实变化后系统重拼、没有简报都如实标出；
   - 待我处理按部门长、分包领导层面的协调事项组织：升级到经理的高风险问题按责任单位归成一行“待协调”（只是归类展示，不生成任务、不派单），
     展开才见逐条依据；赶工决定等仍是原待办行（TodoItem 的同一套就地操作）。“建议对接”按岗位分工给出，不是已任命的责任人；
   - 累计产值卡只在产值接口对本岗位开放时出现，拿不到就不显示，不补零；
   - 现场照片 4:3 完整显示（contain），点开看原图；文件缺失如实显示；
   - 手机：标题、指标网格、简报、经理事项在前；进度/质量/安全默认收起，点标题展开。
   - 一屏化（RJ 10-10）：第四行收成一行入口——工笔文书只放最近一份报表与“起草文书”（全部文书类型在抽屉里分类列出），
     现场动态只放两张 4:3 小图与“进入现场圈”；口径说明（AI 只整理线索、产值非计量认证）收进“待我处理”标题旁的小问号；
     简报每方面至多两行、待办说明一行，全文在悬停提示与依据页。 */
const PM_BRIEF_LABEL = { ai: "AI按当前事实整理", template: "AI 文字未通过核对，改用系统模板", system: "系统按当前事实生成" };
const PM_CONTACT = { progress: "工程主管", quality: "工程主管", safety: "安全主管", report: "工程主管", site: "工程主管" };
const PM_TODO_SHOW = 3;
const PM_CAT = { progress: "进度", quality: "质量", safety: "安全", report: "报表", site: "其他" };   // 待办类别标签（与后端 MODULES 同名），一眼分清是哪一类事
// 金额单位写中文（RJ 10-11）：“万美元”，不写“万 USD”；没登记的币种照原样写
const PM_CUR = { USD: "美元", NGN: "奈拉", CNY: "元", RMB: "元", EUR: "欧元" };
const pmUnit = (cur) => "万" + (cur ? (PM_CUR[cur] || " " + cur) : "");
const pmWan = (v) => (v == null ? "—" : (Math.round(v / 1000) / 10).toLocaleString("zh-CN"));   // 原值 → “万”，一位小数

// 经理待办的一行：沿用 TodoItem 的数据与就地操作（主按钮、快捷决定、确认提示），只换成“事项｜建议对接｜下一步”三栏、去掉来历与长说明
// 关联时同时核验预警批次、模拟批次、节点和目标日。条件推算与随机模拟各自保留原值。
function pmNodeDifference(a, node, cp, batch) {
  if (!batch || a?.archived || a?.import_id!==batch || cp?.forecast_import_id!==batch ||
      !node?.code || !node.target || !node.projected || typeof node.predicted!=="boolean") return "";
  const m=cp.milestones?.find(x=>x.code===node.code && x.p6_date===node.target);
  if (!m?.p50 || (m.p50>node.target)===node.predicted) return "";
  return "预测有分歧 · 模拟 P50 "+m.p50+" · 先核进度、剩余工期和约束";
}
const PmTodoRow = {
  extends: TodoItem,
  props: { impact: String, difference: String },
  template: `<tr :class="['pm-tr', it.overdue ? 'over' : '']"><td class="pm-tt"><b :title="it.title"><span :class="['pm-cat', it.module]">{{ cat }}</span>{{ it.title }}</b>
      <small v-if="impact" class="pm-impact">{{ impact }}</small>
      <small v-else :title="it.reason"><span :class="['chip', tone]">{{ it.status }}</span>{{ short }}</small>
      <small v-if="difference" class="pm-impact pm-diff">{{difference}}</small></td>
    <td class="pm-to"><span :title="contact">{{ contact }}</span></td>
    <td class="pm-ta"><button v-if="it.action_route || links.length" type="button" class="btn sm pm-det" @click="detail">{{ it.source==='crash' ? '看依据' : it.source==='report' ? '审阅稿件' : (it.action_route || '').startsWith('alert') ? '查预警' : '查看' }}</button>
      <button v-else-if="it.quick.length" type="button" class="btn sm" :disabled="busy" @click="finish">{{ busy ? '处理中' : it.quick[0].label }}</button></td></tr>`,
  // RJ 10-11：经理首页的待办只给“详情”，采纳、暂不处理等办理动作都在详情页里做
  methods: {
    finish() { if (confirm("确认完成「" + this.it.title + "」？")) this.runQuick(this.it.quick[0]); },
    detail() { const r = this.it.action_route || (this.links[0] && this.links[0].route); if (r) todoGo(r); else if (this.primary) this.main(); } },
  computed: {
    contact() { return PM_CONTACT[this.it.module] || "—"; },
    cat() { if(this.it.source==="crash")return "待拍板"; return this.it.module_name || PM_CAT[this.it.module] || "其他"; },
    // 说明只留标题里没有的信息：去掉括号里的机制说明，丢掉数字都已在标题里出现的分句；完整说明在悬停提示
    short() {
      const nums = (t) => t.match(/\d+/g) || [];
      const segs = this.it.reason.replace(/（[^）]*）|\([^)]*\)/g, "").split("；").map((x) => x.trim()).filter(Boolean);
      const keep = segs.filter((x) => { const n = nums(x); return !(n.length && n.filter((v) => this.it.title.includes(v)).length * 2 >= n.length); });
      return (keep.length ? keep : segs.slice(-1)).join("；");
    },
  },
};

// 升级到经理的高风险问题，按责任单位归成一行：催办链确已提请项目经理的是“待协调”（有诉求），只是超期、未走到提请的是“需关注”。
// 展开看逐条依据（每条进详情页，催办、改派等仍在详情页办）；只是归类展示，系统不据此派单、不指定责任人
const PmCoordRow = {
  props: { g: Object },
  template: `<tr :class="['pm-tr', g.requested ? 'over' : '']"><td class="pm-tt"><b :title="title"><span :class="['pm-cat', cat.cls]">{{ cat.label }}</span>{{ title }}</b><small :title="reason"><span :class="['chip', g.requested ? 'red' : 'orange']">{{ g.requested ? '待协调' : '需关注' }}</span>{{ reason }}</small></td>
      <td class="pm-to"><span :title="contact">{{ contact }}</span></td>
      <td class="pm-ta"><div class="zb-btns"><button v-if="g.items.length === 1 && g.items[0].action_route" type="button" class="btn sm pm-det" @click="todoGo(g.items[0].action_route)">{{ g.items[0].module === 'safety' ? '查隐患' : '查问题' }}</button>
        <button v-else type="button" class="btn sm pm-det" :aria-expanded="open" @click="open = !open">{{ open ? '收起' : '展开 ' + g.items.length + ' 项' }}</button></div></td></tr>
    <tr class="pm-tx" v-if="open"><td colspan="3"><div class="pm-tx-i" v-for="it in g.items" :key="it.id"><span :class="['chip', it.overdue ? 'red' : 'orange']">{{ it.status }}</span>
      <span class="pm-tx-t" :title="it.reason">{{ it.title }}</span><button class="zb-link" type="button" v-if="it.action_route" @click="todoGo(it.action_route)">查看记录</button></div>
      <div class="tiny muted">按责任人所属单位归类；系统未据此派发任务或指定责任人。</div></td></tr>`,
  data: () => ({ open: false }),
  computed: {
    cat() { const ms = [...new Set(this.g.items.map((i) => i.module))]; return { cls: ms[0] || "", label: ms.map((m) => PM_CAT[m] || m).join("·") }; },
    unit() { return (this.g.company || "").replace(/[（(].*?[）)]/g, ""); },   // 简称：“甲分包单位（路基桥梁）”→“甲分包单位”
    kind() {
      const s = this.g.items.filter((i) => i.module === "safety").length, q = this.g.items.length - s;
      return `高风险${s ? "隐患 " + s + " 项" : ""}${s && q ? "、" : ""}${q ? "质量问题 " + q + " 项" : ""}`;
    },
    title() { return `${this.unit || "未登记单位"}：${this.kind}${this.g.requested ? "已提请经理" : "超期未闭环"}`; },
    reason() {
      const late = this.g.items.filter((i) => i.overdue), max = Math.max(0, ...late.map((i) => +((i.status.match(/(\d+)/) || [])[1] || 0)));
      const t = late.length ? `最长超期 ${max} 天` : "催办链已提请";
      return this.g.requested ? `${t}；需协调该单位领导层督办` : t + " · 主管跟进";
    },
    contact() {
      const roles=[...new Set(this.g.items.map(i=>PM_CONTACT[i.module]).filter(Boolean))];
      if (this.g.requested) roles.push((this.unit || "该单位")+"负责人");
      return roles.join("、");
    },
  },
  methods: { todoGo },
};

// 领域卡头条：原指标卡的数字并进对应领域卡（同一数、同一去处），点击进详情页
const PmHead = {
  props: { k: Object },
  template: `<button type="button" :class="['pm-hl', k.tone]" @click.stop="todoGo(k.route)" :title="k.title || k.sub"><b>{{ k.value }}</b>
    <span class="pm-hl-t"><em>{{ k.label }}</em><small>{{ k.sub }}</small></span><ic n="chevron"></ic></button>`,
  methods: { todoGo },
};

// 产值周图（RJ 10-11）：按所在卡片的实际宽高绘制、铺满卡片。纵轴按“周完成”的最大值 ×1.3 定，柱子不被少数很高的计划压扁；
// 周计划画成折线；超出纵轴的点贴在图顶并标“↑计划值”，不按比例画（悬停提示里是完整数字）
const PmOutChart = {
  props: { ws: Array, unit: String, aria: String },
  template: `<div class="pm-out-c" ref="box"><svg class="zb-bars pm-out-svg" :viewBox="'0 0 ' + W + ' ' + H" role="img" :aria-label="aria">
      <g v-for="(t, i) in ticks" :key="'t' + i"><line x1="40" :x2="W - 4" :y1="t.y" :y2="t.y" class="zb-grid"></line><text x="36" :y="t.y + 4" class="zb-ax" text-anchor="end">{{ t.v }}</text></g>
      <g v-for="(b, i) in bars" :key="b.week">
        <rect v-if="b.h" :x="b.x" :y="b.y" :width="bw" :height="b.h" rx="3" :class="i === bars.length - 1 ? 'zb-b1' : 'zb-b2'"></rect>
        <text v-if="i % step === (bars.length - 1) % step" :x="b.cx" :y="H - 3" class="zb-ax" text-anchor="middle">{{ b.week.slice(5) }}</text></g>
      <path v-if="planPath" :d="planPath" class="pm-out-line"></path>
      <circle v-for="b in bars.filter((x) => x.py != null)" :key="'p' + b.week" :cx="b.cx" :cy="b.py" r="3" :class="['pm-out-dot', {over: b.over}]"></circle>
      <rect v-for="(b, i) in bars" :key="'h' + b.week" :x="b.cx - slot / 2" :y="0" :width="slot" :height="base" class="pm-out-hit" @mouseenter="hov = i" @mouseleave="hov = -1"></rect>
      <g v-if="tipBox" class="pm-out-tip" pointer-events="none"><rect :x="tipBox.x" :y="tipBox.y" :width="tipBox.w" height="22" rx="5"></rect>
        <text :x="tipBox.x + tipBox.w / 2" :y="tipBox.y + 15" text-anchor="middle">{{ tipBox.t }}</text></g></svg></div>`,
  data: () => ({ W: 420, H: 180, hov: -1 }),
  mounted() {
    const fit = () => { const b = this.$refs.box; if (b && b.clientWidth) { this.W = Math.max(260, b.clientWidth); this.H = Math.max(140, b.clientHeight); } };
    this.ro = new ResizeObserver(fit); this.ro.observe(this.$refs.box); fit();
  },
  unmounted() { if (this.ro) this.ro.disconnect(); },
  computed: {
    base() { return this.H - 18; },
    top() { return 26; },
    max() { return Math.max(1, ...this.ws.map((w) => w.v || 0)) * 1.3; },
    slot() { return (this.W - 48) / Math.max(1, this.ws.length); },
    bw() { return Math.max(6, Math.min(34, this.slot * 0.55)); },
    step() { return this.W / Math.max(1, this.ws.length) < 46 ? 2 : 1; },
    ticks() { const h = this.base - this.top; return [0, this.max / 2, this.max].map((v) => ({ v: pmWan(v), y: this.base - (v / this.max) * h })); },
    // 周计划折线（RJ 10-11）：按周连线，缺计划的周断开；超出纵轴的点贴在图顶并标“↑计划值”
    planPath() {
      let d = "", open = false;
      for (const b of this.bars) { if (b.py == null) { open = false; continue; } d += (open ? " L" : " M") + b.cx.toFixed(1) + " " + b.py.toFixed(1); open = true; }
      return d.trim();
    },
    // 悬停提示（RJ 10-11）：柱子不再标数字，鼠标移到某一周时在图上显示完成值与计划值
    tipBox() {
      const b = this.bars[this.hov]; if (!b) return null;
      const t = `${b.week.slice(5)} 完成 ${b.v != null ? pmWan(b.v) : "—"}${b.p != null ? " · 计划 " + pmWan(b.p) : ""}`;
      const w = t.length * 7 + 14, x = Math.min(this.W - w - 2, Math.max(42, b.cx - w / 2));
      const y = Math.max(2, Math.min(b.py != null ? b.py : b.y, b.h ? b.y : this.base) - 30);
      return { t, w, x, y };
    },
    bars() {
      const h = this.base - this.top;
      return this.ws.map((w, i) => {
        const cx = 44 + this.slot * i + this.slot / 2, bh = w.v ? (w.v / this.max) * h : 0, over = w.p != null && w.p > this.max;
        return { ...w, cx, x: cx - this.bw / 2, h: bh, y: this.base - bh, over, pl: pmWan(w.p), lv: pmWan(w.v),
          py: w.p == null ? null : over ? this.top : this.base - (w.p / this.max) * h,
          tip: `周起 ${w.week.slice(5)}：完成 ${w.v != null ? pmWan(w.v) + " " + this.unit : "无数据"}${w.p != null ? "；计划 " + pmWan(w.p) + " " + this.unit : ""}` };
      });
    },
  },
};

const PmHome = {
  components: { PmTodoRow, PmCoordRow, PmHead, PmOutChart },
  template: `<div class="pm-home">
    <section class="zb-hero"><div class="zb-hero-tx"><h1>{{ projName }}</h1><div class="zb-hero-sub">项目经理 · 智能管理台</div></div></section>
    <load-state compact v-if="err" :error="err" @retry="load"></load-state>
    <load-state compact v-else-if="!d" :loading="true"></load-state>
    <template v-if="d && !err">
    <div class="zb-row pm-r2">
      <section class="zb-card pm-todo"><div class="zb-ch"><ic n="clipboard"></ic><h2>待我处理</h2><help-tip :text="d.boundary + (out ? '产值为内部产值统计（非计量认证）。' : '')"></help-tip><span class="zb-n" v-if="entries.length">{{ entries.length }} 组</span><span class="pm-tally tiny muted" v-if="tally">{{ tally }}</span><span class="grow"></span>
          <button class="zb-link" type="button" v-if="know.n" @click="showKnow">需要知道 {{ know.n }} 项 <ic n="chevron"></ic></button></div>
        <div class="banner warn" role="alert" v-if="d.incomplete">部分待办未加载。<button class="zb-link" @click="load">重新加载</button></div>
        <zb-drawer v-if="knowOpen" title="需要知道" @close="knowOpen = false">
          <button type="button" class="pm-know-item" v-for="p in know.parts" :key="p.source" @click="openPart(p)">{{ p.label }}<b>{{ p.n }} 项 <ic n="chevron"></ic></b></button>
        </zb-drawer>
        <table class="pm-todo-t" v-if="entries.length"><thead><tr><th>事项</th><th>建议对接</th><th>下一步</th></tr></thead>
          <tbody><template v-for="e in shownEntries" :key="e.key"><pm-coord-row v-if="e.group" :g="e"></pm-coord-row><pm-todo-row v-else :it="e.it" :impact="impact(e.it)" :difference="difference(e.it)" @changed="load"></pm-todo-row></template></tbody></table>
        <div class="pm-more" v-if="entries.length > PM_TODO_SHOW"><button class="zb-link" @click="allTodo = !allTodo">{{ allTodo ? '收起' : '另有 ' + (entries.length - PM_TODO_SHOW) + ' 项，展开' }}</button></div>
        <div class="zb-empty" v-if="!entries.length">{{ d.empty && d.empty.title ? d.empty.title : '现在没有需要你协调或拍板的事项' }}</div></section>
      <section class="zb-card pm-brief"><div class="zb-ch"><ic n="file"></ic><h2>管理简报</h2><span class="grow"></span>
          <span :class="['zb-src', brief && brief.source === 'ai' ? 'ai' : '']">{{ briefLabel }}<help-tip v-if="briefNote" :text="briefNote"></help-tip></span>
          <button class="zb-link" :disabled="busy" @click="refresh"><ic n="refresh"></ic>{{ busy ? '生成中' : (brief ? '刷新' : '生成') }}</button></div>
        <button type="button" class="pm-bl" @click="todoGo(a.route)" v-for="a in briefRows" :key="a.area"><span :class="['pm-bl-ic', a.cls]"><ic :n="a.icon"></ic></span><b>{{ a.area }}：</b>
          <span class="pm-bl-t" :title="a.full"><em v-if="a.sys" class="zb-sys">{{ a.sys }}</em>{{ a.text }}</span><ic n="chevron"></ic></button></section>

    </div>

    <div class="zb-row pm-r3">
      <section :class="['zb-card', 'pm-prog', {shut: shut('prog')}]"><div class="zb-ch" @click="tog('prog')"><ic n="flag"></ic><h2>进度与关键节点</h2><span class="grow"></span><span class="tiny muted" v-if="p6">P6 数据日期 {{ p6.data_date }}</span></div>
        <pm-head :k="kp.prog"></pm-head>
        <div class="zb-body"><ol class="pm-ms" v-if="ms.length"><li v-for="m in ms" :key="m.code"><i></i><div><div class="pm-ms-h"><button type="button" class="zb-link pm-node" v-if="m.code && d.p6?.import_id" @click="todoGo('planck?node=' + encodeURIComponent(m.code) + '&batch=' + d.p6.import_id)" :title="'倒查节点 · ' + m.name"><b>{{ m.short_name || m.name }}</b><ic n="chevron"></ic></button><b v-else>{{ m.short_name || m.name }}</b><span>计划 {{ m.p6_date || '—' }}</span></div>
          <div class="pm-ms-f">模拟 P50 {{ m.p50 || '—' }} · 按期概率估计 {{ m.prob_label || '未知' }}</div>
          <button type="button" class="zb-link pm-diff" v-if="compareNode(m)" @click="todoGo('alert?id='+compareNode(m).id)">{{ compareNode(m).label }}</button></div></li></ol>
        <div class="zb-empty" v-else>{{ p6 ? '暂无里程碑预测。进入“预测与赶工”核对当前批次和节点。' : '尚无当前计划，请工程主管先导入 P6 计划。' }}</div>
        <div class="zb-foot"><a @click="todoGo('progress?tab=alerts&status=confirmed')">已确认进度预警 <b>{{ alertN.all }}</b> 项</a><a @click="todoGo('progress?tab=forecast')">预测与赶工 <ic n="chevron"></ic></a></div></div></section>

      <section :class="['zb-card', 'pm-qual', {shut: shut('qual')}]"><div class="zb-ch" @click="tog('qual')"><ic n="shield"></ic><h2>质量问题与提醒</h2></div>
        <pm-head :k="kp.qual"></pm-head>
        <div class="zb-body"><div class="pm-q-zero" v-if="q.open === 0 && !q.reminders"><span class="pm-q-ok"><ic n="check-circle"></ic></span><div><b>当前台账暂无未闭环问题</b><div class="tiny muted">已闭环记录可在质量台账查看</div></div></div>
        <div class="pm-q-nums" v-else><button type="button" :class="{red: q.overdue}" @click="todoGo('quality?only=qualityLate')" :disabled="!q.overdue"><b>{{ q.overdue ?? '—' }}</b><span>其中超期<ic v-if="q.overdue" n="chevron"></ic></span></button><button type="button" @click="todoGo('quality?only=reminders')" :disabled="!q.reminders"><b>{{ q.reminders ?? '—' }}</b><span>待执行质控提醒<ic v-if="q.reminders" n="chevron"></ic></span></button></div>
        </div></section>

      <section :class="['zb-card', 'pm-safe', {shut: shut('safe')}]"><div class="zb-ch" @click="tog('safe')"><ic n="chart"></ic><h2>安全变化 · 近 4 周</h2><span class="grow"></span><span class="tiny muted">AI 候选 {{ week.c }} · 确认 {{ week.n }} · 闭环 {{ week.r }}</span></div>
        <pm-head :k="kp.safe"></pm-head>
        <div class="zb-body"><svg class="zb-bars" viewBox="0 0 420 80" role="img" :aria-label="'近 4 周按发现日：AI 候选 ' + week.c + ' 项，确认 ' + week.n + ' 项，其中现已闭环 ' + week.r + ' 项'">
          <g v-for="(t, i) in ticks" :key="'t' + i"><line x1="22" x2="416" :y1="t.y" :y2="t.y" class="zb-grid"></line><text x="16" :y="t.y + 4" class="zb-ax" text-anchor="end">{{ t.v }}</text></g>
          <g v-for="b in bars" :key="b.day"><title>{{ b.day.slice(5) }}～{{ b.end.slice(5) }}：AI 候选 {{ b.c }} · 确认 {{ b.n }} · 闭环 {{ b.r }}</title>
            <rect :x="b.x" :y="b.y0" width="18" :height="b.h0" class="pm-sc"></rect><rect :x="b.x + 21" :y="b.y1" width="18" :height="b.h1" class="zb-b1"></rect><rect :x="b.x + 42" :y="b.y2" width="18" :height="b.h2" class="zb-b2"></rect>
            <text :x="b.x + 9" :y="b.y0 - 3" class="zb-bv" text-anchor="middle" v-if="b.c">{{ b.c }}</text><text :x="b.x + 30" :y="b.y1 - 3" class="zb-bv" text-anchor="middle" v-if="b.n">{{ b.n }}</text><text :x="b.x + 51" :y="b.y2 - 3" class="zb-bv" text-anchor="middle" v-if="b.r">{{ b.r }}</text>
            <text :x="b.x + 30" y="79" class="zb-ax" text-anchor="middle">{{ b.day.slice(5) }} 周</text></g></svg>
        <div class="zb-foot"><span class="zb-legend"><i class="sc"></i>AI 候选（待确认）<i class="b1"></i>已确认<i class="b2"></i>其中现已闭环</span><span class="tiny muted">按发现日 · 候选确认后才进台账</span></div></div></section>
    </div>

    <div :class="['zb-row', 'pm-r4', {'has-out': oc || sideError.out}]">
      <section class="zb-card pm-out" v-if="oc"><div class="zb-ch"><ic n="chart"></ic><h2>产值 · 近 {{ oc.ws.length }} 周</h2><span class="grow"></span>
          <a class="zb-link" @click="todoGo('output')" :title="oc.title">累计 <b class="pm-out-cum">{{ oc.cum }}</b> {{ oc.unit }} <ic n="chevron"></ic></a></div>
        <pm-out-chart :ws="oc.ws" :unit="oc.unit" :aria="oc.aria"></pm-out-chart>
        <div class="zb-foot"><span class="zb-legend"><i class="b2"></i>周完成<i class="pl"></i>周计划</span><span class="tiny muted" :title="oc.title">{{ oc.sub }}</span></div></section>

      <section class="zb-card" v-else-if="sideError.out"><h2>产值</h2><div class="zb-empty">未能读取产值。<button class="zb-link" @click="loadSide('out')">重试</button></div></section>
      <section class="zb-card pm-docs"><div class="zb-ch"><ic n="file"></ic><h2>工笔文书</h2><span class="grow"></span>
          <button class="zb-link" type="button" v-if="docGroups.length" @click="docsOpen = true">起草文书 · {{ types.length }} 类 <ic n="chevron"></ic></button>
          <button v-else-if="sideError.types" class="zb-link" @click="loadSide('types')">重试读取文书类型</button></div>
        <ul class="pm-rl" v-if="rpts.length"><li v-for="r in rpts.slice(0, 4)" :key="r.id" @click="todoGo('report?id=' + r.id)" :title="'打开' + (r.kind === 'week' ? '周报' : '月报') + ' ' + r.period_start + '～' + r.period_end">
          <span :class="['pm-rl-k', r.kind]">{{ r.kind === 'week' ? '周' : '月' }}</span><span class="pm-rl-t"><b>{{ r.kind === 'week' ? '周报' : '月报' }} {{ r.period_start.slice(5) }}～{{ r.period_end.slice(5) }}</b>
          <small v-if="r.created_at">生成于 {{ fmtDT(r.created_at) }}</small></span>
          <span :class="['chip', r.status === 'published' ? 'green' : '']">{{ r.status === 'published' ? '已发布' : '草稿' }}</span></li></ul>
        <div class="zb-empty" v-else-if="sideError.rpts">未能读取报表。<button class="zb-link" @click="loadSide('rpts')">重试</button></div>
        <div class="zb-empty" v-else>{{ reportsLoaded ? '还没有周报或月报' : '正在读取报表…' }}</div>
        <div class="zb-foot"><a @click="todoGo('rpt')">周报与月报 <ic n="chevron"></ic></a></div></section>

      <section class="zb-card pm-site"><div class="zb-ch"><ic n="camera"></ic><h2>现场动态</h2><span class="grow"></span><a class="zb-link" @click.stop="todoGo('circle')">进入现场圈 <ic n="chevron"></ic></a></div>
        <div class="pm-shots" v-if="shots.length"><figure v-for="p in shots" :key="p.key"><button type="button" class="zb-ph" @click="todoGo('circle?key=' + encodeURIComponent(p.key))" :title="'查看原动态 · ' + (p.place || p.text || '')">
            <img v-if="!p.broken" :src="p.photo.thumb" alt="" loading="lazy" @error="p.broken = true"><span v-else class="zb-ph-miss">文件不可用</span></button>
          <figcaption :title="(p.place || p.text || p.tag) + ' · ' + p.author + ' · ' + p.when"><b>{{ p.place || p.text || p.tag }}</b><small>{{ p.author }} · {{ p.when }}</small></figcaption></figure></div>
        <ul class="pm-rl pm-posts" v-else-if="posts.length"><li v-for="p in posts" :key="p.key" @click="todoGo('circle?key=' + encodeURIComponent(p.key))" :title="p.text">
          <span class="pm-rl-t"><b>{{ p.text || p.tag }}</b><small>{{ [p.tag, p.place, p.author, p.when].filter(Boolean).join(' · ') }}</small></span></li></ul>
        <div class="zb-empty" v-else-if="sideError.feed">未能读取现场动态。<button class="zb-link" @click="loadSide('feed')">重试</button></div>
        <div class="zb-empty" v-else-if="shotsLoaded">现场圈还没有记录</div></section>
    </div>
    <zb-drawer v-if="docsOpen" title="起草文书" @close="docsOpen = false"><div class="pm-dw-g" v-for="g in docGroups" :key="g.name"><b>{{ g.name }}</b>
      <div class="zb-btns"><button v-for="t in g.items" :key="t.kind" type="button" class="zb-chip" @click="docsOpen = false; openDoc(t)">{{ t.short }}</button></div></div></zb-drawer>
    </template></div>`,
  data: () => ({ narrow: window.matchMedia("(max-width: 640px)").matches, opened: {}, allTodo: false, docsOpen: false, PM_TODO_SHOW,
    sideError: {}, reportsLoaded: false, knowOpen: false, d: null, cp: null, alerts: [], out: null, rpts: [], types: [], shots: [], posts: [], shotsLoaded: false, err: null, busy: false, store }),
  computed: {
    projName() { return store.me && store.me.project ? store.me.project.name : ""; },
    k() { return (this.cp && this.cp.kpis) || {}; },
    q() { return this.k.quality || {}; },
    s() { return this.k.safety || {}; },
    p6() { return this.k.p6 || (this.d && this.d.p6) || null; },
    // 进度风险：已确认（未关闭）的进度预警，接口已剔除“数据缺口”旧预警；主数字是红色，橙黄附后
    alertN() { const n = { red: 0, orange: 0, yellow: 0, all: 0 }; for (const a of this.alerts) { n[a.level] = (n[a.level] || 0) + 1; n.all++; } return n; },
    kpis() {
      const a = this.alertN, out = [
        { k: "prog", label: "进度风险", icon: "alert", value: a.red, tone: a.red ? "red" : "", route: "progress?tab=alerts&status=confirmed&level=red",
          sub: "已确认红色预警" + (a.orange || a.yellow ? ` · 另橙 ${a.orange} · 黄 ${a.yellow}` : "") },
        { k: "qual", label: "质量未闭环", icon: "shield", value: this.q.open || 0, tone: this.q.overdue ? "red" : "green", route: "quality?only=open",
          sub: "当前台账" + (this.q.overdue ? ` · 超期 ${this.q.overdue}` : "") },
        { k: "safe", label: "安全未闭环", icon: "helmet", value: this.s.open || 0, tone: this.s.overdue ? "orange" : "", route: "safety",
          sub: `高风险 ${this.s.high || 0} · 超期 ${this.s.overdue || 0}` + (this.cp && this.cp.safety_cand ? ` · AI 候选待确认 ${this.cp.safety_cand}` : "") },
      ];
      const r = this.out && this.out.report;
      if (r && r.cumulative && r.cumulative.actual != null) {
        const cur = r.currency || this.out.currency || "";
        // 卡片只放一行副标题（上周完成值，没有时写来源），完整来源放悬停提示；币种未登记只写“万”，不加货币符号
        const lw = r.last_week && r.last_week.actual != null ? `上周 ${pmWan(r.last_week.actual)} ${pmUnit(cur)}` : "";
        out.push({ k: "out", label: "累计产值", icon: "chart", value: pmWan(r.cumulative.actual), unit: " " + pmUnit(cur), tone: "", route: "output",
          sub: lw || r.cumulative.src || "周产值记录", title: [lw, r.cumulative.src].filter(Boolean).join(" · ") });
      }
      return out;
    },
    kp() { return Object.fromEntries(this.kpis.map((k) => [k.k, k])); },
    // 产值周图：近 12 个完整周（不含本周），柱为周完成（周记录优先，缺时系统统计，与“上周”同一取法），短横线为周计划；最近一周深色并标数
    // 产值周图数据：近 12 个完整周（不含本周），完成值周记录优先、缺时系统统计（与“上周”同一取法）；画法见 PmOutChart
    oc() {
      const o = this.out, k = this.kp.out;
      if (!k) return null;
      const ws = ((o && o.series) || []).slice(0, -1).slice(-12).map((w) => ({ week: w.week, v: w.record_actual != null ? w.record_actual : w.system, p: w.planned }));
      if (!ws.length) return null;
      const cur = o.report.currency || o.currency || "", unit = pmUnit(cur);
      return { ws, unit, cum: k.value, sub: k.sub, title: k.title || k.sub,
        aria: `近 ${ws.length} 周产值：` + ws.map((w) => `周起 ${w.week.slice(5)} 完成 ${w.v != null ? pmWan(w.v) : "无数据"}${w.p != null ? "，计划 " + pmWan(w.p) : ""} ${unit}`).join("；") };
    },
    brief() { return (this.cp && this.cp.brief) || null; },
    briefLabel() { return this.brief && (this.brief.items || []).length ? PM_BRIEF_LABEL[this.brief.source] || "今日简报" : "按台账整理"; },
    briefNote() {
      if (!this.brief) return "点“生成”由简报Agent 按当前事实整理";
      return [this.brief.created_at ? "生成于 " + fmtDT(this.brief.created_at) : "", this.brief.source === "system" ? this.brief.note : ""].filter(Boolean).join("。");
    },
    // 进度、质量各一行：取简报里该方面排第一的事项，简报没写到的方面用系统统计如实补一句（标“统计”）；
    // 安全一行按经理层面表达（关注、督办、协调）：数字取安全台账，提请协调的单位取催办链已提请的升级项，引用简报头条隐患名；整句标“按台账”，不冒充 AI 结论
    briefRows() {
      const items = (this.brief && this.brief.items) || [];
      const out = [];
      for (const [area, icon, cls, src, route] of [["进度", "trend", "p", "P6 预警", "progress?tab=alerts&status=confirmed"], ["质量", "shield", "q", "质量台账", "quality"]]) {
        const it = items.find((x) => x.area === area), r = { area, icon, cls, src, route };
        out.push(it ? { ...r, text: it.action ? `${it.title}，${it.action}` : `${it.title}：${it.detail}`, full: `${it.title}：${it.detail}${it.action ? "。建议：" + it.action : ""}` }
          : { ...r, text: this.factLine(area), full: "", sys: "统计" });
      }
      out.push({ area: "安全", icon: "helmet", cls: "s", src: "安全台账", route: "safety", ...this.safetyLine() });
      return out;
    },
    know() { return (this.d && this.d.know) || { n: 0, parts: [] }; },
    // 待办归类：升级到经理的高风险问题按责任单位、是否经催办链提请分组（待协调 / 需关注），其余待办原样；顺序按后端排好的紧急程度，组的位置取组内第一条
    entries() {
      const out = [], groups = {};
      for (const it of (this.d && this.d.items) || []) {
        if (it.source === "escalated") {
          const c = it.company || "", k = c + (it.requested ? "|asked" : "|watch");
          if (!groups[k]) out.push((groups[k] = { key: "g:" + k, group: true, company: c, requested: !!it.requested, items: [] }));
          groups[k].items.push(it);
        } else out.push({ key: it.id, it });
      }
      // 仅把待知会的分组移到正式决定后。已明确提请协调的事项保留优先级。
      return out.filter(e=>!e.group || e.requested).concat(out.filter(e=>e.group && !e.requested));
    },
    tally() {
      const g = this.entries.filter((e) => e.group), a = g.filter((e) => e.requested).length, w = g.length - a;
      return [a ? `待协调 ${a}` : "", w ? `需关注 ${w}` : ""].filter(Boolean).join(" · ");
    },
    shownEntries() { return this.allTodo ? this.entries : this.entries.slice(0, PM_TODO_SHOW); },
    ms() { return ((this.cp && this.cp.milestones) || []).slice(0, 2); },
    // 安全变化 · 近 4 周（RJ 10-12）：按周（周一起）统计——AI 候选（待确认，未进台账）、已确认新增、其中现已闭环；某周没有记录即 0
    week() {
      const day = this.k.day || today(), d0 = new Date(day + "T00:00:00"), mon = new Date(d0); mon.setDate(d0.getDate() - ((d0.getDay() + 6) % 7));
      const iso = (t) => `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
      const wk = [];
      for (let i = 3; i >= 0; i--) { const s = new Date(mon); s.setDate(mon.getDate() - 7 * i); const e = new Date(s); e.setDate(s.getDate() + 6); wk.push({ day: iso(s), end: iso(e), c: 0, n: 0, r: 0 }); }
      for (const r of (this.cp && this.cp.safety_trend) || []) { const w = wk.find((x) => r.day >= x.day && r.day <= x.end); if (w) { w.c += r.cand || 0; w.n += r.n || 0; w.r += r.resolved || 0; } }
      const sum = (k) => wk.reduce((a, x) => a + x[k], 0);
      return { days: wk, c: sum("c"), n: sum("n"), r: sum("r"), max: Math.max(1, ...wk.map((x) => Math.max(x.c, x.n))) };
    },
    ticks() { const m = this.week.max, step = m <= 4 ? 1 : Math.ceil(m / 4); const out = []; for (let v = 0; v <= m; v += step) out.push({ v, y: 66 - (v / m) * 54 }); return out; },
    bars() { const m = this.week.max; return this.week.days.map((x, i) => { const h0 = (x.c / m) * 54, h1 = (x.n / m) * 54, h2 = (x.r / m) * 54; return { ...x, x: 40 + i * 96, h0, h1, h2, y0: 66 - h0, y1: 66 - h1, y2: 66 - h2 }; }); },
    docGroups() {
      const out = [];
      for (const t of this.types) {
        const name = t.legacy ? "报表" : t.group;
        let g = out.find((x) => x.name === name);
        if (!g) out.push((g = { name, items: [] }));
        g.items.push({ ...t, short: (typeof GB_SHORT !== "undefined" && GB_SHORT[t.kind]) || t.zh || t.name });
      }
      return out;
    },
  },
  mounted() {
    this.load(); this.loadSide();

    this.mq = window.matchMedia("(max-width: 640px)"); this.onMq = (e) => { this.narrow = e.matches; }; this.mq.addEventListener("change", this.onMq);
  },
  unmounted() { this.mq.removeEventListener("change", this.onMq); },
  methods: {
    todoGo, fmtDT,
    compareNode(m) {
      for (const a of this.alerts) {
        const n=a.detail?.node_impacts?.find(x=>x.code===m.code && x.target===m.p6_date);
        if(pmNodeDifference(a,n,this.cp,this.d.p6?.import_id))
          return {id:a.id,label:"与交接推算 "+n.projected+" 有分歧 · 核对依据 →"};
      }
    },
    difference(it) {
      if (it.source!=="crash" || !it.trace) return "";
      const a=this.alerts.find(x=>x.id===it.trace.id && x.import_id===it.trace.import_id);
      const nodes=a?.detail?.node_impacts || [];
      return pmNodeDifference(a,nodes.find(x=>x.predicted)||nodes[0],this.cp,this.d.p6?.import_id);
    },
    impact(it) {
      if (it.source!=="crash" || !it.trace) return "";
      const a=this.alerts.find(x=>x.id===it.trace.id && x.import_id===it.trace.import_id && x.import_id===this.d.p6?.import_id);
      if (!a) return "判定已变化，请核对原单";
      const nodes=a.detail?.node_impacts || [];
      const m=nodes.find(x=>x.predicted) || nodes[0];
      if (!m) return "节点影响待核 · 查看原单";
      return (m.short_name || m.name || m.code)+" · 目标 "+(m.target||"待核")+" · 条件推算 "+(m.projected||"待核")+(nodes.length>1?" 等 "+nodes.length+" 个节点":"");
    },
    showKnow() { if (this.know.parts.length === 1) this.openPart(this.know.parts[0]); else this.knowOpen = true; },
    openPart(p) { this.knowOpen = false; todoGo(p.route + (p.source === "know_alert" ? "&level=red_orange" : p.ids?.length ? "&ids=" + p.ids.join(",") : "")); },
    // 手机上辅助块默认收起，点标题展开；电脑端始终展开
    shut(k) { return this.narrow && !this.opened[k]; },
    tog(k) { if (this.narrow) this.opened = { ...this.opened, [k]: !this.opened[k] }; },
    safetyLine() {
      const s = this.s, it = ((this.brief && this.brief.items) || []).find((x) => x.area === "安全");
      if (!s.open) return { text: "当前台账无未闭环安全隐患", full: "", sys: "统计" };
      const g = this.entries.filter((e) => e.group && e.items.some((i) => i.module === "safety"));
      const short = (c) => (c || "未登记单位").replace(/[（(].*?[）)]/g, "");
      const asked = [...new Set(g.filter((e) => e.requested).map((e) => short(e.company)))], watch = [...new Set(g.filter((e) => !e.requested).map((e) => short(e.company)))];
      let t = `未闭环 ${s.open}（高风险 ${s.high || 0}、超期 ${s.overdue || 0}）`;
      if (asked.length) t += `；${asked.join("、")}已提请协调，督办其领导层落实整改`;
      else if (watch.length) t += `；督办${watch.join("、")}超期整改，必要时协调其领导层`;
      else t += "；由安全主管跟进整改";
      return { text: t, full: it ? `简报头条隐患：${it.title}（${it.detail}）` : "", sys: "按台账" };
    },
    factLine(area) {
      if (area === "进度") return this.alertN.all ? `已确认进度预警 ${this.alertN.all} 项（红 ${this.alertN.red}），详见预警页` : "暂无已确认的进度预警";
      if (area === "质量") return this.q.open ? `质量问题未闭环 ${this.q.open} 项${this.q.overdue ? `，其中超期 ${this.q.overdue} 项` : ""}` : "当前台账无未闭环质量问题";
      return this.s.open ? `安全隐患未闭环 ${this.s.open} 项，高风险 ${this.s.high || 0}，超期 ${this.s.overdue || 0}` : "当前台账无未闭环安全隐患";
    },
    async load() {
      try {
        const [d, cp, al] = await Promise.all([GET("/api/todo"), GET("/api/cockpit"), GET("/api/alerts?status=confirmed")]);
        this.d = d; this.cp = cp; this.alerts = al; this.err = null;
      } catch (e) { this.err = e; }
    },
    // 次要块各自加载，失败只影响本块
    async loadSide(only) {
      const read = async (name, url, apply) => {
        if (only && name !== only) return;
        this.sideError[name] = false;
        try { apply(await GET(url, { quiet: true })); }
        catch (_) { this.sideError[name] = true; }
      };
      read("out", "/api/output/overview", o => { this.out = o; });
      read("rpts", "/api/reports", r => { this.rpts = r; this.reportsLoaded = true; });
      read("types", "/api/gongbi/types", r => { this.types = r.types || []; });
      await read("feed", "/api/feed", f => {
        this.posts = (f.posts || []).slice(0, 4).map((p) => ({ key: p.key, text: (p.text || "").replace(/\s+/g, " ").trim(), tag: p.tag,
          place: p.geo && p.geo.place, author: p.author ? p.author.name : "", when: (p.time || "").slice(5, 10) }));
        this.shots = (f.posts || []).filter((p) => p.photos && p.photos.length).slice(0, 4).map((p) => ({ key: p.key, photo: p.photos[0], text: p.text, tag: p.tag,
          place: p.geo && p.geo.place, author: p.author ? p.author.name : "", when: (p.time || "").slice(5, 10), broken: false }));
        this.shotsLoaded = true;
      });
    },
    openDoc(t) { if (t.kind === "week" || t.kind === "month") go("rpt", { seg: t.kind }); else go("reports", { kind: t.kind }); },
    async refresh() {
      if (this.busy) return;
      this.busy = true;
      try { const b = await POST("/api/brief"); this.cp = await GET("/api/cockpit"); toast(b && b.note && /暂不可用/.test(b.note) ? b.note : "简报已更新", !!(b && b.note && /暂不可用/.test(b.note))); } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
  },
};
