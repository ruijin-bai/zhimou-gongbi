/* x_nudge：催办Agent 升级链（催办台 + 今日动态小卡）与订阅式问数（我的看板）。
   - 路由 chase：催办台（规则、立即运行/预览、升级记录），入口在安全主管/工程主管/项目经理侧栏；
   - 插槽 top:work / top:eng / top:sdash：同一张紧凑的“我的看板”卡 = 催办Agent 今日动态 + 钉住/订阅的问数；
   - 问工笔回答下的“钉到工作台/订阅”按钮在 views.js，通过 NUDGE.bump() 通知看板刷新。 */

const NUDGE_ROLES = ["safety_sup", "eng_sup", "manager"];
const NUDGE_STAGES = ["提醒本人", "单位安全员", "港湾主管", "项目经理待决策"];
const NUDGE_AREA = { safety: "安全隐患", quality: "质量质控", log: "日志/周确认", action: "行动项" };
const NUDGE = { ver: reactive({ n: 0 }), bump() { this.ver.n++; } };
const nudgeOk = () => !!store.me && NUDGE_ROLES.includes(store.me.user.role);
const stripRefs = (t) => String(t || "").replace(/\[[A-Za-z]+\d+\]/g, "").replace(/\s+/g, " ").trim();
function nudgeRefs(a) {
  if (!a) return [];
  const list = (a.refs && a.refs.length) ? a.refs : (String(a.answer || "").match(/\[([A-Za-z]+\d+)\]/g) || []).map((s) => s.slice(1, -1));
  return [...new Set(list)].slice(0, 8);
}
function nudgeOpenRef(ref) {
  if (/^L\d+$/.test(ref)) go("log", { id: ref.slice(1) });
  else if (/^W\d+$/.test(ref)) go("alert", { id: ref.slice(1) });
  else go("progress", { tab: "plan", q: ref });
}

// ---------------------------------------------------------------------------- 我的看板（首页小卡）
const NudgeBoard = {
  template: `<div class="card nb mb" v-if="ok">
    <div class="row between"><span class="nb-hd"><ic n="clipboard"></ic>我的看板</span><a class="small" @click="go('chase')">催办台 →</a></div>
    <div class="nb-chase small" @click="go('chase')" :title="'静默时段 ' + (t ? t.quiet : '')">
      <span><ic n="clock"></ic>催办：今日</span>
      <template v-if="t && !t.enabled"><span class="muted"> 规则已关闭</span></template>
      <template v-else-if="t && t.objects">自动提醒 <b>{{ t.persons }}</b> 人 · <b>{{ t.objects }}</b> 件事项<template v-if="t.escalated_n">；已升级主管 <b class="nb-warn">{{ t.escalated_n }}</b> 件</template><template v-if="t.deferred_quiet || t.deferred_cap">；延后 {{ t.deferred_quiet + t.deferred_cap }} 件（{{ t.deferred_quiet ? '静默时段' : '每日上限' }}）</template></template>
      <template v-else-if="t"><span class="muted">暂无待提醒事项（静默时段 {{ t.quiet }}）</span></template>
      <span class="muted" v-else>加载中</span></div>
    <div class="nb-pin" v-for="p in shown" :key="p.id">
      <div class="row"><b class="small grow nb-q"><ic n="pin"></ic>{{ p.question }}</b><span class="chip blue" v-if="p.schedule_name"><ic n="bell"></ic>{{ p.schedule_name }}</span></div>
      <div class="small nb-ans" v-if="p.answer" @click="open[p.id] = !open[p.id]" :class="{full: open[p.id]}">{{ open[p.id] ? stripRefs(p.answer.answer) : short(p.answer.answer) }}</div>
      <div class="small muted" v-else>暂无答案，请刷新</div>
      <div class="tiny muted row wrap nb-meta">
        <template v-if="refsOf(p).length">出处：<span class="ref" v-for="r in refsOf(p)" :key="r" @click="openRef(r)">{{ r }}</span></template>
        <span v-if="p.last_run_at">更新于 {{ fmtDT(p.last_run_at) }}</span>
        <a @click="refresh(p)">{{ busy === p.id ? '刷新中' : '刷新' }}</a>
        <a @click="sub(p)">{{ p.schedule ? '取消订阅' : '订阅每周一' }}</a>
        <a @click="unpin(p)">取消</a></div>
      <div class="tiny nb-err" v-if="p.last_error">刷新失败：{{ p.last_error }}，仍显示上次结果</div></div>
    <a class="tiny" v-if="pins.length > 3" @click="all = !all">{{ all ? '收起' : '展开全部（' + pins.length + '）' }}</a>
    <div class="tiny muted" v-if="!pins.length">可在问工笔回答中固定或订阅，结果显示于此。</div>
  </div>`,
  data: () => ({ t: null, pins: [], busy: 0, all: false, open: {}, ver: NUDGE.ver }),
  computed: { ok: nudgeOk, shown() { return this.all ? this.pins : this.pins.slice(0, 3); } },
  watch: { "ver.n"() { this.load(); } },
  mounted() { this.load(); },
  methods: {
    go, fmtDT, stripRefs,
    async load() {
      if (!nudgeOk()) return;
      try { this.t = await GET("/api/nudge/today"); } catch (_) { this.t = null; }
      try { this.pins = await GET("/api/nudge/pins"); } catch (_) { this.pins = []; }
    },
    short(t) { const s = stripRefs(t); return s.length > 90 ? s.slice(0, 90) + "…" : s; },
    refsOf(p) { return nudgeRefs(p.answer); },
    openRef: nudgeOpenRef,
    async refresh(p) {
      this.busy = p.id;
      try {
        const r = await POST(`/api/nudge/pins/${p.id}/refresh`);
        if (!r.ok) toast("刷新失败：" + (r.error || "") + "，仍显示上次结果", true); else toast("已更新");
        await this.load();
      } catch (e) { toast(e.message, true); } finally { this.busy = 0; }
    },
    async sub(p) {
      try { await PUT(`/api/nudge/pins/${p.id}`, { schedule: p.schedule ? "" : "mon" }); toast(p.schedule ? "已取消订阅，保留在看板" : "已订阅每周一，更新后通知"); await this.load(); }
      catch (e) { toast(e.message, true); }
    },
    async unpin(p) {
      try { await DEL(`/api/nudge/pins/${p.id}`); await this.load(); } catch (e) { toast(e.message, true); }
    },
  },
};

