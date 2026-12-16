/* x_xlsxlog：Excel 日报导入（技术员，RJ 2026-10-09 意见 7）。入口在随手记首页“日志与周确认”卡片里一行。
   - 上传项目现用的“生产日报”.xlsx → 规则识别（不调用模型、不补数）→ 预览核对；识别出的每一行都是“候选·待确认”；
   - 整行计量仅选已核对位置和单位的作业；分段需人工录入每一段的部位、数量、凭据，不分摊余量。
   - 草稿照常在日志页核对、提交，导入本身不提交、不改进度计划。接口见 app/routers/xlsxlog.py。 */
const XL_ACTS = [["p6", "计入工程量"], ["split", "分段核量"], ["text", "只记施工内容"], ["skip", "不导入"]];
const xlNumber = v => v != null && String(v).trim() !== "" && Number.isFinite(+v);
const xlFmt = (v, u) => xlNumber(v) ? +v + (u || "") : "未填";
const xlKeep = () => ({ overview: true, tomorrow: true, staff: true, machinery: true });

// 搜索只筛选列表，保留原选择。整行和分段由父级分别传入允许的作业。
const XlActivity = {
  props: ["entry", "items", "label", "disabled"],
  template: `<div class="xl-activity">
    <label class="work-search work-map"><ic n="search"></ic>
      <input type="search" v-model="entry.q" placeholder="查作业编码、名称或桩号" :aria-label="'筛选'+label+'的作业'" :disabled="disabled">
      <small>{{ matches.length }} 项</small></label>
    <select class="in" v-model="entry.activity_code" :aria-label="label+'挂接作业'" :disabled="disabled">
      <option disabled value="">选择 P6 作业</option>
      <option v-if="entry.activity_code && !matches.some(a=>a.code===entry.activity_code)" :value="entry.activity_code">
        已选 {{ selected ? format(selected) : entry.activity_code+'（不可用）' }}</option>
      <option v-for="a in matches" :key="a.code" :value="a.code">{{format(a)}}</option>
    </select>
    <span class="small" v-if="selected">{{format(selected)}}</span>
    <span class="small" v-if="entry.q && !matches.length">没有匹配项，请换个关键词。</span>
  </div>`,
  computed: {
    selected() { return this.items.find(a => a.code === this.entry.activity_code); },
    matches() {
      const terms = this.entry.q.trim().toLowerCase().split(/\s+/);
      return !terms[0] ? this.items : this.items.filter(a => terms.every(w => this.format(a).toLowerCase().includes(w)));
    },
  },
  methods: { format(a) { return [a.code, a.name, a.unit].filter(Boolean).join(" · "); } }
};

