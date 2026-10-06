/* 各角色专属首页与页面：安全员（分包）、工程主管、安全主管、系统管理员。技术员见 tech.js，项目经理见 mgr.js / cockpit.js。 */

// ---------------------------------------------------------------------------- 小部件
// 双系列柱图：每个日期两根柱（如 新增/闭环、人/机）
const PairBars = {
  props: { items: Array, a: String, b: String, aName: String, bName: String, height: { type: Number, default: 110 } },
  template: `<div><div class="pbars" :style="{height: height + 'px'}"><div class="pcol" v-for="(it, i) in items" :key="i" :title="tip(it)">
      <div class="pbar a" :style="{height: h(it[a]) + '%'}"></div><div class="pbar b" :style="{height: h(it[b]) + '%'}"></div></div></div>
    <div class="row between tiny muted" style="margin-top:4px"><span>{{ items.length ? items[0].label : '' }}</span>
      <span class="legend"><i class="a"></i>{{ aName }} <i class="b"></i>{{ bName }}</span><span>{{ items.length ? items[items.length - 1].label : '' }}</span></div></div>`,
  computed: { max() { return Math.max(1, ...this.items.map((i) => Math.max(i[this.a] || 0, i[this.b] || 0))); } },
  methods: { h(v) { return v ? Math.max(5, (v / this.max) * 100) : 0; }, tip(it) { return it.label + "  " + this.aName + " " + (it[this.a] ?? 0) + " / " + this.bName + " " + (it[this.b] ?? 0); } },
};

// 横向占比条（类别分布、分包对比）
const HBars = {
  props: { items: Array, color: { type: String, default: "var(--brand)" } },
  template: `<div><div class="hbar-row" v-for="it in items" :key="it.name"><span class="hbar-name small">{{ it.name }}</span>
    <div class="hbar"><i :style="{width: (it.n / max * 100) + '%', background: color}"></i></div><b class="hbar-n small">{{ it.n }}</b></div>
    <div class="empty small" v-if="!items.length">暂无</div></div>`,
  computed: { max() { return Math.max(1, ...this.items.map((i) => i.n)); } },
};

const Stat = {
  props: ["v", "l", "tone", "sub"],
  template: `<div :class="['kpi', tone || '']"><div class="v">{{ v }}</div><div class="l">{{ l }}</div><div class="tiny muted" v-if="sub">{{ sub }}</div></div>`,
};

const LedgerPage = {
  components: { FindingBoard },
  template: `<div><h1 class="mb">隐患台账</h1><div class="tiny muted mb">本单位隐患：待整改、待港湾复核、已闭环。</div><finding-board agent="safety"></finding-board></div>`,
};

const RISK = { high: ["red", "高风险"], medium: ["orange", "待核实"], low: ["green", "低风险"], none: ["", "未预审"] };

