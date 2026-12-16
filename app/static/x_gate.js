/* x_gate：放行Agent（🚦 放行清单）。
   往前看未来 7/14/21 天将开工的 P6 作业，按工序列出开工/浇筑条件：系统核到的打勾，没核到的是“待落实”（不等于没做），缺项指到责任人。
   - 路由 gate：天数切换 + KPI + 按最紧迫排序的作业卡片，点开就地展开条件清单，就地标记/指派，不跳页；一屏化（10-10）：卡片列表内部分页（电脑每页 4 项、手机 3 项，从待办直达时翻到该项所在页），说明收进问号；
   - 放行清单缺项是首页统一待办（/api/todo）的来源之一（技术员只看自己负责范围），“看放行条件”直达 gate 页并展开对应作业；原 top:todo 小卡（todo 只是导航分区键、不是路由，从未渲染）已清理；
   - “系统已核到”与“某某确认”分开显示；材料复试及验收未结，须先在原单核实。 */
(function () {
  const VERDICT = { ready: ["green", "可开工"], near: ["orange", "临近缺项"], gap: ["yellow", "有缺项"], blocked: ["red", "受阻"] };
  const EFF = { ready: ["green", "已具备", "✓"], na: ["", "不适用", "–"], blocked: ["red", "受阻", "⛔"], missing: ["red", "缺项", "✗"], unknown: ["yellow", "待落实", "help"] };
  const MAN = { ready: "确认已具备", na: "标为不适用", blocked: "标为受阻" };
  const NOTE_HINT = { ready: "凭证或说明（选填）", na: "不适用原因（必填）", blocked: "受阻原因（必填）" };
  const when = (d) => (d == null ? "未排期" : d === 0 ? "今日开工" : d > 0 ? d + " 天后开工" : "应开未开 " + -d + " 天");

  // ---------------------------------------------------------------------- 放行清单页
  const GatePage = {
    template: `<div class="xg">
      <page-head page="gate" :class="{'ph-hubbed': hubAct}"><template #actions><div class="row xg-days hub-act"><div class="seg"><button v-for="n in [7, 14, 21]" :key="n" :class="{on: days === n}" @click="setDays(n)">未来 {{ n }} 天</button></div>
          <button v-if="data && data.perms.admin" class="btn sm" :disabled="busy" @click="notifyNow">发送预警</button></div></template></page-head>
      <div v-if="err" class="banner warn">{{ err }}</div>
      <template v-if="data">
        <empty-state v-if="!data.has_plan" reason="放行清单要看未来几天将开工的作业，需要先导入 P6 计划。" :action="can('plan_import') ? {label: '去导入 P6 计划', route: 'progress?tab=plan', id: 'plan-file'} : null"></empty-state>
        <template v-else>
          <div class="zb-kpis n4 rp-kpis xg-kpis">
            <button type="button" :class="['zb-kpi', {on: f === ''}]" @click="f = ''"><span class="zb-kpi-ic"><ic n="calendar"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">窗口内作业</span>
              <b class="zb-kpi-v">{{ data.kpi.total }}<small> 项</small></b><span class="zb-kpi-s">未来 {{ days }} 天排期开工</span></span></button>
            <button type="button" :class="['zb-kpi', data.kpi.ready ? 'green' : '', {on: f === 'ready'}]" @click="f = f === 'ready' ? '' : 'ready'"><span class="zb-kpi-ic"><ic n="check-circle"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">可开工</span>
              <b class="zb-kpi-v">{{ data.kpi.ready }}<small> 项</small></b><span class="zb-kpi-s">条件已具备</span></span></button>
            <button type="button" :class="['zb-kpi', data.kpi.near ? 'orange' : '', {on: f === 'near'}]" @click="f = f === 'near' ? '' : 'near'"><span class="zb-kpi-ic"><ic n="clock"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">临近缺项</span>
              <b class="zb-kpi-v">{{ data.kpi.near }}<small> 项</small></b><span class="zb-kpi-s">3 天内或已超开工日</span></span></button>
            <button type="button" :class="['zb-kpi', data.kpi.blocked ? 'red' : '', {on: f === 'blocked'}]" @click="f = f === 'blocked' ? '' : 'blocked'"><span class="zb-kpi-ic"><ic n="ban"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">受阻</span>
              <b class="zb-kpi-v">{{ data.kpi.blocked }}<small> 项</small></b><span class="zb-kpi-s">有条件被标为受阻</span></span></button></div>
          <empty-state v-if="!shown.length" :reason="f ? '该类别下没有作业。' : '未来 ' + days + ' 天没有排期开工的作业。'" :action="emptyAction"></empty-state>
          <section class="zb-card fc-wbs-l xg-l" v-if="shown.length"><div class="zb-ch"><ic n="check-circle"></ic><h2>开工条件清单</h2><span class="zb-n">{{ shown.length }}</span><help-tip text="按分部（WBS 一级工程）分组，组内先受阻、临近缺项，再按开工先后；名称后的小字是分项（末级 WBS）。“+N / 今日 / −N”是距计划开工的天数（负数为应开未开）；进度条是已具备条件占应具备条件的比例。点“详情”逐项核对、标记、指派。"></help-tip></div>
            <div class="fc-wbs-b"><template v-for="g in gateGroups" :key="g.name">
              <div class="fc-wr g zb-fold" role="button" tabindex="0" :aria-expanded="!fold[g.name]" @keydown.enter.prevent="tf(g.name)" @click="tf(g.name)"><span class="fc-wn"><ic n="chevron" :class="['zb-car', {rot: !fold[g.name]}]"></ic><ic n="folder"></ic><b>{{ g.name }}</b><small>{{ g.items.length }} 项作业<template v-if="g.bad"> · 受阻/临近 {{ g.bad }}</template></small></span><span class="xg-gh">条件已具备</span><span></span><span class="fc-wd"></span></div>
              <div class="fc-wr action-row" @click="toggle(it.code)" v-for="it in (fold[g.name] ? [] : g.items)" :key="it.code" :id="'xg-' + it.code"><span class="fc-wn"><span :class="['chip', 'xg-vc', VERDICT[it.verdict][0]]">{{ it.verdict === 'near' && it.days_to_start < 0 ? '已超开工日' : VERDICT[it.verdict][1] }}</span><act-name :c="it.code" :n="it.name" :s="it.short_name"></act-name>
                  <small><b :class="it.days_to_start != null && it.days_to_start <= 3 ? 'neg' : ''" :title="(it.plan_start ? '计划开工 ' + it.plan_start + ' · ' : '') + when(it.days_to_start)">{{ when(it.days_to_start) }}</b></small>
                  <small class="xg-leaf" v-if="zbWbs(it.wbs_path).leaf" :title="it.wbs_path">{{ zbWbs(it.wbs_path).leaf }}</small><span class="chip red xg-cp" v-if="it.is_critical">关键线路</span></span>
                <span :class="['fc-wbar', 'xg-wb', 'v-' + it.verdict]"><i :style="{ width: Math.max(it.done_n ? 2 : 0, it.need_n ? Math.round(it.done_n * 100 / it.need_n) : 0) + '%' }"></i></span>
                <span :class="['fc-wp', 'xg-wp', 'v-' + it.verdict]">{{ it.done_n }}<small> / {{ it.need_n }}</small></span>
                <span class="fc-wd"><button type="button" class="zb-link" @click.stop="toggle(it.code)">详情<ic n="chevron"></ic></button></span></div></template></div></section>
          <zb-drawer v-if="openItem" :title="openItem.short_name || openItem.name" :wide="true" @close="open = ''; ed = null"><template v-for="it in [openItem]" :key="it.code">
            <div class="xg-dh"><span :class="['chip', VERDICT[it.verdict][0]]">{{ it.verdict === 'near' && it.days_to_start < 0 ? '已超开工日' : it.verdict_name }}</span>
              <span :class="['chip', it.days_to_start <= 3 ? 'orange' : 'blue']">{{ when(it.days_to_start) }}</span><span class="chip red" v-if="it.is_critical">关键线路</span></div>
            <div class="tiny muted mt">批次 {{ data.import_id }} · {{ it.wbs_path || '—' }} · 计划 {{ it.plan_start || '—' }}<template v-if="it.total_float_d != null"> · 总浮时 {{ fmtN(it.total_float_d) }} 天</template> · {{ it.category_name }}
              · 责任：<template v-if="it.units.length">{{ it.units.join('、') }}<template v-if="it.owners.length">（{{ it.owners.join('、') }}）</template></template><template v-else>未配置责任范围</template></div>
            <div class="tiny mt mb">已具备 {{ it.done_n }} / {{ it.need_n }}<span v-if="it.na_n" class="muted"> （另 {{ it.na_n }} 项不适用）</span>
              <span v-if="it.missing_n"> · 缺项 <b class="xg-red">{{ it.missing_n }}</b></span><span v-if="it.unknown_n"> · 待落实 {{ it.unknown_n }}</span><span v-if="it.blocked_n"> · 受阻 <b class="xg-red">{{ it.blocked_n }}</b></span></div>
            <div class="xg-body">
              <div v-if="!det[it.code]" class="zb-empty">加载中</div>
              <template v-else>
                <template v-for="g in groups(det[it.code])" :key="g.name">
                  <div class="xg-grp">{{ g.name }}</div>
                  <div v-for="c in g.list" :key="c.key" :class="['xg-c', 'e-' + c.effective, {'xg-target':c.key===target && it.code===focusCode}]">
                    <div class="xg-c-top"><span :class="['chip', EFF[c.effective][0]]"><ic :n="EFF[c.effective][2]"></ic>{{ EFF[c.effective][1] }}</span>
                      <b class="xg-lbl">{{ c.label }}</b><span class="chip" v-if="c.custom">自定义</span>
                      <span class="chip orange" v-if="c.conflict">{{ c.recheck ? "需重新核实" : "与系统核验不一致" }}</span>
                      <span class="chip blue" v-if="c.owner"><ic n="user"></ic>{{ c.owner.name }}</span>
                      <span :class="['chip', c.overdue ? 'red' : '']" v-if="c.due_date">期限 {{ c.due_date.slice(5) }}</span></div>
                    <div class="tiny xg-sys" v-if="c.auto">{{ c.auto_state === 'unknown' ? '系统未核到：' : '系统已核到：' }}{{ c.auto_text }}</div>
                    <div class="tiny muted xg-sys" v-else>{{ c.auto_text }}</div>
                    <div class="row wrap" v-if="c.sources?.length">
                      <template v-for="s in c.sources" :key="s.label">
                        <button v-if="s.route==='finding' || featOn(s.route)" type="button" class="zb-link" @click="go(s.route, {...s.params, gateCode:it.code, gateBatch:data.import_id, gateDays:days})">{{ s.label }} ›</button>
                      </template>
                    </div>
                    <div class="tiny xg-man" v-if="c.manual"><b v-if="c.conflict">原确认暂不生效 · </b>{{ c.manual.by_name || '有权者' }} {{ MAN[c.manual.state] || '' }} · {{ fmtDT(c.manual.at) }}<template v-if="c.manual.note">：{{ c.manual.note }}</template></div>
                    <p class="tiny xg-red" v-if="c.recheck">{{ c.review_reason }}。{{ c.locked ? '先回原单补证。' : det[it.code].perms.admin ? '核对后重新登记本项。' : '请主管复核。' }}</p>
                    <details v-if="c.checks?.length" class="tiny xg-man" style="overflow-wrap:anywhere">
                      <summary>核实记录 · {{ c.checks.length }} 次</summary>
                      <div v-for="(v,i) in c.checks" :key="i" class="mt">
                        <b>{{ fmtDT(v.at) }} · {{ v.by_name || '原经办人' }} · {{ MAN[v.state] || '撤销人工' }}</b>
                        <div>{{ v.origin==='legacy'?'旧记录，原依据待核':v.origin==='field'?'现场核实':'原单核实' }}　{{v.note}}</div>
                        <div v-for="r in v.refs" :key="r.id">{{ c.key==='material' ? '复试批次' : '验收单' }} #{{r.id}} {{r.lot || ''}} {{r.report || ''}}<span v-if="r.tickets.length"> · 进场单 #{{r.tickets.join('、#')}}</span>
                          <div v-for="x in r.voids" :key="x.id">进场单 #{{x.id}} 已作废 · {{ x.reason }}</div>
                        </div>
                      </div>
                    </details>
                    <div class="work-next xg-feedback" v-if="c.feedback">
                      <b>{{ c.feedback.name }} · {{ c.feedback.pending && !['ready','na'].includes(c.effective) ? '已反馈，待核对' : '现场反馈' }}</b>
                      <span class="tiny muted">{{fmtDT(c.feedback.at)}}</span><p>{{c.feedback.text}}</p>
                    </div>
                    <button v-if="c.can_feed" class="btn sm primary" @click="feedback(it,c)">{{c.feedback?.pending?'更新落实情况':'反馈落实情况'}}</button>
                    <div class="xg-act" v-if="det[it.code].perms.edit">
                      <button class="btn sm" :disabled="busy || c.locked || (c.recheck && !det[it.code].perms.admin)" @click="edit(it.code, c, 'ready')">{{ c.recheck ? "重新核实" : "已具备" }}</button>
                      <button class="btn sm" :disabled="busy" @click="edit(it.code, c, 'blocked')">受阻</button>
                      <button class="btn sm" v-if="det[it.code].perms.admin" :disabled="busy || c.locked" @click="edit(it.code, c, 'na')">不适用</button>
                      <button class="btn sm ghost" v-if="c.manual && (!c.recheck || det[it.code].perms.admin)" :disabled="busy" @click="revoke(it.code, c)">撤销人工</button>
                      <button class="btn sm ghost" v-if="det[it.code].perms.admin" :disabled="busy" @click="editOwner(it.code, c)">指派</button>
                      <button class="btn sm ghost danger" v-if="c.custom && det[it.code].perms.admin" :disabled="busy" @click="del(it.code, c)">删除</button></div>
                    <div class="xg-ed" v-if="ed && ed.code === it.code && ed.key === c.key">
                      <template v-if="ed.mode === 'state'"><div class="small mb"><b>{{ MAN[ed.state] }}</b>：{{ c.label }}</div>
                        <div class="row"><input class="in" v-model.trim="ed.note" maxlength="200" :placeholder="ed.proof ? '填写本次现场核实依据' : NOTE_HINT[ed.state]" @keyup.enter="saveState">
                          <button class="btn primary sm" :disabled="busy || needNote" @click="saveState">确认</button><button class="btn sm" @click="ed = null">取消</button></div>
                        <div class="tiny muted mt" v-if="needNote">{{ ed.proof ? '请记录本次查验的部位、凭证或实测结果' : ed.state === 'blocked' ? '标为受阻要写明原因（至少 2 个字），责任人才知道卡在哪里' : '标为不适用要写明原因（至少 2 个字）' }}</div></template>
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
</template></zb-drawer>
        </template>
      </template>
      <load-state v-else-if="!err" loading></load-state>
      <ai-note page="gate"></ai-note></div>`,
    data: () => ({ data: null, err: "", days: lsGet("xg_days", 14), f: "", open: "", target:store.route.params.cond || "", focusCode:store.route.params.open, det: {}, ed: null, newLabel: "", busy: false, VERDICT, EFF, MAN, NOTE_HINT, zbWbs, fold: {}, hubAct: false }),
    computed: {
      shown() { return this.data.items.filter((r) => !this.f || r.verdict === this.f); },
      // 开工条件清单（RJ 10-11）：与预测页“里程碑节点偏差情况”同样式——按放行结论分组的滚动列表，“详情”在抽屉里逐项核对
      gateGroups() { const o = { blocked: 0, near: 1, gap: 2, ready: 3 };
        return zbByWbs(this.shown, (r) => r.wbs_path).map((g) => ({ ...g, bad: g.items.filter((r) => r.verdict === "blocked" || r.verdict === "near").length,
          items: g.items.slice().sort((x, y) => (o[x.verdict] ?? 4) - (o[y.verdict] ?? 4) || (x.days_to_start ?? 999) - (y.days_to_start ?? 999)) })); },
      openItem() { return (this.data && this.open && (this.det[this.open] || this.data.items.find((r) => r.code === this.open))) || null; },
      needNote() { return !!this.ed && this.ed.mode === "state" && (this.ed.proof || ["na", "blocked"].includes(this.ed.state)) && (this.ed.note || "").length < 2; },
      emptyAction() {
        if (this.f) return { label: "显示全部", fn: () => { this.f = ""; } };
        return this.days < 21 ? { label: "看未来 21 天", fn: () => this.setDays(21) } : null;
      },
    },
    unmounted() { window.removeEventListener("resize", this.onHub); },
    async mounted() {
      this.onHub = () => { this.hubAct = zbHubOn(); }; this.onHub(); window.addEventListener("resize", this.onHub);
      const { open: o, batch, days } = store.route.params;
      if (batch && [7, 14, 21].includes(Number(days))) this.days = Number(days);
      await this.load();
      if (this.data && ((batch && String(this.data.import_id) !== batch) || (o && !batch && this.data.multiple))) {
        this.err = "P6 计划已换批。请返回来源页，按当前计划重新核对作业。";
        return;
      }
      if (o && this.data && (this.target || this.data.items.some((r) => r.code === o))) {
        this.f = "";
        await this.toggle(o);
        if(this.target && this.det[o]){
          await nextTick();
          const found=document.querySelector(".zb-dw .xg-target");
          if(found)found.scrollIntoView({block:"center"});
          else toast("该条件已变化，请核对当前清单",true);
          return;
        }
        nextTick(() => { const el = document.getElementById("xg-" + o); if (el && el.scrollIntoView) el.scrollIntoView({ block: "start" }); });
      } else if (batch && o && this.data) {
        this.err = "该作业已不在当前开工条件清单中，请核对最新状态。";
      }
    },
    methods: {
      go, can, fmtDT, fmtN, when, featOn: key=>featOn(key),
      async load() {
        this.err = "";
        try {
          const fresh = await GET("/api/gate?days=" + this.days);
          if (this.data && this.data.import_id !== fresh.import_id) {
            this.open = ""; this.det = {}; this.ed = null;
            this.err = "P6 计划已换批，请重新选择当前作业。";
          }
          this.data = fresh;
        } catch (e) { this.err = e.message; }
      },
      tf(k) { this.fold = { ...this.fold, [k]: !this.fold[k] }; },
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
        delete this.det[code];
        const batch = this.data.import_id;
        try {
          const detail = await GET("/api/gate/" + encodeURIComponent(code) + "?batch=" + batch);
          if (this.data.import_id === batch) this.det[code] = detail;
        }
        catch (e) { toast(e.message, true); this.open = ""; }
      },
      async feedback(it,c){
        const note=await decideAt({title:"反馈落实情况",subject:it.code+" · "+c.label,required:true,max:300,
          label:"现场情况与依据",value:c.feedback?.pending?c.feedback.text:"",
          help:"工程主管收到后核对。反馈不更改开工条件。",ok:"提交给工程主管",
          save:async text=>{this.det[it.code]=await POST("/api/gate/"+encodeURIComponent(it.code)+"/items/"+encodeURIComponent(c.key)+"/feedback",{batch:this.data.import_id,note:text});}});
        if(note!==null)toast("已提交给工程主管，等待核对");
      },
      edit(code, c, state) { this.ed = { code, key: c.key, mode: "state", state, evidence: c.evidence_version,
        proof: state === "ready" && (c.field_check || c.recheck), note: !c.recheck && state === "ready" && c.manual && c.manual.state === "ready" ? c.manual.note : "" }; },
      editOwner(code, c) { this.ed = { code, key: c.key, mode: "owner", owner_id: c.owner ? c.owner.id : 0, due: c.due_date || "" }; },
      // 写操作返回最新详情：就地替换，并静默刷新列表上的摘要
      async apply(code, p) {
        this.busy = true;
        try { this.det[code] = await p; this.ed = null; await this.load(); }
        catch (e) { toast(e.message, true); } finally { this.busy = false; }
      },
      saveState() {
        const e = this.ed;
        if (this.needNote) return toast("请填写原因", true);
        return this.apply(e.code, PUT(`/api/gate/${encodeURIComponent(e.code)}/items/${encodeURIComponent(e.key)}`, { batch: this.data.import_id, state: e.state, note: e.note, evidence_version: e.evidence }));
      },
      revoke(code, c) { return this.apply(code, PUT(`/api/gate/${encodeURIComponent(code)}/items/${encodeURIComponent(c.key)}`, { batch: this.data.import_id, state: "pending", evidence_version: c.evidence_version })); },
      saveOwner() {
        const e = this.ed;
        return this.apply(e.code, PUT(`/api/gate/${encodeURIComponent(e.code)}/items/${encodeURIComponent(e.key)}/owner`, { batch: this.data.import_id, owner_id: e.owner_id || null, due_date: e.due || null }));
      },
      async addCustom(code) {
        if (this.newLabel.length < 2) return;
        await this.apply(code, POST(`/api/gate/${encodeURIComponent(code)}/items`, { batch: this.data.import_id, label: this.newLabel }));
        this.newLabel = "";
      },
      del(code, c) {
        if (!confirm("删除自定义条件“" + c.label + "”？")) return;
        return this.apply(code, DEL(`/api/gate/${encodeURIComponent(code)}/items/${encodeURIComponent(c.key)}?batch=${this.data.import_id}`));
      },
      async notifyNow() {
        this.busy = true;
        try {
          const r = await POST("/api/gate/notify?batch=" + this.data.import_id);
          toast(r.sent ? `已提醒 ${r.sent} 人次（${r.activities} 项作业）` : (r.duplicates ? "今日已提醒" : "3 天内开工作业无缺项，无需提醒"));
        } catch (e) { toast(e.message, true); } finally { this.busy = false; }
      },
    },
  };

  EXT.route("gate", GatePage);
})();