const XlsxImportPage = {
  components: { XlActivity },
  template: `<div class="ra xl"><page-head :title="confirmed ? '核对 Excel 日报' : '导入 Excel 日报'">
      <template #meta>逐行核对原表。保存后回到日志页提交，主管核定后计入进度。</template></page-head>
    <section v-if="!confirmed" class="zb-card mb"><div class="xl-pick">
      <label class="btn primary"><ic n="file"></ic> {{ d ? '换一份' : '选择 Excel 文件' }}<input type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" hidden @change="pick" :disabled="busy || saving"></label>
      <span class="tiny muted grow">支持“生产日报 / Daily Report”模板，旧版 .xls 请先在 Excel 里另存为 .xlsx</span></div>
      <div class="small muted mt" v-if="busy">读取中…</div>
      <div class="banner warn" v-if="loadError" role="alert">{{loadError}}</div></section>
    <template v-if="d">
      <details class="banner warn" v-if="p.warnings.length > 3">
        <summary>有 {{p.warnings.length}} 条识别提示，点击查看详情</summary>
        <p v-for="(w,i) in p.warnings" :key="i">{{w}}</p>
      </details>
      <template v-else><div class="banner warn" v-for="(w, i) in p.warnings" :key="'w' + i">{{ w }}</div></template>
      <div class="banner info" v-if="!confirmed && d.imported_before">这份文件 {{ d.imported_before.at.slice(0, 16).replace('T', ' ') }} 已导入过，请先核对原日志，避免重复计量。
        <a @click="go('log', {id: d.imported_before.log_id})">查看那次的日志</a></div>
      <section class="zb-card mb"><div class="zb-ch"><ic n="calendar"></ic><h2>{{ p.section || '日报' }} · 批次 {{ d.import_id }}</h2><span class="grow"></span>
        <button v-if="d.log_id" class="btn sm" @click="go('log', {id: d.log_id})" :disabled="saving">返回原日志</button></div>
        <div class="small">{{ d.filename }}</div>
        <div class="xl-kv">
          <label>施工日期<input class="in" type="date" v-model="day" :max="today()" :disabled="confirmed || saving"></label>
          <span>天气<b>{{ p.weather || '未填' }}</b></span>
          <span>填报人<b>{{ p.reporter || '未填' }}</b></span>
          <span>复核人<b>{{ p.reviewer || '未填' }}</b></span></div>
        <div class="banner warn mt" v-if="logLocked">当天日志已{{ d.day_log.status === 'approved' ? '核定' : '提交' }}，不能修改计量。</div>
        <div class="banner warn mt" v-else-if="readonly">本批次仅供查阅。请返回原日志核对当前状态。</div>
        <div class="banner info mt" v-else-if="confirmed">正在修订{{ d.day_log.status === 'returned' ? '已退回的日志' : '草稿' }}。仅更新本批次进度表，施工日期及其余各栏保持不变。</div>
        <div class="tiny muted mt" v-else-if="d.day_log && day === p.date">这天已有日志，请在保存后核对原有记录及新增内容。</div></section>

      <section class="zb-card mb"><label class="xl-sec"><input type="checkbox" v-model="keep.staff" :disabled="confirmed || saving"><b>人员</b></label>
        <div class="small">中方 {{ xlFmt(p.staff_cn, ' 人') }} · 属地 {{ xlFmt(p.staff_local, ' 人') }}</div>
        <label class="xl-sec mt"><input type="checkbox" v-model="keep.machinery" :disabled="confirmed || saving"><b>进场设备</b></label>
        <div class="small">{{ p.equipment || '未填' }}</div>
        <div class="tiny muted" v-if="p.equipment && !p.machines.length">没有分项，按合计 {{ xlFmt(p.equipment_count, ' 台') }} 记</div></section>

      <section class="zb-card mb" v-if="p.overview.length"><label class="xl-sec"><input type="checkbox" v-model="keep.overview" :disabled="confirmed || saving"><b>当日施工内容（{{ p.overview.length }} 条）</b></label>
        <ol class="xl-lines"><li v-for="(x, i) in p.overview" :key="i"><span class="tiny muted" v-if="x.group">{{ x.group }} · </span>{{ x.text }}</li></ol></section>

      <section class="zb-card mb"><div class="zb-ch"><ic n="layers"></ic><h2>现场进度表</h2><span class="grow"></span>
          <span v-if="!readonly" :class="['rt-count', {ok: left === 0}]">已决定 {{ p.rows.length - left }}/{{ p.rows.length }} 行</span></div>
        <template v-if="!readonly && p.rows.length">
          <div class="small">逐行核对作业、部位和单位。缺量或匹配不明时只记施工内容，明示 0 可保留为零量。</div>
          <button class="btn sm mt" @click="suggestAll" :disabled="saving">按建议先填一遍（仍可逐行改）</button>
        </template>
        <div class="xl-row" v-for="r in p.rows" :key="r.i" :data-excel="r.excel_row" tabindex="-1" :class="{done: readonly || ok(r)}">
          <div class="row wrap" style="gap:6px"><span class="xl-row-id">Excel 第 {{ r.excel_row }} 行</span>
            <b>{{ r.area ? r.area + ' · ' : '' }}{{ r.content }}</b>
            <span class="chip orange" v-if="!readonly && !dec[r.i].action">待确认</span></div>
          <div class="small" v-if="r.location">原表部位 {{ r.location }}</div>
          <div class="small">当日原值 <b class="xl-raw">{{ rawDaily(r) }}</b> · 单位 {{ r.unit_inherited ? '原行空白，上行 '+r.unit : (r.unit || '未填') }} · 累计 {{ xlFmt(r.cum, r.unit) }}<template v-if="r.pct_text"> · 占比 {{ r.pct_text }}</template></div>
          <div class="small xl-note" v-if="r.review_reason">{{r.review_reason}}</div>
          <div class="small xl-note" v-if="!measurable(r)">数量或单位待核，不能计入工程量。</div>
          <template v-if="readonly">
            <b class="small">{{ actionName(dec[r.i].action) }}</b>
            <div class="small" v-if="dec[r.i].action === 'p6'">
              {{dec[r.i].activity_code}} · {{ xlFmt(dec[r.i].qty,r.unit) }} {{dec[r.i].reason}}</div>
            <template v-if="dec[r.i].action === 'split'">
              <div class="small" v-for="(s,k) in dec[r.i].segments" :key="k">
                第 {{k+1}} 段 · {{s.activity_code}} · {{s.location}} · {{xlFmt(s.qty,s.unit)}} · 凭据 {{s.evidence}}</div>
              <div class="xl-balance">{{ balance(r) }}</div></template>
          </template>
          <template v-else>
            <div class="rt-seg mt" role="group" :aria-label="'第'+r.excel_row+'行处理方式'">
              <button type="button" v-for="o in XL_ACTS" :key="o[0]" :class="{on: dec[r.i].action === o[0]}"
                :aria-pressed="dec[r.i].action === o[0]" :disabled="saving || !canChoose(r, o[0])" @click="choose(r,o[0])">{{ o[1] }}</button>
            </div>
            <div class="xl-whole" v-if="dec[r.i].action === 'p6'">
              <xl-activity :entry="dec[r.i]" :items="allowed[r.i]" :label="'第'+r.excel_row+'行'" :disabled="saving"></xl-activity>
              <label>计入量（{{r.unit}}）<input class="in xl-qty" type="number" min="0" :max="r.daily" step="any" inputmode="decimal" v-model="dec[r.i].qty" :disabled="saving" :readonly="r.daily===0"></label>
              <label class="xl-reason-field" v-if="adjusted(r)">改量依据<input class="in xl-reason" v-model="dec[r.i].reason" placeholder="说明与原表的差异及原因" maxlength="300" :disabled="saving"></label>
            </div>
            <template v-if="dec[r.i].action === 'split'">
              <div class="small mt">按凭据逐段录入，区段不能重叠。余量待核，不计入进度。没有凭据可选“只记施工内容”。</div>
              <fieldset class="xl-segment" v-for="(s,k) in dec[r.i].segments" :key="s.key" :disabled="saving">
                <legend>第 {{k+1}} 段</legend>
                <div class="xl-seg-fields">
                  <xl-activity :entry="s" :items="d.activities" :label="'第'+r.excel_row+'行第'+(k+1)+'段'" :disabled="saving"></xl-activity>
                  <label>核量部位<input class="in xl-location" v-model="s.location" placeholder="如 CH1+000-CH1+060 或 3#墩" maxlength="120"></label>
                  <label>本段数量（{{r.unit}}）<input class="in xl-qty" type="number" min="0" :max="r.daily" step="any" inputmode="decimal" v-model="s.qty"></label>
                  <label class="xl-proof">核量凭据<input class="in xl-evidence" v-model="s.evidence" placeholder="测量记录编号、签认单或复核依据" maxlength="300"></label>
                  <button type="button" class="btn sm xl-remove" :aria-label="'删除第'+(k+1)+'段'" @click="dec[r.i].segments.splice(k,1)">删除该段</button>
                </div>
              </fieldset>
              <div class="xl-split-foot">
                <button class="btn sm xl-add" type="button" @click="addSegment(r)" :disabled="saving || dec[r.i].segments.length>=100">添加一段</button>
                <div class="xl-balance" aria-live="polite">{{balance(r)}}</div>
              </div>
            </template>
            <div class="small xl-note" v-if="dec[r.i].action === 'text'">只保留文字，{{ measurable(r) ? xlFmt(r.daily,r.unit)+' 待核' : '数量待核' }}，不计入进度。</div>
            <div class="small xl-note" v-if="dec[r.i].action === 'skip'">主动跳过，本行不写入日志。</div>
            <div class="small xl-err" v-if="dec[r.i].action && problem(r)" role="status">{{problem(r)}}</div>
          </template>
        </div>
        <empty-state compact v-if="!p.rows.length" reason="没有识别出进度表的行，只能导入文字部分。"></empty-state></section>

      <section class="zb-card mb" v-if="p.tomorrow.length"><label class="xl-sec"><input type="checkbox" v-model="keep.tomorrow" :disabled="confirmed || saving"><b>明日计划（{{ p.tomorrow.length }} 条）</b></label>
        <ol class="xl-lines"><li v-for="(x, i) in p.tomorrow" :key="i"><span class="tiny muted" v-if="x.group">{{ x.group }} · </span>{{ x.text }}</li></ol></section>

      <section v-if="!readonly" class="zb-card xl-go">
        <div class="small xl-err" v-if="saveError" role="alert">{{ saveError }}</div>
        <button v-if="left" class="btn primary big block" @click="firstMissing">定位第 {{ firstRow }} 行 · 尚有 {{left}} 行待核对</button>
        <button v-else class="btn primary big block" :disabled="!ready" @click="confirmIt">{{ saving ? '保存中…' : confirmed ? '保存修订，返回原日志' : '生成 ' + day + ' 的日志草稿' }}</button>
        <div class="tiny muted mt" v-if="!day || day > today()">请填写不晚于今天的施工日期。</div>
        <div class="tiny muted mt" v-else>保存后仍需核对并提交日志。只记文字及待核余量均不计入进度。</div></section>
    </template></div>`,
  data: () => ({
    d: null, busy: false, saving: false, day: "", dec: {}, keep: xlKeep(), XL_ACTS,
    loadError: "", saveError: "", segmentKey: 0,
  }),
  computed: {
    p() { return this.d.parsed; },
    confirmed() { return !!this.d?.confirmed_at; },
    logLocked() { return (this.confirmed || this.day === this.p.date) && ["submitted", "approved"].includes(this.d.day_log?.status); },
    readonly() {
      return this.logLocked || (this.confirmed && (!this.d.can_revise || this.d.revision == null ||
        !["draft", "returned"].includes(this.d.day_log?.status)));
    },
    allowed() {
      const map = new Map(this.d.activities.map(a => [a.code, a]));
      return Object.fromEntries(this.p.rows.map(r => [r.i, (r.allowed_codes || []).map(code => map.get(code)).filter(Boolean)]));
    },
    firstRow() { return this.p.rows.find(r => !this.ok(r))?.excel_row; },
    left() { return this.p.rows.filter(r => !this.ok(r)).length; },
    ready() {
      return !this.saving && !this.busy && !this.readonly && !!this.day && this.day <= this.today() &&
        (!this.confirmed || this.day === this.d.log_date) && this.left === 0;
    },
  },
  async mounted() {
    const id = store.route?.params?.id;
    if (!id) return;
    this.busy = true;
    try { this.apply(await GET("/api/logs/xlsx/" + id)); }
    catch (e) { this.loadError = e.message; }
    finally { this.busy = false; }
  },
  methods: {
    go, today, xlFmt,
    focusRow(row) {
      const el = this.$el?.querySelector('[data-excel="' + row + '"]');
      if (el) {
        (el.querySelector(".xl-err") || el).scrollIntoView({block:"center"});
        el.focus({preventScroll:true});
      }
    },
    firstMissing() { this.focusRow(this.firstRow); },
    rawDaily(r) {
      const raw = String(r.raw_daily ?? r.daily ?? "").trim();
      return !raw ? "未填" : !xlNumber(r.daily) ? raw + "（无法计量）" : +r.daily === 0 ? raw + "（明示零）" : raw;
    },
    actionName(action) { return XL_ACTS.find(o => o[0] === action)?.[1] || "原行未留处理记录"; },
    measurable(r) { return xlNumber(r.daily) && +r.daily >= 0 && !r.unit_inherited && !!r.unit?.trim(); },
    canChoose(r, action) {
      if (action === "p6") return this.measurable(r) && this.allowed[r.i].length > 0;
      if (action === "split") return this.measurable(r) && +r.daily > 0 && this.d.activities.length > 0;
      return action === "skip" || action === "text";
    },
    choose(r, action) {
      if (this.readonly || !this.canChoose(r,action)) return;
      this.dec[r.i].action = action;
      if (action === "split" && !this.dec[r.i].segments.length) this.addSegment(r);
    },
    addSegment(r) {
      const segments = this.dec[r.i].segments;
      if (segments.length < 100) segments.push({ key: ++this.segmentKey, activity_code: "", q: "", location: "", qty: "", unit: r.unit, evidence: "" });
    },
    apply(d) {
      this.d = d;
      this.day = d.log_date || d.parsed.date || "";
      this.keep = { ...xlKeep(), ...d.keep };
      this.saveError = this.loadError = "";
      const saved = new Map((d.decisions || []).map(x => [x.i,x]));
      this.dec = Object.fromEntries(d.parsed.rows.map(r => {
        const x = saved.get(r.i) || {};
        return [r.i, { action: x.action || "", activity_code: x.activity_code || "", q: "", qty: x.qty ?? r.daily ?? "",
          reason: x.reason || "", segments: (x.segments || []).map(s => ({ ...s, key: ++this.segmentKey, q: "" })) }];
      }));
    },
    adjusted(r) { const v = this.dec[r.i].qty; return xlNumber(v) && +v !== +r.daily; },
    splitTotal(r) {
      const total = this.dec[r.i].segments.reduce((n, s) => n + (xlNumber(s.qty) && +s.qty > 0 ? +s.qty : 0), 0);
      return +total.toPrecision(15);  // 消除小数相加产生的浮点尾差
    },
    balance(r) {
      const total = this.splitTotal(r), diff = +(r.daily - total).toPrecision(15);
      return "已填 " + xlFmt(total,r.unit) + " · " + (diff < 0 ? "超出 " : "待核 ") + xlFmt(Math.abs(diff),r.unit);
    },
    problem(r) {
      const x = this.dec[r.i];
      if (!x?.action) return "请选择处理方式";
      if (!this.canChoose(r, x.action)) return "当前作业、部位或单位无法核对，请重新选择处理方式。";
      if (x.action === "p6") {
        if (!this.allowed[r.i].some(a => a.code === x.activity_code)) return "请选择与部位、单位相符的 P6 作业";
        if (!xlNumber(x.qty) || +x.qty < 0 || +x.qty > +r.daily) return "计入量应在 0 与原表当日量之间。";
        if (this.adjusted(r) && !x.reason.trim()) return "请填写改量依据。";
      }
      if (x.action === "split") {
        if (!x.segments.length) return "请添加一段或改选只记施工内容。";
        if (this.splitTotal(r) > +r.daily) return "分段合计超过原表当日量，请修改。";
        const seen = new Set();
        for (const [k,s] of x.segments.entries()) {
          const prefix = "第 " + (k+1) + " 段";
          if (!this.d.activities.some(a => a.code === s.activity_code)) return prefix + "请选择有权限的作业。";
          const place = s.location.trim().replace(/\s+/g,"").toUpperCase();
          if (!place) return prefix + "请填写部位。";
          if (seen.has(place)) return prefix + "部位重复，请核对。";
          seen.add(place);
          if (!xlNumber(s.qty) || +s.qty <= 0) return prefix + "数量应大于 0。";
          if (s.unit !== r.unit) return prefix + "单位与原表不同，请重新添加。";
          if (/^(?:[-—/\\]*|无|n\/a|无依据|待核|待补|无凭据)$/i.test(s.evidence.trim())) return prefix + "请填写核量凭据。";
        }
      }
      return "";
    },
    ok(r) { return !this.problem(r); },
    async pick(ev) {
      const f = ev.target.files[0]; ev.target.value = ""; if (!f || this.busy || this.saving || this.confirmed) return;
      const fd = new FormData(); fd.append("file", f);
      this.busy = true; this.loadError = "";
      try { this.apply(await POST("/api/logs/xlsx", fd)); }
      catch (e) { this.loadError = e.message; }
      finally { this.busy = false; }
    },
    // 只填未决定的行。明确的零可以计入；缺量、同分、跨段或无合适作业均保留文字。
    suggestAll() {
      if (this.readonly) return;
      for (const r of this.p.rows) {
        const x = this.dec[r.i]; if (x.action) continue;
        const [first, next] = r.candidates || [];
        if (first && (!next || first.score > next.score) && !r.review_reason && this.canChoose(r, "p6") &&
            this.allowed[r.i].some(a => a.code === first.code)) {
          Object.assign(x, { action: "p6", activity_code: first.code });
        } else x.action = "text";
      }
    },
    decision(r) {
      const {action, activity_code, qty, reason, segments} = this.dec[r.i];
      const base = { i:r.i, action };
      if (action === "p6") return { ...base, activity_code, qty:+qty, reason:this.adjusted(r) ? reason.trim() : "" };
      if (action === "split") return { ...base, segments: segments.map(s => ({
        activity_code:s.activity_code, location:s.location.trim(), qty:+s.qty, unit:r.unit, evidence:s.evidence.trim()
      })) };
      return base;
    },
    async confirmIt() {
      if (!this.ready) return;
      this.saving = true; this.saveError = "";
      try {
        const body = { log_date:this.day, decisions:this.p.rows.map(r => this.decision(r)), keep:this.keep };
        if (this.confirmed) body.revision = this.d.revision;
        const res = await POST("/api/logs/xlsx/" + this.d.import_id + "/confirm", body);
        toast((this.confirmed ? "已保存修订" : "已生成日志草稿") + "，请核对后提交");
        go("log", { id: res.log_id });
      } catch (e) {
        this.saveError = e.message;
        const row = this.saveError.match(/第\s*(\d+)\s*行/);
        if (row) this.focusRow(row[1]);
      } finally { this.saving = false; }
    },
  },
};
EXT.route("xlsx", XlsxImportPage);