// ---------------------------------------------------------------------------- 安全员（分包·手机）
const SafeHome = {
  components: { Stat, SafetySnap, ExtSlot, CandidateBox },
  template: `<div v-if="d">
  <div class="role-hero"><div class="tiny">{{ d.today }} · {{ d.company }}</div><h1>{{ store.me.user.name }} · 今日安全</h1></div>
  <safety-snap :embedded="true"></safety-snap>
  <div class="grid g4 mt"><stat :v="d.counts.pending" l="待整改"></stat><stat :v="d.counts.rectifying" l="待港湾复核"></stat>
    <stat :v="d.counts.overdue" l="已超期" :tone="d.counts.overdue ? 'red' : ''"></stat><stat :v="d.counts.resolved_week" l="本周已闭环" tone="green"></stat></div>
  <div class="tiny muted mt" v-if="d.snaps_today.photos">今日随手拍 {{ d.snaps_today.photos }} 张，识别隐患 {{ d.snaps_today.hazards }} 项<span v-if="d.snaps_today.pending">，识别中 {{ d.snaps_today.pending }} 张</span></div>

  <div v-if="d.candidate_count"><div class="sec-title mt2"><h2>待确认隐患 <span class="chip orange">{{ d.candidate_count }}</span></h2><span class="tiny muted">AI 识别，确认后才派单、计入台账</span></div>
    <div class="card due-card" v-for="f in d.candidates" :key="f.id">
      <div class="row wrap"><span :class="['chip', LEVEL_F[f.level]]">{{ f.level_name }}</span><span class="chip orange">候选·待确认</span></div>
      <div class="small mt" @click="go('finding', {id: f.id})"><b>{{ f.title }}</b></div>
      <candidate-box :f="f" @changed="load"></candidate-box></div></div>

  <div class="sec-title mt2"><h2>待整改事项 <span class="muted small">{{ d.due.length }}</span></h2></div>
  <div :class="['card', 'due-card', f.overdue ? 'over' : '']" v-for="f in d.due" :key="f.id">
    <div class="task"><img v-if="f.ref_type === 'media'" :src="'/api/media/' + f.ref_id + '/thumb'" @click="go('finding', {id: f.id})"><div class="grow">
      <div class="row wrap"><span :class="['chip', LEVEL_F[f.level]]">{{ f.level_name }}</span><span class="chip">{{ f.status_name }}</span><div class="grow"></div>
        <span class="tiny" :style="{color: f.overdue ? 'var(--red)' : ''}">{{ f.overdue ? '已超期 ' : '期限 ' }}{{ f.due_date }}</span></div>
      <div class="small mt" @click="go('finding', {id: f.id})"><b>{{ f.title }}</b></div>
      <div class="tiny muted">责任人：{{ f.assignee || '未指派' }}<span v-if="f.body.measure"> · 措施：{{ f.body.measure }}</span></div></div></div>
    <div class="row wrap mt">
      <button class="btn ai sm" v-if="['open', 'rejected'].includes(f.status)" :disabled="!!busy" @click="rectify(f)"><template v-if="busy === f.id">复核中</template><template v-else><ic n="camera"></ic> 拍整改照片</template></button>
      <span class="tiny muted" v-else>整改照片待港湾复核</span>
      <button class="btn sm" @click="go('finding', {id: f.id})">详情 · 派单</button></div></div>
  <div class="card empty" v-if="!d.due.length">暂无待整改隐患</div>
  <ext-slot name="shome:due"></ext-slot>

  <div class="sec-title mt2"><h2>今日重点作业巡查</h2><span class="tiny muted">按作业名称关键词提示</span></div>
  <div class="card" v-if="d.focus.length"><div class="readrow" v-for="a in d.focus" :key="a.code">
    <div class="row wrap"><span :class="['chip', a.critical ? 'red' : '']">{{ a.critical ? '关键' : '一般' }}</span><b class="small">{{ a.name }}</b>
      <span class="chip orange" v-for="t in a.tags" :key="t">{{ t }}</span></div>
    <div class="tiny muted">{{ a.code }} · {{ a.active ? '施工中' : '计划' }} {{ a.start }} ~ {{ a.finish }}</div></div></div>
  <div class="card empty small" v-else>暂无本单位负责范围内的在施作业</div>

  <div class="sec-title mt2"><h2>本单位人员</h2></div>
  <div class="card"><div class="row wrap"><span class="chip blue" v-for="m in d.team" :key="m.id">{{ m.name }} · {{ m.role_name }}</span></div>
    <div class="tiny muted mt">仅可派单给本单位人员，闭环由港湾安全主管复核。</div></div>
</div><div v-else class="empty">加载中</div>`,
  data: () => ({ d: null, busy: 0, store, LEVEL_F }),
  mounted() { this.load(); },
  methods: {
    go,
    async load() { this.d = await GET("/api/safety/home"); },
    async rectify(f) {
      const [file] = await takePhotos({ multi: false }); if (!file) return;
      this.busy = f.id;
      try { const fd = new FormData(); fd.append("purpose", "rectify"); addPhotos(fd, [file]); const [m] = await POST("/api/media", fd);
        await POST("/api/findings/" + f.id + "/rectify", { media_id: m.id }); toast("整改照片已提交复核"); await this.load(); }
      catch (e) { toast(e.message, true); } finally { this.busy = 0; }
    },
  },
};