// ---------------------------------------------------------------------------- 催办台
const ChaseDesk = {
  template: `<div v-if="rules">
  <div class="row between wrap mb"><h1><ic n="clock"></ic>催办台</h1>
    <div class="row"><button class="btn sm" :disabled="busy" @click="run(true)">预览</button><button class="btn primary sm" :disabled="busy" @click="run(false)">{{ busy ? '运行中' : '立即运行' }}</button></div></div>
  <div class="tiny muted mb">每 30 分钟自动检查超期或临期的隐患与质控、缺报的日志与周确认、已分配的行动项；逐级提醒，处理后自动停止，不改变业务状态，不提醒公司领导与系统管理员。</div>

  <div class="card cd-chain">
    <div class="row wrap cd-flow">
      <span class="chip blue">① 责任人本人</span><span class="cd-gap">+{{ form.gap_hours[0] }}小时未处理</span>
      <span class="chip blue">② 所属单位安全员</span><span class="cd-gap">+{{ form.gap_hours[1] }}小时</span>
      <span class="chip blue">③ 港湾主管<span class="tiny">（安全：安全主管；其他：工程主管）</span></span><span class="cd-gap">+{{ form.gap_hours[2] }}小时</span>
      <span class="chip orange">④ 项目经理待决策</span></div>
    <div class="tiny muted mt">某一级无对应人员时，自动顺延至下一级。</div></div>

  <div class="card mt" v-if="rep">
    <div class="row between"><h2>{{ rep.dry ? '预览结果（未发送）' : '本次运行' }}</h2><span class="tiny muted">{{ fmtDT(rep.at) }}</span></div>
    <div class="small">{{ rep.summary }}</div>
    <div class="cd-sent" v-for="(s, i) in rep.sent" :key="i"><span class="chip blue">{{ s.stage_name }}</span> <b>{{ s.to.name }}</b><span class="muted tiny">（{{ s.to.role_name }}）</span>
      <span class="tiny"> · {{ s.items.map((x) => x.subject).slice(0, 3).join('；') }}<template v-if="s.items.length > 3"> 等 {{ s.items.length }} 件</template></span></div>
    <div class="cd-sent" v-for="(s, i) in rep.deferred" :key="'d' + i"><span class="chip yellow">延后</span> <b>{{ s.to.name }}</b> <span class="tiny muted">{{ s.why }} · {{ s.items.length }} 件</span></div>
    <details class="mt" v-if="rep.skipped.length"><summary class="small">未发送原因（{{ rep.skipped.length }} 件）</summary>
      <div class="tiny cd-why" v-for="(s, i) in rep.skipped" :key="'s' + i"><b>{{ s.subject }}</b> <span class="muted">— {{ s.reason }}</span></div></details>
  </div>

  <div class="card mt"><div class="row between"><h2>规则</h2><span class="tiny muted">仅港湾管理岗可修改</span></div>
    <div class="cd-form">
      <label class="cd-f"><input type="checkbox" v-model="form.enabled"> 启用自动催办</label>
      <label class="cd-f">临期提前 <input class="in cd-n" type="number" min="0" max="7" v-model.number="form.lead_days"> 天提醒本人</label>
      <div class="cd-f">升级间隔（小时）
        <input class="in cd-n" type="number" min="1" v-model.number="form.gap_hours[0]"> →
        <input class="in cd-n" type="number" min="1" v-model.number="form.gap_hours[1]"> →
        <input class="in cd-n" type="number" min="1" v-model.number="form.gap_hours[2]"></div>
      <div class="cd-f">静默时段 <input class="in cd-t" type="time" v-model="form.quiet_start"> 至 <input class="in cd-t" type="time" v-model="form.quiet_end"> <span class="tiny muted">期间不发送，次日顺延；起止相同则不设</span></div>
      <label class="cd-f">每人每日上限 <input class="in cd-n" type="number" min="1" max="20" v-model.number="form.daily_cap"> 条</label>
      <div class="cd-f">催办范围
        <label><input type="checkbox" v-model="form.sources.findings"> 隐患与质控</label>
        <label><input type="checkbox" v-model="form.sources.logs"> 日志/周确认</label>
        <label><input type="checkbox" v-model="form.sources.actions"> 行动项</label></div></div>
    <div class="row mt"><button class="btn primary sm" :disabled="busy" @click="save">保存规则</button><button class="btn sm" @click="reset">恢复默认</button>
      <span class="tiny muted" v-if="!rules.scheduler">后台调度未开启（ZB_SCHEDULER=0），仅可手动运行</span></div></div>

  <div class="card mt"><div class="row between"><h2>最近升级记录</h2><a class="small" @click="load">刷新</a></div>
    <table class="t" v-if="log.length"><thead><tr><th>时间</th><th>阶段</th><th>提醒了谁</th><th>事项</th><th>当时状态</th><th></th></tr></thead><tbody>
      <tr v-for="r in log" :key="r.id" :class="{muted: r.status === 'skipped'}">
        <td class="nowrap tiny">{{ fmtDT(r.at) }}</td>
        <td class="nowrap"><span :class="['chip', r.stage >= 3 ? 'orange' : 'blue']">{{ r.stage_name }}</span></td>
        <td class="small">{{ r.status === 'skipped' ? '无可提醒人员，已顺延' : r.to }}<span class="tiny muted" v-if="r.to_role"> {{ r.to_role }}</span></td>
        <td class="small"><a v-if="r.link && r.link.startsWith('finding')" @click="open(r.link)">{{ r.subject }}</a><template v-else>{{ r.subject }}</template>
          <span class="tiny muted"> {{ r.area_name }}<template v-if="r.owner"> · 责任人 {{ r.owner }}</template></span></td>
        <td class="tiny">{{ r.status_text }}</td>
        <td class="tiny nowrap"><span class="chip green" v-if="r.handled">已处理</span><span class="muted" v-else-if="r.via">{{ r.via === 'ai' ? 'AI 话术' : '模板话术' }}</span></td></tr></tbody></table>
    <div class="empty small" v-else>暂无升级记录</div></div>
  </div><div class="empty" v-else-if="err">{{ err }}</div><div class="empty" v-else>加载中</div>`,
  data: () => ({ rules: null, defaults: null, form: null, log: [], rep: null, busy: false, err: "" }),
  mounted() { this.load(); },
  methods: {
    fmtDT,
    async load() {
      try {
        const r = await GET("/api/nudge/rules");
        this.rules = r.rules; this.defaults = r.defaults; this.form = clone(r.rules);
        this.log = await GET("/api/nudge/log?limit=60");
      } catch (e) { this.err = e.message; }
    },
    reset() { this.form = clone(this.defaults); },
    async save() {
      this.busy = true;
      try { const r = await PUT("/api/nudge/rules", this.form); this.rules = r.rules; this.form = clone(r.rules); toast("规则已保存"); NUDGE.bump(); }
      catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
    async run(dry) {
      this.busy = true;
      try { this.rep = await POST("/api/nudge/run", { dry }); if (!dry) { toast("已运行，发送提醒 " + this.rep.sent.length + " 条"); this.log = await GET("/api/nudge/log?limit=60"); NUDGE.bump(); } }
      catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
    open(link) { const [n, qs] = link.split("?"); const [, id] = (qs || "").split("="); go(n, id ? { id } : {}); },
  },
};

EXT.route("chase", ChaseDesk);
["top:work", "top:eng", "top:sdash"].forEach((s) => EXT.slot(s, NudgeBoard));
