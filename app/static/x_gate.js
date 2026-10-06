/* x_gate：放行Agent（🚦 放行清单）。
   往前看未来 7/14/21 天将开工的 P6 作业，按工序列出开工/浇筑条件：系统核到的打勾，没核到的是“待落实”（不等于没做），缺项指到责任人。
   - 路由 gate：天数切换 + KPI + 按最紧迫排序的作业卡片，点开就地展开条件清单，就地标记/指派，不跳页；
   - EXT.feed eng / work：首页 AI 提醒流里的“放行预警”条目（无临近缺项/受阻时不出），动作直达 gate 页并展开对应作业；插槽 top:todo 仍用 GateDigest 小卡；
   - “系统已核到”与“某某确认”分开显示；人工优先于系统核验；条件为通用模板，以项目方案和监理要求为准。 */
(function () {
  const VERDICT = { ready: ["green", "可开工"], near: ["orange", "临近缺项"], gap: ["yellow", "有缺项"], blocked: ["red", "受阻"] };
  const EFF = { ready: ["green", "已具备", "✓"], na: ["", "不适用", "–"], blocked: ["red", "受阻", "⛔"], missing: ["red", "缺项", "✗"], unknown: ["yellow", "待落实", "help"] };
  const MAN = { ready: "确认已具备", na: "标为不适用", blocked: "标为受阻" };
  const NOTE_HINT = { ready: "凭证或说明（选填）", na: "不适用原因（必填）", blocked: "受阻原因（必填）" };
  const when = (d) => (d == null ? "未排期" : d === 0 ? "今日开工" : d > 0 ? d + " 天后开工" : "应开未开 " + -d + " 天");

  // ---------------------------------------------------------------------- 首页预警
  // 工程主管/项目经理：每项开工条件未齐的作业一条 AI 提醒（受阻红、临近缺项橙）
  async function gateFeedItems() {
    const d = await GET("/api/gate/digest", { quiet: true });
    return (d && d.count ? d.items : []).map((i) => ({
      agent: "放行Agent", level: i.verdict === "blocked" ? "red" : "orange",
      title: `${i.code} ${i.name} · ${when(i.days_to_start)}${i.is_critical ? " · 关键线路" : ""}`,
      basis: `${i.verdict_name}${i.first_gap ? "；缺：" + i.first_gap + (i.gap_n > 1 ? " 等 " + i.gap_n + " 项" : "") : ""}`,
      actions: [{ label: "看放行条件", route: "gate", params: { open: i.code } }] }));
  }

  // 技术员首页（top:todo）仍用小卡
  const GateDigest = {
    template: `<div class="card xg-dg mb" v-if="d && d.count">
      <div class="row between"><b><ic n="signal"></ic>放行预警</b><a class="small" @click="go('gate')">放行清单 →</a></div>
      <div class="small mt">未来 7 天 <b>{{ d.count }}</b> 项作业开工条件未齐<template v-if="d.blocked">，其中 {{ d.blocked }} 项受阻</template>。</div>
      <div class="xg-dg-i" v-for="i in d.items" :key="i.code" @click="go('gate', {open: i.code})">
        <span :class="['chip', i.verdict === 'blocked' ? 'red' : 'orange']">{{ i.verdict_name }}</span>
        <span class="grow"><b>{{ i.code }}</b> {{ i.name }}<span class="muted"> · {{ when(i.days_to_start) }}</span><template v-if="i.first_gap"><span class="muted"> · 缺：</span>{{ i.first_gap }}<span class="muted" v-if="i.gap_n > 1"> 等 {{ i.gap_n }} 项</span></template></span>
        <span class="chip red" v-if="i.is_critical">关键</span></div></div>`,
    data: () => ({ d: null }),
    async mounted() { try { this.d = await GET("/api/gate/digest", { quiet: true }); } catch (_) { this.d = null; } },
    methods: { go, when },
  };

  // ---------------------------------------------------------------------- 放行清单页
  const GatePage = {
    template: `<div class="xg">
      <div class="row between wrap mb"><h1><ic n="signal"></ic>放行清单</h1>
        <div class="row xg-days"><div class="seg"><button v-for="n in [7, 14, 21]" :key="n" :class="{on: days === n}" @click="setDays(n)">未来 {{ n }} 天</button></div>
          <button v-if="data && data.perms.admin" class="btn sm" :disabled="busy" @click="notifyNow">发送预警</button></div></div>
      <div v-if="err" class="banner warn">{{ err }}</div>
      <template v-if="data">
        <div class="banner info xg-note">{{ data.notice }} 放行智能体仅列示条件、核对数据并提醒，是否具备由有权者确认。</div>
        <div v-if="!data.has_plan" class="empty">暂未导入 P6 计划。</div>
        <template v-else>
          <div class="grid g4 xg-kpis mb">
            <div :class="['kpi', {on: f === ''}]" @click="f = ''"><div class="v">{{ data.kpi.total }}</div><div class="l">窗口内作业</div></div>
            <div :class="['kpi green', {on: f === 'ready'}]" @click="f = f === 'ready' ? '' : 'ready'"><div class="v">{{ data.kpi.ready }}</div><div class="l">可开工</div></div>
            <div :class="['kpi orange', {on: f === 'near'}]" @click="f = f === 'near' ? '' : 'near'"><div class="v">{{ data.kpi.near }}</div><div class="l">临近缺项（3 天内）</div></div>
            <div :class="['kpi red', {on: f === 'blocked'}]" @click="f = f === 'blocked' ? '' : 'blocked'"><div class="v">{{ data.kpi.blocked }}</div><div class="l">受阻</div></div></div>
          <div class="tiny muted mb">另有 {{ data.kpi.gap }} 项有缺项（开工较晚）。<a v-if="f" @click="f = ''">显示全部</a> 数据日期 {{ data.data_date || '未知' }} · 按紧迫度排序</div>
          <div v-if="!shown.length" class="empty">{{ f ? '该类别暂无作业' : '未来 ' + days + ' 天暂无需放行作业' }}</div>
          <div v-for="it in shown" :key="it.code" :id="'xg-' + it.code" :class="['card', 'xg-card', 'v-' + it.verdict]">
            <div class="xg-head" @click="toggle(it.code)">
              <div class="row wrap"><span :class="['chip', VERDICT[it.verdict][0]]">{{ it.verdict_name }}</span>
                <span class="xg-title grow">{{ it.code }} {{ it.name }}</span>
                <span :class="['chip', it.days_to_start <= 3 ? 'orange' : 'blue']">{{ when(it.days_to_start) }}</span>
                <span class="chip red" v-if="it.is_critical">关键线路</span>
                <span class="xg-arrow"><ic :n="open === it.code ? 'arrow-up' : 'chevron'"></ic></span></div>
              <div class="tiny muted mt">{{ it.wbs_path || '—' }} · 计划 {{ it.plan_start || '—' }}<template v-if="it.total_float_d != null"> · 总浮时 {{ fmtN(it.total_float_d) }} 天</template> · {{ it.category_name }}
                · 责任：<template v-if="it.units.length">{{ it.units.join('、') }}<template v-if="it.owners.length">（{{ it.owners.join('、') }}）</template></template><template v-else>未配置责任范围</template></div>
              <div class="xg-bar"><i :style="{width: (it.need_n ? it.done_n * 100 / it.need_n : 0) + '%'}"></i></div>
              <div class="tiny mt">已具备 {{ it.done_n }} / {{ it.need_n }}<span v-if="it.na_n" class="muted"> （另 {{ it.na_n }} 项不适用）</span>
                <span v-if="it.missing_n"> · 缺项 <b class="xg-red">{{ it.missing_n }}</b></span><span v-if="it.unknown_n"> · 待落实 {{ it.unknown_n }}</span><span v-if="it.blocked_n"> · 受阻 <b class="xg-red">{{ it.blocked_n }}</b></span></div>
              <div class="xg-gaps" v-if="open !== it.code && it.top_gaps.length">
                <span v-for="g in it.top_gaps" :key="g.key" :class="['chip', EFF[g.effective][0]]">{{ g.label }}<template v-if="g.owner"> · {{ g.owner }}</template></span>
                <span class="tiny muted" v-if="it.gap_n > it.top_gaps.length">等 {{ it.gap_n }} 项</span></div></div>

            <div class="xg-body" v-if="open === it.code">
              <div v-if="!det[it.code]" class="empty small">加载中</div>
              <template v-else>
                <template v-for="g in groups(det[it.code])" :key="g.name">
                  <div class="xg-grp">{{ g.name }}</div>
                  <div v-for="c in g.list" :key="c.key" :class="['xg-c', 'e-' + c.effective]">
                    <div class="xg-c-top"><span :class="['chip', EFF[c.effective][0]]"><ic :n="EFF[c.effective][2]"></ic>{{ EFF[c.effective][1] }}</span>
                      <b class="xg-lbl">{{ c.label }}</b><span class="chip" v-if="c.custom">自定义</span>
                      <span class="chip orange" v-if="c.conflict">与系统核验不一致</span>
                      <span class="chip blue" v-if="c.owner"><ic n="user"></ic>{{ c.owner.name }}</span>
                      <span :class="['chip', c.overdue ? 'red' : '']" v-if="c.due_date">期限 {{ c.due_date.slice(5) }}</span></div>
                    <div class="tiny xg-sys" v-if="c.auto">{{ c.auto_state === 'unknown' ? '系统未核到：' : '系统已核到：' }}{{ c.auto_text }}</div>
                    <div class="tiny muted xg-sys" v-else>{{ c.auto_text }}</div>
                    <div class="tiny xg-man" v-if="c.manual">{{ c.manual.by_name || '有权者' }} {{ MAN[c.manual.state] || '' }} · {{ fmtDT(c.manual.at) }}<template v-if="c.manual.note">：{{ c.manual.note }}</template></div>
                    <div class="xg-act" v-if="det[it.code].perms.edit">
                      <button class="btn sm" :disabled="busy" @click="edit(it.code, c, 'ready')">已具备</button>
                      <button class="btn sm" :disabled="busy" @click="edit(it.code, c, 'blocked')">受阻</button>
                      <button class="btn sm" v-if="det[it.code].perms.admin" :disabled="busy" @click="edit(it.code, c, 'na')">不适用</button>
                      <button class="btn sm ghost" v-if="c.manual" :disabled="busy" @click="revoke(it.code, c)">撤销人工</button>
                      <button class="btn sm ghost" v-if="det[it.code].perms.admin" :disabled="busy" @click="editOwner(it.code, c)">指派</button>
                      <button class="btn sm ghost danger" v-if="c.custom && det[it.code].perms.admin" :disabled="busy" @click="del(it.code, c)">删除</button></div>
                    <div class="xg-ed" v-if="ed && ed.code === it.code && ed.key === c.key">
                      <template v-if="ed.mode === 'state'"><div class="small mb"><b>{{ MAN[ed.state] }}</b>：{{ c.label }}</div>
                        <div class="row"><input class="in" v-model.trim="ed.note" maxlength="200" :placeholder="NOTE_HINT[ed.state]" @keyup.enter="saveState">
                          <button class="btn primary sm" :disabled="busy" @click="saveState">确认</button><button class="btn sm" @click="ed = null">取消</button></div></template>
                      <template v-else><div class="small mb"><b>指派责任人和期限</b>：{{ c.label }}</div>
                        <div class="row"><select class="in" v-model.number="ed.owner_id"><option :value="0">不指定</option>
                            <option v-for="p in det[it.code].people" :key="p.id" :value="p.id">{{ p.name }} · {{ p.role_name }}<template v-if="p.company"> · {{ p.company }}</template></option></select>
                          <input class="in" type="date" v-model="ed.due" style="flex:0 1 150px">
                          <button class="btn primary sm" :disabled="busy" @click="saveOwner">保存</button><button class="btn sm" @click="ed = null">取消</button></div></template></div>
                  </div>
                </template>
                <div class="xg-add" v-if="det[it.code].can_add_custom">
                  <input class="in" v-model.trim="newLabel" maxlength="60" placeholder="自定义条件，如：业主代表到场见证" @keyup.enter="addCustom(it.code)">
                  <button class="btn sm" :disabled="busy || newLabel.length < 2" @click="addCustom(it.code)"><ic n="plus"></ic>增加条件</button></div>
                <div class="tiny muted mt">{{ det[it.code].notice }}</div>
              </template></div>
          </div>
        </template>
      </template>
      <div v-else-if="!err" class="empty">加载中</div></div>`,
    data: () => ({ data: null, err: "", days: lsGet("xg_days", 14), f: "", open: "", det: {}, ed: null, newLabel: "", busy: false, VERDICT, EFF, MAN, NOTE_HINT }),
    computed: { shown() { return this.data.items.filter((r) => !this.f || r.verdict === this.f); } },
    async mounted() {
      await this.load();
      const o = store.route.params.open;
      if (o && this.data && this.data.items.some((r) => r.code === o)) {
        this.f = "";
        await this.toggle(o);
        nextTick(() => { const el = document.getElementById("xg-" + o); if (el && el.scrollIntoView) el.scrollIntoView({ block: "start" }); });
      }
    },
    methods: {
      go, fmtDT, fmtN, when,
      async load() {
        this.err = "";
        try { this.data = await GET("/api/gate?days=" + this.days); } catch (e) { this.err = e.message; }
      },
      setDays(n) { if (n === this.days) return; this.days = n; lsSet("xg_days", n); this.load(); },
      groups(d) {
        const out = [];
        for (const c of d.conditions) {
          let g = out.find((x) => x.name === c.category_name);
          if (!g) out.push((g = { name: c.category_name, list: [] }));
          g.list.push(c);
        }
        return out;
      },
      async toggle(code) {
        this.ed = null;
        if (this.open === code) { this.open = ""; return; }
        this.open = code;
        await this.loadDetail(code);
      },
      async loadDetail(code) {
        try { this.det[code] = await GET("/api/gate/" + encodeURIComponent(code)); }
        catch (e) { toast(e.message, true); this.open = ""; }
      },
      edit(code, c, state) { this.ed = { code, key: c.key, mode: "state", state, note: state === "ready" && c.manual && c.manual.state === "ready" ? c.manual.note : "" }; },
      editOwner(code, c) { this.ed = { code, key: c.key, mode: "owner", owner_id: c.owner ? c.owner.id : 0, due: c.due_date || "" }; },
      // 写操作返回最新详情：就地替换，并静默刷新列表上的摘要
      async apply(code, p) {
        this.busy = true;
        try { this.det[code] = await p; this.ed = null; await this.load(); }
        catch (e) { toast(e.message, true); } finally { this.busy = false; }
      },
      saveState() {
        const e = this.ed;
        if (["na", "blocked"].includes(e.state) && e.note.length < 2) return toast("请填写原因", true);
        return this.apply(e.code, PUT(`/api/gate/${encodeURIComponent(e.code)}/items/${encodeURIComponent(e.key)}`, { state: e.state, note: e.note }));
      },
      revoke(code, c) { return this.apply(code, PUT(`/api/gate/${encodeURIComponent(code)}/items/${encodeURIComponent(c.key)}`, { state: "pending" })); },
      saveOwner() {
        const e = this.ed;
        return this.apply(e.code, PUT(`/api/gate/${encodeURIComponent(e.code)}/items/${encodeURIComponent(e.key)}/owner`, { owner_id: e.owner_id || null, due_date: e.due || null }));
      },
      async addCustom(code) {
        if (this.newLabel.length < 2) return;
        await this.apply(code, POST(`/api/gate/${encodeURIComponent(code)}/items`, { label: this.newLabel }));
        this.newLabel = "";
      },
      del(code, c) {
        if (!confirm("删除自定义条件“" + c.label + "”？")) return;
        return this.apply(code, DEL(`/api/gate/${encodeURIComponent(code)}/items/${encodeURIComponent(c.key)}`));
      },
      async notifyNow() {
        this.busy = true;
        try {
          const r = await POST("/api/gate/notify");
          toast(r.sent ? `已提醒 ${r.sent} 人次（${r.activities} 项作业）` : (r.duplicates ? "今日已提醒" : "3 天内开工作业无缺项，无需提醒"));
        } catch (e) { toast(e.message, true); } finally { this.busy = false; }
      },
    },
  };

  EXT.route("gate", GatePage);
  EXT.nav("tech", ["gate", "🚦", "放行清单"], { after: "todo" });
  EXT.slot("top:todo", GateDigest);
  EXT.feed(["eng", "work"], gateFeedItems);
})();