// ---------------------------------------------------------------------------- 工程主管（港湾）
const EngHome = {
  components: { Stat, PairBars, AiFeed },
  template: `<div v-if="e && p"><div class="row between wrap mb"><div><h1>工程主管工作台</h1>
      <div class="small muted">{{ e.p6 ? 'P6：' + e.p6.file + ' · 数据日期 ' + e.p6.data_date : '未导入 P6 计划' }}</div></div>
</div>
  <div class="banner warn" v-if="!e.p6">未导入 P6 计划，进度预警与作业挂接不可用 →<a @click="go('progress', {tab: 'plan'})">去导入</a></div>
  <div class="banner warn" v-else-if="e.p6.stale_days > 7">P6 数据日期距今 {{ e.p6.stale_days }} 天，请更新后重新导入。</div>

  <ai-feed home="eng"></ai-feed>
  <div class="grid g4">
    <stat :v="e.review.pending" l="待预审分包日志" :sub="'高风险 ' + e.review.risk.high + ' · 待核实 ' + e.review.risk.medium + ' · 低风险 ' + e.review.risk.low" :tone="e.review.risk.high ? 'red' : ''"></stat>
    <stat :v="e.missing_today.length" l="今日无记录技术员" :tone="e.missing_today.length ? 'orange' : 'green'" :sub="'上周未确认 ' + e.week_unconfirmed.length + ' 人'"></stat>
    <stat :v="e.slip.length" l="进度预警作业（前8）" :tone="e.slip.some(s => s.level === 'red') ? 'red' : e.slip.length ? 'orange' : 'green'" :sub="'红色 ' + e.slip.filter(s => s.level === 'red').length"></stat>
    <stat :v="e.quality.open" l="质量问题未闭环" :tone="e.quality.overdue ? 'red' : ''" :sub="'超期 ' + e.quality.overdue + ' · 待执行质控提醒 ' + e.quality.reminders"></stat></div>

  <div class="grid g2 stack mt">
    <div class="col">
      <div class="card"><div class="row between"><h2>分包日志预审</h2>
          <button class="btn sm primary" v-if="can('log_review') && e.review.low_ids.length" :disabled="busy" @click="approveLow">通过 {{ e.review.low_ids.length }} 份低风险</button></div>
        <div class="tiny muted mb">已逐份预审，仅需处理高风险与待核实项。</div>
        <div class="readrow row" v-for="l in e.review.items" :key="l.id" style="cursor:pointer" @click="go('log', {id: l.id})">
          <span :class="['chip', RISK[l.risk][0]]">{{ RISK[l.risk][1] }}</span><span class="tiny muted nowrap">{{ l.date.slice(5) }}</span>
          <span class="grow small"><b>{{ l.author }}</b> <span class="muted">{{ l.company }}</span> {{ l.summary }}</span><span class="tiny" v-if="l.flags"><ic n="alert"></ic> {{ l.flags }}</span></div>
        <div class="empty small" v-if="!e.review.items.length">暂无待预审日志</div>
        <div class="tiny muted" v-if="e.review.pending > e.review.items.length">显示重点 {{ e.review.items.length }} 份，共 {{ e.review.pending }} 份待预审</div></div>
      <div class="card"><div class="row between"><h2>进度预警 TOP</h2></div>
        <div class="readrow" v-for="s in e.slip" :key="s.code"><div class="row wrap"><span :class="['chip', s.level]">{{ LEVEL[s.level] }}</span><b class="small">{{ s.code }} {{ s.name }}</b>
          <span class="chip red" v-if="s.critical">关键</span></div>
          <div class="tiny muted">{{ s.rule }} · 滞后 {{ fmtN(s.slip) }} 天 / 总浮时 {{ fmtN(s.float) }} 天 · 责任单位：{{ s.companies.length ? s.companies.join('、') : '未按负责范围匹配' }}</div></div>
        <div class="empty small" v-if="!e.slip.length">暂无预警</div></div>
      <div class="card"><div class="row between"><h2>数据缺口 <span class="muted small">{{ e.gaps_total }}</span></h2></div>
        <div class="tiny muted mb">已开工关键作业连续多日没有日报进度。这是“没报”，不是“落后”：不计入进度预警和预警准确率，也不推送项目经理。</div>
        <div class="readrow" v-for="g in e.gaps" :key="g.code"><div class="row wrap"><b class="small grow">{{ g.code }} {{ g.name }}</b>
            <span class="chip orange">已 {{ g.idle_days }} 天无进度</span>
            <button class="btn sm" v-if="can('nudge') && g.owners.length" :disabled="sent['g' + g.code]" @click="nudgeGap(g)">{{ sent['g' + g.code] ? '已提醒' : '提醒补报' }}</button></div>
          <div class="tiny muted">最后上报：{{ g.last_report || '数据日期后无上报' }} · 责任人：{{ g.owners.length ? g.owners.map(o => o.name + (o.company ? '（' + o.company + '）' : '')).join('、') : '未按负责范围匹配到技术员，请人工联系' }}</div></div>
        <div class="empty small" v-if="!e.gaps.length">暂无数据缺口</div>
        <div class="tiny muted" v-if="e.gaps_total > e.gaps.length">显示前 {{ e.gaps.length }} 项，共 {{ e.gaps_total }} 项</div></div>
      <div class="card"><div class="row between"><h2>质量待办</h2></div>
        <div class="readrow row" v-for="f in e.quality.items" :key="f.id" style="cursor:pointer" @click="go('finding', {id: f.id})">
          <span :class="['chip', LEVEL_F[f.level]]">{{ f.level_name }}</span><span class="grow small">{{ f.title }}</span>
          <span class="tiny" :style="{color: f.overdue ? 'var(--red)' : ''}">{{ f.overdue ? '超期 ' : '' }}{{ f.assignee || '未指派' }}</span></div>
        <div class="empty small" v-if="!e.quality.items.length">暂无未闭环质量问题</div></div>
    </div>
    <div class="col">
      <div class="card"><h2>待提醒人员</h2>
        <div class="tiny muted">今日无现场记录</div>
        <div class="readrow row" v-for="m in e.missing_today" :key="'m' + m.id"><span class="grow small"><b>{{ m.name }}</b> <span class="muted">{{ m.company }}</span></span>
          <button class="btn sm" :disabled="sent[m.id]" @click="nudge(m, '今日暂无现场记录，请补充随手记')">{{ sent[m.id] ? '已提醒' : '提醒' }}</button></div>
        <div class="tiny muted" v-if="!e.missing_today.length"><ic n="check"></ic> 全员已有记录</div>
        <div class="tiny muted mt">上周进度确认未提交</div>
        <div class="readrow row" v-for="m in e.week_unconfirmed" :key="'w' + m.id"><span class="grow small"><b>{{ m.name }}</b> <span class="muted">{{ m.company }}</span></span>
          <button class="btn sm" :disabled="sent['w' + m.id]" @click="nudge(m, '上周进度尚未确认，请尽快提交', 'w')">{{ sent['w' + m.id] ? '已提醒' : '提醒' }}</button></div>
        <div class="tiny muted" v-if="!e.week_unconfirmed.length"><ic n="check"></ic> 上周均已确认</div></div>
      <div class="card scroll-x"><h2>分包单位一览</h2><table class="t"><thead><tr><th>单位</th><th class="right">今日记录</th><th class="right">今日人数</th><th class="right">安全未闭环</th><th class="right">超期</th><th class="right">预警</th></tr></thead>
        <tbody><tr v-for="c in p.companies" :key="c.company"><td><b>{{ c.company }}</b><div class="tiny muted">{{ c.members }} 人</div></td>
          <td class="right">{{ c.record_today }}/{{ c.techs }}</td><td class="right">{{ c.people_today || '—' }}</td><td class="right">{{ c.safety_open }}</td>
          <td class="right"><span :class="['chip', c.safety_overdue ? 'red' : '']">{{ c.safety_overdue }}</span></td><td class="right">{{ c.alerts }}</td></tr>
          <tr v-if="!p.companies.length"><td colspan="6" class="muted">暂无分包单位账号</td></tr></tbody></table></div>
      <div class="card"><h2>近14天人、机投入</h2><div class="tiny muted mb">取自分包日志人数与台数合计，无日志日期留空。</div>
        <pair-bars v-if="trend.length" :items="trend" a="labor" b="machinery" a-name="人" b-name="机械台" :height="120"></pair-bars><div class="empty small" v-else>暂无日志数据</div></div>
      <div class="card"><div class="row between"><h2>阻碍进度的问题（近7天）</h2></div>
        <div class="row wrap mb"><span class="chip orange" v-for="c in p.blockers.counts" :key="c.type">{{ c.type }} {{ c.n }}</span><span class="tiny muted" v-if="!p.blockers.counts.length">无材料/设备/图纸/外部类问题</span></div>
        <div class="readrow" v-for="(b, i) in p.blockers.items.slice(0, 6)" :key="i"><div class="small"><span class="chip">{{ b.type }}</span> <b>{{ b.desc }}</b></div>
          <div class="tiny muted">{{ b.date.slice(5) }} · {{ b.author }} · {{ b.company }}<span v-if="b.measure"> · 措施：{{ b.measure }}</span><span v-if="b.activity_code"> · 影响 {{ b.activity_code }}</span></div></div></div>
      <div class="card"><h2>清单映射与产值</h2><div class="row wrap"><span class="chip green">已确认 {{ e.mapping.confirmed }}</span><span class="chip orange" v-if="e.mapping.suggested">待确认 {{ e.mapping.suggested }}</span>
        <span class="chip red" v-if="e.mapping.unmapped_progress">有进度但未映射 {{ e.mapping.unmapped_progress }}</span></div>
        <div class="tiny muted mt">未映射作业不计入产值统计。</div></div>
    </div></div></div><div v-else class="empty">加载中</div>`,
  data: () => ({ e: null, p: null, busy: false, sent: {}, store, LEVEL_F, LEVEL, RISK }),
  computed: { trend() { return this.p.trend.map((d) => ({ ...d, label: d.date.slice(5) })); } },
  mounted() { this.load(); },
  methods: {
    go, can, fmtN,
    async load() { [this.e, this.p] = await Promise.all([GET("/api/eng/overview"), GET("/api/production/overview")]); },
    async nudge(m, text, prefix) {
      try { await POST("/api/users/" + m.id + "/nudge", { text }); this.sent = { ...this.sent, [(prefix || "") + m.id]: true }; toast("已发提醒"); } catch (e) { toast(e.message, true); }
    },
    async nudgeGap(g) {
      try {
        const text = g.code + " " + g.name + " 已连续 " + g.idle_days + " 天没有日报进度，请补记随手记或在本周确认中补上进度";
        for (const o of g.owners) await POST("/api/users/" + o.id + "/nudge", { text });
        this.sent = { ...this.sent, ["g" + g.code]: true }; toast("已提醒 " + g.owners.length + " 人");
      } catch (e) { toast(e.message, true); }
    },
    async approveLow() {
      if (!confirm("通过 " + this.e.review.low_ids.length + " 份低风险日志？")) return;
      this.busy = true;
      try { const r = await POST("/api/logs/batch-approve", { ids: this.e.review.low_ids }); toast("已通过 " + r.approved + " 份"); await this.load(); } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
  },
};

// ---------------------------------------------------------------------------- 安全主管（港湾）
const SafetyDash = {
  components: { Stat, PairBars, HBars, AssignBox, AiFeed },
  template: `<div v-if="d"><div class="row between wrap mb"><div><h1>安全驾驶舱</h1><div class="small muted">全场隐患 · 分包对比 · 超期督办 · 整改复核</div></div>
    <div class="row wrap"><button class="btn" v-if="can('site_safety')" :disabled="scanning" @click="rescan">{{ scanning ? '识别中' : '重新识别' }}</button></div></div>
  <ai-feed home="sdash"></ai-feed>
  <div class="grid g4">
    <stat :v="k.open" l="未闭环隐患" :sub="'高风险 ' + k.high + ' · 未指派 ' + k.unassigned" :tone="k.high ? 'red' : ''"></stat>
    <stat :v="k.overdue" l="已超期未整改" :tone="k.overdue ? 'red' : 'green'"></stat>
    <stat :v="k.review" l="待复核" :tone="k.review ? 'orange' : 'green'" sub="整改照片已提交"></stat>
    <stat :v="k.close_rate_30d === null ? '—' : pct(k.close_rate_30d)" l="近30天闭环率" :sub="'平均闭环 ' + (k.avg_close_days === null ? '—' : k.avg_close_days + ' 天') + ' · 近7天新增 ' + k.new_7d + ' / 闭环 ' + k.resolved_7d"></stat></div>

  <div class="card mt"><div class="row between"><h2>待复核 <span class="muted small">{{ d.review.length }}</span></h2><span class="tiny muted">AI 已对比整改前后照片，由安全主管确认闭环</span></div>
    <div class="review-item" v-for="f in d.review" :key="f.id"><div class="pair">
      <div><div class="tiny muted">发现时</div><img v-if="f.ref_type === 'media'" :src="'/api/media/' + f.ref_id + '/thumb'" @click="store.viewer = '/api/media/' + f.ref_id + '/file'"></div>
      <div><div class="tiny muted">整改后</div><img v-if="f.rectify_media_id" :src="'/api/media/' + f.rectify_media_id + '/thumb'" @click="store.viewer = '/api/media/' + f.rectify_media_id + '/file'"><div class="ph" v-else>无照片</div></div></div>
      <div class="grow"><div class="row wrap"><span :class="['chip', LEVEL_F[f.level]]">{{ f.level_name }}</span><span class="chip">{{ f.status_name }}</span><span class="chip blue">{{ f.company }}</span></div>
        <div class="small mt"><b>{{ f.title }}</b></div><div class="tiny muted">责任人 {{ f.assignee || '—' }}</div>
        <div class="small mt" v-if="f.verify">AI 复核：<b :style="{color: f.verify.resolved === true ? 'var(--green)' : f.verify.resolved === false ? 'var(--red)' : ''}">{{ f.verify.resolved === true ? '已消除' : f.verify.resolved === false ? '未消除' : '待人工' }}</b> <span class="muted">{{ f.verify.reason }}</span></div>
        <div class="row wrap mt"><button class="btn primary sm" v-if="can('site_safety')" @click="decide(f, 'resolved')">确认闭环</button><button class="btn sm" v-if="can('site_safety')" @click="decide(f, 'open')">退回重改</button>
          <button class="btn sm" @click="go('finding', {id: f.id})">详情</button></div></div></div>
    <div class="empty small" v-if="!d.review.length">暂无待复核整改</div></div>

  <div class="grid g2 stack mt">
    <div class="card"><h2>超期督办 <span class="muted small">{{ d.overdue.length }}</span></h2>
      <div class="readrow" v-for="f in d.overdue" :key="f.id"><div class="row wrap"><span :class="['chip', LEVEL_F[f.level]]">{{ f.level_name }}</span><b class="small grow" style="cursor:pointer" @click="go('finding', {id: f.id})">{{ f.title }}</b>
          <span class="chip red">超 {{ f.days_over }} 天</span></div>
        <div class="tiny muted">{{ f.company }} · {{ f.assignee || '未指派' }} · 期限 {{ f.due_date }}</div>
        <div class="row wrap mt"><button class="btn sm" v-if="f.assignee_id" @click="nudge(f)"><ic n="bell"></ic> 催办</button><assign-box :finding="f" @changed="load" v-if="can('dispatch')"></assign-box></div></div>
      <div class="empty small" v-if="!d.overdue.length">暂无超期隐患</div></div>
    <div class="card scroll-x"><h2>分包安全对比</h2><table class="t"><thead><tr><th>单位</th><th class="right">未闭环</th><th class="right">超期</th><th class="right">高风险</th><th class="right">30天闭环率</th><th class="right">平均闭环</th></tr></thead>
      <tbody><tr v-for="c in d.by_company" :key="c.company"><td><b>{{ c.company }}</b></td><td class="right">{{ c.open }}</td>
        <td class="right"><span :class="['chip', c.overdue ? 'red' : '']">{{ c.overdue }}</span></td><td class="right">{{ c.high }}</td>
        <td class="right">{{ c.close_rate === null ? '—' : pct(c.close_rate) }}<div class="lvl-bar" v-if="c.close_rate !== null"><i :style="{width: Math.min(100, c.close_rate * 100) + '%', background: 'var(--green)'}"></i></div></td>
        <td class="right">{{ c.avg_days === null ? '—' : c.avg_days + ' 天' }}</td></tr>
        <tr v-if="!d.by_company.length"><td colspan="6" class="muted">暂无隐患记录</td></tr></tbody></table>
      <div class="tiny muted mt">闭环率 = 近30天发现且已闭环 ÷ 近30天发现，无样本不显示。“港湾”指派给港湾人员的事项。</div></div></div>

  <div class="grid g2 stack mt">
    <div class="card"><h2>近14天：新增 vs 闭环</h2><pair-bars :items="trend" a="new" b="resolved" a-name="新增" b-name="闭环" :height="120"></pair-bars></div>
    <div class="card"><h2>未闭环隐患类别</h2><h-bars :items="d.by_category" color="var(--orange)"></h-bars></div></div></div><div v-else class="empty">加载中</div>`,
  data: () => ({ d: null, scanning: false, store, LEVEL_F }),
  computed: { k() { return this.d.kpis; }, trend() { return this.d.trend.map((x) => ({ ...x, label: x.date.slice(5) })); } },
  mounted() { this.load(); },
  methods: {
    go, can, pct,
    async load() { this.d = await GET("/api/safety/overview"); },
    async rescan() { this.scanning = true; try { const r = await POST("/api/safety/rescan"); toast("识别 " + r.scanned + " 张，新增隐患 " + r.created.length); this.load(); } catch (e) { toast(e.message, true); } finally { this.scanning = false; } },
    async decide(f, status) {
      let note = "";
      if (status === "open") { note = prompt("退回原因（将通知责任人）："); if (note === null) return; if (!note.trim()) { toast("请填写退回原因", true); return; } }
      try { await POST("/api/findings/" + f.id + "/status", { status, note }); toast(status === "resolved" ? "已确认闭环" : "已退回重改"); this.load(); } catch (e) { toast(e.message, true); }
    },
    async nudge(f) { const t = prompt("催办说明（可空）：", ""); if (t === null) return; try { await POST("/api/findings/" + f.id + "/nudge", { text: t }); toast("已催办"); } catch (e) { toast(e.message, true); } },
  },
};

// ---------------------------------------------------------------------------- 系统管理员
const ACTION_NAME = { login: "登录", dev_login: "开发态登录", "user.create": "新增账号", "user.update": "修改账号", "user.nudge": "提醒人员", "project.update": "修改项目设置",
  "finding.resolved": "闭环事项", "finding.dismissed": "忽略事项", "finding.open": "重新打开事项", "finding.assign": "派单", "finding.nudge": "催办", "log.submit": "提交日志",
  "log.approve": "审核通过日志", "log.return": "退回日志", "report.draft": "保存报表", "report.published": "发布报表",
  "ai.config": "调整AI模型与限额", "ai.key.add": "新增AI Key", "ai.key.update": "修改AI Key", "ai.key.delete": "删除AI Key", "ai.key.test": "测试AI Key", "ai.rebalance": "重新分配AI Key" };

const SysHome = {
  components: { Stat },
  template: `<div v-if="o"><div class="row between wrap mb"><div><h1>系统概况</h1><div class="small muted">AI 连通 · 运行状态 · 最近操作</div></div>
</div>
  <div class="grid g3">
    <stat :v="o.users.active + ' / ' + o.users.total" l="启用账号" :sub="o.users.never_logged.length ? o.users.never_logged.length + ' 人从未登录' : '均已登录'"></stat>
    <stat :v="o.ai.ready ? '就绪' : '未就绪'" :l="'AI：' + o.ai.label" :tone="o.ai.ready ? 'green' : 'red'" :sub="'近7天 ' + o.ai.runs_7d + ' 次，失败 ' + o.ai.failed_7d"></stat>
    <stat :v="o.system.db_mb + ' MB'" l="数据库" :sub="'照片 ' + o.system.media_count + ' 张 · ' + o.system.media_mb + ' MB'"></stat></div>
  <div class="grid g2 stack mt">
    <div class="col">
      <div class="card"><div class="row between"><h2>AI 连通</h2><span><a class="small" @click="go('aimgr')">模型与额度 →</a>　<button class="btn sm" :disabled="testing" @click="test">{{ testing ? '测试中' : '连通测试' }}</button></span></div>
        <div class="small">{{ o.ai.label }}<span v-if="o.ai.keys"> · Key {{ o.ai.keys.usable }}/{{ o.ai.keys.total }} 可用</span> · 视觉 {{ o.ai.vision_model }}<span v-if="o.ai.reason" style="color:var(--red)"> · {{ o.ai.reason }}</span></div>
        <div class="small muted">近7天 {{ o.ai.runs_7d }} 次 · 均耗时 {{ o.ai.avg_latency_s === null ? '—' : o.ai.avg_latency_s + 's' }} · 失败 {{ o.ai.failed_7d }}</div>
        <div class="small mt" v-if="testResult">{{ testResult }}</div>
        <div class="tiny muted mt" v-if="o.ai.recent_failures.length">最近失败</div>
        <div class="tiny" v-for="(f, i) in o.ai.recent_failures.slice(0, 3)" :key="i">{{ fmtDT(f.created_at) }} {{ f.kind }}：{{ (f.error || '').slice(0, 60) }}</div></div>
      <div class="card"><h2>运行状态</h2><div class="small">上次每日判定：{{ o.system.last_detect ? fmtDT(o.system.last_detect) : '未运行' }}</div>
        <div class="small">上次晚间整理：{{ o.system.last_evening ? fmtDT(o.system.last_evening) : '未运行' }}</div></div>
    </div>
    <div class="col">
      <div class="card"><div class="row between"><h2>最近操作</h2><a class="small" @click="go('audit')">AI 与审计 →</a></div>
        <div class="readrow small" v-for="a in o.audit.slice(0, 8)" :key="a.id"><span class="tiny muted">{{ fmtDT(a.created_at).slice(5) }}</span> {{ a.name || '系统' }} {{ ACTION_NAME[a.action] || a.action }} <span class="muted">{{ a.target }}</span></div></div>
    </div></div></div><div v-else class="empty">加载中</div>`,
  data: () => ({ o: null, testing: false, testResult: "", ACTION_NAME }),
  mounted() { this.load(); },
  methods: {
    go, fmtDT,
    async load() { this.o = await GET("/api/admin/overview"); },
    async test() { this.testing = true; this.testResult = ""; try { const r = await POST("/api/ai/test"); this.testResult = "连通：" + (r.provider === "mock" ? "模拟" : r.model) + " " + r.latency_ms + "ms"; } catch (e) { this.testResult = "失败：" + e.message; } finally { this.testing = false; } },
  },
};

const CAP_NAME = { progress_ops: "P6与进度判定/赶工", site_safety: "安全隐患闭环/忽略", site_quality: "质量与数据事项闭环", output_ops: "产值映射与导入", log_review: "分包日志审核",
  report_gen: "生成/编辑周月报", report_publish: "审核发布报表", metrics_ops: "应用成效与AI调用", dispatch: "派单/改派", nudge: "催办" };

const UsersPage = {
  template: `<div v-if="info"><div class="row between wrap mb"><div><h1>账号与权限</h1><div class="small muted">分包单位设技术员、安全员；港湾设工程主管、安全主管、项目经理。</div></div>
    <button class="btn primary" @click="edit({role: 'tech', active: true, wbs_scope: '', email: '', company: ''})">新增账号</button></div>
  <div class="card mt scroll-x"><h2>账号 <span class="muted small">{{ shown.length }}</span></h2>
    <div class="rgroups">
      <div class="rchips"><button :class="['rchip', {on: !role}]" @click="role = ''">全部 <b>{{ users.length }}</b></button></div>
      <div class="rchips" v-for="g in roleGroups" :key="g.org"><span class="tiny muted">{{ g.label }}</span>
        <button v-for="r in g.roles" :key="r.key" :class="['rchip', {on: role === r.key}]" @click="role = r.key">{{ r.name }} <b>{{ count(r.key) }}</b></button></div></div>
    <div class="small muted rduty" v-if="curRole"><b>{{ curRole.name }}</b> · {{ info.orgs[curRole.org] }} · {{ curRole.device }}：{{ curRole.duty }}</div>
    <table class="t nw"><thead><tr><th>账号</th><th>姓名</th><th>角色</th><th>所属单位</th><th>负责范围</th><th>最近登录</th><th>状态</th><th></th></tr></thead>
      <tbody><tr v-for="u in shown" :key="u.id" :style="{opacity: u.active ? 1 : .5}"><td>{{ u.username }}</td><td>{{ u.name }}</td><td><span :class="['chip', 'r-chip-' + u.role]">{{ u.role_name }}</span></td>
        <td class="small">{{ u.org === 'sub' ? (u.company || '未标注') : u.org === 'harbour' ? '港湾' : '系统' }}</td><td class="small">{{ u.wbs_scope || (u.org === 'sub' ? '全部' : '') }}</td>
        <td class="tiny muted">{{ u.last_login ? fmtDT(u.last_login) : '—' }}</td><td>{{ u.active ? '启用' : '停用' }}</td><td><button class="btn sm" @click="edit(u)">编辑</button></td></tr></tbody></table></div>
  <details class="card mt scroll-x"><summary class="rsum"><h2>权限矩阵</h2><span class="tiny muted">系统固定定义</span></summary>
    <table class="t"><thead><tr><th>能力</th><th v-for="r in matrixRoles" :key="r.key" class="right">{{ r.name }}</th></tr></thead>
      <tbody><tr v-for="(n, c) in CAP_NAME" :key="c"><td>{{ n }}</td><td class="right" v-for="r in matrixRoles" :key="r.key"><span v-if="r.caps.includes(c)" style="color:var(--green)">●</span><span v-else class="muted">·</span></td></tr></tbody></table>
    <div class="tiny muted mt">各岗位仅可查看相关数据，分包单位仅限本单位范围。安全隐患闭环/忽略限安全主管与项目经理，质量与日志审核限工程主管与项目经理。</div></details>

  <div class="modal-bg" v-if="form" @click.self="form = null"><div class="modal"><h2>{{ form.id ? '编辑账号' : '新增账号' }}</h2>
    <div class="field mt"><label class="f">账号</label><input class="in" v-model.trim="form.username" :disabled="!!form.id"></div>
    <div class="field"><label class="f">姓名</label><input class="in" v-model.trim="form.name"></div>
    <div class="field"><label class="f">角色</label><select class="in" v-model="form.role">
      <optgroup v-for="g in roleGroups" :key="g.org" :label="g.label"><option v-for="r in g.roles" :key="r.key" :value="r.key">{{ r.name }}</option></optgroup></select>
      <div class="tiny muted mt">{{ roleDuty }}</div></div>
    <div class="field" v-if="isSub"><label class="f">所属分包单位</label><input class="in" list="company-list" v-model.trim="form.company" placeholder="例如：XX劳务公司"><datalist id="company-list"><option v-for="c in companies" :key="c" :value="c"></option></datalist></div>
    <div class="field" v-if="isSub"><label class="f">负责范围（留空为全部）</label><input class="in" v-model="form.wbs_scope" placeholder="WBS 名称或作业代码前缀，逗号分隔"></div>
    <div class="field"><label class="f">邮箱（接收预警）</label><input class="in" v-model.trim="form.email"></div>
    <div class="field"><label class="f">{{ form.id ? '重置密码（留空不改）' : '初始密码（至少6位）' }}</label><input class="in" type="password" v-model="form.password"></div>
    <label class="small" v-if="form.id"><input type="checkbox" v-model="form.active"> 启用</label>
    <div class="row mt2"><div class="grow"></div><button class="btn" @click="form = null">取消</button><button class="btn primary" @click="saveUser">保存</button></div></div></div></div><div v-else class="empty">加载中</div>`,
  data: () => ({ info: null, users: [], form: null, role: "", CAP_NAME }),
  computed: {
    shown() { return this.users.filter((u) => !this.role || u.role === this.role); },
    curRole() { return this.role ? this.info.roles.find((r) => r.key === this.role) : null; },
    roleGroups() { return ["sub", "harbour", "system"].map((org) => ({ org, label: this.info.orgs[org], roles: this.info.roles.filter((r) => r.org === org && r.key !== "leader") })); },
    roleDuty() { const r = this.info.roles.find((x) => x.key === this.form.role); return r ? r.duty : ""; },
    isSub() { const r = this.info.roles.find((x) => x.key === this.form.role); return !!r && r.org === "sub"; },
    companies() { return [...new Set(this.users.filter((u) => u.company).map((u) => u.company))]; },
    matrixRoles() { return this.info.roles.filter((r) => r.key !== "leader"); },
  },
  mounted() { this.load(); },
  methods: {
    fmtDT,
    count(k) { return this.users.filter((u) => u.role === k && u.active).length; },
    async load() { [this.info, this.users] = await Promise.all([GET("/api/roles"), GET("/api/users")]); },
    edit(u) { this.form = { ...u, password: "" }; },
    async saveUser() {
      try { if (this.form.id) await PUT("/api/users/" + this.form.id, this.form); else await POST("/api/users", this.form); this.form = null; toast("已保存"); this.load(); }
      catch (e) { toast(e.message, true); }
    },
  },
};

const AuditPage = {
  template: `<div><div class="row between wrap mb"><h1>AI 与审计</h1><div class="seg"><button v-for="t in tabs" :key="t[0]" :class="{on: tab === t[0]}" @click="tab = t[0]; load()">{{ t[1] }}</button></div></div>
  <div class="card scroll-x" v-if="tab === 'audit'"><div class="row wrap mb"><select class="in" style="width:auto" v-model="action" @change="load"><option value="">全部操作</option>
      <option v-for="a in actions" :key="a[0]" :value="a[0]">{{ a[1] }}</option></select><span class="tiny muted">最近 200 条</span></div>
    <table class="t nw"><thead><tr><th>时间</th><th>人员</th><th>操作</th><th>对象</th><th>说明</th></tr></thead>
      <tbody><tr v-for="a in rows.slice(0, n)" :key="a.id"><td class="nowrap small">{{ fmtDT(a.created_at) }}</td><td>{{ a.name || '系统' }}</td><td>{{ ACTION_NAME[a.action] || a.action }}</td><td class="small muted">{{ a.target }}</td><td class="small muted">{{ (a.detail || '').slice(0, 80) }}</td></tr>
        <tr v-if="!rows.length"><td colspan="5" class="empty">暂无记录</td></tr></tbody></table><div class="row mt" v-if="rows.length > n"><button class="btn sm" @click="n += 30">显示更多（剩余 {{ rows.length - n }} 条）</button></div></div>
  <div class="card scroll-x" v-else><div class="tiny muted mb">记录每次大模型调用：模型、提示词版本、耗时与结果；仅发往境内白名单主机。</div>
    <table class="t nw"><thead><tr><th>时间</th><th>用途</th><th>模型</th><th>提示词版本</th><th class="right">耗时</th><th>结果</th></tr></thead>
      <tbody><tr v-for="r in rows.slice(0, n)" :key="r.id"><td class="nowrap small">{{ fmtDT(r.created_at) }}</td><td>{{ r.kind }}</td><td class="small">{{ r.provider === 'mock' ? '离线模拟' : r.model }}</td><td class="small muted">{{ r.prompt_version }}</td>
        <td class="right">{{ r.latency_ms === null ? '—' : (r.latency_ms / 1000).toFixed(1) + 's' }}</td><td><span :class="['chip', r.ok ? 'green' : 'red']">{{ r.ok ? '成功' : '失败' }}</span><span class="tiny muted" v-if="r.error"> {{ r.error.slice(0, 50) }}</span></td></tr>
        <tr v-if="!rows.length"><td colspan="6" class="empty">暂无调用</td></tr></tbody></table><div class="row mt" v-if="rows.length > n"><button class="btn sm" @click="n += 30">显示更多（剩余 {{ rows.length - n }} 条）</button></div></div></div>`,
  data: () => ({ n: 30, tab: "audit", rows: [], action: "", ACTION_NAME }),
  computed: { tabs: () => [["audit", "操作审计"], ["ai", "AI 调用"]],
    actions: () => [["login", "登录"], ["user.", "账号管理"], ["project.", "项目设置"], ["finding.", "隐患/事项处置"], ["log.", "日志"], ["report.", "报表"], ["ai.", "AI模型与额度"]] },
  mounted() { this.load(); },
  methods: { fmtDT, async load() { this.n = 30; this.rows = this.tab === "audit" ? await GET("/api/admin/audit?limit=200&action=" + encodeURIComponent(this.action)) : await GET("/api/ai/runs"); } },
};
