// ISO 周：返回 [年, 周]，周一为一周开始，含当年第一个周四的那一周是第 1 周
function isoWeek(ds) {
  const d = new Date(ds + "T00:00:00Z"), day = (d.getUTCDay() + 6) % 7;
  d.setUTCDate(d.getUTCDate() - day + 3);
  const y = d.getUTCFullYear(), first = new Date(Date.UTC(y, 0, 4));
  return [y, 1 + Math.round(((d - first) / 864e5 - 3 + ((first.getUTCDay() + 6) % 7)) / 7)];
}
// ---------------------------------------------------------------------------- 日志编辑/查看
const LogEditor = {
  components: { SrcChips, ReviewTable },
  props: ["id"],
  template: `<div v-if="log" :class="['rd-fx',{'field-reviewing':reviewDesk}]">
  <page-head :title="(log.mode === 'manual' ? '手工对照日志' : log.period === 'week' ? '周进度确认' : '施工日志') + ' · ' + log.log_date + (log.period === 'week' ? ' ～ ' + log.period_end : '')" :page="reviewable ? 'log_review' : 'log_edit'">
    <template #badge><span class="chip blue" v-if="log.auto">随手记自动整理</span>
      <span v-if="log.status" :class="['chip', STATUS_CHIP[log.status]]">{{ STATUS[log.status] }}</span>
      <span class="chip" v-if="!editable">{{ log.author.name }}</span></template>
    <template #meta><a v-if="!$fromPage?.()" @click="back">← 返回</a></template>
    <template #actions><div class="row small muted" v-if="editable"><span>用时 {{ mmss(active) }}</span><span v-if="saving">保存中…</span><span v-else-if="dirty">未保存</span><span v-else>已保存</span></div></template></page-head>
  <div class="banner warn" v-if="log.mode === 'manual'">手工对照模式：不使用 AI，按同一模板填写，仅计时，用于与 AI 日志对比耗时。</div>
  <div class="banner warn" v-if="log.status === 'returned'">审核退回：{{ log.review_note }}</div>
  <div class="banner info" v-if="!editable && log.status === 'draft'">作者还未提交，以下是草稿内容。</div>
  <log-progress-trust v-if="!reviewDesk || log.period!=='week' || log.progress_rows?.voided?.length" :log="log"></log-progress-trust>
  <div class="banner warn" v-if="store.me.ai.provider === 'mock' && log.mode === 'ai'">当前为离线模拟模型，仅供测试，草稿不代表真实识别能力。</div>

  <div class="rd-body" v-fit="260"><!-- 一屏化（验收 I15）：电脑端日志正文在面板内滚动，提交/审核栏留在面板外 -->
  <section class="zb-card rd-card log-unit" v-if="log.attribution">
    <div class="row wrap">
      <strong>施工单位　{{ log.attribution.company }}</strong>
      <span class="muted small">{{ log.attribution.source }}{{ log.attribution.version ? ' · 提交 v'+log.attribution.version : '' }}</span>
      <button type="button" class="btn sm" v-if="log.attribution.can_correct" @click="unitOpen=!unitOpen">{{unitOpen?'收起':'核正归属'}}</button>
    </div>
    <div v-if="unitOpen && log.attribution.can_correct">
      <p class="small">只核正统计归属，原件权限、工程量和已发稿保持不变。随周提交的日报一并核正。</p>
      <form @submit.prevent="correctUnit">
        <label>本项目施工单位<input required maxlength="60" v-model.trim="unitName" /></label>
        <label>原始凭据及原因<input required minlength="4" maxlength="300" v-model.trim="unitProof" /></label>
        <button class="btn primary" :disabled="unitBusy || !unitName || unitProof.length<4">确认核正</button>
      </form>
    </div>
    <details class="small" v-if="log.attribution.history.length">
      <summary>查看归属记录（{{ log.attribution.history.length }}）</summary>
      <div v-for="r in log.attribution.history" :key="r.id">{{ fmtDT(r.recorded_at) }} · v{{r.version}} · {{r.source}} · {{r.company || '归属待核'}} · 经办 #{{r.operator_id}} {{r.evidence}}</div>
    </details>
  </section>
  <field-review v-if="reviewDesk" :log="log" :left="dqLeft" @locate="$refs.checks?.scrollIntoView({block:'start'})"></field-review>
  <div ref="checks" class="zb-card rd-card mt field-check" v-if="!editable && dqRows.length">
    <review-table title="核对预审意见" mode="verify" :rows="dqRows" v-model="dqDec" :readonly="!reviewable" :cols="DQ_COLS"
      hint="每条结论判为“属实”或“误报”；判为误报须写明原因。全部决定后才能通过或退回。"></review-table></div>
  <div class="grid g2 stack">
    <div class="zb-card rd-card" v-if="log.period !== 'week'">
      <div class="zb-ch"><ic n="camera"></ic><h2>现场照片</h2><span class="zb-n">{{ log.photos.length }}</span><span class="grow"></span>
        <span class="tiny muted" v-if="log.mode === 'ai'">AI 读取前 8 张</span></div>
      <div class="ev-grid rd-ph">
        <div class="rd-phw" v-for="(p, i) in log.photos" :key="p.id"><ev-photo :src="p.thumb" :full="p.url" :label="'P' + (i + 1)" size="f" :time="phTime(p)">{{ caption(i) ? (phTime(p) ? ' · ' : '') + caption(i) : '' }}</ev-photo>
          <button class="rd-phx" v-if="editable" @click="removePhoto(p)" title="移除这张照片" aria-label="移除这张照片"><ic n="x"></ic></button></div>
        <button type="button" class="rd-phadd" v-if="editable" :disabled="uploading" @click="upload()"><ic n="camera"></ic><span>{{ uploading ? '上传中…' : '拍照' }}</span></button>
      </div>
      <div class="zb-empty" v-if="!log.photos.length && !editable">这份日志没有附照片。</div>
      <div class="field mt" v-if="editable && log.mode === 'ai'"><label class="f">现场记录</label>
        <textarea class="in" rows="4" v-model="voice" @input="dirty = true; scheduleSave()" placeholder="示例：3号墩承台钢筋绑扎完成约60%，钢筋工12人，汽车吊1台；钢筋缺8吨；明日继续绑扎并支模。"></textarea></div>
      <div class="small mt pre" v-else-if="log.voice_text"><b>{{ log.record_sources?.v || '来源待核' }}</b> {{ log.voice_text }}</div>
      <div class="row mt">
        <input class="in" style="max-width:220px" v-if="editable" v-model="weather" @input="dirty = true; scheduleSave()" placeholder="天气，如晴 32℃">
        <span class="small" v-else-if="log.weather">天气：{{ log.weather }}</span>
        <div class="grow"></div>
        <button class="btn ai big" v-if="editable && log.mode === 'ai'" :disabled="drafting" @click="draft">{{ drafting ? '生成中…' : ((log.has_ai_draft || log.imported) ? '重新生成' : 'AI 生成日志') }}</button>
      </div>
    </div>
    <div class="col">
      <div class="card thinking" v-if="drafting"><div class="spinner"></div><div><b>正在分析 {{ log.photos.length }} 张照片、记录与 P6 计划</b>
        <div class="small muted">已用 {{ draftSec }} 秒，通常 15–60 秒</div></div></div>
      <div :class="['checks', flags.length ? '' : 'ok']" v-if="log.checks && ((log.has_ai_draft || log.imported) || log.status !== 'draft')">
        <div class="row between"><b>{{ flags.length ? '规则提示 ' + flags.length + ' 处' : '规则校验通过' }}</b>
          <span class="tiny muted" v-if="log.ai_run">{{ log.ai_run.provider === 'mock' ? '模拟' : log.ai_run.model }} · {{ (log.ai_run.latency_ms / 1000).toFixed(1) }}s</span></div>
        <div class="check" v-for="(c, i) in log.checks" :key="i"><span class="lv"><ic :n="c.level === 'error' ? 'ban' : c.level === 'warn' ? 'alert' : 'help'"></ic></span>
          <span><span class="muted small" v-if="secTitle(c.section)">[{{ secTitle(c.section) }}{{ c.index !== null && typeof c.index === 'number' ? ' 第' + (c.index + 1) + '条' : '' }}]</span> {{ c.message }}</span></div>
      </div>
      <div class="zb-card rd-card" v-if="editable && !(log.has_ai_draft || log.imported) && log.mode === 'ai' && log.status === 'draft' && !drafting">
        <h2>今日日志流程</h2>
        <div class="small mt">1. 上传现场照片<br>2. 记录工程量、人机、问题与次日计划<br>3. 生成日志，核对标黄项后提交</div>
        <div class="tiny muted mt">内容挂接 P6 作业，提交后自动回填进度并参与关键路径预警。</div>
      </div>
      <div class="zb-card rd-card" v-if="log.activities.length && editable">
        <div class="zb-ch"><ic n="chart"></ic><h2>今日相关 P6 作业</h2><span class="zb-n">{{ log.activities.length }}</span></div>
        <div class="small" style="max-height:180px;overflow:auto">
          <div v-for="a in log.activities" :key="a.code" class="row"><span :class="['chip', a.is_critical ? 'red' : '']">{{ a.is_critical ? '关键' : '非关键' }}</span>
            <b class="grow"><act-name :c="a.code" :n="a.name" :s="a.short_name"></act-name></b><span class="tiny muted nowrap">{{ a.early_start }}~{{ a.early_finish }}</span></div>
        </div>
      </div>
    </div>
  </div>

  <div class="zb-card rd-card mt" v-if="content && ((log.has_ai_draft || log.imported) || log.mode === 'manual' || log.status !== 'draft')">
    <div class="zb-ch"><ic n="file"></ic><h2>{{ log.period === 'week' ? '周确认内容' : '日志内容' }}</h2></div>
    <div class="field"><label class="f">{{ log.period === 'week' ? '本周概述' : '当日概述' }}</label>
      <input class="in" v-if="editable" v-model="visibleSummary" @input="touch"><div v-else>{{ visibleSummary }}</div></div>
    <div class="sec" v-for="sec in SECTIONS" :key="sec.key">
      <div class="sec-h"><h3>{{ log.period === 'week' ? ({tomorrow: '下周计划', progress: '本周完成工程量（回填P6）', labor: '人员投入（日均）', machinery: '机械投入（日均）'}[sec.key] || sec.title) : sec.title }}</h3><span class="muted small">{{ (content[sec.key] || []).length }}</span><div class="grow"></div>
        <button class="btn ghost sm" v-if="editable" @click="addRow(sec)"><ic n="plus"></ic>添加</button></div>
      <div class="empty small" style="padding:8px" v-if="!(content[sec.key] || []).length">无</div>
      <div v-for="(row, i) in content[sec.key]" :key="i" :class="['item', rowFlag(sec.key, i), editable ? 'edit' : '']">
        <template v-if="editable">
          <template v-for="c in sec.cols" :key="c.k">
            <select v-if="c.type === 'act'" :aria-label="c.label" :class="['in', c.grow ? 'wide' : '']" :style="colStyle(c)" v-model="row[c.k]" @change="touch">
              <option value="">（未挂接）</option>
              <option v-for="a in actOptions(row[c.k])" :key="a.code" :value="a.code">{{ a.short_name || a.name }}</option></select>
            <select v-else-if="c.type === 'sel'" :aria-label="c.label" class="in" :style="colStyle(c)" v-model="row[c.k]" @change="touch">
              <option v-for="o in c.opts" :key="o">{{ o }}</option></select>
            <input v-else :class="['cell', c.type === 'num' ? 'num' : '', c.grow ? 'wide' : '']" :style="colStyle(c)" :placeholder="c.label"
              :aria-label="c.label" :aria-invalid="c.type==='num' && logNumberBad(row[c.k])" v-model="row[c.k]" @input="touch" :inputmode="c.type === 'num' ? 'decimal' : 'text'">
          </template>
          <src-chips :sources="row.sources" :photos="log.photos" :record="log.record_sources?.v"></src-chips>
          <button class="btn ghost sm del" @click="delRow(sec, i)" title="删除"><ic n="x"></ic></button>
        </template>
        <template v-else>
          <div class="grow small">
            <template v-for="(c, j) in visCols(sec, row)" :key="c.k"><span :class="c.grow ? '' : 'muted'">{{ c.type === 'act' ? actLabel(row[c.k]) : row[c.k] }}{{ c.k === 'pct' ? '%' : '' }}</span><span class="muted" v-if="j < visCols(sec, row).length - 1"> · </span></template>
          </div><src-chips :sources="row.sources" :photos="log.photos" :record="log.record_sources?.v"></src-chips>
        </template>
      </div>
    </div>
    <div class="field sec"><label class="f">其他记事</label>
      <textarea class="in" v-if="editable" v-model="content.notes" @input="touch" rows="2"></textarea><div v-else class="pre small">{{ content.notes || '无' }}</div></div>
  </div>

  <div class="zb-card rd-card mt" v-if="!reviewDesk && log.period === 'week' && log.days"><div class="zb-ch"><ic n="calendar"></ic><h2>本周每日日志</h2></div><div class="row wrap">
    <a v-for="d in log.days" :key="d.date" :class="['chip', d.log_id ? STATUS_CHIP[d.status] || 'blue' : '']" @click="d.log_id && go('log', {id: d.log_id})">{{ d.date.slice(5) }} {{ d.log_id ? (STATUS[d.status] || '') : '无' }}{{ d.notes ? ' · ' + d.notes + '条' : '' }}</a></div></div>
  <div class="zb-card rd-card mt" v-if="log.notes && log.notes.length"><div class="zb-ch"><ic n="mic"></ic><h2>当日随手记原文</h2><span class="zb-n">{{ log.notes.length }}</span></div><div class="small rd-note" v-for="n in log.notes" :key="n.id"><b class="tiny muted">{{ n.time }}</b> {{ recordText(n.text) }}</div></div>
  <div class="grid g2 stack mt" v-if="!editable">
    <div class="ai-box" v-if="log.dq && !(reviewDesk && log.period === 'week')"><div class="hd"><ic n="file"></ic>数据审核预审 · {{ log.dq.score }} 分</div>
      <span :class="['chip', {low: 'green', medium: 'orange', high: 'red'}[log.dq.risk]]">{{ {low: '低风险，仍需核实', medium: '有待核实项', high: '高风险'}[log.dq.risk] }}</span>
      <div class="small mt">{{ log.dq.summary }}</div><div class="small" v-for="(f, i) in log.dq.focus" :key="i">· 重点核实：{{ f }}</div>
      <template v-if="!dqRows.length"><div class="tiny muted mt" v-for="(c, i) in log.dq.checks" :key="'c' + i">[{{ c.source }}] {{ c.message }}</div></template>
      <div class="tiny muted mt" v-else>{{ dqRows.length }} 条检查结论需逐条核对。</div></div>
    <div class="zb-card rd-card" v-if="(log.hazards && log.hazards.length) || (log.qa && log.qa.length)">
      <div v-if="log.hazards.length"><div class="zb-ch"><ic n="helmet"></ic><h2>照片隐患</h2><span class="zb-n">{{ log.hazards.length }}</span></div>
        <div class="small" v-for="h in log.hazards" :key="h.id" style="cursor:pointer" @click="go('finding', {id: h.id})">{{ h.level_name }} · {{ h.title }}（{{ h.status_name }}）</div></div>
      <div v-if="log.qa.length" class="mt"><div class="zb-ch"><ic n="help"></ic><h2>AI 问答</h2></div><div class="small" v-for="(q, i) in log.qa" :key="i">问：{{ q.question }} <b>答：{{ q.answer || '未回答' }}</b></div></div></div>
  </div>
  <div class="zb-card rd-card rd-meta mt" v-if="!editable">
    <div class="small muted">提交：{{ fmtDT(log.submitted_at) || '—' }}<span v-if="'edit_seconds' in log"> · 编写用时 {{ log.edit_seconds ? mmss(log.edit_seconds) : '—' }}</span>
      <span v-if="log.edit_ratio !== null && log.edit_ratio !== undefined"> · 相对AI草稿修改率 {{ pct(log.edit_ratio) }}</span>
      <span v-if="log.reviewer"> · 审核：{{ log.reviewer }} {{ fmtDT(log.reviewed_at) }}</span></div>
  </div>

  </div>
  <div class="bottom-bar" v-if="reviewable">
    <button v-if="reviewDesk" class="zb-link" type="button" @click="$el.querySelector('.field-review')?.scrollIntoView({block:'start'})">回看依据</button>
    <span class="small muted grow">{{ !dqRows.length ? "请人工核对内容和依据" : dqLeft ? '还有 ' + dqLeft + ' 条检查结论未决定' : '检查结论已全部决定，可通过或退回' }}</span>
    <button class="btn" :disabled="dqLeft > 0 || reviewing" @click="review('return')">退回</button>
    <button class="btn primary" :disabled="dqLeft > 0 || reviewing" @click="review('approve')">{{ reviewing ? '处理中…' : '审核通过' }}</button>
  </div>
  <div class="bottom-bar" v-if="editable">
    <span class="small muted grow">{{ flags.length ? '待确认 ' + flags.length + ' 处' : '可提交' }}</span>
    <button class="btn" :disabled="saving || submitting" @click="saveNow()">保存</button>
    <button class="btn primary" :disabled="submitting || saving || (!(log.has_ai_draft || log.imported) && log.mode === 'ai')" @click="submit">{{ submitting ? '提交中…' : '确认提交' }}</button>
  </div>
  <ai-note :page="reviewable ? 'log_review' : 'daylog'"></ai-note>
</div>
<load-state v-else loading :error="err" @retry="load"></load-state>`,
  data: () => ({ log: null, unitOpen:false, unitBusy:false, unitName:"", unitProof:"", err: null, content: null, dqDec: {}, reviewing: false, DQ_COLS: { item: "检查项", ai: "AI 检查结论", ev: "依据", dec: "人工决定" }, voice: "", weather: "", dirty: false, go, saving: false, drafting: false, draftSec: 0,
    uploading: false, submitting: false, active: 0, note: "", timer: null, saveT: null, store, SECTIONS, STATUS, STATUS_CHIP }),
  computed: {
    visibleSummary: {
      get() { return recordText(this.content?.summary); },
      set(value) { this.content.summary = preserveRecordPrefix(this.content.summary, value); },
    },
    editable() { return this.log && this.log.editable; },
    // 项目经理拿到的日志详情没有规则校验（checks）、审核状态与编写用时（后端剔除），缺字段时不报错、不显示
    flags() { return ((this.log && this.log.checks) || []).filter((c) => c.level !== "info"); },
    // 日志预审（只给工程主管）：数据审核Agent 的每条检查结论一行；待办里的“去预审”跳到这里，待办表不再另放一份
    dqRows() { return this.log && this.log.dq_review ? this.log.dq_review.rows.map((r) => ({ key: r.key, label: r.label, ai_text: r.ai_value, ai_raw: r.ai_value, evidence: r.evidence, flag: r.flag ? "错误级，需认真核实" : "" })) : []; },
    reviewDesk() { return this.store.me.user.role==="eng_sup" && this.log?.mode==="ai" && !this.editable && ["submitted","approved"].includes(this.log.status); },
    reviewable() { return !!this.log?.dq_review?.reviewable; },
    dqLeft() { return reviewStatus(this.dqRows, this.dqDec, "verify").remaining; },
  },
  async mounted() {
    await this.load();
    this.timer = setInterval(() => {
      if (this.editable && document.visibilityState === "visible") { this.active++; if (this.active % 5 === 0) lsSet(`zb_active_${this.id}`, this.active); }
    }, 1000);
  },
  unmounted() { clearInterval(this.timer); clearTimeout(this.saveT); if (this.dirty) this.saveNow(); },
  methods: {
    fmtDT, pct,
    back() { backOr(["logs", "week", "home", "eng", "drive"], "logs"); },   // 日志详情返回（验收 D1）：工程主管回日志列表，其他岗位回来处
    mmss(s) { s = Math.round(s); return `${Math.floor(s / 60)}分${String(s % 60).padStart(2, "0")}秒`; },
    async load() {
      this.err = null;
      try {
        const l = await GET(`/api/logs/${this.id}`);
        this.apply(l, true);
        this.active = lsGet(`zb_active_${this.id}`, 0);
      } catch (e) { this.err = e; }
    },
    apply(l, withContent) {
      this.log = l;
      this.dqDec = l.dq_review ? reviewFromSaved(l.dq_review.rows) : {};
      if (withContent) { this.content = clone(l.content); this.voice = l.voice_text; this.weather = l.weather; this.dirty = false; }
    },
    caption(i) { const n = (this.content && this.content.photo_notes || []).find((x) => x.photo === `P${i + 1}`); return n ? n.caption : ""; },
    phTime(p) { return String(p.taken_at || p.uploaded_at || "").slice(5, 16).replace("T", " "); },   // 照片时间：拍摄时间优先，没有则写上传时间（MM-DD HH:mm）
    secTitle(k) { const s = SECTIONS.find((x) => x.key === k); return s ? s.title : k === "photos" ? "照片" : ""; },
    rowFlag(sec, i) {
      const c = (this.log.checks || []).filter((x) => x.section === sec && x.index === i);
      return c.some((x) => x.level === "error") ? "err" : c.some((x) => x.level === "warn") ? "flag" : "";
    },
    colStyle(c) { return c.grow ? "flex:1;min-width:120px" : `width:${c.w || 80}px;flex-shrink:0`; },
    actOptions(cur) {
      const list = this.log.activities.slice();
      if (cur && !list.find((a) => a.code === cur)) list.unshift({ code: cur, name: "(不在今日窗口)" });
      return list;
    },
    visCols(sec, row) { return sec.cols.filter((c) => row[c.k] !== null && row[c.k] !== "" && row[c.k] !== undefined); },   // 只读行：只列有值的栏，栏间用“ · ”隔开
    actLabel(code) { if (!code) return ""; const a = this.log.activities.find((x) => x.code === code); return a ? a.short_name || a.name : code; },
    logNumberBad,
    touch() { this.dirty = true; this.scheduleSave(); },
    addRow(sec) { (this.content[sec.key] = this.content[sec.key] || []).push(blankRow(sec)); this.touch(); },
    delRow(sec, i) { this.content[sec.key].splice(i, 1); this.touch(); },
    scheduleSave() { clearTimeout(this.saveT); this.saveT = setTimeout(() => this.saveNow(false), 1500); },
    async saveNow(manual=true) {
      if(this.saving)return false;
      if(!this.editable || !this.dirty)return true;
      clearTimeout(this.saveT);
      this.saving=true;
      try {
        const content=logPayload(this.content,this.$el,manual),weather=this.weather,voice_text=this.voice;
        const l=await PUT(`/api/logs/${this.id}`,{content,version:this.log.version,weather,voice_text});
        this.log={...l};
        // 请求期间如有新输入，沿用返回的版本继续保存，不覆盖正在编辑的行。
        this.dirty=weather!==this.weather||voice_text!==this.voice||JSON.stringify(content)!==JSON.stringify(logPayload(this.content,this.$el,false));
        if(this.dirty)this.scheduleSave();
        return !this.dirty;
      }catch(e){
        if(manual || !this.$el?.querySelector?.('.cell[aria-invalid="true"]'))toast(e.message,true);
        return false;
      }finally{this.saving=false;}
    },
    async upload() {
      const got = await takePhotosToUpload();
      if (!got) return;
      const { files, scan } = got;
      this.uploading = true;
      try {
        for (let i = 0; i < files.length; i += 4) {
          const fd = new FormData(); fd.append("log_id", this.id);
          addPhotos(fd, files.slice(i, i + 4), scan);
          await POST("/api/media", fd);
        }
        const l = await GET(`/api/logs/${this.id}`); this.log = { ...l, checks: this.log.checks };
      } catch (e) { toast(e.message, true); } finally { this.uploading = false; }
    },
    async removePhoto(p) { const l = await DEL(`/api/logs/${this.id}/photos/${p.id}`); this.log = { ...l, checks: this.log.checks }; },
    async draft() {
      if ((this.log.has_ai_draft || this.log.imported) && !confirm("重新生成将覆盖当前内容，是否继续？")) return;
      if(!await this.saveNow())return;
      this.drafting = true; this.draftSec = 0;
      const t = setInterval(() => this.draftSec++, 1000);
      try { const l = await POST(`/api/logs/${this.id}/draft`, { version:this.log.version, voice_text: this.voice, weather: this.weather }); this.apply(l, true); toast("草稿已生成，请核对标黄项"); }
      catch (e) { toast(e.message, true); } finally { clearInterval(t); this.drafting = false; }
    },
    async submit() {
      const errs = this.log.checks.filter((c) => c.level === "error");
      if (errs.length && !confirm(`存在 ${errs.length} 处错误提示，是否继续提交？`)) return;
      this.submitting = true;
      try {
        this.dirty = true; if(!await this.saveNow())return;
        const l = await POST(`/api/logs/${this.id}/submit`, { version: this.log.version, active_seconds: this.active });
        lsDel(`zb_active_${this.id}`); this.apply(l, true); toast("已提交，进度已回填");
      } catch (e) { toast(e.message, true); } finally { this.submitting = false; }
    },
    async correctUnit() {
      if (this.unitBusy || !this.log?.attribution?.can_correct) return;
      this.unitBusy=true;
      try {
        const data=await POST(`/api/logs/${this.id}/unit`,{company:this.unitName,evidence:this.unitProof,
          version:this.log.version,seq:this.log.attribution.seq});
        this.apply(data,true);
        this.unitOpen=false; this.unitName=this.unitProof="";
        toast("已核正施工单位，原件归属记录已保存");
      } catch(e) { toast(e.message,true); } finally { this.unitBusy=false; }
    },
    async review(action) {
      if(this.reviewing || this.dqLeft)return;
      const submit=async note=>{
        const l=await POST(`/api/logs/${this.id}/review`,{action,note,version:this.log.version,decisions:reviewPayload(this.dqRows,this.dqDec)});
        this.apply(l,true);
        if(action==="approve")this.$nextTick(()=>this.$el.querySelector(".field-review")?.scrollIntoView({block:"nearest"}));
        toast(action==="approve"?"已审核通过":"已退回");
      };
      this.reviewing=true;
      try{
        if(action==="return"){
          await decideAt({title:"退回补正",subject:[this.log.author.name,logDateText(this.log)].filter(Boolean).join(" · "),
            label:"退回原因",help:"技术员会收到说明。写明需要补充的日期、部位或记录。",required:true,ok:"退回给技术员",save:submit});
        }else await submit("");
      }catch(e){toast(e.message,true);}
      finally{this.reviewing=false;}
    },
  },
};

const TodayLog = {
  components: { LogEditor },
  props: ["mode"],
  template: `<log-editor v-if="id" :id="id" :key="id"></log-editor><load-state v-else loading :error="err" @retry="open"></load-state>`,
  data: () => ({ id: null, err: null }),
  mounted() { this.open(); },
  methods: {
    async open() {
      this.err = null;
      try { const l = await POST("/api/logs", { log_date: store.route.params.date || today(), mode: this.mode || "ai" }); this.id = l.id; }
      catch (e) { this.err = e; }
    },
  },
};

// 技术员日志列表：已过去的空草稿（无摘要、无照片、无问题）不显示；今天/本周还没结束的周确认草稿保留（随手记可能还没整理）
function logIsEmptyDraft(l, todayStr) {
  const end = l.period === "week" ? (l.period_end || l.log_date) : l.log_date;
  return !!l.empty && end < todayStr;   // 是否为空由后端按内容判定（摘要/施工/进度/口述/照片/随手记都没有）
}
// 按周（周一起）分组：本周、上周默认展开，更早的折叠。日期按 UTC 解析，避免时区把日子算偏
function logWeekGroups(items, todayStr) {
  const iso = (t) => t.toISOString().slice(0, 10);
  const monday = (d) => { const t = new Date(d + "T00:00:00Z"); t.setUTCDate(t.getUTCDate() - (t.getUTCDay() + 6) % 7); return iso(t); };
  const plus = (d, n) => { const t = new Date(d + "T00:00:00Z"); t.setUTCDate(t.getUTCDate() + n); return iso(t); };
  const span = (m) => `${m.slice(5)}～${plus(m, 6).slice(5)}`;
  const thisMon = monday(todayStr), lastMon = plus(thisMon, -7);
  const byWeek = {};
  let hidden = 0;
  for (const l of items) {
    if (logIsEmptyDraft(l, todayStr)) { hidden++; continue; }
    const m = monday(l.log_date);
    (byWeek[m] = byWeek[m] || []).push(l);
  }
  const weeks = Object.keys(byWeek).sort().reverse();
  const label = (m) => (m === thisMon ? `本周（${span(m)}）` : m === lastMon ? `上周（${span(m)}）` : span(m));
  const recent = weeks.filter((m) => m >= lastMon).map((m) => ({ label: label(m), items: byWeek[m] }));
  const older = weeks.filter((m) => m < lastMon).map((m) => ({ label: label(m), items: byWeek[m] }));
  return { recent, older, olderN: older.reduce((n, g) => n + g.items.length, 0), hidden };
}

// 日志列表行的显示（U-34、S-4）：周确认写“周确认 MM-DD～MM-DD”，还没整理的写“还没整理”/“待汇总”，用时写“X 分钟”
const logDateText = (l) => (l.period === "week" ? "周确认 " + l.log_date.slice(5) + "～" + (l.period_end || "").slice(5) : l.log_date);
const logSummaryText = l => recordText(l.summary)?.trim() || (
  l.status === "submitted" || l.status === "approved" ? "未填摘要，查看记录" :
  l.status === "returned" ? "已退回，查看意见" : l.period === "week" ? "待汇总" : "还没整理"
);
const logMinutesText = (l) => (l.edit_seconds ? (l.edit_seconds / 60).toFixed(1) + " 分钟" : "—");

const LogRow = {
  props: ["l"],
  template: `<tr class="click rd-r" tabindex="0" @keydown.enter.prevent="go('log',{id:l.id})" @click="go('log', {id: l.id})">
      <td class="nowrap rd-d">{{ logDateText(l) }}</td><td class="rd-s">{{ logSummaryText(l) }}</td>
      <td class="hide-m">{{ l.photos }}</td><td class="hide-m"><span :class="['chip', l.flags ? 'orange' : 'green']">{{ l.flags }}</span></td>
      <td class="nowrap hide-m">{{ logMinutesText(l) }}</td><td class="hide-m">{{ l.edit_ratio === null ? '—' : pct(l.edit_ratio) }}</td>
      <td class="rd-st"><span :class="['chip', STATUS_CHIP[l.status]]">{{ STATUS[l.status] }}</span></td>
      <td class="rd-mm">照片 {{ l.photos }}<template v-if="l.flags"> · <b class="rd-flag">需确认 {{ l.flags }}</b></template></td></tr>`,
  data: () => ({ STATUS, STATUS_CHIP }),
  methods: { go, pct, logDateText, logSummaryText, logMinutesText },
};

const LogList = {
  components: { LogRow, ListDigest },
  template: `<div>
  <page-head :page="isTech() ? 'logs_tech' : 'logs_eng'"><template #actions><div class="seg"><button v-for="s in tabs" :key="s[0]" :class="{on: status === s[0]}" @click="setStatus(s[0])">{{ s[1] }}</button></div></template></page-head>
  <load-state class="mb" compact v-if="err || !loaded" :loading="!loaded" :error="err" @retry="load"></load-state>
  <field-incoming v-if="engReview" @change="notifyList"></field-incoming>
  <div class="field-update" v-if="changed" role="status">
    <span>{{ changed.id ? '收到新的现场提交' : '待审核记录有更新' }}</span>
    <button type="button" v-if="changed.id" class="btn sm primary" @click="go('log',{id:changed.id})">{{ byWeek ? '复核周确认' : '复核日报' }}</button>
    <button type="button" class="zb-link" @click="load()">按当前筛选刷新</button>
  </div>
  <form class="log-filters" :class="{'logs-open':filterOpen || filtered}" @submit.prevent="searchLogs">
    <button type="button" class="btn sm log-expand" :aria-expanded="filterOpen || filtered" @click="filterOpen=!filterOpen" v-if="!filtered"><ic n="search"></ic>{{filterOpen ? '收起筛选' : '搜索与筛选'}}</button>
    <button type="button" v-if="isTech() && !isLocalUser()" class="btn sm" @click="go('xlsx')"><ic n="file"></ic>导入 Excel 日报</button>
    <input type="search" class="in" aria-label="查找日志" :placeholder="isTech() ? '搜索日志概述' : '技术员姓名或日志概述'" v-model.trim="term" maxlength="80" @search="!term && searchLogs()">
    <input type="month" class="in" aria-label="日志月份" v-model="month" @change="searchLogs">
    <select class="in" v-model="period" aria-label="记录类型" @change="searchLogs"><option value="">全部类型</option><option value="day">每日日志</option><option value="week">周确认</option></select>
    <button class="btn sm" type="submit">查找</button>
    <button type="button" class="zb-link" v-if="filtered" @click="clearLogs">清除筛选</button>
    <span class="tiny muted" v-if="archive">已提交及已审核 · 按日志日期归档</span>
  </form>
  <div class="rd-dg" v-fit="140" v-if="loaded && !isTech() && items.length > 1 && !(byWeek && status==='submitted' && items.length<=3)"><list-digest kind="logs" title="日志小结" :lead="dg.lead" key-title="建议逐份细看" key-hint="数据审核判为高风险" :keys="dg.keys" :groups="dg.groups"></list-digest></div>
  <section class="zb-card rd-logs">
    <div class="zb-ch"><ic n="file"></ic><h2>{{ listTitle }}</h2><span class="zb-n" v-if="loaded">{{ isTech() ? techRows.length : byWeek && status==='submitted' ? items.filter(x=>x.period==='week').length : items.length }}</span>
      <span class="zb-src">{{ isTech() ? '本人日志与周确认，按周归组' : '分包技术员提交，点一行查看与审核' }}</span></div>
    <div class="field-count" v-if="byWeek && status==='submitted' && items.length">
      <span v-if="items.some(x=>x.period==='week')"><b>复核周确认 {{items.filter(x=>x.period==='week').length}} 份</b></span>
      <span v-if="items.some(x=>x.period==='day')">日报 {{items.filter(x=>x.period==='day').length}} 份随周核对，无需另审</span>
      <span v-if="more">仅计已加载记录</span>
    </div>
    <div class="scroll-x log-wrap">
    <zb-paged v-if="isTech()" tag="table" cls="t log-t" :items="techRows" :size="LOG_PAGE" unit="份">
      <template #head><thead><tr><th>日期</th><th>概述</th><th class="hide-m">照片</th><th class="hide-m">需确认</th><th class="hide-m">用时</th><th class="hide-m">修改率</th><th>状态</th></tr></thead></template>
      <template #default="{ item, i }"><tr class="lg-h" v-if="i % LOG_PAGE === 0 || techRows[i - 1]._g !== item._g"><td colspan="8" class="small muted" style="padding-top:12px"><b>{{ item._g }}</b></td></tr>
        <log-row :l="item"></log-row></template>
      <template #empty><div class="zb-empty" v-if="loaded"><empty-state compact :reason="emptyReason" :action="emptyAction"></empty-state></div></template></zb-paged>
    <zb-paged v-else tag="table" cls="t log-t" :items="items" :size="LOG_PAGE" unit="份">
      <template #head><thead><tr><th>日期</th><th>技术员</th><th>概述</th><th class="hide-m">照片</th><th class="hide-m">规则 / 预审</th><th class="hide-m">用时</th><th class="hide-m">修改率</th><th>状态</th></tr></thead></template>
      <template #default="{ item: l }"><tr class="click rd-r" @click="go('log', {id: l.id})">
      <td class="nowrap rd-d">{{ logDateText(l) }}</td><td class="rd-a">{{ l.author }}<div class="tiny muted">{{ l.unit_company }}</div></td><td class="rd-s">{{ logSummaryText(l) }}</td>
      <td class="hide-m">{{ l.photos }}</td><td class="hide-m"><span :class="['chip', l.flags ? 'orange' : 'green']">规则 {{ l.flags }}</span> <span v-if="l.dq_pending" class="chip orange">预审 {{l.dq_pending}}</span></td>
      <td class="nowrap hide-m">{{ logMinutesText(l) }}</td><td class="hide-m">{{ l.edit_ratio === null ? '—' : pct(l.edit_ratio) }}</td>
      <td class="rd-st"><span :class="['chip', STATUS_CHIP[l.status]]">{{ byWeek && l.period==='day' && l.status==='submitted' ? '随周核对' : STATUS[l.status] }}</span></td>
      <td class="rd-mm">照片 {{ l.photos }}<template v-if="l.flags"> · <b class="rd-flag">规则 {{ l.flags }}</b></template><b v-if="l.dq_pending" class="rd-flag"> · 预审 {{l.dq_pending}}</b></td></tr></template>
      <template #empty><div class="zb-empty" v-if="loaded"><empty-state compact :reason="emptyReason" :action="emptyAction"></empty-state></div></template></zb-paged></div>
    <button type="button" class="zb-link log-earlier" v-if="more" :disabled="loadingMore" @click="load(true)">{{ loadingMore ? '加载中' : '已取最近 ' + rows.length + ' 份，加载更早的日志' }}</button>
    <div class="tiny muted rd-hid" v-if="isTech() ? grp.hidden : engHidden && !status">已隐藏 {{ isTech() ? grp.hidden + ' 份没有任何内容的空草稿' : engHidden + ' 份作者还没整理的空草稿' }}</div></section>
  <details class="log-more mt" v-if="isTech()"><summary>其他记录方式</summary>
    <button type="button" class="zb-link" @click="go('manual')">手工填写并计时，用于对比耗时</button></details></div>`,
  data: () => ({ rows: [], status: "", loaded: false, err: null, filterOpen:false, changed:null, term:"", month:"", period:"", query:"", archive:false, more:false, loadingMore:false, seq:0, LOG_PAGE: window.innerWidth < 861 ? 7 : 10, STATUS, STATUS_CHIP }),
  computed: {
    engReview(){return roleOf()==="eng_sup";},
    byWeek(){return this.engReview && store.me.project?.config?.cadence!=="day";},
    filtered() { return !!(this.archive || this.term || this.query || this.period || this.month); },
    // 技术员的日志按周归组后逐页显示（电脑每页 10 份、手机 7 份，内部分页，不再“更早的日志”展开追加）：本周、上周在前，更早的（grp.older）接在后面几页；
    // 每页第一行和换周处带周标题
    techRows() { return [...this.grp.recent, ...this.grp.older].flatMap((g) => g.items.map((l) => ({ ...l, _g: g.label }))); },
    // 技术员看自己的全部（空草稿由 logWeekGroups 计数隐藏）；审核人看分包日志时不列作者还没整理的空草稿（U-21）
    items() {
      if (isTech()) return this.rows;
      const rows=this.rows.filter((l) => !l.empty);
      return this.byWeek && this.status==="submitted" ? rows.sort((a,b)=>Number(b.period==="week")-Number(a.period==="week")):rows;
    },
    listTitle() { const t = (this.tabs.find((x) => x[0] === this.status) || ["", "全部"])[1]; return this.byWeek && this.status==='submitted' ? '周确认待审核' : t === "全部" ? "全部日志" : t; },
    engHidden() { return isTech() ? 0 : this.rows.filter((l) => l.empty).length; },
    grp() { return logWeekGroups(this.items, today()); },
    // 日志小结（审核岗，2026-10-08）：只用列表已有字段——周确认/每日、数据审核风险、需确认处数、作者；不另算口径
    dg() {
      const its = this.items, st = { submitted: "待审核", approved: "已审核", returned: "已退回" }[this.status] || "";
      const wk = its.filter(l=>l.period==="week").length, risk=k=>its.filter(l=>l.dq_risk===k).length;
      const flagged=its.filter(l=>l.flags>0).length;
      const pending=ls=>ls.reduce((n,l)=>n+(l.dq_pending || 0),0);
      const keys = its.filter((l) => l.dq_risk === "high").map((l) => ({ id: l.id, title: logDateText(l) + " · " + l.author, tag: "高风险", tone: "red",
        why: l.flags ? `${l.flags} 处需确认` : "数据审核高风险", route: "log", params: { id: l.id } }));
      const by = {};
      for (const l of its.filter((x) => x.dq_risk !== "high")) (by[l.author || "未署名"] = by[l.author || "未署名"] || []).push(l);
      const groups = Object.entries(by).sort((a, b) => b[1].length - a[1].length).map(([a, ls]) => {
        const f=ls.filter(l=>l.flags>0).length,w=ls.filter(l=>l.period==="week").length,n=pending(ls);
        const tag=n?`预审待核 ${n} 项`:f?"有规则提示":"无规则提示";
        return {k:a,title:`${a} ${ls.length} 份`,tag,tone:f||n?"orange":"",
          text:[w?`其中周确认 ${w} 份`:"均为日报",f?`${f} 份有规则提示`:"",n?`逐项核对 ${n} 条预审意见`:""].filter(Boolean).join("，")};
      });
      const lead=`${this.more?"已加载":"共"}${its.length} 份${st}日志（周确认 ${wk} · 每日 ${its.length-wk}）`+
        (risk("high")||risk("medium")?`，高风险 ${risk("high")} 份、中风险 ${risk("medium")} 份`:"")+
        (flagged?`，${flagged} 份有规则提示`:"")+(pending(its)?`，${pending(its)} 条预审意见待核`:"")+"。";
      return { lead, keys, groups };
    },
    emptyReason() {
      if (this.filtered) return "已加载的记录中没有符合条件的日志。";
      if (this.status && !(this.status === "submitted" && !isTech())) return "这个状态下没有日志。";
      if (isTech()) return "还没有日志。随手记会在每晚 20:00 自动整理成日志，不用另外填写。";
      return this.status === "submitted" ? "没有待审核的分包日志。" : "分包单位还没有提交日志。";
    },
    emptyAction() {
      if (this.filtered) return { label: "清除筛选", fn: this.clearLogs };
      if (this.status) return { label: "看全部日志", fn: () => this.setStatus("") };
      return isTech() ? { label: "记一条随手记", route: "home", focus: "note" } : null;
    },
    tabs() { return !isTech() ? [["", "全部"], ["submitted", "待审核"], ["approved", "已审核"], ["returned", "已退回"]] : [["", "全部"], ["draft", "草稿"], ["submitted", "待审核"], ["returned", "退回"]]; } },
  created() {
    const m = store.route.params.month;
    if (roleOf() === "eng_sup" && /^\d{4}-\d{2}$/.test(m || "")) { this.month = m; this.archive = true; }
    this.status = isTech() || this.archive ? "" : "submitted";
  },
  mounted() { this.load(false, true); },
  methods: { isLocalUser() { return isLocalUser(); }, go, isTech, pct, logDateText, logSummaryText, logMinutesText,
    notifyList(id) { this.changed={id}; },
    setStatus(s) { this.status = s; this.archive = false; this.searchLogs(); },
    clearLogs() { this.term = this.month = this.period = ""; this.archive = false; this.searchLogs(); },
    searchLogs() { this.query = this.term; this.load(); },
    async load(append = false, first = false) {
      const seq = ++this.seq;
      if(append!==true)this.changed=null;
      this.err = null; this.loadingMore = append === true;
      if (!this.loadingMore) { this.loaded = false; this.rows = []; this.more = false; }
      try {
        const params = new URLSearchParams({status:this.status, q:this.query, period:this.period, offset:this.rows.length});
        if (this.month) params.set("month", this.month);
        if (this.archive) { params.set("archived","true"); params.set("mode","all"); }
        let rows = await GET("/api/logs?" + params);
        if (seq !== this.seq) return;
        if (first && this.status === "submitted" && !this.filtered && !rows.length) {
          rows = await GET("/api/logs?status=");
          if (seq !== this.seq) return;
          if (rows.length) this.status = "";
        }
        const known = new Set(this.rows.map(x => x.id));
        this.rows = this.rows.concat(rows.filter(x => !known.has(x.id)));
        this.more = rows.length === 300; this.loaded = true;
      } catch (e) { if (seq === this.seq) { if (this.loadingMore) toast(errText(e), true); else this.err = e; } }
      finally { if (seq === this.seq) this.loadingMore = false; }
    } },
};

// ---------------------------------------------------------------------------- 预警
// 浮时统一写整数日历天（U-16、S-4）：只改显示，不改计算口径
function fmtDays(v) {
  if (v === null || v === undefined || v === "" || Number.isNaN(Number(v))) return "—";
  return Math.round(Number(v)) + " 天";
}
// 措施期限（U-15①②）：AI 留下的占位符（“N天内”）、空着的、或早于判定日的期限都不可用，界面写“期限待定”并标红
function measureDueBad(due, asOf) {
  const t = String(due || "").trim();
  if (!t || /[NnXx]\s*(天|日|个工作日)/.test(t)) return true;
  const ds = t.match(/\d{4}-\d{2}-\d{2}/g) || [];
  return !!asOf && ds.some((d) => d < asOf);
}
// 误报 / 处置关闭的常用原因（S-7）：卡内就地点选，可再补充说明，不弹浏览器原生输入框
const FB_REASONS = {
  false_alarm: ["现场实际已完成，进度未及时上报", "作业已调整或取消", "P6 计划逻辑有误", "判定所用的 P6 数据已过时"],
  closed: ["已组织赶工", "已调整计划并报批", "已落实人员和机械"],
};

// 预警原因分析正文的容器（一屏化 10-10）：详情页（full）电脑端放进固定高度面板内滚动，手机收成“原因、影响与措施”一行、点开抽屉看全文；
// 列表里的卡片（非 full）电脑端原样展开、手机同样收进抽屉。只改排布，不改内容。
const AcFold = {
  props: { full: Boolean },
  template: `<div v-if="!full && !narrow"><slot></slot></div><div v-else-if="!narrow" class="rp-ac-fit" v-fit="120"><slot></slot></div>
    <div v-else class="rp-ac-fold"><button type="button" class="zb-link" @click="open = true">原因、影响与措施<ic n="chevron"></ic></button>
      <zb-drawer v-if="open" title="原因分析" @close="open = false"><slot></slot></zb-drawer></div>`,
  data: () => ({ narrow: window.innerWidth < 861, open: false }),
  mounted() { this.onR = () => { this.narrow = window.innerWidth < 861; }; window.addEventListener("resize", this.onR); },
  unmounted() { window.removeEventListener("resize", this.onR); },
};

// 分部分项（RJ 10-11）：WBS 路径“施工 / 桥梁工程 / … / 上部结构” → 分部（一级工程）与分项（末级 WBS），跳过“施工”这类通用层；
// 计划体检、工效与预警、开工条件的清单都按分部分组，样式沿用预测页“里程碑节点偏差情况”
// 操作移到页签行（RJ 10-11）：页面在“现场圈 / 质量控制 …”这类页签下时，把页头操作按钮挪进页签行右端，不再空占一行（宽屏才挪）
function zbHubOn() { return window.innerWidth >= 900 && !!document.querySelector(".hubbar .hub-slot"); }
function zbWbs(p) { const s = String(p || "").split(" / ").map((x) => x.trim()).filter((x) => x && x !== "施工"); return { l1: s[0] || "未分 WBS", leaf: s.length > 1 ? s[s.length - 1] : "" }; }
function zbByWbs(items, pathOf) {
  const m = new Map();
  for (const x of items) { const k = zbWbs(pathOf(x)).l1; if (!m.has(k)) m.set(k, { name: k, items: [] }); m.get(k).items.push(x); }
  return [...m.values()].sort((a, b) => b.items.length - a.items.length);
}
// 权限随登录来源变化。旧会话缓存没有来源时，只开放查阅，服务端逐次校验。
function warningAccess() {
  return store.me?.warning_access || { writable:false, real:false, message:"未取得预警权限，请刷新后重试。" };
}

function warningReceipt(n) {
  if (n.settled_at) return "自动收起";
  if (n.receipt_pending) return "签收待核";
  return n.read_at ? "已读" : "未读";
}

const AlertCard = {
  components: { LevelChip, AcFold },
  // full：详情页用，页头多写 P6 数据日期（AC-3.6）。声明为布尔，<alert-card full> 的无值写法才是 true（Vue 3 未声明类型时传入的是空字符串）
  props: { a: Object, full: Boolean },
  emits: ["changed"],
  template: `<div :class="['zb-card', 'alert-card', 'rp-ac', a.level]">
  <div class="row between wrap"><div class="row wrap"><level-chip :level="a.level"></level-chip><span class="chip">{{ a.rule_name }}</span>
    <span :class="['chip', a.status === 'open' ? 'orange' : a.status === 'confirmed' ? 'blue' : '']">{{ ALERT_STATUS[a.status] }}</span>
    <span class="chip" v-if="a.replay" title="由历史/反推 P6 计划回放产生，不计入预警命中率与应用成效">回放</span></div>
    <span class="tiny muted">判定日 {{ a.as_of }}<template v-if="full"> · {{ p6Date ? 'P6 数据日期 ' + p6Date : 'P6 数据日期未知' }}</template></span></div>
  <h3 class="rp-ac-t" @click="go('alert', {id: a.id})">{{ a.title }}</h3>
  <div class="rp-ac-m small">
    <div><div class="muted tiny">计划应完成<help-tip text="按 P6 计划，到判定日这项作业应完成的百分比。"></help-tip></div><b>{{ fmtN(f.planned_pct) }}%</b></div>
    <div><div class="muted tiny">实际<template v-if="f.actual_source">（{{ f.actual_source }}）</template><help-tip text="括号里是实际进度的来源：日报确认的完成量，或 P6 数据日期时的完成%。与“计划应完成”之差就是落后的进度。"></help-tip></div><b>{{ fmtN(f.actual_pct) }}%</b></div>
    <div><div class="muted tiny">滞后 / 总浮时<help-tip text="滞后：按实际进度折算，比计划晚了多少天（挣值法）。总浮时：这项作业可以推迟而不影响完工的天数。滞后超过总浮时就会拖总工期，判为红色。"></help-tip></div><b>{{ fmtN(f.slip_days) }} 天 / {{ fmtDays(f.total_float_d) }}</b></div>
    <div><div class="muted tiny">预测完成<help-tip text="按目前推进速度推算的完成日期；后面的“计划”是 P6 计划完成日期。"></help-tip></div><b>{{ f.forecast_finish || '—' }}</b> <span class="tiny muted" v-if="f.early_finish">计划 {{ f.early_finish }}</span></div>
  </div>
  <div class="lvl-bar mt"><i :style="{width: Math.min(100, f.planned_pct || 0) + '%', background: '#cdd9e6'}"></i>
    <i :style="{width: Math.min(100, f.actual_pct || 0) + '%', background: a.level === 'red' ? 'var(--red)' : a.level === 'orange' ? 'var(--orange)' : '#d6b300'}"></i></div>
  <div class="small mt" v-if="f.milestones && f.milestones.length">下游关联（延期待核）<span v-for="m in f.milestones" :key="m.code" class="chip" style="margin-right:4px">{{ m.name }} {{ m.planned }}</span></div>
  <div v-for="m in f.node_impacts" class="small mt"><b>{{m.name}}</b> · 目标 {{m.target}} · 按交接间隔推算 {{m.projected}} · {{m.predicted?'存在超期风险':'尚有余量'}}
    <p class="small" v-if="m.simulation?.differs"><b>预测有分歧</b> · 工期模拟 P50 {{m.simulation.p50}}，按期概率估计 {{m.simulation.probability || '未知'}}。交接推算沿紧前作业传递滞后，模拟按剩余工期抽样。请先核实现场进度、剩余工期和交接约束，再决定是否赶工。</p></div>
  <div class="small mt" v-if="a.import_id">批次 #{{a.import_id}} <span v-if="a.archived"> · 旧版只读</span> · 首次记录 {{a.first_detected?.slice(0,19).replace('T',' ')}} <a v-if="!full" class="zb-link" @click="go('alert',{id:a.id})">核对通知与反馈</a></div>
  <section class="pm-choice" v-if="full && (a.pending_decision || a.last_decision)">
    <div class="small" v-if="a.last_decision">{{ a.last_decision.current ? '经理已决定' : '历史决定 · 非本轮' }}{{a.last_decision.readonly?'（只读）':''}} · {{a.last_decision.decision==='adopt'?'采纳赶工方案':'暂不处理'}} · {{fmtDT(a.last_decision.decided_at)}} {{a.last_decision.note}}</div>
    <template v-if="a.pending_decision">
      <b>经理决定</b>
      <p class="small">{{a.plan_summary}}</p>
      <div class="row wrap"><button type="button" class="btn sm primary" @click="go('progress',{tab:'forecast'})">核对预测与赶工</button>
        <button type="button" class="btn sm" :disabled="sending" v-for="q in access.writable ? a.pending_decision : []" :key="q.label" @click="recordDecision(q)">{{q.label}}</button></div>
    </template>
    <div v-if="decisionError" role="alert">{{decisionError}} <button class="zb-link" @click="$emit('changed')">刷新原单</button></div>
  </section>
  <zb-clamp class="small mt" v-if="f.risk_signals" :lines="2" title="日报风险信号">日报风险信号：<span v-for="r in f.risk_signals" :key="r.log_id + r.desc"><a @click.stop="go('log', {id: r.log_id})">{{ logRef('L' + r.log_id) }}</a> {{ r.type }}：{{ r.desc }}；</span></zb-clamp>
  <div class="ai-box mt" v-if="a.explanation">
    <div class="hd">原因分析<template v-if="a.explanation_as_of"> · 基于 {{ a.explanation_as_of }} 判定</template><span class="chip orange" v-if="a.explanation_stale" style="margin-left:6px">基于旧判定</span><help-tip v-if="a.explanation_stale" label="基于旧判定" :text="'分析之后判定已更新（当前判定日 ' + a.as_of + '：' + a.title + '），以下分析基于旧判定，请' + (access.writable && can('progress_ops') ? '点“重新分析”' : '等待工程主管重新分析') + '。'"></help-tip></div>
    <div :class="a.explanation_stale ? 'muted' : ''"><b>{{ ex.judgement }}</b></div>
    <ac-fold :full="full">
    <div class="small mt" v-for="(c, i) in ex.causes" :key="i">原因{{ i + 1 }}<template v-if="c.type">（{{ c.type }}）</template>：{{ c.cause }}
      <a v-for="e in c.evidence" :key="e" class="src" @click="/^L\d+$/.test(e) && go('log', {id: e.slice(1)})">{{ logRef(e) }}</a></div>
    <div class="small mt" v-if="ex.impact">影响：{{ ex.impact }}</div>
    <div class="small mt" v-for="(m, i) in ex.measures" :key="'m' + i">措施{{ i + 1 }}：{{ m.action }} <span class="muted" v-if="m.owner || m.due">（{{ m.owner }}，<b v-if="measureDueBad(m.due, a.as_of)" style="color:var(--red)" title="AI 给的期限不可用（占位符或早于判定日），请人工确定">期限待定</b><template v-else>{{ m.due }}</template>）</span></div>
    <div class="tiny muted mt" v-if="ex.data_gaps.length">信息缺口：{{ ex.data_gaps.join('；') }}</div></ac-fold>
  </div>
  <div class="small mt muted" v-if="a.feedback_note && (a.archived || !access.writable || !can('progress_ops'))">反馈：{{ a.feedback_note }}</div>
  <div class="zb-btns rp-ac-act mt" v-if="!a.archived && access.writable && can('progress_ops')">
    <button class="btn sm" :disabled="busy || sending" @click="explain">{{ busy ? '分析中…' : (a.explanation ? '重新分析' : '分析原因') }}</button>
    <template v-if="a.status === 'open'"><button class="btn sm primary" :disabled="sending||busy" @click="fb('confirmed')">确认属实</button>
      <button :class="['btn', 'sm', {primary: ask === 'false_alarm'}]" :disabled="sending||busy" :aria-expanded="ask==='false_alarm'" @click="openAsk('false_alarm')">误报</button></template><template v-if="['open','confirmed'].includes(a.status)"><button :class="['btn', 'sm', {primary: ask === 'closed'}]" :disabled="sending||busy" :aria-expanded="ask==='closed'" @click="openAsk('closed')">处置关闭</button></template>
    <button class="btn sm" v-if="full && a.status==='false_alarm'" :disabled="sending||busy" @click="correctFalseAlarm">更正为属实</button>
    <span class="small muted rp-ac-fb" v-if="a.feedback_note">反馈：{{ a.feedback_note }}</span>
  </div>
  <div class="mt alert-note" v-if="access.writable && ask && (a.status === 'open' || (a.status==='confirmed' && ask==='closed'))" :inert="sending || null">
    <div class="small"><b>{{ ask === 'false_alarm' ? '误报原因（必填）' : '处置说明（可空）' }}</b> <span class="tiny muted">点选常用原因，或在下面补充</span></div>
    <div class="row wrap mt"><button type="button" v-for="r in FB_REASONS[ask]" :key="r" class="btn sm" :aria-pressed="note.split('；').includes(r)" @click="toggleReason(r)"><ic v-if="note.split('；').includes(r)" n="check"></ic>{{ r }}</button></div>
    <textarea class="in mt" rows="3" ref="reason" :aria-label="ask==='false_alarm'?'误报原因':'处置说明'" v-model="note" @input="fbErr=''" :placeholder="ask === 'false_alarm' ? '为什么是误报' : '采取了什么处置（可空）'"></textarea>
    <div v-if="fbErr" class="banner warn" role="alert">{{fbErr}}</div>
    <div class="row mt"><div class="grow"></div><button class="btn sm" @click="openAsk('')">取消</button>
      <button class="btn sm primary" :disabled="sending || (ask === 'false_alarm' && !note.trim())" @click="fb(ask)">{{ sending ? '提交中…' : '提交' }}</button></div></div></div>`,
  data: () => ({ busy: false, ask: "", note: "", fbErr:"", decisionError:"", sending: false, ALERT_STATUS, FB_REASONS }),
  computed: {
    access: warningAccess,
    f() { const d = this.a.detail || {}; return d.planned_pct == null && d.plan_pct != null ? { ...d, planned_pct: d.plan_pct } : d; },   // 兼容导入/仿真数据的旧字段名
    // 原因分析统一成当前格式：导入/仿真数据可能是 summary/causes(字符串)/actions，缺的栏位按空处理，不让整页报错
    ex() {
      const e = this.a.explanation || {};
      return { judgement: e.judgement || e.summary || "", impact: e.impact || "",
               causes: (e.causes || []).map((c) => (typeof c === "string" ? { cause: c, evidence: [] } : { ...c, evidence: c.evidence || [] })),
               measures: e.measures || (e.actions || []).map((x) => (typeof x === "string" ? { action: x } : x)), data_gaps: e.data_gaps || [] };
    },
    // AC-3.6：预警所依据的 P6 数据日期；老预警取不到时为空，界面写“P6 数据日期未知”，不补默认值
    p6Date() { return this.a.p6_data_date || (this.a.explanation || {}).p6_data_date || ""; },
  },
  methods: {
    go, can, fmtN, fmtDT, fmtDays, measureDueBad,
    async correctFalseAlarm() {
      if(this.sending||this.busy)return;
      const {id,revision,title,feedback_note}=this.a;
      this.sending=true;
      try {
        await decideAt({title:"更正为属实",subject:title,help:"原误报依据为「"+feedback_note+"」。保留首判，按新依据重新研判。",label:"更正依据",ok:"确认更正",required:true,
          save:async note=>{await POST("/api/alerts/"+id+"/feedback",{status:"confirmed",note,revision});this.$emit("changed");}});
      } finally { this.sending=false; }
    },
    async recordDecision(q) {
      if(this.sending)return;
      this.sending=true;this.decisionError="";
      try {
        const note=await decideAt({title:q.label,subject:this.a.title,help:q.confirm,label:"决定依据",ok:"确认记录"});
        if(note===null)return;
        await POST(q.api.url,{...q.api.body,note});
        this.$emit("changed");toast(q.done);
      } catch(e){this.decisionError=e.message;}
      finally{this.sending=false;}
    },
    // 日志引用（U-15⑤）：不露 L342 这类内部编号，写成“日志 09-17 钱志远”；查不到日期时只写“日志”；非日志引用原样
    logRef(e) {
      const m = /^L(\d+)$/.exec(String(e || ""));
      if (!m) return e;
      const id = Number(m[1]);
      const l = ((this.a && this.a.logs) || []).find((x) => Number(x.log_id) === id);
      if (l) return `日志 ${String(l.date || "").slice(5)}${l.author ? " " + l.author : ""}`;
      const r = ((this.f && this.f.risk_signals) || []).find((x) => Number(x.log_id) === id);
      return r && r.date ? `日志 ${String(r.date).slice(5)}` : "日志";
    },
    async explain() { this.busy = true; try { this.$emit("changed", await POST(`/api/alerts/${this.a.id}/explain`)); } catch (e) { toast(e.message, true); } finally { this.busy = false; } },
    toggleReason(r){
      const reasons=this.note.split("；").filter(Boolean),i=reasons.indexOf(r);
      if(i<0)reasons.push(r);else reasons.splice(i,1);
      this.note=reasons.join("；");this.fbErr="";
    },
    async leaveFeedback(){
      if(this.sending || this.busy)return false;
      if(!this.note.trim())return true;
      const ok=await decideAt({title:"放弃未提交的反馈？",subject:this.note,help:"取消可回到预警继续填写。",ok:"放弃反馈",confirmOnly:true});
      return ok!==null;
    },
    async openAsk(status){
      if(this.ask===status || !await this.leaveFeedback())return;
      this.ask=status;this.note="";this.fbErr="";
      this.$nextTick(()=>this.$refs.reason?.closest(".alert-note")?.scrollIntoView({block:"nearest"}));
    },
    async fb(status) {
      if(this.sending || this.busy || (status==="confirmed" && !await this.leaveFeedback()))return;
      this.fbErr="";
      const note = status === "confirmed" ? "" : String(this.note || "").trim();
      if (status === "false_alarm" && !note) { toast("请写明误报原因", true); return; }
      this.sending = true;
      try { this.$emit("changed", await POST(`/api/alerts/${this.a.id}/feedback`, { status, note, revision:this.a.revision })); this.ask = ""; this.note = ""; toast("已记录"); }
      catch (e) { if(status==="confirmed")toast(e.message,true);else this.fbErr=e.message; } finally { this.sending = false; }
    },
  },
};

// 预警小结（2026-10-08 用户确认做样板）：列表顶部先给结论再给明细。
// - 只按已有字段归并（判定规则、颜色、滞后天数、总浮时、是否影响里程碑），数字全部取自本页预警，不调用 AI、不另算口径；
// - “需要拍板”= 红色、影响里程碑、或滞后已超过总浮时（与判定规则“滞后超过浮时为红色”同一口径），逐条列出；其余同规则同颜色的合成一句话；
// - 批量操作就是对每一条调用原来的 /api/alerts/{id}/feedback（确认属实 / 误报须选原因），不新增接口、不改状态语义。
const alertNum = (v) => (v === null || v === undefined || v === "" ? null : Number(v));
function alertIsKey(a) {
  const f = a.detail || {}, s = alertNum(f.slip_days), fl = alertNum(f.total_float_d);
  return a.level === "red" || (f.milestones && f.milestones.length > 0) || (s !== null && fl !== null && s > fl);
}
const AlertDigest = {
  props: { items: Array, status: String },
  components: { LevelChip, DigestHead },
  emits: ["changed", "only"],
  template: `<section class="ad" v-if="items.length">
    <digest-head kind="alerts" title="预警小结" :facts="facts" :fallback="lead"><template #tools>
      <button v-if="key.length && rest.length" :class="['btn', 'sm', only ? 'primary' : '']" @click="only = !only; $emit('only', only)">{{ only ? '显示全部' : '只看需拍板的 ' + key.length + ' 项' }}</button></template></digest-head>
    <div class="ad-key" v-if="key.length"><div class="ad-sub"><i class="dot red"></i>需要拍板 · {{ key.length }} 项<small>红色、影响里程碑或滞后已超过总浮时</small></div>
      <a v-for="a in key" :key="a.id" class="ad-k" @click="go('alert', {id: a.id})"><level-chip :level="a.level"></level-chip><span class="grow">{{ a.title }} <span class="chip" v-if="a.replay">回放</span></span><small>{{ why(a) }}</small><ic n="chevron"></ic></a></div>
    <div class="ad-grp" v-for="g in groups" :key="g.k"><div class="ad-gt"><level-chip :level="g.level"></level-chip><b>{{ g.items.length }} 项“{{ g.rule }}”</b><span>{{ g.text }}</span></div>
      <div class="ad-acts" v-if="canAct && g.open.length"><button class="btn sm primary" :disabled="!!busy" @click="batch(g, 'confirmed')">{{ busy === g.k + 'confirmed' ? '提交中…' : '这 ' + g.open.length + ' 项确认属实' }}</button>
        <button :class="['btn', 'sm', ask === g.k ? 'primary' : '']" :disabled="!!busy" @click="ask = ask === g.k ? '' : g.k; note = ''">标为误报</button>
        <span class="tiny muted">逐条提交，和在单条预警上操作一样留痕</span></div>
      <div class="ad-ask" v-if="ask === g.k"><span class="tiny"><b>误报原因（必选）</b></span><span v-for="r in reasons" :key="r" :class="['chip', note === r ? 'blue' : '']" @click="note = r">{{ r }}</span>
        <button class="btn sm primary" :disabled="!note || !!busy" @click="batch(g, 'false_alarm')">{{ busy ? '提交中…' : '提交 ' + g.open.length + ' 项' }}</button></div></div></section>`,
  data: () => ({ only: false, busy: "", ask: "", note: "" }),
  computed: {
    canAct() { return can("progress_ops") && warningAccess().writable; },
    reasons() { return FB_REASONS.false_alarm; },
    key() { return this.items.filter(alertIsKey); },
    rest() { return this.items.filter((a) => !alertIsKey(a)); },
    groups() {
      const by = {};
      for (const a of this.rest) { const k = a.rule + "|" + a.level; (by[k] = by[k] || { k, rule: a.rule_name, level: a.level, items: [] }).items.push(a); }
      const order = { red: 0, orange: 1, yellow: 2 };
      return Object.values(by).sort((x, y) => (order[x.level] ?? 3) - (order[y.level] ?? 3) || y.items.length - x.items.length).map((g) => {
        const codes = g.items.map((a) => a.activity_short || a.activity_code), slips = g.items.map((a) => alertNum((a.detail || {}).slip_days)).filter((v) => v !== null),
          floats = g.items.map((a) => alertNum((a.detail || {}).total_float_d)).filter((v) => v !== null);
        const parts = [codes.slice(0, 3).join("、") + (codes.length > 3 ? " 等" : "")];
        if (slips.length) { const lo = Math.round(Math.min(...slips)), hi = Math.round(Math.max(...slips)); if (hi > 0) parts.push(lo === hi ? `滞后 ${hi} 天` : `滞后 ${lo}–${hi} 天`); }
        if (floats.length === g.items.length && floats.length) parts.push(`总浮时最少还有 ${Math.round(Math.min(...floats))} 天`);
        return { ...g, text: parts.join("，"), open: g.items.filter((a) => a.status === "open") };
      });
    },
    // 交给进度智能体写判断的只有这些系统已算好的内容（AI 小结的数字白名单也取自这里）
    facts() { return { lead: this.lead, key: this.key.map((a) => a.title + "：" + this.why(a)), groups: this.groups.map((g) => `${g.items.length} 项“${g.rule}”（${({ red: "红色", orange: "橙色", yellow: "黄色" })[g.level] || ""}）：${g.text}`) }; },
    lead() {
      const n = (lv) => this.items.filter((a) => a.level === lv).length, st = { open: "待处理", confirmed: "已确认", false_alarm: "误报", closed: "已关闭" }[this.status] || "";
      const bits = [["red", "红"], ["orange", "橙"], ["yellow", "黄"]].filter(([lv]) => n(lv)).map(([lv, t]) => `${t} ${n(lv)}`);
      const head = `共 ${this.items.length} 项${st}预警（${bits.join(" · ")}）`;
      if (!this.key.length) return head + "，都没有影响里程碑，滞后也都在总浮时以内，可以按下面的分组一次处理。";
      return head + `，其中 ${this.key.length} 项需要拍板，其余 ${this.rest.length} 项归成 ${this.groups.length} 组。`;
    },
  },
  methods: {
    go,
    why(a) {
      const f = a.detail || {}, s = alertNum(f.slip_days), fl = alertNum(f.total_float_d), out = [];
      if (f.milestones && f.milestones.length) out.push("影响 " + f.milestones.map((m) => m.name).join("、"));
      if (s !== null && fl !== null && s > fl) out.push(`滞后 ${Math.round(s)} 天，超过浮时 ${Math.round(fl)} 天`);
      else if (a.level === "red") out.push("红色预警");
      return out.join("；");
    },
    async batch(g, status) {
      const note = status === "false_alarm" ? this.note : "";
      if (status === "false_alarm" && !note) return;
      this.busy = g.k + status; let ok = 0;
      try { for (const a of g.open) { this.$emit("changed", await POST(`/api/alerts/${a.id}/feedback`, { status, note, revision:a.revision })); ok++; } toast(`已提交 ${ok} 项`); this.ask = ""; this.note = ""; }
      catch (e) { toast((ok ? `已提交 ${ok} 项，` : "") + e.message, true); } finally { this.busy = ""; }
    },
  },
};

// 判定快照与通知、反馈、实际结果分栏，历史回测不得推断曾发送。
const WarningBook = {
  props: ["history"],
  template: `<button v-if="history || visible" class="zb-link witness-open" type="button" @click="load">{{history?'逐条复算':'节点核验'}}<ic n="chevron"></ic></button>
  <zb-drawer v-if="opened" :wide="true" :title="history?'历史回测 · 首次事前判定':'在线前瞻 · 节点核验'" @close="opened=false">
    <div class="warn-book">
    <p v-if="!history && access.message" class="banner warn">{{access.message}}</p>
    <p v-if="err" role="alert" class="banner warn">{{err}}</p>
    <div v-if="data">
      <p class="small">{{history?'首期目标仅作对照，未核批准文件及实际送达。':data.simulation?'仿真项目，仅用于核对流程。真实履约待核。':'需事先登记目标，后续用独立完工依据核实。'}}</p>
      <div v-if="!history && data.current" class="small mt">现行批次 #{{data.current}} · 数据日期 {{data.data_date}}
        <details v-if="eng && access.writable && !data.registered"><summary class="zb-link">登记已批准的目标版本</summary>
        <p>本批次目标完成日及现行阈值将用于今后的判定。先前预警保留原依据。</p>
        <div class="row wrap"><input class="in" maxlength="100" v-model.trim="refNo" aria-label="目标批准文件编号" placeholder="目标批准文件编号"><button type="button" class="btn primary sm" :disabled="busy||!refNo" @click="freeze">登记本版</button></div></details>
        <span v-if="data.registered"> · 已登记目标</span></div>
      <div class="seg mt"><button type="button" v-for="k in ['node','activity']" :key="k" :class="{on:kind===k}" @click="kind=k">{{k==='node'?'节点':'作业'}}</button></div>
      <div class="row wrap mt"><span class="grow"><b>已判定 {{s.samples}} 项</b> · 待核 {{s.unknown}} 项</span>
        <a v-if="eng && !history" class="zb-link small" href="/api/warnings/export.csv" download>导出核验底表</a></div>
      <div class="small muted" v-if="!history && s.interventions && s.unknown">待核中 · 已登记执行 {{s.interventions.executed}} · 经理采纳 {{s.interventions.adopted}} · 人工登记干预 {{s.interventions.manual}} · 归因不明 {{s.interventions.uncertain}}</div>
      <div class="row wrap small mt"><span>命中 {{s.tp}}</span><span>误报 {{s.fp}}</span><span>漏报 {{s.fn}}</span><span>正确未报 {{s.tn}}</span></div>
      <div class="small mt">命中率 {{rate(s.precision)}} · 召回率 {{rate(s.recall)}} · 总体判对 {{rate(s.accuracy)}}</div>
      <details class="tiny muted mt"><summary>判定依据与提前量</summary>同一目标版本只取首次有效红色预警，未报取首个可判对照。作业看滞后与浮时，节点按零时距完成至开始关系逐段扣除等待天数，汇合取最大值。按自然日条件推算，需核实日历、资源及约束。提前量从首次判定算至目标日。分母少于 5 项只列分数。<span v-if="!history">按首判时的作业、节点路径和目标版本核对干预。单纯签收不计执行。执行、已采纳、核实有干预或时序不明的样本单列在待核中，均不进入分母。</span></details>
      <div v-if="!items.length" class="zb-empty">尚无可核验样本。</div>
      <zb-paged v-else :key="kind" :items="items" :size="8" :m-size="4" unit="项" :fit="false"><template #default="{item:r}">
        <details class="readrow mt" :key="key(r)" style="display:block;overflow-wrap:anywhere;line-height:1.75">
          <summary style="cursor:pointer"><b>{{r.name}}</b> · {{label(r)}}<div class="tiny muted">{{r.judge}} · {{r.predicted==null?'无法判定':r.predicted?'事前预警':'未触发'}} · {{r.reason||('提前量 '+(r.lead==null?'—':r.lead+' 天'))}}</div></summary>
          <div class="small">目标 {{r.target||'待核'}} · 推算 {{r.projected||'—'}} · 实际 {{r.actual_finish||'待核'}}</div>
          <div class="small">依据 {{r.reference || (history?'首期对照':'未登记')}} · {{r.code}} · {{r.import_id?'批次 #'+r.import_id:r.version}} · {{r.observations.length}} 次观察</div>
          <div class="small" v-if="kind==='node' && r.links?.length">控制链 {{r.path.join(' → ')}}<div v-for="e in r.links">{{e.pred}} → {{e.succ}}，等待 {{e.gap}} 天，净传递 {{e.net}} 天</div></div>
          <div class="small" v-if="kind==='activity'">基准 {{r.base_pct??'—'}}% · 实际 {{r.pct??'—'}}% · 滞后 {{r.slip??'—'}} 天 · 浮时 {{r.float_days??'—'}} 天</div>
          <a class="zb-link small" v-if="!history && (eng || manager)" @click="go('progress',{tab:'plan',import_id:r.import_id,code:r.code})">查看该批横道图</a>
          <div class="small" v-for="a in r.evidence"><a class="zb-link" @click="go('alert',{id:a.id})">预警 #{{a.id}} · {{ALERT_STATUS[a.status]}}</a> · {{a.feedback_note||'未填写说明'}}
            <div v-for="n in a.notifications" class="tiny muted">{{roleName(n.role)}} · {{n.created_at.slice(0,19).replace('T',' ')}} · {{warningReceipt(n)}} · {{channel(n.channels_json)}}</div>
            <div v-if="!a.notifications.length">未取得送达记录</div>
            <div v-for="d in a.decisions" class="tiny">经理决定 · {{d.decision==='adopt'?'采纳赶工方案':'暂不处理'}} · {{d.decided_at.slice(0,10)}} {{d.note}}</div></div>
          <div class="small mt" v-for="e in r.interventions">
            <b>{{e.source==='execute'?'执行记录':'经理采纳'}} · {{e.code}}</b> · 批次 #{{e.batch}} ·
            <span v-if="'actual_day' in e">实到 {{e.actual_day || '待核'}} · 登记 </span>{{e.at?.slice(0,19).replace('T',' ') || '时间待核'}}
            <div v-if="e.case">例会 #{{e.meeting}} · 行动项 #{{e.item}} ·
              <button v-if="eng || manager" class="zb-link" type="button" @click="go('agents',{tab:'ask',ledger:String(e.case)})">查复盘 #{{e.case}}</button>
              <span v-else>复盘 #{{e.case}}</span>
              <div v-for="f in e.feedback" class="tiny muted">E{{f.id}} · {{f.day}} · {{f.kind==='effective'?'现场核实有效':'现场未达预期'}}{{f.revoked?'（已撤回）':''}}</div>
            </div>
            <div v-else>预警 #{{e.alert}} · 决定 #{{e.decision}}</div>
            <div v-if="e.issue">{{e.issue}}</div>
          </div>
          <div v-if="r.intervention && r.intervention!=='none'" class="small muted">保留首判和原核验记录，本项不计入命中率、召回率及总体判对比例。</div>
          <details class="tiny muted"><summary>判定快照与原始数值</summary><pre style="white-space:pre-wrap;word-break:break-word">{{JSON.stringify(r.observations,null,2)}}</pre></details>
          <div v-if="r.review" class="small">核验依据 {{r.review.reference}} · 批次 #{{r.review.outcome_import}} · {{r.review.created_at.slice(0,10)}}</div>
          <p v-if="r.source_issue" class="banner warn">{{r.source_issue}}。旧批次只保留原件。请由工程主管重新导入计划原件，核对并登记新的批准目标编号后再判定。</p>
          <div v-else-if="eng && access.writable && !r.review && r.target_id && !history" class="row wrap mt">
            <select class="in" v-model="r.action" aria-label="核验情况"><option disabled value="">登记核验情况</option>
              <option v-if="r.can_verify" value="verified">已核对独立完工原件</option><option value="intervention">措施干预</option><option value="changed">批准变更</option><option value="invalid">证据无效</option></select>
            <input class="in" v-model.trim="r.proof" aria-label="核验依据编号" maxlength="160" placeholder="核验依据编号"><button class="btn sm" type="button" :disabled="busy||!r.action||!r.proof" @click="review(r)">保存核验</button></div>
        </details></template></zb-paged>
    </div>
    <div v-else-if="!err">正在读取判定记录…</div>
    </div>
  </zb-drawer>`,
  data:()=>({data:null,kind:"node",busy:false,opened:false,err:"",refNo:"",ALERT_STATUS}),
  computed:{
    visible:()=>["eng_sup","manager","leader"].includes(roleOf()),
    access: warningAccess,
    eng:()=>roleOf()==="eng_sup",
    manager:()=>roleOf()==="manager",
    s(){return this.data.summary[this.kind]},
    items(){return this.data.rows.filter(r=>r.kind===this.kind)}
  },
  methods:{
    go, warningReceipt, key:r=>[r.kind,r.code,r.check_id].join("-"),
    channel:j=>Object.entries(JSON.parse(j)).map(([k,v])=>({inapp:"站内",email:"邮件",webhook:"群机器人"}[k])+({sent:k==="inapp"?"已入站":"已提交",skipped:"未发送"}[v]||"失败")).join(" · "),
    roleName:r=>({eng_sup:"工程主管",manager:"项目经理",admin:"管理员",tech:"技术员"}[r]||r),
    rate:r=>!r.n?"不可计算":r.rate==null?r.k+"/"+r.n:(r.rate*100).toFixed(1)+"%",
    label:r=>({executed:"已执行 · 待核",adopted:"已采纳 · 待核",manual:"有干预 · 待核",uncertain:"归因待核"}[r.intervention])||({TP:"命中",TN:"正确未报",FP:"误报",FN:"漏报",unknown:"待核"}[r.outcome]),
    async load(){this.opened=true;this.err="";this.data=null;try{const d=this.history||await GET("/api/warnings");this.data={...d,rows:d.rows.map(r=>({...r,action:"",proof:""}))}}catch(e){this.err=e.message}},
    async save(path,payload){if(this.busy || !this.eng || !this.access.writable || this.history)return;this.busy=true;try{await POST("/api/warnings/"+path,payload);this.refNo="";await this.load();toast("已记录")}catch(e){this.err=e.message;toast(e.message,true)}finally{this.busy=false}},
    freeze(){return this.save("target",{import_id:this.data.current,reference:this.refNo})},
    review(r){if(r.source_issue||r.review)return;return this.save("review",{check_id:r.check_id,code:r.code,kind:r.kind,outcome_import:this.data.current,reason:r.action,reference:r.proof})}
  }
};

const Alerts = {
  components: { AlertCard, AlertDigest, ...(typeof WarningBook==="undefined"?{}:{WarningBook}), ...(typeof FieldEfficiency === "undefined" ? {} : { FieldEfficiency }) },
  // 10-10 改版：先给态势（全部预警、红色预警分开写；人员反馈是确认/误报的人工计数，不是模型准确率），再筛选 + 小结 + 明细。
  // 一屏化：电脑端小结（左）与明细（右）并排，各自面板内滚动；明细内部分页（电脑每页 4 条、手机 2 条）。
  template: `<div class="rp-al-page">
  <div class="banner warn" v-if="access.message">{{access.message}}</div>
  <div class="zb-kpis n4 rp-kpis" v-if="all">
    <button type="button" :class="['zb-kpi', {on: status === '' && !lvl}]" @click="lvl = ''; setStatus('')"><span class="zb-kpi-ic"><ic n="alert"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">全部预警</span>
      <b class="zb-kpi-v">{{ all.length }}<small> 项</small></b><span class="zb-kpi-s" :title="allSub">{{ allSub }}</span></span></button>
    <button type="button" :class="['zb-kpi', redN ? 'red' : '', {on: lvl === 'red'}]" @click="setStatus('confirmed', 'red')"><span class="zb-kpi-ic"><ic n="octagon"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">红色预警</span>
      <b class="zb-kpi-v">{{ redN }}<small> 项</small></b><span class="zb-kpi-s">{{ (redN ? '已确认未关闭' : '没有已确认未关闭的红色预警') + (redOpen ? ' · 另待确认 ' + redOpen : '') }}</span></span></button>
    <button type="button" :class="['zb-kpi', openN ? 'orange' : 'green', {on: status === 'open' && !lvl}]" @click="lvl = ''; setStatus('open')"><span class="zb-kpi-ic"><ic n="clock"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">待确认</span>
      <b class="zb-kpi-v">{{ openN }}<small> 项</small></b><span class="zb-kpi-s">{{ openN ? '等待确认属实或误报' : '没有待人工反馈的预警' }}</span></span></button>
    <button type="button" :class="['zb-kpi', slow && slow.length ? 'orange' : 'green']" @click="slowOpen = true"><span class="zb-kpi-ic"><ic n="hourglass"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">工效偏低作业<help-tip text="按日志实测推进速度与 P6 原定工期比较；“慢于计划 25%”表示剩余工作要多用约 25% 的时间。来自最近一次预测。"></help-tip></span>
      <b class="zb-kpi-v">{{ slow ? slow.length : '—' }}<small> 项</small></b><span class="zb-kpi-s">{{ slow == null ? '还没有预测' : slow.length ? '实测慢于 P6 原定工效' : '没有工效明显偏低的作业' }}</span></span></button></div>
  <zb-drawer v-if="slowOpen" title="工效偏低作业" @close="slowOpen = false"><div class="readrow" v-for="x in slow || []" :key="x.code"><b><act-name :c="x.code" :n="x.name" :s="x.short_name"></act-name></b> <span class="chip orange">慢于计划 {{ fmtN((x.productivity_factor - 1) * 100) }}%</span> <span class="tiny muted">{{ x.basis }}</span></div>
    <div class="zb-empty" v-if="!slow || !slow.length">{{ slow == null ? '还没有预测，到“预测与赶工”运行预测后显示。' : '没有工效明显偏低的作业。' }}</div></zb-drawer>
  <div class="rp-bar"><div class="seg"><button v-for="s in tabs" :key="s[0]" :class="{on: status === s[0]}" @click="setStatus(s[0])">{{ s[1] }}</button></div>
      <button type="button" class="zb-chip rp-lvl" v-if="lvl" @click="lvl = ''">只看{{ levelLabel }}{{ status === 'confirmed' ? '（已确认未关闭）' : '' }} ×</button>
      <warning-book></warning-book><field-efficiency></field-efficiency>
      <a v-if="seesGaps" class="zb-link field-history" href="#/backtest" title="用多期 P6 更新检验预警命中与漏报">历史回测<ic n="chevron"></ic></a>
      <help-tip label="判定规则">判定规则：挣值法计算滞后天数并与 P6 总浮时比较，滞后超过浮时为红色。<template v-if="isAdmin">阈值在 项目与规则 中调整。</template><template v-if="seesGaps">关键作业连续多日没有日报进度属于“数据缺口”（没报，不是落后），不在此列预警，也不计入预警准确率；旧库里留存的此类历史预警标为“数据缺口（历史）”。</template></help-tip>
      <span class="grow"></span>
      <template v-if="access.writable && can('progress_ops')"><label class="rp-asof"><span class="tiny muted">判定日</span><span class="small">{{asOf}}</span></label><button class="btn primary sm" :disabled="busy" @click="detect">{{ busy ? '判定中…' : '运行判定' }}</button></template></div>
  <load-state class="mb" compact v-if="err || !loaded" :loading="!loaded" :error="err" @retry="load"></load-state>
  <section class="zb-card fc-wbs-l al-list" v-if="loaded && listItems.length"><div class="zb-ch"><ic n="alert"></ic><h2>预警清单</h2><span class="zb-n">{{ listItems.length }}</span><help-tip text="按分部（WBS 一级工程）分组，组内先红后橙黄、再按滞后天数从多到少；名称后的小字是分项（末级 WBS）。进度条是作业实际完成%（浅色刻度为到判定日计划应完成%）；“+N”是挣值法折算的滞后天数。点“详情”核对依据，有权限的岗位可确认属实或标为误报。"></help-tip></div>
    <div class="fc-wbs-b"><template v-for="g in alGroups" :key="g.name">
      <div class="fc-wr g zb-fold" @click="tf(g.name)"><span class="fc-wn"><ic n="chevron" :class="['zb-car', {rot: !fold[g.name]}]"></ic><ic n="folder"></ic><b>{{ g.name }}</b><small>{{ g.items.length }} 项预警<template v-if="g.red"> · 红 {{ g.red }}</template></small></span><span class="al-gh">实际 / 计划应完成</span><span></span><span class="fc-wd"></span></div>
      <div class="fc-wr" v-for="a in (fold[g.name] ? [] : g.items)" :key="a.id"><span class="fc-wn"><i :class="['al-dot', a.level]"></i><span class="act-name" :title="a.title">{{ a.title }}</span><small><b class="neg" v-if="(a.detail || {}).slip_days > 0" :title="'滞后 ' + fmtN(a.detail.slip_days) + ' 天，总浮时 ' + fmtN(a.detail.total_float_d) + ' 天'">+{{ fmtN(a.detail.slip_days) }}</b></small>
          <small class="al-leaf" v-if="zbWbs(a.wbs_path).leaf" :title="a.wbs_path">{{ zbWbs(a.wbs_path).leaf }}</small>
          <span :class="['chip', 'al-st', a.status === 'open' ? 'orange' : a.status === 'confirmed' ? 'blue' : '']">{{ ALERT_STATUS[a.status] }}</span></span>
        <span :class="['fc-wbar', 'alw-bar', a.level]"><i :style="{ width: Math.max(2, Math.min(100, (a.detail || {}).actual_pct || 0)) + '%' }"></i><em v-if="(a.detail || {}).planned_pct != null" :style="{ left: Math.min(100, a.detail.planned_pct) + '%' }"></em></span>
        <span :class="['fc-wp', 'al-p', a.level]">{{ (a.detail || {}).actual_pct == null ? '—' : fmtN(a.detail.actual_pct) + '%' }}<small v-if="(a.detail || {}).planned_pct != null"> / {{ fmtN(a.detail.planned_pct) }}%</small></span>
        <span class="fc-wd"><button type="button" class="zb-link" @click="curAl = a">详情<ic n="chevron"></ic></button></span></div></template></div></section>
  <zb-drawer v-if="curAl" :title="curAl.title" :wide="true" @close="closeAlert"><alert-card ref="alertDetail" :key="curAl.id" :a="curAl" @changed="(x) => { replace(x); curAl = listItems.find((y) => y.id === curAl.id) || null; }"></alert-card></zb-drawer>
  <section class="zb-card" v-if="loaded && !listItems.length"><empty-state compact :reason="lvl ? ('这个分类下没有' + levelLabel + '预警。') : emptyReason" :action="lvl ? {label: '显示全部颜色', fn: () => (lvl = '')} : emptyAction"></empty-state></section></div>`,
  data: () => ({ store, items: [], all: null, lvl: "", status: "open", asOf: "", busy: false, stats: null, loaded: false, err: null, hasPlan: true, showAll: window.innerWidth >= 861, onlyKey: false, slow: null, slowOpen: false, curAl: null, ALERT_STATUS, zbWbs, fold: {} }),   // 手机先只看小结，明细点“展开”再看（一屏化）
  computed: {
    access: warningAccess,
    // 明细默认展开（用户 2026-10-08：小结放上面，下面照常列出，避免大片空白），可收起；“只看需拍板”时只列需拍板的那几条
    // 预警清单（RJ 10-11）：与预测页“里程碑节点偏差情况”同样式——按颜色分组的滚动列表，点“详情”在抽屉里看原因并办理
    levelLabel() { return {red:"红色", orange:"橙色", yellow:"黄色", red_orange:"红橙"}[this.lvl]; },
    listItems() { if (this.lvl === "red_orange") return this.items.filter(a => ["red","orange"].includes(a.level)); return this.lvl ? this.items.filter((a) => a.level === this.lvl) : this.items; },
    alGroups() { const o = { red: 0, orange: 1, yellow: 2 };
      return zbByWbs(this.listItems, (a) => a.wbs_path).map((g) => ({ ...g, red: g.items.filter((a) => a.level === "red").length,
        items: g.items.slice().sort((x, y) => (o[x.level] ?? 3) - (o[y.level] ?? 3) || ((y.detail || {}).slip_days || 0) - ((x.detail || {}).slip_days || 0)) })); },
    shownItems() {
      if (this.lvl) return this.listItems;
      if (this.items.length <= 1) return this.items;
      if (this.onlyKey) return this.items.filter(alertIsKey);
      return this.showAll ? this.items : [];
    },
    // 态势数字只按接口返回的预警逐条数，不另算口径；全部与红色分开写，不相加。
    // “红色预警”与经理首页、领导总览同一口径（验收 B2）：已确认未关闭（status=confirmed，已关闭、误报不计）；待确认的红色另写
    redN() { return (this.all || []).filter((a) => a.level === "red" && a.status === "confirmed").length; },
    confirmedN() { return (this.all || []).filter((a) => a.status === "confirmed").length; },
    redOpen() { return (this.all || []).filter((a) => a.level === "red" && a.status === "open").length; },
    openN() { return (this.all || []).filter((a) => a.status === "open").length; },
    allSub() {
      const n = (s) => (this.all || []).filter((a) => a.status === s).length;
      return [["confirmed", "已确认"], ["false_alarm", "误报"], ["closed", "已关闭"]].map(([s, t]) => `${t} ${n(s)}`).join(" · ");
    },
    // 人员反馈：确认属实 ÷（确认属实 + 误报），是人工反馈计数；没有反馈时不出百分比
    fbSub() {
      const s = this.stats;
      if (!s) return "—";
      const n = s.confirmed + s.false_alarm;
      return n ? `确认占比 ${pct(s.precision)}（${s.confirmed}/${n}），人员反馈计数，不是模型准确率` : "还没有人员反馈，不计算确认占比";
    },
    tabs: () => [["", "全部"], ["open", "待确认"], ["confirmed", "已确认"], ["false_alarm", "误报"], ["closed", "已关闭"]],   // “全部”排第一（RJ 10-09），默认仍看待处理
    isAdmin: () => roleOf() === "admin",  // 阈值只有系统管理员能在“项目与规则”里改，其他岗位不提
    // “数据缺口”只给工程主管看（同后端 GAP_VIEW_ROLES）；项目经理只关注进度、质量、安全，不出现缺报概念（F-14③）
    seesGaps: () => roleOf() === "eng_sup",
    statsDef() {
      const d = (this.stats && this.stats.definition) || "";
      return this.seesGaps ? d : d.split(/[；;]/).filter((x) => x && !x.includes("数据缺口")).join("；");
    },
    emptyReason() {
      if (this.status && this.status !== "open") return "这个分类下没有预警。";
      if (!this.hasPlan) return "还没有 P6 计划，没有可判定的作业。";
      // 有已确认未关闭的预警时不说“没发现滞后”，免得与首页“进度风险”数字矛盾
      if (this.confirmedN) return `没有待确认的预警。已确认未关闭的预警 ${this.confirmedN} 项（红 ${this.redN}）在“已确认”页签。`;
      return "没有待确认的预警。最近一次判定没发现滞后，或还没运行过判定。";
    },
    emptyAction() {
      if (this.status && this.status !== "open") return { label: "看待确认的", fn: () => this.setStatus("open") };
      if (this.status === "open" && this.confirmedN) return { label: `看已确认未关闭的 ${this.confirmedN} 项`, fn: () => this.setStatus("confirmed") };
      if (this.status === "open" && this.all && this.all.length) return { label: `看全部 ${this.all.length} 项预警`, fn: () => this.setStatus("") };   // 运行判定已在上方工具行，不重复放
      if (!can("progress_ops") || !this.access.writable) return null;
      return this.hasPlan ? { label: "运行判定", fn: this.detect } : !can("plan_import") ? null : { label: "去导入 P6 计划", route: "progress?tab=plan", id: "plan-file" };
    },
  },
  // 首页卡片带筛选进入：#/progress?tab=alerts&status=confirmed&level=red 直接列出卡上那几条
  created() { this.fromRoute(); },
  mounted() { this.asOf = today(); this.load();
    // 工效偏低作业（RJ 10-11 从“预测与赶工”移到这里）：取最近一次预测的结果，拿不到就显示“还没有预测”
    GET("/api/schedule/forecast", { quiet: true }).then((f) => { this.slow = f && !f.none ? f.slow_activities || [] : null; }).catch(() => { this.slow = null; }); },
  watch: { "store.route.params"(p, o) { if (p && (p.status !== (o || {}).status || p.level !== (o || {}).level)) { this.fromRoute(); this.load(); } } },
  methods: {
    tf(k) { this.fold = { ...this.fold, [k]: !this.fold[k] }; },
    can, pct, fmtN,
    fromRoute() {
      const p = store.route.params || {};
      if ("status" in p && ["", "open", "confirmed", "false_alarm", "closed"].includes(p.status)) this.status = p.status;
      this.lvl = ["red", "orange", "yellow", "red_orange"].includes(p.level) ? p.level : "";
    },
    setStatus(s, level = "") { this.status = s; this.lvl = level; this.showAll = window.innerWidth >= 861; this.onlyKey = false; this.load(); },
    async load() {
      const seq = this.seq = (this.seq || 0) + 1;
      this.err = null; this.loaded = false;
      try {
        // 各分类分别有 300 条上限，不可用“全部”的前 300 条代替某个分类。
        const [all, stats, imports, filtered] = await Promise.all([GET("/api/alerts?status="), GET("/api/alerts/stats"),
          !can("progress_ops") ? null : GET("/api/p6/imports", {quiet:true}).catch(() => null),
          this.status ? GET("/api/alerts?status=" + this.status) : null]);
        if (seq !== this.seq) return;
        this.all = all; this.stats = stats; this.hasPlan = !imports || imports.length > 0;
        this.items = filtered || all;
        if (!this.autoAll && this.status === "open" && !this.items.length && all.length && !(store.route.params || {}).status) { this.status = ""; this.items = all; }
        this.autoAll = true; this.loaded = true;
      } catch (e) { if (seq === this.seq) this.err = e; }
    },
    async closeAlert(){
      const ref=this.$refs.alertDetail;
      if(!ref || await ref.leaveFeedback())this.curAl=null;
    },
    replace(a) {
      for (const list of new Set([this.all, this.items])) {
        const i = (list || []).findIndex(x => x.id === a.id);
        if (i >= 0) list.splice(i, 1, a);
      }
      if (this.status) this.items = this.items.filter(x => x.status === this.status);
      GET("/api/alerts/stats").then((s) => { this.stats = s; }).catch(() => {});
    },
    async detect() {
      if (!this.access.writable || this.busy) return;
      this.busy = true;
      try {
        const r = await POST("/api/alerts/detect", { as_of: this.asOf });
        toast(`监测 ${r.monitored} 项作业，触发 ${r.triggered}，新增 ${r.new}，升级 ${r.escalated}${r.ai_pending ? '，AI 分析进行中' : ''}`);
        await this.load();
        if (r.ai_pending) setTimeout(() => this.load(), 15000);
      } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
  },
};

const AlertDetail = {
  components: { AlertCard },   // “慢在哪”（x_slowdiag.js 的 SlowDiag）加载后挂到这里的 components，放在右栏
  props: ["id"],
  // 一屏化（10-10）：电脑端两列、整页一屏——左栏预警卡（原因分析在面板内滚动），右栏（慢在哪 / 相关日志证据 / 推送记录）与左栏等高、栏内滚动；
  // 日志摘录每条最多两行，全文点开抽屉；日志与推送记录内部分页（电脑每页 5 条，手机每页 1 条）。
  template: `<div v-if="a" class="rp-ad"><page-head page="alert_detail"><template #meta><a v-if="!$fromPage?.()" @click="back">← 返回</a></template></page-head>
    <div class="banner warn" v-if="access.message">{{access.message}}</div>
    <div class="rp-ad-g"><div class="rp-ad-l"><alert-card :a="a" :full="true" :key="a.id+'-'+(a.last_decision?.decided_at||'')+'-'+(a.pending_decision?.[0]?.api?.body?.revision||'')" @changed="load"></alert-card></div>
    <div class="rp-ad-rw"><div class="rp-ad-r">
    <slow-diag v-if="!a.archived"></slow-diag>
    <section class="zb-card rp-sec rp-ad-logs"><div class="zb-ch"><ic n="file"></ic><h2>相关日志证据</h2><span class="zb-n">{{ a.logs.length }}</span><span class="tiny muted">近 14 天提到这项作业的日志</span></div>
      <div><zb-paged :items="a.logs" :size="5" :m-size="1" unit="条" :fit="false"><template #default="{ item: l }">
        <div class="rp-log" :key="l.log_id"><zb-clamp :lines="2" :title="'日志 ' + l.date + ' ' + (l.author || '')"><a @click.stop="go('log', {id: l.log_id})">日志 {{ l.date }}</a> <span class="muted">{{ l.author }}</span>：{{ logText(l) }}</zb-clamp></div></template></zb-paged>
      <div class="zb-empty" v-if="!a.logs.length">{{a.archived?"旧版只显示留存的判定和推送记录。":"近 14 天没有提到这项作业的日志，原因分析缺少日志依据。"}}</div></div></section>
    <section class="zb-card rp-sec rp-ad-nt"><div class="zb-ch"><ic n="send"></ic><h2>推送记录</h2><span class="zb-n">{{ a.notifications.length }}</span><span class="grow"></span><button class="btn sm" v-if="!a.archived && access.writable && ['open','confirmed'].includes(a.status) && can('progress_ops')" @click="renotify">重新推送</button></div>
      <div><zb-paged :items="a.notifications" :size="5" :m-size="1" unit="条" :fit="false"><template #default="{ item: n }">
        <div class="rp-nt"><b>{{ n.name }}</b><span class="tiny muted">{{ fmtDT(n.created_at) }}</span><span class="small">{{ warningReceipt(n) }} · {{ channels(n.channels_json) }}</span></div></template></zb-paged>
      <div class="zb-empty" v-if="!a.notifications.length">还没有推送记录。</div></div></section></div></div></div>
    <ai-note page="alerts"></ai-note></div><load-state v-else loading :error="err" @retry="load"></load-state>`,
  data: () => ({ a: null, err: null }),
  computed: { access: warningAccess },
  mounted() { this.load(); },
  methods: {
    go, can, fmtDT, warningReceipt,
    back() { backOr("progress", "progress", { tab: "alerts", ...(this.a && this.a.status ? { status: this.a.status } : {}) }); },
    // 日志摘录里没有累计值时接口给的是“累计None%”：显示成“累计—”，不当成数字
    logText(l) {
      // 只整理系统生成的工程量摘录。桩号、文字记录与原始日志保持原文。
      return l.items.map(line => {
        if(!/^进度：(?:累计)?-?\d/.test(line))return line;
        return line.replace(/(进度：|累计)(-?\d+\.\d{5,})(?=[^\d.]|$)/g,(all,prefix,n)=>{
          const shown=Number(Number(n).toFixed(4));
          if(!Number.isFinite(shown)||!shown)return all;
          return prefix+(shown===Number(n)?"":"≈")+shown;
        });
      }).concat(l.general).join("；").replace(/None%?/g, "—");
    },
    async load() { this.err = null; try { this.a = await GET(`/api/alerts/${this.id}`); } catch (e) { this.err = e; } },
    channels(j) { const c = JSON.parse(j); const n = { inapp: "站内", email: "邮件", webhook: "群机器人" }; const s = { sent: "已提交", skipped: "未发送" };
      return Object.entries(c).map(([k, v]) => `${n[k] || k}:${v.startsWith("failed")?"失败 "+v.slice(7):k==="inapp" && v==="sent"?"已入站":s[v] || v}`).join("  "); },
    async renotify() { try {const r=await POST(`/api/alerts/${this.id}/notify`); toast(r.skipped||("站内 "+r.recipients.length+" 人，外部渠道请核对推送记录")); this.load();} catch(e){toast(e.message,true)} },
  },
};

// ---------------------------------------------------------------------------- P6 计划
const Plan = {
  components: { LevelChip },
  template: `<div class="rp-plan">
  <section class="zb-card rp-gantt"><div class="zb-ch"><ic n="calendar"></ic><h2>P6 计划</h2><span class="zb-n">{{ items.length }}</span>
      <span class="tiny muted rp-cur" v-if="batch">{{ batch.is_current ? '现行' : '历史' }} #{{batch.id}} · {{batch.proj_name}} · {{batch.data_date}}</span><span class="grow"></span>
      <div class="seg" v-if="gantt"><button :class="{on: view === 'gantt'}" @click="view = 'gantt'">横道图</button><button :class="{on: view === 'table'}" @click="view = 'table'">表格</button></div></div>
    <div class="pk-batch row wrap" v-if="imports.length">
      <select aria-label="计划批次" :value="batch ? batch.id : ''" @change="chooseBatch($event.target.value)">
        <option value="" disabled>选择计划批次</option>
        <option v-for="b in imports" :key="b.id" :value="b.id">{{b.is_current ? '现行' : '历史'}} #{{b.id}} · {{b.data_date}} · {{b.file_name}}</option>
      </select>
      <span v-if="batch" class="tiny muted">文件 {{ batch.sha256.slice(0,12) }} · {{ missing == null ? '日历待核' : missing ? '缺可用日历 ' + missing + ' 项' : '已解析日历' }}</span>
      <button class="zb-link" v-if="originNode" @click="returnTrace">返回节点倒查</button>
    </div>
    <div class="pk-batch tiny" v-if="historical">历史快照只展示本批 P6 数据，不叠加当前日志、预警和今日应完成比例。</div>
    <div class="pk-batch small" v-if="ambiguous">链接未带批次。请先选择计划批次，再核对同码作业。</div>
    <div class="rp-bar rp-plan-f" v-if="!ambiguous"><input type="search" class="in rp-q" aria-label="查找计划作业" v-model.trim="q" @input="exact = false" placeholder="作业代码、名称或 WBS" @keyup.enter="!$event.isComposing && load()" @search="!q && load()">
      <button type="button" class="btn sm" @click="load">查找</button><button type="button" v-if="q || only || applied" class="zb-link" @click="clearPlan">清除筛选</button>
      <div class="seg"><button v-for="s in tabs" :key="s[0]" :class="{on: only === s[0]}" @click="only = s[0]; load()">{{ s[1] }}</button></div></div>
    <component :is="gantt" v-if="gantt && view === 'gantt' && loaded && items.length" :items="items" :batch="batch.id"></component>
    <div class="pk-batch small" v-if="exact && items.length" :key="items[0].code">
      <details open><summary>核对 {{items[0].code}} · {{items[0].name}}</summary>
        <div>本版计划 {{ items[0].early_start || '—' }} 至 {{ items[0].early_finish || '—' }}　实际开始 {{items[0].act_start || '待核'}}　实际完成 {{items[0].act_finish || '待核'}}　P6 完成 {{ items[0].phys_pct == null ? '未知' : fmtN(items[0].phys_pct) + '%' }} （{{ items[0].pct_type || '类型未标' }}）</div>
        <div v-if="items[0].act_start > batch.data_date || items[0].act_finish > batch.data_date" class="pk-late">实际日期晚于本版数据日期，请先核对原计划。</div>
        <div v-if="!items[0].predecessors.length">未读到本批紧前关系。</div>
        <div v-for="r in items[0].predecessors" :key="r.pred_code + r.kind + r.lag_d">紧前 {{r.pred_code}} · {{r.pred_name}}　{{r.kind}} {{r.lag_d}} 天　实际完成 {{r.act_finish || '待核'}}</div>
        <div v-if="!historical">现场依据　{{ items[0].reports ? '本批有效记录 ' + items[0].reports + ' 行' : '待核' }}　{{ items[0].log_pct == null ? '完成率待核' : items[0].log_pct + '% · ' + items[0].log_pct_date }}
          <template v-for="g in items[0].log_quantities">　{{g.qty}} {{g.unit}}</template>
          <span v-for="id in [...items[0].log_ids_self,...items[0].log_ids_approved]" :key="id">　L{{id}}</span>
          <span v-if="items[0].level">　<level-chip :level="items[0].level"></level-chip> {{items[0].slip == null ? '' : '作业滞后 ' + items[0].slip + ' 天'}}</span>
        </div>
      </details>
    </div>
    <div class="scroll-x rp-plan-t" v-show="view === 'table' || !gantt || !items.length"><zb-paged v-if="items.length" :items="items" :size="15" :m-size="8" unit="项作业" tag="table" cls="t" :fit="200"><template #head><thead><tr><th>作业</th><th>WBS</th><th>计划</th><th class="right">总浮时</th><th class="right">P6完成</th><th class="right">日志累计</th><th class="right">今日应完成</th><th>判定</th></tr></thead></template>
      <template #default="{ item: a }"><tr :key="a.code"><td><span v-if="a.is_critical" class="chip red">关键</span> <b><act-name :c="a.code" :n="a.name" :s="a.short_name"></act-name></b></td>
        <td class="small muted">{{ a.wbs_path }}</td><td class="small nowrap">{{ a.early_start }} ~ {{ a.early_finish }}</td>
        <td class="right nowrap">{{ fmtDays(a.total_float_d) }}</td><td class="right">{{ a.phys_pct == null ? "—" : fmtN(a.phys_pct) + "%" }}</td>
        <td class="right">{{ a.log_pct === null ? '—' : fmtN(a.log_pct) + '%' }}<div class="tiny muted" v-if="a.log_qty != null">{{ fmtN(a.log_qty, 2) }}{{ a.log_unit }}</div>
          <div class="tiny" v-if="a.log_qty_self || a.log_qty_approved"><trust-split :self="a.log_qty_self" :approved="a.log_qty_approved" :self-ids="a.log_ids_self" :approved-ids="a.log_ids_approved" :unit="a.log_unit"></trust-split></div></td>
        <td class="right">{{ a.plan_pct === null ? '—' : fmtN(a.plan_pct) + '%' }}</td>
        <td><level-chip v-if="a.level" :level="a.level"></level-chip><span class="small" v-if="a.slip"> 滞后{{ fmtN(a.slip) }}天</span><span v-if="a.act_finish" class="chip green">已完成</span></td></tr></template></zb-paged>
      <empty-state compact v-if="loaded && !items.length && !ambiguous" :reason="emptyReason" :action="emptyAction"></empty-state>
      <load-state compact v-if="err || !loaded" :loading="!loaded" :error="err" @retry="load"></load-state></div></section>
  <details class="zb-card rp-imp" v-if="can('plan_import')" :open="loaded && (!imports.length || !!file)"><summary class="zb-ch"><ic n="download"></ic><h2>导入 P6 计划</h2>
      <help-tip text="支持 .xer（推荐）或 Excel；XER 含数据日期。每次导入形成新批次，以最新批次为准。"></help-tip>
      <span class="tiny muted">{{ imports.length ? '新一期 P6 更新到了再导入' : '还没有导入 P6 计划' }}</span><span class="grow"></span><span class="rp-imp-o">展开</span></summary>
    <div class="rp-imp-b"><div class="banner warn" v-if="access.message">{{access.message}}</div><div class="row wrap"><input id="plan-file" ref="planFile" aria-label="选择 P6 计划文件" :disabled="busy" type="file" accept=".xer,.xlsx" @change="file = $event.target.files[0]; review = null; source = dataDate = ''">
      <label class="small">数据日期 <input type="date" class="in" style="width:160px;display:inline-block" v-model="dataDate" :disabled="busy" @change="review=null"></label>
      <button class="btn sm" :disabled="!file || busy" @click="preview">预检计划</button>
      <button class="btn sm" v-if="file" :disabled="busy" @click="cancel">取消导入</button>
      <a class="btn sm" v-if="imports.length" href="/api/p6/export-progress">导出现行进度表</a></div>
    <div v-if="review" class="pk-preview small">
      <label v-if="review.projects.length > 1">选择源项目
        <select aria-label="选择源项目" :value="source" :disabled="busy" @change="source=$event.target.value;preview()">
          <option disabled value="">请选择</option>
          <option v-for="x in review.projects" :key="x.source_id" :value="x.source_id">{{x.source_name}} #{{x.source_id}} · {{x.tasks}} 行 · {{x.data_date || '日期待核'}}</option>
        </select>
      </label>
      <template v-if="!review.select">
        <div><b>{{review.source_name || '项目名待核'}} {{ review.source_id ? '#' + review.source_id : '' }}</b> · {{review.data_date || '请填写数据日期再预检'}} · 文件 {{ review.sha256.slice(0,12) }}</div>
        <div>{{review.activities}} 项作业 · {{review.relations}} 条关系 · 缺紧前 {{review.missing_predecessors}} 项 · 重复 {{review.duplicate_relations}} 条 · 未纳入 {{review.unresolved_relations + review.unknown_relations}} 条（悬空、跨项目或类型与时距未知）</div>
        <div>完成率 <template v-for="(n,k) in review.pct_types">{{k}} {{n}} 项　</template>未知值 {{review.unknown_pct}} 项</div>
        <div>可用日历 {{review.calendars}} 份<span v-if="review.missing_calendars.length" class="pk-late">　{{review.missing_calendars.length}} 项缺可用日历，排程需核实。</span></div>
        <div v-if="review.file_date && review.file_date !== review.data_date" class="pk-late">原数据日期 {{review.file_date}}，已手动更改。</div>
        <div v-if="access.writable && review.current_id">将替换现行 #{{review.current_id}} · {{review.current_date}}，保留旧版快照。<b v-if="review.current_date >= review.data_date" class="pk-late">{{review.current_date === review.data_date ? '同日修订' : '数据日期回退，请复核'}}</b></div>
        <button v-if="access.writable" class="btn primary sm" :disabled="busy || !review.data_date" @click="upload">确认导入为现行计划</button>
      </template>
    </div></div>
  </details></div>`,
  // RJ 10-09：P6 计划默认看横道图（可全屏），表格是可选视图；导入卡片放在图表之后。10-10：导入收进图表下方的折叠区（还没导入时自动展开），甘特为主；一屏化：横道图与表格都在面板内滚动（v-fit），整页一屏
  data: () => ({ items: [], imports: [], batch: null, batchId: "", exact: false, source:"", review:null, originNode:"", originBatch:"", originDays:"", ambiguous:false, missing:null, q: "", applied: "", only: "", planSeq: 0, file: null, dataDate: "", busy: false, loaded: false, err: null, view: "gantt" }),
  computed: {
    access: warningAccess,
    historical() { return this.batch && !this.batch.is_current; },
    tabs() { return [["", "全部"], ["critical", "关键作业"], ["alert", "触发预警"], ["active", "进行中"]].filter(t => !this.historical || t[0] !== "alert"); },
    gantt: () => (typeof PlanGantt !== "undefined" ? PlanGantt : null),   // 横道图在 x_gantt.js
    emptyReason() {
      if (this.imports.length) return "没有符合条件的作业。";
      return can("plan_import") ? "还没有导入 P6 计划。导入后这里会列出作业、浮时和日志进度。" : "项目还没有导入 P6 计划，请工程主管先导入。";
    },
    emptyAction() {
      if (this.imports.length) return { label: "清除筛选", fn: this.clearPlan };
      return can("plan_import") ? { label: "选择 .xer 文件", fn: () => { const el = document.getElementById("plan-file"); if (el) el.click(); } } : null;
    },
  },
  mounted() {
    const p = store.route.params;
    this.batchId = p.import_id || p.batch || ""; this.exact = !!p.code;
    this.q = p.code || p.q || ""; this.originNode = p.node; this.originBatch = p.origin || this.batchId; this.originDays = p.days || 14;
    this.load();
  },
  methods: {
    can, fmtN, fmtDT, fmtDays,
    clearPlan() { this.exact = false; this.q = this.only = ""; this.load(); },
    chooseBatch(id) {
      const week = new URLSearchParams(location.hash.split("?")[1]).get("week");
      go("progress", {tab:"plan", import_id:id, [this.exact ? "code" : "q"]:this.q,
        ...(this.originNode ? {node:this.originNode, origin:this.originBatch, days:this.originDays} : {}),
        ...(week !== null ? {week} : {})});
    },
    returnTrace() { go("planck",{node:this.originNode,batch:this.originBatch,days:this.originDays}); },
    async load() {
      const seq = this.planSeq = (this.planSeq || 0) + 1, query = this.q;
      this.err = null; this.items = []; this.loaded = false;
      try {
        const [r, imports] = await Promise.all([
          GET("/api/p6/activities?" + (this.exact ? "code=" : "q=") + encodeURIComponent(query) +
              "&only=" + this.only + (this.batchId ? "&import_id=" + encodeURIComponent(this.batchId) : "")),
          GET("/api/p6/imports")
        ]);
        if (seq !== this.planSeq) return;
        this.imports = imports; this.applied = query; this.loaded = true;
        this.ambiguous = !!query && !this.batchId && imports.length > 1;
        if (this.ambiguous) return;
        this.batch = r.import; this.missing = r.missing_calendars; this.batchId = this.batch?.id || "";
        this.items = r.items;
        if (this.batchId && store.route.name === "progress") {
          const url = new URL(location.href), params = new URLSearchParams(url.hash.split("?")[1]);
          params.set("import_id", this.batchId); params.delete("q"); params.delete("code");
          if (query) params.set(this.exact ? "code" : "q",query);
          url.hash = "/progress?" + params.toString().replaceAll("+", "%20");
          history.replaceState(history.state,"",url);
        }
      } catch (e) { if (seq === this.planSeq) this.err = e; }
    },
    form() {
      const fd = new FormData(); fd.append("file", this.file);
      if (this.dataDate) fd.append("data_date", this.dataDate);
      if (this.source) fd.append("source_id", this.source);
      return fd;
    },
    cancel() {
      this.file = this.review = null; this.dataDate = this.source = "";
      if (this.$refs.planFile) this.$refs.planFile.value = "";
    },
    async preview() {
      this.busy = true; this.review = null;
      try { this.review = await POST("/api/p6/preview", this.form(), {noQueue:true}); }
      catch(e) { toast(e.message, true); } finally { this.busy = false; }
    },
    async upload() {
      if (this.busy || !this.access.writable) return;
      this.busy = true;
      try {
        const fd = this.form();
        fd.append("expected_current", this.review.current_id); fd.append("expected_sha", this.review.sha256);
        const r = await POST("/api/p6/import", fd, {noQueue:true});
        this.cancel(); toast("已导入 " + r.activities + " 项作业、" + r.relations + " 条关系，关键作业 " + r.critical + " 项");
        await loadMe(); go("progress", {tab:"plan",import_id:r.import_id});
      } catch (e) { this.review = null; toast(e.message, true); } finally { this.busy = false; }
    },
  },
};

// ---------------------------------------------------------------------------- 报表
// 工笔文书（用户 10-08 定名）：不带 fixed 时是函件 / 分析分区（#/reports?tab=letter|ana）或报表里的英文周报 / 月报（cat="en" only=类型），整页交给 x_docs.js 的 GongbiHome。
// 周报 / 月报（原来的生成、核验、发布流程）10-09 起与日报合成“报表”（main.js ReportHub），这里以 fixed="week|month" 嵌入。
const Reports = {
  components: typeof GongbiHome !== "undefined" ? { GongbiHome } : {},
  props: { fixed: String, cat: String, only: String },
  template: `<gongbi-home v-if="!fixed && gb" :cat="gbCat" :only="only" :key="gbCat"></gongbi-home><div v-else><page-head :page="fixed ? 'rpt' : 'reports'" :title="fixed ? (fixed === 'week' ? '周报' : '月报') : undefined"><template #actions><template v-if="legacy && canGen">
      <label class="small rp-date">包含日期 <input type="date" class="in" v-model="ref"></label>
      <button class="btn primary ai" :disabled="busy" @click="gen"><ic n="sparkles"></ic>{{ busy ? '生成中 ' + sec + 's' : '生成' + (kind === 'week' ? '周报' : '月报') }}</button>
      <help-tip text="表格数据取自已提交日志与 P6；叙述中的非统计数字由“数字守卫”标注。"></help-tip></template></template></page-head>
  <template v-if="legacy">
  <load-state class="mb" compact v-if="err || !loaded" :loading="!loaded" :error="err" @retry="load"></load-state>
  <div class="rp-split" v-if="wide && items.length"><div class="zb-card rp-list rd-rpl"><div class="zb-ch rd-rpl-h"><ic n="file"></ic><h2>{{ kname }}</h2><span class="zb-n">{{ items.length }}</span><span class="grow"></span><span class="zb-src">{{ listSrc }}</span></div><zb-paged :items="items" :size="8" :m-size="5" unit="份" cls="rd-rpl-b"><template #default="{ item: r }"><div :class="['rp-li', {on: r.id === sel}]" role="button" tabindex="0" @click="sel = r.id" @keyup.enter="sel = r.id">
      <b>{{ r.kind === 'week' ? '周报' : '月报' }} · {{ r.period_start.slice(5) }} ～ {{ r.period_end.slice(5) }} · R{{r.id}}</b>
      <div class="row wrap rp-chips"><span :class="['chip', r.status === 'published' ? 'green' : '']">{{ r.status === 'published' ? '已发布' : r.superseded ? '历史草稿' : r.returned ? '退回改稿' : '草稿' }}</span>
        <span v-if="r.missing_snapshot" class="chip orange">缺少事实底稿</span><span v-else :class="['chip', !r.warnings ? 'green' : 'orange']">数字核验 · {{ !r.warnings ? '通过' : r.status === 'published' ? '发布时保留 ' + r.warnings + ' 处' : r.warnings + ' 处待核' }}</span></div>
      <div class="tiny muted"><template v-if="r.gen_seconds != null && r.gen_seconds >= 0">生成用时 {{ r.gen_seconds }} 秒 · </template>{{ fmtDT(r.created_at) }}</div></div></template></zb-paged></div>
    <div class="rp-detail"><component :is="rv" :id="sel" :key="sel" :embed="true" @changed="load"></component></div></div>
  <section class="zb-card rd-rpt" v-else><div class="zb-ch"><ic n="file"></ic><h2>{{ kname }}</h2><span class="zb-n" v-if="loaded">{{ items.length }}</span><span class="grow"></span><span class="zb-src">{{ listSrc }}</span></div>
    <div class="scroll-x" v-if="items.length"><zb-paged tag="table" cls="t rd-rt" :items="items" :size="12" :m-size="6" unit="份"><template #head><thead><tr><th>周期</th><th>状态</th><th>数字核验</th><th class="hide-m">生成用时</th><th class="hide-m">生成时间</th></tr></thead></template>
    <template #default="{ item: r }"><tr class="click" @click="go('report', {id: r.id})">
      <td class="nowrap rd-p"><b>{{ r.kind === 'week' ? '周报' : '月报' }} R{{r.id}}</b> {{ r.period_start }} ～ {{ r.period_end }}</td><td class="rd-st"><span :class="['chip', r.status === 'published' ? 'green' : '']" :title="r.superseded ? '同一周期已有更新的版本' : null">{{ r.status === 'published' ? '已发布' : r.superseded ? '历史草稿' : r.returned ? '退回改稿' : '草稿' }}</span></td>
      <td class="rd-ck"><span v-if="r.missing_snapshot" class="chip orange">缺少事实底稿</span><span v-else :class="['chip', !r.warnings ? 'green' : r.status === 'published' ? '' : 'orange']">数字核验 · {{ !r.warnings ? '通过' : r.status === 'published' ? '发布时保留 ' + r.warnings + ' 处' : r.warnings + ' 处待核' }}</span></td>
      <td class="nowrap hide-m">{{ r.gen_seconds != null && r.gen_seconds >= 0 ? r.gen_seconds + ' 秒' : '—' }}</td><td class="small muted hide-m">{{ fmtDT(r.created_at) }}</td></tr></template></zb-paged></div>
    <div class="zb-empty" v-else-if="loaded"><empty-state compact :reason="emptyReason" :action="emptyAction"></empty-state></div></section></template>
  <ai-note page="reports"></ai-note></div>`,
  data: () => ({ items: [], kind: "week", ref: "", busy: false, sec: 0, loaded: false, err: null, wide: false, sel: null, gb: typeof GongbiHome !== "undefined" }),
  computed: {
    legacy() { return this.kind === "week" || this.kind === "month"; },
    // 分区：显式给的 cat，否则看地址 ?tab=，再否则按 ?kind= 的文书类型归区（旧链接 #/reports?kind=… 仍打开该类型所在分区）
    gbCat() { const p = store.route.params || {}; return this.cat || (["letter", "ana"].includes(p.tab) ? p.tab : (typeof gbTabOf !== "undefined" && gbTabOf(p.kind)) || "letter"); },
    rv() { return ReportView; },
    kname() { return this.kind === "month" ? "月报" : "周报"; },
    listSrc() { return roleOf() === "leader" ? "只列已发布" : "数字取自系统统计，AI 起草"; },
    // 项目经理只查看、审核周报 / 月报，不在这里生成（RJ 10-11）：起草由工程主管做，经理的待办里“去审核”照常
    canGen() { return can("report_gen") && roleOf() !== "manager"; },
    emptyReason() { return this.canGen ? `还没有生成过${this.kname}。表格数据取自已提交日志和 P6，一键即可起草。` : roleOf() === "leader" ? `还没有已发布的${this.kname}。` : `还没有${this.kname}，请工程主管先生成。`; },
    emptyAction() { return this.canGen ? { label: "生成" + this.kname, fn: () => this.gen() } : null; },
  },
  // 宽屏（≥1100px）左边报告列表、右边直接看正文（右侧就是报告页本身，同一套保存、核实、发布）；窄屏仍是表格，点开进报告页
  mounted() {
    const d = new Date(today()); d.setDate(d.getDate() - 1); this.ref = d.toISOString().slice(0, 10);
    this.mq = window.matchMedia("(min-width: 1100px)"); this.wide = this.mq.matches; this.onMq = (e) => { this.wide = e.matches; }; this.mq.addEventListener("change", this.onMq);
    if (this.fixed) { this.kind = this.fixed; this.load(); }
  },
  unmounted() { if (this.mq) this.mq.removeEventListener("change", this.onMq); },
  methods: {
    go, can, fmtDT,
    async load() {
      this.err = null;
      try { this.items = (await GET("/api/reports")).filter((r) => !this.fixed || r.kind === this.fixed); this.loaded = true; if (!this.items.some((r) => r.id === this.sel)) this.sel = this.items.length ? this.items[0].id : null; } catch (e) { this.err = e; }
    },
    async gen() {
      if(this.busy)return;
      this.busy = true; this.sec = 0; const t = setInterval(() => this.sec++, 1000);
      try { const r = await POST("/api/reports", { kind: this.kind, ref_date: this.ref }); go("report", { id: r.id }); }
      catch (e) { toast(e.message, true); } finally { clearInterval(t); this.busy = false; }
    },
  },
};

// 周报 / 月报详情（全站一屏化 10-10）：页头（标题、流程、下载/保存/审核发布）和数字守卫固定，正文放在固定高度阅读面板里滚动；
// 电脑端目录在右侧（嵌在列表右侧时为面板上方一行），点目录在面板内定位；手机按节切换（目录一行可横滑 + 上一节/下一节），整页不超过约 2 屏。
// 阅读面板里的是文书正文：不截断，按公文排版。
const ReportView = {
  props: ["id", "embed"],   // embed：嵌在周报/月报页右侧，不出“返回”和边界说明
  emits: ["changed"],
  template: `<div v-if="r" :class="['rv', 'rd-fx', {'rv-embed': embed, 'rv-pg': pager, 'field-stage': projecting}]" @keydown="stageKey" :role="projecting?'dialog':null" :aria-modal="projecting || null" :aria-label="projecting?title:null">
  <div v-if="projecting" class="stage-title">
    <div><b>{{ f.project }} · {{ r.kind==='week'?'施工周报':'施工月报' }}</b>
      <span>{{ r.period_start }} 至 {{ r.period_end }}　{{ r.status==='published' ? '已发布' : '草稿 · 未发布' }}{{ f.draft_provider==='mock' ? '　离线模拟起草' : '' }}{{sim?'　仿真项目':''}}</span>
    </div>
    <button type="button" ref="leaveStage" @click="project(false)" title="Esc 退出汇报"><ic n="x"></ic>退出汇报</button>
  </div>
  <page-head page="report" :title="title" steps="report" :current="step"><template #meta><a v-if="!embed && !$fromPage?.()" @click="go('rpt', {seg: r.kind})">← 返回{{ r.kind === 'week' ? '周报' : '月报' }}列表</a><span class="rv-meta">{{ r.period_start }} ～ {{ r.period_end }} · 依据日志 {{ f.logs.count }} 份<template v-if="f.logs.expected !== undefined">（应报 {{ f.logs.expected }}）</template> · 日志照片 {{ f.photos }} 张<template v-if="r.gen_seconds > 0"> · 生成 {{ r.gen_seconds }} 秒</template> · 按项目模板撰写</span></template>
    <template #actions><button v-if="embed" type="button" class="btn" ref="startStage" @click="project(true)">汇报视图</button>
      <select v-model="docLang" class="btn" :disabled="exporting" aria-label="Word 版式" title="英文版式保留正文、作业名称与单位原文">
        <option value="zh">中文</option><option value="en">English</option>
      </select>
      <button class="btn" type="button" :disabled="exporting || savingReport" @click="downloadWord(false)">下载 Word</button>
      <template v-if="editable && !versionNote && !returning">
        <button class="btn" :disabled="savingReport" @click="save('draft')">{{savingReport?'保存中…':r.return_reason?'保存并送审':'保存'}}</button>
        <button class="btn" v-if="can('report_publish')" :disabled="savingReport" @click="returning=true">退回改稿</button>
        <button class="btn primary" v-if="can('report_publish')" :disabled="numsLeft > 0" :aria-busy="savingReport" :title="numsLeft > 0 ? '还有 ' + numsLeft + ' 处数字没核实' : null" @click="save('published')">审核发布</button>
      </template></template></page-head>
  <div v-if="docLang==='en'" class="small muted">English headings and tables. Original narrative, names and units are retained.</div>
  <div class="banner warn rv-bn" role="status" v-if="r.return_reason && !versionNote">
    <b>{{ can('report_publish') ? '等待工程主管改稿' : '项目经理已退回' }}</b>　{{r.return_reason}}
  </div>
  <form class="banner info rv-bn" v-if="returning && !versionNote" @submit.prevent="save('returned')">
    <label>改稿意见<textarea class="in" rows="2" maxlength="500" v-model="returnReason" placeholder="请说明工程主管需要修改的内容" required></textarea></label>
    <div class="row wrap"><span class="grow small">本页改动将随意见一起保存。</span>
      <button type="button" class="btn" :disabled="savingReport" @click="returning=false">取消</button>
      <button class="btn primary" :disabled="savingReport || !returnReason.trim()">确认退回</button>
    </div>
  </form>
  <header v-if="!embed" class="field-paper field-band">
    <div class="field-band-text"><h2>{{r.kind==='week'?'施工周报':'施工月报'}} · R{{r.id}} <span>{{r.status==='published'?'已发布':newer?'历史草稿':versionNote?'依据已更新':r.return_reason?'退回改稿':can('report_publish')?'待审核发布':'草稿'}}</span></h2>
      <div>{{r.period_start}} 至 {{r.period_end}}　{{ f.draft_provider==='mock' ? '离线模拟起草' : f.draft_provider ? 'AI 起草' : '' }}</div>
    </div>
    <div class="field-report-actions">
      <button v-if="progressKey" type="button" @click="jump(progressKey)">工程量 <ic n="chevron"></ic></button>
      <button v-if="photos.length" type="button" @click="jump('media')"><ic n="camera"></ic> 现场影像 {{photos.length}}</button>
      <button class="field-next" ref="startStage" type="button" @click="project(true)">汇报视图</button>
    </div>
  </header>
  <field-dossier v-if="sourceCode && evidence" :projecting="projecting" :facts="f" :code="sourceCode" :source="photoSource" @close="sourceCode='';photoSource=null"></field-dossier>
  <zb-drawer v-else-if="photoSource" :wide="true" title="照片来源" @close="photoSource=null">
    <section class="field-origin" :class="{'stage-proof':projecting}">
      <h2>{{photoSource.day.date}} · 现场日报 L{{photoSource.day.id}}</h2>
      <field-evidence :id="photoSource.day.id" :version="photoSource.day.version" :photo-id="photoSource.photoId" compact></field-evidence>
      <template v-if="photoSource.entries.length">
        <h3>本期引用这份日报的作业</h3>
        <p class="muted">按日报关联，照片是否对应具体作业需人工核实。</p>
        <button v-for="(a,i) in photoSource.entries" :key="i" type="button" @click="photoSource.entry=a;sourceCode=a.code">
          <span>{{a.short_name || a.code}}<small>{{ a.period==='week'?'周确认':'日报' }} L{{a.log_id}} · {{a.origin?(a.origin==='approved'?'核定':'自报'):''}} {{a.qty==null?'':a.qty+' '+(a.unit||'')}}</small></span>
          <strong>查依据 <ic n="chevron"></ic></strong>
        </button>
      </template>
      <p v-else class="muted">本版没有关联到这份日报的工程量明细。</p>
    </section>
  </zb-drawer>
  <div class="banner warn rv-bn work-revision" v-if="versionNote" role="status">
    <div><b>{{versionNote}}</b><div class="small">{{newer ? '在新窗口对照，当前编辑内容保留在本页。' : retryDraft ? '按原周期另起一稿，保留旧稿。请在新稿重新核对数字。' : '请从列表打开本期最新版本。'}}</div></div>
    <a class="btn primary" v-if="newer" target="_blank" rel="noopener" :href="'#/report?id='+newer.id">{{newer.status==='published'?'查看发布稿':'打开新稿核对'}} <ic n="chevron"></ic></a>
    <button class="btn primary" v-else-if="retryDraft" :disabled="savingReport" @click="regenerate">{{savingReport?'核对中…':'按最新依据起草'}}</button>
    <button class="btn" v-else @click="go('rpt',{seg:r.kind})">查看同周期版本</button>
  </div>
  <div class="banner warn rv-bn" v-if="nums.length && r.status !== 'published'">以下数字或单位与统计依据不符，请核实或删除。<template v-if="can('report_publish')">发布前须逐条核实。</template>
    <span v-for="n in nums" :key="n.field + n.number" class="nowrap" style="margin-right:10px"><b>{{ secTitle(n.field) }}「{{ n.number }}」</b>
      <label class="tiny" v-if="editable && can('report_publish')"> <input type="checkbox" v-model="checked[n.field + n.number]">已核实</label></span></div>
  <div class="banner info rv-bn" v-else-if="nums.length">数字守卫：发布时保留了 {{ nums.length }} 处统计数据里没有的数字：<b v-for="n in nums" :key="n.field + n.number">{{ secTitle(n.field) }}「{{ n.number }}」 </b></div>
  <div class="banner warn rv-bn" v-if="tplIssues.length">模板检查：<span v-for="n in tplIssues" :key="n.field">{{ secTitle(n.field) }} {{ n.issue }}；</span></div>
  <div :class="['rv-wrap', {'rv-side': !embed}]">
  <nav class="rv-toc" v-if="toc.length > 1" aria-label="报表目录"><div class="rv-toc-h"><ic n="file"></ic>报表目录</div>
    <div class="rv-toc-l"><a v-for="t in toc" :key="t.k" :class="{on: t.k === curK}" role="button" tabindex="0" :aria-current="t.k === curK ? 'true' : null" @click="jump(t.k)" @keyup.enter="jump(t.k)">{{ t.t }}</a></div></nav>
  <div class="rv-main">
  <div v-if="projecting" class="stage-index" aria-live="polite">
    <b>{{String(idx+1).padStart(2,'0')}}</b><span> / {{ String(toc.length).padStart(2,'0') }}</span>
    <span class="stage-line"><i :style="{transform:'scaleX('+((idx+1)/toc.length)+')'}"></i></span>
    <span v-if="nums.length" class="stage-warning">{{ nums.length }} 处表外数字{{ r.status==='published'?'已核实':'待核实' }}</span>
    <span v-else-if="tplIssues.length" class="stage-warning">{{ tplIssues.length }} 项模板提示</span>
  </div>
  <div class="rv-read" v-fit="220" ref="read" @scroll.passive="spy">
  <template v-for="sec in r.template.sections" :key="sec.key">
  <div class="zb-card rv-sec" :id="aid(sec.key)" v-show="!pager || curK === sec.key">
    <div class="zb-ch"><h2>{{ sec.title }}</h2><span class="grow"></span><span class="tiny muted" v-if="sec.type === 'narrative'">{{ (nar[sec.key] || '').length }}/{{ sec.max_chars }} 字</span></div>
    <template v-if="editable && !projecting && !(can('report_publish') && (sec.key==='output'||sec.table==='output'))"><div class="tiny muted mb">写作要求：{{ sec.instruction }}</div>
    <textarea v-if="sec.type === 'narrative'" class="in" rows="3" v-model="nar[sec.key]" :readonly="savingReport" @input="dirty=true"></textarea>
    <textarea v-else class="in" rows="2" v-model="lists[sec.key]" :readonly="savingReport" @input="dirty=true" placeholder="每行一条"></textarea></template>
    <template v-else><p class="rv-p" v-if="sec.type === 'narrative'" v-html="prose(sec.key, nar[sec.key])"></p>
      <ol class="rv-ol" v-else><li v-for="(x, i) in listItems(sec.key)" :key="i">{{ x }}</li></ol></template>
    <div class="stage-spread" v-if="projecting && idx===0 && sec.key===curK && !sec.table && (photos.length || progressKey)">
      <div v-if="photos.length" class="stage-contact">
        <button type="button" @click="jump('media')" aria-label="查看本期现场影像">
          <img :src="photos[0].thumb" :alt="photos[0].caption">
          <span><ic n="camera"></ic>本期现场影像 · {{ photos.length }} 张</span>
        </button>
      </div>
      <div class="stage-jobs" v-if="progressKey && f.progress?.length">
        <button class="stage-link" type="button" @click="jump(progressKey)">本期完成量 <ic n="chevron"></ic></button>
        <button v-for="a in f.progress.slice(0,3)" :key="a.code" type="button" class="stage-activity" @click="evidence ? sourceCode=a.code : jump(progressKey)">
          <span>{{a.short_name || a.name}} <small>{{a.code}}</small></span>
          <strong>{{ a.qty.map(q=>q.qty+' '+q.unit).join('、') || (a.end_pct == null ? '数量未填' : '累计 '+a.end_pct+'%') }}</strong>
          <small>{{ evidence ? '查依据' : '看进度' }}</small>
        </button>
        <button v-if="f.progress.length>3" class="stage-link" type="button" @click="jump(progressKey)">查看全部 {{ f.progress.length }} 项作业</button>
      </div>
    </div>
    <details class="mt" v-if="['safety','quality'].includes(sec.key) && f[sec.key]?.records" style="overflow-wrap:anywhere">
      <summary v-if="sec.key==='safety'">查看依据 · 已确认 {{f.safety.found}} 项，其中闭环 {{f.safety.resolved}} 项 · 另有候选待确认 {{f.safety.pending}} 项</summary>
      <summary v-else>查看依据 · 质量问题 {{f.quality.issues}} 项，其中闭环 {{f.quality.resolved}} 项 · 隐蔽验收 {{f.quality.inspections.length}} 项</summary>
      <p class="small muted mt">按发现日期归期，状态和照片取自本版起草时记录。候选不计入台账。</p>
      <div class="row wrap" v-if="sec.key==='safety' && roleOf()==='safety_sup' && f.safety.pending_ids?.length">
        <span class="small muted">起草时待确认</span>
        <a v-for="id in f.safety.pending_ids" :key="id" class="btn sm" :href="'#/finding?id='+id" target="_blank" rel="noopener">查候选 #{{id}}</a>
      </div>
      <div v-for="x in f[sec.key].records" :key="x.id" class="mt">
        <b>{{sec.key==='safety'?'S':'Q'}}{{x.id}} · {{x.label}}</b>　{{x.title}}
        <div class="small muted">{{x.created_at.slice(0,10)}} 发现<template v-if="x.resolved_at"> · {{x.resolved_at.slice(0,10)}} 闭环</template></div>
        <div class="row wrap">
          <a v-if="x.before" :href="'/api/media/'+x.before+'/file'" target="_blank" rel="noopener" class="btn sm">原图 #{{x.before}}</a>
          <a v-if="x.after" :href="'/api/media/'+x.after+'/file'" target="_blank" rel="noopener" class="btn sm">{{x.status==='open' || x.status==='rejected'?'上次整改图':'整改图'}} #{{x.after}}</a>
          <a v-if="['manager','eng_sup','safety_sup'].includes(roleOf())" class="btn sm" :href="'#/finding?id='+x.id" target="_blank" rel="noopener">查当前原单</a>
        </div>
      </div>
      <div v-for="x in f[sec.key].inspections" :key="'c'+x.id" class="mt">
        <b>验收单 #{{x.id}} · {{x.label}}</b>　{{x.part}} · {{x.date}}
        <div class="small muted"><template v-if="x.batch">计划批次 #{{x.batch}} · </template>
          <template v-if="!x.current">非当前批次 · </template>{{x.missing_shots.length?'缺照 '+x.missing_shots.length+' 项':x.complete?'资料齐备':'资料待核'}} · 开工另核</div>
      </div>
    </details>
    <div class="scroll-x mt" v-if="r.tables[sec.key] && r.tables[sec.key].rows.length"><table class="t rv-t"><thead><tr><th v-for="h in r.tables[sec.key].headers" :key="h">{{ h }}</th></tr></thead>
      <tbody><tr v-for="(row, i) in r.tables[sec.key].rows" :key="i"><td v-for="(c, j) in row" :key="j" :data-l="r.tables[sec.key].headers[j]" :class="{nw: String(c).length <= 12}"><button class="field-lookup" type="button" v-if="sec.table==='progress' && j===2 && evidence && row[0]" :aria-label="row[1]+' '+c+' 查依据'" @click="sourceCode=row[0]">{{c}} <span>查依据</span></button><template v-else>{{ c }}</template></td></tr></tbody></table></div>
    <div class="tiny muted trust-note" v-if="r.tables[sec.key] && r.tables[sec.key].headers.some((h) => /自报|核定/.test(h))"><trust-tag kind="self"></trust-tag>分包提交、待港湾审核的数量；<trust-tag kind="approved"></trust-tag>港湾已审核通过的数量；合计为两者之和，被退回的不计入。<span v-if="sec.table === 'output'">产值为内部产值统计（非计量认证）。</span></div></div>
  <section class="zb-card rv-k10" :id="aid('k10')" v-if="r.kpi10 && k10After === sec.key" v-show="!pager || curK === 'k10'"><div class="zb-ch"><ic n="chart"></ic><h2>产值与进度</h2><span class="zb-src">公司周报十项指标</span></div><kpi10 :d="r.kpi10" mode="report"></kpi10></section>
  </template>
  <section class="zb-card rv-media" :id="aid('media')" v-show="!pager || curK === 'media'"><div class="zb-ch"><ic n="camera"></ic><h2>现场影像</h2><span class="zb-n">{{ photos.length || f.photos || 0 }}</span><span class="zb-src">本期已提交日志所附照片</span></div>
    <div v-if="photos.length && !projecting" class="field-export">
      <span>勾选照片，附在已保存的报表末尾。原稿不变。</span>
      <button type="button" class="btn" @click="picks=[]" v-if="picks.length" :disabled="exporting">清空选择</button>
      <button type="button" class="btn primary" @click="downloadWord(true)" :disabled="!picks.length || exporting || savingReport">{{exporting?'正在生成…':'下载附图 Word · '+picks.length+' 张'}}</button>
    </div>
    <div class="ev-grid rv-ev" v-if="photos.length"><div v-for="p in photos" :key="p.id" class="field-print-pick"><ev-photo :src="p.thumb" :full="p.url" size="f" :time="p.time">{{ p.caption ? (p.time ? ' · ' : '') + p.caption : '' }}</ev-photo>
      <div class="field-print-actions"><button v-if="photoLogs[p.id]" type="button" class="zb-link" :aria-label="'查照片来源 '+p.caption+' '+p.time" @click="photoSource={...photoLogs[p.id],photoId:p.id}">查照片来源 <ic n="chevron"></ic></button>
      <label v-if="!projecting"><input type="checkbox" :value="p.id"  v-model="picks" :disabled="exporting" :aria-label="'附入文档 '+p.caption+' '+p.time">附入文档</label></div>
    </div></div>
    <div class="zb-empty" v-else>{{ f.photos ? '本期已提交日志附照片 ' + f.photos + ' 张；报表暂未附带照片清单，接入后在这里展示。' : '本期已提交日志没有附照片。' }}</div></section>
  </div>
  <div class="rv-pgn" v-if="pager && toc.length > 1"><button type="button" class="btn" :disabled="idx <= 0" @click="move(-1)">上一节</button><span class="tiny muted">{{ idx + 1 }} / {{ toc.length }}</span><button type="button" class="btn" :disabled="idx >= toc.length - 1" @click="move(1)">下一节</button></div>
  </div></div>
  <ai-note page="reports" v-if="!embed"></ai-note></div><load-state v-else loading :error="err" @retry="load"></load-state>`,
  data: () => ({ picks:[], exporting:false, docLang:"zh", returning:false, returnReason:"", dirty:false, photoSource:null, sourceCode:"", projecting:false, savingReport:false, versionNote:"", newer:null, retryDraft:false, sim:typeof isSim==="function" && isSim(), r: null, err: null, nar: {}, lists: {}, checked: {}, cur: "", pager: false }),
  computed: {
    // 能改稿（草稿 + 有起草权限）时是编辑框；已发布或只读时按公文排版直接阅读
    editable() { return this.r.status === "draft" && !this.r.superseded && !this.r.sources_changed && can("report_gen") && !(this.r.return_reason && can("report_publish")); },
    evidence() { return this.f.field_index || this.f.quantity_sources; },
    f() { return this.r.facts; },
    progressKey() { return this.r.template.sections.find(s=>s.table==="progress" && this.r.tables[s.key]?.rows?.length)?.key; },
    // 标题写明是哪一周 / 哪个月（RJ 10-11）：周报按报告起始日的 ISO 周（周一为一周开始）写“2026年第41周”，月报写“2026年10月”
    title() {
      const t = (this.r.template.title || "{project} 施工报告").replace("{project}", this.f.project), s = this.r.period_start || "";
      if (this.r.kind === "week" && s) { const [y, w] = isoWeek(s); return `${t}（${y}年第${w}周）`; }
      if (this.r.kind === "month" && s) return `${t}（${s.slice(0, 4)}年${+s.slice(5, 7)}月）`;
      return t;
    },
    nums() { return this.r.number_check.filter((x) => x.number); },
    tplIssues() { return this.r.number_check.filter((x) => x.issue); },
    step() { return reportStep(this.r, this.nums.length + this.tplIssues.length); },
    // U-18：有待核数字时逐条勾“已核实”（或改稿删掉）才能发布；已发布的不再要求
    numsLeft() { return this.r.status === "published" ? 0 : this.nums.filter((n) => !this.checked[n.field + n.number]).length; },
    // 设计 22：十项指标作为“产值与进度”一节，放在产值节之后（模板没有产值节时放在最后一节之后）；月报没有十项指标
    k10After() {
      const s = this.r.template.sections; if (!this.r.kpi10 || !s.length) return "";
      const o = s.find((x) => x.table === "output"); return (o || s[s.length - 1]).key;
    },
    // 现场影像：报表接口给出照片清单（r.photos：id、thumb、url、time、caption）时按 4:3 展示；没给就只写张数，不放示意图
    photoLogs() {
      const idx=this.evidence, links={};
      if(!idx?.days || !Array.isArray(this.f.photo_refs))return links;
      const days=new Map(idx.days.map(day=>[day.id,{day,entries:[]}]));
      const codes=new Set((this.f.progress||[]).map(x=>x.code));
      for(const row of idx.entries||[])if(codes.has(row.code)){
        for(const id of row.days||[])days.get(id)?.entries.push(row);
      }
      for(const ref of this.f.photo_refs)if(days.has(ref.log_id))links[ref.id]=days.get(ref.log_id);
      return links;
    },
    photos() { return Array.isArray(this.r.photos) ? this.r.photos : []; },
    toc() {
      const out = [];
      for (const s of this.r.template.sections) {
        out.push({ k: s.key, t: s.title.replace(/^[一二三四五六七八九十]+、/, "") });
        if (s.key === this.k10After) out.push({ k: "k10", t: "产值与进度" });
      }
      out.push({ k: "media", t: "现场影像" });
      return out;
    },
    curK() { return this.toc.some((t) => t.k === this.cur) ? this.cur : (this.toc[0] || {}).k; },
    idx() { return Math.max(0, this.toc.findIndex((t) => t.k === this.curK)); },
  },
  mounted() {
    // 手机（≤760px）按节切换；电脑端整篇在阅读面板里滚动
    this.mq = window.matchMedia("(max-width: 760px)"); this.pager = this.mq.matches; this.onMq = (e) => { this.pager = this.projecting || e.matches; }; this.mq.addEventListener("change", this.onMq);
    this.load();
  },
  unmounted() { if (this.mq) this.mq.removeEventListener("change", this.onMq); },
  methods: {
    go, can, roleOf,
    async downloadWord(photos) {
      if((photos && !this.picks.length) || this.exporting || this.savingReport)return;
      if(this.dirty){toast("请先保存改稿，确保下载的正文与本页一致。",true);return;}
      this.exporting=true;
      try {
        const urlDoc="/api/reports/"+this.r.id+"/docx", opts={raw:true,noQueue:true};
        const response=photos
          ? await POST(urlDoc,{photo_ids:this.picks,revision:this.r.revision,lang:this.docLang},opts)
          : await GET(urlDoc+"?lang="+this.docLang+"&revision="+this.r.revision,opts);
        if(!response.ok){
          const failure=await response.json().catch(()=>({}));
          throw new Error(failure.detail || "文档未能导出，请重试");
        }
        const url=URL.createObjectURL(await response.blob());
        const a=document.createElement("a");
        a.href=url; a.download=(this.r.kind==="week"?"周报":"月报")+"_"+this.r.period_start+"_R"+this.r.id+"_"+this.docLang+(photos?"_附图":"")+".docx";
        document.body.appendChild(a);a.click();a.remove();
        setTimeout(()=>URL.revokeObjectURL(url),60000);
      } catch(e){toast(e.message,true);}
      finally{this.exporting=false;}
    },
    project(on) {
      this.projecting=on; this.pager=on || this.mq.matches;
      this.$nextTick(()=>{
        (on ? this.$refs.leaveStage : this.$refs.startStage)?.focus({preventScroll:true});
        this.jump(this.curK);
      });
    },
    stageKey(e) {
      if (!this.projecting || this.sourceCode || this.photoSource || store.viewer || e.altKey || e.ctrlKey || e.metaKey) return;
      if (e.key==="Tab") {
        const nodes=[...this.$el.querySelectorAll('button:not(:disabled),a[href],[tabindex="0"]')].filter(x=>x.offsetHeight);
        if(!nodes.length)return;
        if(e.shiftKey && e.target===nodes[0]){e.preventDefault();nodes.at(-1).focus();}
        else if(!e.shiftKey && e.target===nodes.at(-1)){e.preventDefault();nodes[0].focus();}
        return;
      }
      if(!["ArrowLeft","ArrowRight","Escape"].includes(e.key))return;
      e.preventDefault();e.stopPropagation();
      if(e.key==="Escape")this.project(false);
      else this.move(e.key==="ArrowLeft"?-1:1);
    },
    aid(k) { return "rv" + this.r.id + "-" + k; },
    // 目录定位：手机切到该节，目录行滚回视口；电脑端在阅读面板内滚到该节（面板没限高时滚动页面）
    jump(k) {
      this.cur = k; this.lock = Date.now();
      this.$nextTick(() => {
        if (this.projecting && this.$refs.read) {
          this.$refs.read.scrollTop=0;
          if(!this.$el.contains(document.activeElement) || !document.activeElement.offsetHeight || document.activeElement.disabled) this.$refs.leaveStage?.focus({preventScroll:true});
        }
        const toc = this.$el.querySelector ? this.$el.querySelector(".rv-toc") : null, on = toc && toc.querySelector(".rv-toc-l a.on");
        if (this.pager) {
          if (on) on.scrollIntoView({ block: "nearest", inline: "center" });
          if (toc && toc.getBoundingClientRect().top < 0) toc.scrollIntoView({ block: "start" });
          return;
        }
        const p = this.$refs.read, el = document.getElementById(this.aid(k)); if (!p || !el) return;
        if (p.scrollHeight > p.clientHeight + 2) p.scrollTo({ top: Math.max(0, el.offsetTop - 2), behavior: "smooth" });
        else el.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    },
    move(d) { const t = this.toc[this.idx + d]; if (t) this.jump(t.k); },
    // 阅读面板滚动时目录跟着高亮当前节（点目录后的平滑滚动期间不抢）
    spy() {
      if (this.pager || Date.now() - (this.lock || 0) < 900) return;
      const p = this.$refs.read; if (!p) return;
      let k = "";
      for (const t of this.toc) { const el = document.getElementById(this.aid(t.k)); if (el && el.offsetTop - 24 <= p.scrollTop) k = t.k; }
      if (p.scrollTop + p.clientHeight >= p.scrollHeight - 4 && this.toc.length) k = this.toc[this.toc.length - 1].k;
      this.cur = k || (this.toc[0] || {}).k || "";
    },
    async load() {
      this.err=null;
      try {
        this.apply(await GET(`/api/reports/${this.id}`));
        // 列表只取最近的稿件，是否允许发布仍以服务端的事务校验为准。
        if(this.r.status==="draft" && can("report_gen"))await this.findVersion().catch(()=>{});
      } catch(e){this.err=e;}
    },
    secTitle(k) { const s = this.r.template.sections.find((x) => x.key === k); return s ? s.title : k; },
    listItems(k) { return (this.lists[k] || "").split("\n").filter((x) => x.trim()); },
    // 阅读排版：先整体转义，再把引用编号（[L333][S14]…）做成小标签、把数字守卫留下的数字标黄（只处理转义后的纯文本，不放行任何 HTML）
    prose(key, text) {
      let h = String(text || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
      h = h.replace(/\[([A-Z]{1,2}\d+)\]/g, '<span class="rv-cite">$1</span>');
      for (const n of this.nums.filter((x) => x.field === key)) {
        const num = String(n.number).replace(/[^0-9.]/g, "").replace(/\./g, "\\.");
        if (num) h = h.replace(new RegExp("(^|[^\\d.])(" + num + ")(?![\\d.])"), '$1<mark class="rv-guard" title="数字守卫：统计数据里没有这个数字">$2</mark>');
      }
      return h;
    },
    apply(r) {
      this.r = r; this.nar = {}; this.lists = {}; this.checked = {}; this.sourceCode = ""; this.photoSource=null;
      this.returning=false;this.returnReason="";this.dirty=false;
      this.retryDraft=!!r.sources_changed;
      this.versionNote=r.superseded?"同周期已有新稿，当前稿仅供对照":r.sources_changed?"起草后依据有变化，请重新核对":"";
      r.template.sections.forEach((s) => { if (s.type === "list") this.lists[s.key] = (r.narrative[s.key] || []).join("\n"); else this.nar[s.key] = recordText(r.narrative[s.key]) || ""; });
    },
    async findVersion() {
      const current=this.r;
      const list=await GET("/api/reports");
      if(this.r!==current)return this.newer;
      this.newer=list.find(item=>item.id!==current.id && item.kind===current.kind &&
        item.period_start===current.period_start && item.period_end===current.period_end &&
        !item.superseded && item.id>current.id);
      if(this.newer)this.versionNote=this.newer.status==="published"?"本期已有发布稿":"同周期已有新稿，当前稿仅供对照";
      return this.newer;
    },
    async regenerate(){
      if(this.savingReport || !this.retryDraft || this.newer)return;
      this.savingReport=true;
      try {
        if(await this.findVersion())return;
        const next=await POST("/api/reports",{kind:this.r.kind,ref_date:this.r.period_start,previous_id:this.r.id},{noQueue:true});
        this.newer={id:next.id,status:next.status};
        this.versionNote="新稿已生成，未发布";
      } catch(e){toast(e.message,true);}
      finally{this.savingReport=false;}
    },
    async save(status) {
      if(this.savingReport || this.versionNote || !this.editable)return;
      this.savingReport=true;
      const narrative = { ...this.nar };
      for (const k of Object.keys(narrative)) narrative[k] = preserveRecordPrefix(this.r.narrative[k], narrative[k]);
      Object.entries(this.lists).forEach(([k, v]) => (narrative[k] = v.split("\n").filter((x) => x.trim())));
      const verified = status === "published" ? this.nums.filter((n) => this.checked[n.field + n.number]).map((n) => ({ field: n.field, number: n.number })) : [];
      try {
        this.apply(await PUT(`/api/reports/${this.id}`, { narrative, status, verified, revision:this.r.revision, reason:this.returnReason }));
        toast(status === "published" ? "已发布" : status==="returned" ? "已退回工程主管改稿" : "已保存");
        this.$emit("changed");
      }
      catch(e){
        if(/报表已更新|已发布的报表|已退回，等待/.test(e.message)){
          this.versionNote="其他页面已更新，本次修改未写入";
          this.newer={id:this.r.id,status:/已发布的报表/.test(e.message)?"published":"draft"};
        } else if(/报表依据已变化|历史草稿/.test(e.message)){
          this.retryDraft=e.message.includes("报表依据已变化");
          this.versionNote=this.retryDraft?"起草后依据有变化，本次未发布":"当前是历史草稿，本次未发布";
          try { await this.findVersion(); } catch(err){toast(err.message,true);}
        } else toast(e.message,true);
      }
      finally { this.savingReport=false; }
    },
  },
};

// ---------------------------------------------------------------------------- 问工笔
const ASK_SAMPLES = {
  scribe: ["最近的施工日志记录了哪些作业？", "上周现场投入了多少人？"],
  safety: ["最近记录了哪些安全隐患？", "有哪些安全问题还没整改？"],
  quality: ["最近记录了哪些质量问题？", "近期有哪些工序需要验收或检测？"],
  dq: ["哪些日志的数据不完整或有异常？"],
  progress: ["本周有哪些关键作业滞后，原因是什么？", "哪些进度预警需要关注？"],
  output: ["最近一周的计划产值和实际产值分别是多少？"],
  report: ["上周的主要进展和问题是什么？"],
  brief: ["今天最需要关注的事项有哪些？"],
  chaser: ["这周催了谁，哪些还没处理？", "哪些事项已经升级到主管？"],
  dispatch: ["上次例会的行动项完成了几条？", "哪些行动项已经超期？"],
  archivist: ["最近有哪些停工或缺料事件？", "哪些部位已经有档案概况？"],
  circle: ["最近智能体在现场圈点评了什么？", "最近的 AI 精选有哪些？"],
  gate: ["未来两周哪些作业还不能开工？", "哪些开工条件还缺？"],
  material: ["哪些材料还没复试？", "哪些试块快到 28 天了？"],
  records: ["哪些隐蔽验收还缺照片？", "哪些作业疑似缺验收资料？"],
};
// 各 Agent 问答实际查询的数据（与后端 services/qa.py 的 SCOPES 一致）
const ASK_SCOPE = {
  scribe: "施工日志的内容与整理情况",
  safety: "安全隐患台账：隐患、等级、责任人、期限、整改与 AI 复核结论",
  quality: "质量问题与质控提醒台账，以及日志中记录的质量类问题",
  dq: "日志数据审核结果：预审评分和发现的问题",
  progress: "P6 计划、进度预警、关键作业滞后及原因",
  output: "周产值（实际与计划）、月末预测和产值分析",
  report: "已生成的周报、月报内容",
  brief: "今日简报与进度预警里需要关注的事项",
  chaser: "催办记录：提醒了谁、到第几级、延后情况和事项是否已处理",
  dispatch: "已确认的例会行动项和一句话指令派单的记录",
  archivist: "从日志归并出的停工、缺料、故障等索赔事件和部位档案概况",
  circle: "现场圈里智能体的点评、回答和 AI 精选理由",
  gate: "未来 14 天要开工作业的放行清单：开工结论和缺项",
  material: "材料票据、疑点、试块到期和复试台账",
  records: "隐蔽验收记录和疑似缺验收资料的作业",
};
const ASK_DEFAULT_SAMPLES = ["本周有哪些关键作业滞后，原因是什么？", "最近记录了哪些设备故障？", "上周现场投入了多少人？"];

// 会审记录沿用原问答。展示实时状态，历史只作为对照，不从旧回答拼动作。
const JointReview = {
  props: ["answer", "latest"],
  emits: ["open", "ask", "resume", "share"],
  template: `<section class="jr" aria-label="协同研判与处置跟踪">
    <div v-if="error" role="alert" class="small">{{ error }} <button class="btn sm" @click="refresh">重试</button></div>
    <template v-if="r">
      <div class="row wrap"><b>{{ r.subject }} · 协同研判</b><span class="grow"></span>
        <span class="small">{{ r.pending }} 待处理 · {{ r.finished }} 已处理</span>
        <button class="btn sm" @click="refresh" :disabled="busy">{{ busy ? '核对中' : '刷新进展' }}</button></div>
      <div class="jr-summary">{{ r.decision }}</div>
      <div class="jr-evidence" v-if="trace">
        <div class="row wrap small">
          <b>{{ trace.stale ? '需重新研判' : proposal ? '赶工会审' : '深度研判' }}</b>
          <span v-if="trace.code">{{ trace.code }}</span>
          <span class="jr-trust">{{ trace.confidence }}</span>
        </div>
        <template v-if="!trace.stale">
          <div class="jr-flow small" aria-label="研判执行过程">
            <span>任务规划 · {{ provider(trace.planner) }}</span><span>{{ trace.steps.length }} 项工具核查</span>
            <template v-if="proposal">
              <span>拟案 · {{ provider(proposal.draft) }}</span>
              <span v-if="proposal.rounds.length">三方质询</span>
              <span v-if="proposal.revision">答复 · {{ provider(proposal.revision) }}</span>
              <span v-if="proposal.rounds.length > 1">二次复核</span>
              <span v-if="talk?.moderator">分歧核查 · {{ provider(talk.moderator) }}</span>
              <span v-if="talk?.comparison">两案比选 · {{ provider(talk.comparison) }}</span>
            </template>
            <template v-else><span>{{ r.specialists.length }} 个专业</span><span>联合核查 · {{ provider(trace.merge) }}</span></template>
          </div>
          <details v-if="proposal?.experience" class="jr-evidence-list">
            <summary>项目复盘 · 匹配 {{ proposal.experience.total }} 组，初稿引用 {{ Object.keys(lessons).length }} 组</summary>
            <div class="small muted">按原作业编码和名称匹配。现场反馈仅供复核，试算天数由计划网络计算。</div>
            <div v-for="e in proposal.experience.items" :key="e.ref" class="small jr-step">
              <b>{{ e.summary }}</b>
              <div v-for="m in e.measures" :key="m.activity_code">{{ m.name }} · {{ m.action }}</div>
              <div v-if="lessons[e.ref]">{{ provider(proposal.draft) }} · 初稿意图 · {{ { adapt:'借鉴', avoid:'规避', verify:'待复核' }[lessons[e.ref].use] }}　{{ lessons[e.ref].reason }}</div>
              <div v-else class="muted">已提供，初稿未明确引用</div>
              <div v-if="e.comparison"><b>程序对照</b>　{{ e.comparison }}</div>
            </div>
          </details>
          <template v-if="proposal && proposal.rounds.length">
            <table class="jr-comparison jr-rounds">
              <caption>同版计划试算 · 基准完工 {{ proposal.rounds[0].trial.project.base }}</caption>
              <thead><tr><th>稿次</th><th>作业及剩余工期缩短比例</th><th>预计完工</th><th>项目提前</th></tr></thead>
              <tbody><tr v-for="(round,i) in proposal.rounds" :key="i">
                <td>{{ i ? '修订稿' : '初稿' }}</td>
                <td><div v-for="m in round.trial.measures" :key="m.activity_code">{{ m.name }} {{ m.cut }}%</div></td>
                <td>{{ round.trial.project.after }}</td><td>{{ round.trial.project.gain_days }} 天</td>
              </tr></tbody>
            </table>
            <div class="small" v-if="proposal.changes.length"><b>修订内容</b>　{{ proposal.changes.join('，') }}</div>
            <div class="small jr-key" v-if="proposal.rounds[1]?.trial.tradeoff"><b>节点取舍</b>　{{ proposal.rounds[1].trial.tradeoff }}</div>
            <template v-for="(round,i) in proposal.rounds" :key="'checks'+i">
              <div class="small jr-key" v-for="t in round.trial.feedback_checks" :key="t"><b>{{ i ? '修订稿' : '初稿' }} · 程序复核</b>　{{ t }}</div>
            </template>
            <details class="jr-evidence-list" v-for="(round,i) in proposal.rounds" :key="i">
              <summary>{{ i ? '修订稿 · 查看措施与二次复核' : '初稿 · 查看措施与三方质询' }}</summary>
              <div class="small" v-for="t in round.trial.targets">{{ t.name }} · 预计提前 {{ t.gain }} 天</div>
              <div class="tiny muted" v-if="round.trial.target_count > 5">仅列前 5 项节点，节点取舍按可见节点全量比较。</div>
              <ol><li v-for="m in round.trial.measures" :key="m.activity_code">
                <b>{{ m.name }} · {{ m.activity_code }} · 缩短 {{ m.cut }}%</b>
                <div>{{ m.action }}</div>
                <div>资源假设　{{ m.needs }}</div><div>待核条件　{{ m.risk }}</div>
                <div class="small muted">单独实施预计提前 {{ m.single }} 天，去掉此项组合收益减少 {{ m.marginal }} 天。</div>
                <div class="small" v-for="t in m.node_losses">仅移除此项，{{ t.name }}少提前 {{ t.days }} 天。</div>
                <div class="tiny muted" v-if="m.affected_nodes > 5">共影响 {{ m.affected_nodes }} 项节点，列出变化最大的 5 项。</div>
              </li></ol>
              <div v-for="(opinion,area) in round.reviews" :key="area" class="jr-step small">
                <b>{{ label[area] }} · {{ provider(opinion) }}{{ opinion.run_id ? ' #' + opinion.run_id : '' }}</b>
                <template v-if="opinion.data">
                  <span>　{{ opinion.data.activity_code }} · {{ stance[opinion.data.stance] }}</span>
                  <span v-if="opinion.matched_by_name" class="tiny muted">（按本轮唯一同名措施匹配）</span>
                  <div>{{ opinion.data.issue }}</div><div>核查要求　{{ opinion.data.check }}</div>
                </template>
                <div v-if="!i && proposal.revision?.data"><b>起草人答复</b>　{{ proposal.revision.data.responses[area] }}</div>
              </div>
            </details>
            <template v-if="talk?.moderator?.data">
              <div class="jr-step small">
                <b>主持人 · {{ decision[talk.moderator.data.decision] }}</b>
                <span v-if="trace.source_history_id" class="muted">　承接原会审 #{{ trace.source_history_id }}</span>
                <div>{{ readableOpinion(talk.moderator.data.reason) }}</div>
                <div>核查要求　{{ readableOpinion(talk.moderator.data.request) }}</div>
                <div v-if="talk.moderator.data.withheld.length">答复承诺暂缓、前稿仍列入　{{ talk.moderator.data.withheld.join('、') }}</div>
              </div>
              <table class="jr-comparison jr-alternatives" v-if="Object.keys(talk.options).length">
                <caption>重拟 · {{ provider(talk.redraft) }}　同一基准分别复算<br>不干预全线 {{ trace.proposal.rounds[0].trial.project.base }} · 初稿 {{ proposal.rounds[0].trial.project.after }}<span v-if="proposal.rounds[1]"> · 修订稿 {{ proposal.rounds[1].trial.project.after }}</span></caption>
                <thead><tr><th>备选</th><th>作业及缩短比例</th><th>全线提前</th><th>节点提前</th></tr></thead>
                <tbody><tr v-for="(opt,key) in talk.options" :key="key">
                  <td><b>{{ key }} 案</b></td>
                  <td><div v-for="m in opt.trial.measures" :key="m.activity_code">{{ m.name }} {{ m.cut }}%</div></td>
                  <td>全线提前 {{ opt.trial.project.gain_days }} 天 · {{ opt.trial.project.after }}</td>
                  <td><div v-for="t in opt.trial.targets">{{ t.name }} · {{ t.gain ? '提前 '+t.gain+' 天' : '不变' }}<div v-if="t.after" class="muted">{{ t.base }}<span v-if="t.after!==t.base"> → {{ t.after }}</span></div></div>
                    <span v-if="opt.trial.target_count > 5">仅列前 5 项</span></td>
                </tr></tbody>
              </table>
              <div v-for="(opt,key) in talk.options" :key="key" class="jr-step small">
                <div v-if="opt.blocks.length"><b>{{ key }} 案限制</b>　{{ opt.blocks.join('。') }}</div>
                <details class="jr-evidence-list">
                  <summary>{{ key }} 案 · 措施、资源与三方复审</summary>
                  <div v-if="opt.changes">相对前稿　{{ opt.changes.join('，') }}</div>
                  <div>预计完工　{{ opt.trial.project.after }}</div>
                  <ol><li v-for="m in opt.trial.measures" :key="m.activity_code">
                    <b>{{ m.name }} · {{ m.activity_code }} · 缩短 {{ m.cut }}%</b>
                    <div>{{ m.action }}</div><div>资源假设　{{ m.needs }}</div><div>待核条件　{{ m.risk }}</div>
                    <div class="muted">去掉此项后，全线提前天数减少 {{ m.marginal }} 天。<span v-if="m.without">预计完工 {{ m.without }}</span></div>
                  </li></ol>
                  <div class="jr-step" v-for="(o,area) in opt.reviews" :key="area">
                    <b>{{ label[area] }} · {{ provider(o) }}{{ o.run_id ? ' #' + o.run_id : '' }}</b>
                    <template v-if="o.data">
                      <span>　{{ o.data.activity_code }} · {{ stance[o.data.stance] }}</span>
                      <div>{{ o.data.issue }}</div><div>核查要求　{{ o.data.check }}</div>
                    </template>
                  </div>
                </details>
              </div>
              <div class="jr-step small" v-if="talk.comparison?.data">
                <b>综合比选 · {{ talk.pick === 'hold' ? '暂缓取舍' : '优先核查 ' + talk.pick + ' 案' }}</b>
                <div>{{ readableOpinion(talk.comparison.data.reason) }}</div>
                <div class="tiny muted">模型意见仅作核查线索。工期以复算表为准，现场状态以台账和人工核实为准。</div>
                <details class="jr-evidence-list"><summary>查看进度、安全、质量和资源取舍</summary>
                  <div v-for="(label,k) in dimensions" :key="k" class="jr-step"><b>{{ label }}</b>　{{ readableOpinion(talk.comparison.data[k]) }}</div>
                </details>
              </div>
            </template>
            <div class="tiny muted">程序提供 {{ proposal.considered }} / {{ proposal.eligible }} 项可试算作业，每稿最多选 3 项，缩短 1% 至 50%。提前天数由排程程序复算，不可相加。成本、资源可得性及现场效果未验证。</div>
          </template>
          <table class="jr-comparison" v-if="trace.scenarios.length">
            <caption>剩余工期试算 · 未改写计划</caption>
            <thead><tr><th>本作业缩短</th><th>项目预计完工</th><th>项目提前</th></tr></thead>
            <tbody><tr><td>原方案</td><td>{{ trace.scenarios[0].base }}</td><td>—</td></tr>
              <tr v-for="s in trace.scenarios" :key="s.cut"><td>{{ s.cut }}%</td><td>{{ s.after }}</td><td>{{ s.gain }} 天</td></tr></tbody>
          </table>
          <div class="small jr-key" v-for="s in highlights" :key="s.tool"><b>{{ s.label }}</b>　{{ s.detail }}</div>
          <details class="jr-evidence-list"><summary>查看取证过程与出处（{{ trace.steps.length }} 项）</summary>
            <ol><li v-for="s in trace.steps" :key="s.tool">
              <div class="row wrap"><b>{{ s.label }}</b><span class="jr-trust">{{ stepStatus[s.status] }}</span></div>
              <div>{{ s.detail }}</div><div class="small muted">{{ s.source }} · {{ s.reason }}</div>
            </li></ol>
            <div class="small" v-for="s in trace.scenarios" :key="s.cut">缩短 {{ s.cut }}% 后，<span v-for="t in s.targets" :key="t.name">{{ t.name }}预计提前 {{ t.gain }} 天。 </span></div>
            <div class="tiny muted">规划记录 {{ trace.planner.run_id || '未产生' }} · 联合核查记录 {{ trace.merge.run_id || '未产生' }}</div>
          </details>
        </template>
      </div>
      <div class="row wrap jr-actions">
        <button v-if="subjectTask" class="btn sm" :disabled="busy" @click="$emit('ask', r.repeat_query || ('深度研判 ' + subjectTask.ref))">{{ isProposal ? '重新拟案' : trace ? '重新深度研判' : '深度研判' }}</button>
        <button v-if="r.proposal_query && !isProposal" class="btn sm" :disabled="busy" title="拟定赶工方案，由进度、安全、质量分别质询" @click="$emit('ask', r.proposal_query)">自主拟案</button>
        <button v-if="proposal && !trace.source_history_id && ['verify','disputed'].includes(proposal.status) && !Object.keys(talk?.options || {}).length" class="btn sm" :disabled="busy" @click="$emit('resume', answer.history_id)">继续协商</button>
        <button v-if="canShare && proposal && !trace.stale && ['verify','disputed'].includes(proposal.status)" class="btn sm" :disabled="busy" @click="$emit('share',{hid:answer.history_id,proposal})">提交项目复盘</button>
        <button v-if="r.can_watch || r.watch" class="btn sm" :disabled="busy" @click="editWatch">{{ r.watch ? '管理关注' : '关注作业' }}</button>
        <button v-if="r.watched_from" class="btn sm" :disabled="busy" @click="openWatch">已关注 · 查看原清单</button>
        <span v-if="r.watch && !editing" class="small muted">已关注{{ r.watch.note ? ' · 个人备注　' + r.watch.note : '' }}</span>
      </div>
      <div class="jr-note" v-if="editing">
        <label class="small">个人关注要点（仅本人可见，不作为研判依据）<textarea class="in" v-model="note" maxlength="200" rows="2" placeholder="例如：下次核对钢筋验收记录和整改期限"></textarea></label>
        <div class="row wrap">
          <button class="btn primary sm" :disabled="saving" @click="saveWatch(false)">保存关注</button>
          <button class="btn sm" :disabled="saving" @click="editing=false">取消</button>
          <button class="btn ghost sm" v-if="r.watch" :disabled="saving" @click="saveWatch(true)">取消关注</button>
        </div>
      </div>
      <div class="tiny muted jr-providers"><span v-for="p in r.specialists" :key="p.agent" :title="p.run_id ? '运行记录 ' + p.run_id : '按规则核查'">{{ label[p.agent] }}Agent · {{ provider(p) }}</span></div>
      <p v-if="r.gaps.length" class="small">{{ r.gaps.join('、') }}未检出同作业在办记录，仍需核实。</p>
      <p v-if="r.missing.length" class="small">原出处 {{ r.missing.join('、') }} 已撤回或关联有变，需重新核实。</p>
      <p v-if="r.extra" class="small">另有 {{ r.extra }} 项待核实，当前清单未覆盖。</p>
      <div class="jr-step" v-for="t in r.tasks" :key="t.ref">
        <div class="row wrap">
          <button class="btn sm" :title="'查看原始记录 ' + t.ref" @click="$emit('open', t.ref)">{{ label[t.agent] }} · {{ t.ref }}</button>
          <b>{{ t.title }}</b><span class="grow"></span><span class="chip" :class="!t.active ? '' : t.overdue ? 'red' : 'blue'">{{ t.state }}</span>
        </div>
        <div class="row wrap small jr-state">
          <span>{{ t.level_name }}{{ t.agent === 'progress' ? '预警' : '等级' }}</span>
          <template v-if="t.agent !== 'progress'"><span>{{ t.owner || '责任人未指定' }}</span><span>{{ t.due || '期限待定' }}{{ t.overdue ? ' · 已逾期' : '' }}</span></template>
          <span v-if="t.nudged_at">上次催办 {{ time(t.nudged_at) }}</span>
          <span v-if="t.active">{{ t.next }}</span><span class="grow"></span>
          <button v-if="t.action && commander" class="btn sm" @click="prepare(t)" :disabled="busy || !!error">{{ t.action === 'assign' ? '拟派单' : '拟催办' }}</button>
          <button v-else class="btn sm" @click="$emit('open', t.ref)">查看记录</button>
        </div>
        <div v-if="t.changed" class="small jr-delta">研判时 · {{ t.previous }}　当前 · {{ t.state }}{{ t.owner ? ' · ' + t.owner : '' }}</div>
        <div v-if="t.check" class="small muted">核查建议 · {{ t.check }}</div>
        <div v-if="t.basis" class="small muted">{{ t.basis }}</div>
        <div v-if="t.cross_checks && t.cross_checks.length" class="small">调整计划前，先核对 {{ t.cross_checks.join('、') }} 的处理结果。</div>
        <div v-if="t.nodes.length" class="small muted">下游节点 · {{ t.nodes.join('、') }}（仅表示依赖关系）</div>
      </div>
      <div class="row wrap tiny muted mt"><span>核对时间 {{ time(r.checked_at) }} · 记录已保留，可继续追问</span><span class="grow"></span>
        <button v-if="r.tasks.some(t => t.active)" class="btn sm" @click="$emit('ask', '协同研判 ' + r.tasks.find(t => t.active).ref)">重新研判</button></div>
      <details v-if="answer.hist || r.changed || r.missing.length"><summary class="small">研判时的记录</summary><div class="small jr-original">{{ answer.answer }}</div></details>
    </template>
    <div v-else-if="busy" class="small">正在核对执行结果…</div>
  </section>`,
  data() { return { r: this.answer.review || null, busy: false, error: "", seq: 0, label: { progress: "进度", quality: "质量", safety: "安全" },
    stance: { revise: "要求修订", verify: "待核实", oppose: "反对" },
    decision: { keep: "保留当前稿", pause: "暂停重拟", redraft: "要求重拟" },
    dimensions: { progress: "进度", safety: "安全", quality: "质量", resources: "资源" },
    stepStatus: { ok: "已核对", gap: "资料缺口", conflict: "存在冲突", hold: "待处理", error: "工具不可用" },
    editing: false, note: "", watchRevision: "", saving: false }; },
  computed: {
    commander() { return AI_INPUT.commander(); },
    trace() { return this.r && this.r.investigation; },
    proposal() { return this.trace && this.trace.proposal; },
    talk() { return this.proposal?.negotiation; },
    canShare() { return warningAccess().writable && ["manager","eng_sup"].includes(roleOf()); },
    lessons() { return Object.fromEntries((this.proposal?.draft?.data?.lessons || []).map(l => [l.ref, l])); },
    isProposal() { return !!this.proposal || (this.r?.proposal_query && this.r.repeat_query === this.r.proposal_query); },
    subjectTask() { return this.r && this.r.tasks.find(t => t.active); },
    highlights() { return (this.trace.steps || []).filter(s => ["conflict", "error"].includes(s.status) || s.tool === "bottleneck" || (s.tool === "scenario" && s.status !== "ok")); },
  },
  mounted() {
    if (!this.r) this.refresh();
    this.update = e => {
      const fid = e && e.detail && e.detail.finding;
      const affected = fid && this.r && this.r.tasks.some(t => t.ref === "F" + fid);
      if ((this.latest || affected || e?.type === "zb-recovery-change") && !document.hidden) this.refresh();
    };
    window.addEventListener("zb-recovery-change", this.update);
    window.addEventListener("zb-command-done", this.update);
    window.addEventListener("focus", this.update);
    this.timer = setInterval(this.update, 60000);
  },
  unmounted() {
    this.seq++; clearInterval(this.timer);
    window.removeEventListener("zb-recovery-change", this.update);
    window.removeEventListener("zb-command-done", this.update);
    window.removeEventListener("focus", this.update);
  },
  methods: {
    time: fmtDT,
    provider(p) { return !p ? "未执行" : ({ not_run: "未执行", unavailable: "未取得意见", rule: "规则复核", mock: "离线模拟", recorded: "留存意见" }[p.provider] || "模型研判"); },
    readableOpinion(text) { return text.replace(/withheld/gi, "承诺未兑现清单"); },
    openWatch() { go("agents", { tab: "ask", hist: this.r.watched_from }); },
    editWatch() {
      this.note = this.r.watch?.note || "";
      this.watchRevision = this.r.watch?.revision || "";
      this.editing = true;
    },
    async saveWatch(remove) {
      if (this.saving) return;
      this.saving = true;
      const url = "/api/agent-reviews/" + this.answer.history_id + "/watch";
      try {
        if (remove) await DEL(url + "?revision=" + encodeURIComponent(this.watchRevision));
        else await PUT(url, { note: this.note, revision: this.watchRevision });
        this.editing = false;
        await this.refresh();
        window.dispatchEvent(new Event("zb-asked"));
        toast(remove ? "已取消关注" : "已保存，可在智能体页查看作业变化");
      } catch (e) { toast(e.message, true); } finally { this.saving = false; }
    },
    prepare(t) {
      if (!this.commander || !t.action || this.busy || this.error) return;
      const text = "协同研判 · " + (t.action === "assign" ? "派单 " : "催办 ") + t.ref;
      const review = { review_id: this.answer.history_id, ref: t.ref, review_version: t.review_version };
      AI_INPUT.req = { kind: "cmd", text, review, key: ++AI_INPUT.seq };
    },
    async refresh() {
      const seq = ++this.seq; this.busy = true;
      try {
        const now = await GET("/api/agent-reviews/" + this.answer.history_id, { quiet: true });
        if (seq !== this.seq) return;
        this.error = ""; this.r = now; this.answer.review = now;
      } catch (e) {
        if (seq === this.seq) { this.r = null; this.error = "无法核对最新台账，" + e.message; }
      } finally { if (seq === this.seq) this.busy = false; }
    },
  },
};
const NodeTransfer = {
  props: ["tr", "node", "latest", "busy"],
  emits: ["ask", "offer"],
  data() {
    const p = this.tr.inputs || {};
    return { donor: this.tr.sources[0]?.code || "", people: p.people ?? "", machines: p.machines ?? "",
      days: p.days ?? "", incoming: p.rates?.["调入"] ?? "", outgoing: p.rates?.["调出"] ?? "" };
  },
  computed: {
    canOffer() { return warningAccess().writable && this.latest && ["manager", "eng_sup"].includes(roleOf()); },
    selected() { return this.tr.sources.find(r => r.code === this.donor); },
    valid() {
      const counts = [this.people, this.machines, this.days];
      return this.selected && counts.every(v => v !== "" && Number.isInteger(+v) && +v >= 0)
        && +this.people + +this.machines > 0 && +this.days > 0 && +this.days <= this.selected.days
        && +this.incoming > 0 && this.outgoing !== "" && +this.outgoing >= 0;
    }
  },
  methods: {
    submit() {
      if (!this.valid || this.busy) return;
      this.$emit("ask", "假设从 " + this.donor + " 调" + this.people + "人" + this.machines + "台，借" + this.days
        + "个工作日，调入段日产" + this.incoming + "，调出段日产" + this.outgoing);
    }
  },
  template: `<section class="node-move">
    <div class="jr-summary" v-if="!tr.options.length">{{ tr.summary }}</div>
    <div v-if="tr.window" class="small">{{ tr.window }}</div>
    <div v-if="tr.options.length" class="move-choices">
      <section v-for="(r,i) in tr.options" :key="r.reference || i" class="move-choice">
        <div class="move-title">
          <strong>{{ r.ok ? (canOffer && r.reference ? '可提交核实' : '试算可保节点') : tr.inputs?.skip_price ? '仅比较工期' : '暂缓借调' }}</strong>
          <b :class="{ 'move-warning': !r.ok }">{{ r.status }}</b>
        </div>
        <p class="move-route">{{ r.source_code }} 调至 {{ node.focus_code }} · {{ r.people }} 人、{{ r.machines }} 台 · 借 {{ r.days }} 个工作日</p>
        <dl class="move-summary">
          <div>
            <dt>增量费用</dt>
            <dd v-if="r.cost">
              <strong v-if="r.cost.over" class="move-warning">超预算{{ r.cost.over_by != null ? ' ' + r.cost.over_by + ' ' + r.cost.currency : '' }}</strong>
              <span v-if="r.cost.labor != null && r.people || r.cost.machine != null && r.machines || r.cost.move != null">已知 {{ r.cost.subtotal }} {{ r.cost.currency }}</span>
              <span v-if="r.cost.limit != null">预算 {{ r.cost.limit }} {{ r.cost.currency }}</span><span v-else>预算未填</span>
              <span v-if="r.cost.missing?.length">待核{{ r.cost.missing.join('、') }}费用</span>
            </dd>
            <dd v-else>未核费用，不判断是否满足预算</dd>
          </div>
          <div>
            <dt>目标节点</dt>
            <dd><span>{{ tr.finish }} → {{ r.finish }}</span>
              <b>{{ r.delta === 0 ? '正好按期' : r.delta == null ? '偏差待核' : (r.delta > 0 ? '比目标晚 ' : '比目标早 ') + Math.abs(r.delta) + ' 天' }}</b></dd>
          </div>
          <div>
            <dt>调出段</dt>
            <dd><span>{{ r.donor_before }} → {{ r.donor_after }}</span>
              <b :class="{ 'move-warning': r.donor_loss>0 }">{{ r.donor_loss == null ? '影响待核' : r.donor_loss === 0 ? '不推迟' : (r.donor_loss>0?'推迟 ':'提前 ') + Math.abs(r.donor_loss) + ' 天' }}</b></dd>
          </div>
          <div><dt>全线完工</dt><dd><span>{{ r.project }}</span>
            <b>{{ r.line_change == null ? '与原排程对照' : r.line_change === 0 ? '不变' : (r.line_change > 0 ? '推迟 ' : '提前 ') + Math.abs(r.line_change) + ' 天' }}</b></dd></div>
        </dl>
        <p class="small" v-if="r.limits?.length"><b>开工仍受限</b> · {{ r.limits.join("、") }}</p>
        <p v-if="r.blocked.length || r.works_count" class="small move-warning">另有 {{ r.blocked.length }} 个里程碑、{{ r.works_count }} 项普通作业推迟。</p>
        <div class="small muted">日期为不借调 → 借调后。偏差按取整前排程计算。{{ r.cost ? '仅计借调期增量，不含窝工、机会损失等。' : '' }}</div>
        <div v-if="canOffer && r.reference" class="move-next">
          <button type="button" :class="['btn', {primary:r.ok}]" :disabled="busy" @click="$emit('offer',{node,option:r})">提交核实</button>
          <span class="small">{{ r.ok ? '核对两段日产、调出余量与归还日。核实不批准施工。' : '仅留受阻依据，不派工。' + (r.cost?.over ? '先调整报价或预算，再核调出影响。' : '请先核对限制条件。') }}</span>
        </div>
        <details class="move-detail">
          <summary>核对借还日期、费用明细与开工条件</summary>
          <div class="small muted" v-if="r.reference">试算编号 {{ r.reference }} · {{ node.milestone_code }} · 计划批次 #{{ node.import_id }}</div>
          <b>{{ r.source_code }} {{ r.source }} → {{ node.focus_code }} {{ tr.receiver }}</b>
          <div>{{ r.start }} 至 {{ r.end }}<span v-if="r.return_on"> · 拟于 {{ r.return_on }} 归还</span></div>
          <p v-if="r.cost_note">{{ r.cost_note }}</p>
        <table class="jr-comparison"><caption>原排程与本次假设 · 日期按整日显示</caption>
          <thead><tr><th>影响范围</th><th>不借调</th><th>借调后</th><th>借调期日产</th></tr></thead>
          <tbody>
            <tr><td>调入段完工</td><td>{{ r.receiver_before }}</td><td>{{ r.receiver_after }}</td><td>{{ r.incoming }} {{ tr.unit }}</td></tr>
            <tr><td>调出段完工</td><td>{{ r.donor_before }}</td><td>{{ r.donor_after }}</td><td>{{ r.outgoing }} {{ tr.unit }}</td></tr>
            <tr class="node-min"><td>目标节点</td><td>{{ tr.finish }}</td><td>{{ r.finish }}</td><td>—</td></tr>
            <tr><td>全线完工</td><td>{{ tr.project }}</td><td>{{ r.project }}</td><td>—</td></tr>
          </tbody>
        </table>
          <div>其他里程碑共 {{ tr.milestone_count }} 个，{{ r.blocked.length }} 个新增推迟。除调出段外，另有 {{ r.works_count }} 项普通作业完工推后。</div>
          <div v-for="m in r.blocked" :key="m.code"><b>{{ m.name }}</b>　{{ m.before }} → {{ m.after }}（推迟 {{ m.loss }} 天）</div>
          <div v-for="w in r.works" :key="w.code">{{ w.name }}　{{ w.before }} → {{ w.after }}（推迟 {{ w.loss }} 天）</div>
          <p v-if="!i">{{ tr.summary }}</p>
          <p>{{ r.basis }}</p>
          <p v-if="node.calc.delayed">{{ node.calc.arrival_text }} 本段试算开工日 {{ node.calc.delayed.start }}。</p>
          <p>开工条件 · {{ node.gates }}</p>
          <div class="muted">{{ tr.note }}</div>
        </details>
        <div class="jr-summary" v-if="r.guard">{{ r.guard.text }}</div>
      </section>
    </div>
    <details v-else><summary>核对到场、开工条件与计算依据</summary>
      <p v-if="node.calc.delayed">{{ node.calc.arrival_text }} 本段试算开工日 {{ node.calc.delayed.start }}。</p>
      <p>{{ node.gates }}</p><p>{{ tr.note }}</p>
    </details>
    <details v-if="latest && tr.sources.length" :open="!tr.options.length">
      <summary>按现场假设试算</summary>
      <form class="node-move-form" @submit.prevent="submit">
        <label>调出段<select class="in" v-model="donor" @change="incoming=outgoing=''"><option v-for="s in tr.sources" :key="s.code" :value="s.code">{{ s.name }} · {{ s.days }} 天</option></select></label>
        <div class="small">调入段为{{ tr.receiver }}。{{ selected?.start }} 至 {{ selected?.end }} 可比较最多 {{ selected?.days }} 个共同工作日。</div>
        <div class="row wrap">
          <label>人数<input class="in" type="number" v-model="people" @input="incoming=outgoing=''" min="0" max="99999" required></label>
          <label>设备台数<input class="in" type="number" v-model="machines" @input="incoming=outgoing=''" min="0" max="99999" required></label>
          <label>借用工作日<input class="in" type="number" v-model="days" min="1" :max="selected?.days" required></label>
          <label>调入后日产（{{ tr.unit }}）<input class="in" type="number" v-model="incoming" min="0.001" max="9999999" step="0.001" required></label>
          <label>调出后日产（{{ tr.unit }}）<input class="in" type="number" v-model="outgoing" min="0" max="9999999" step="0.001" required></label>
          <button class="btn primary sm" type="submit" :disabled="busy || !valid">联动复算</button>
        </div>
        <div class="small muted">更换调出段或调整人机后，请重新核实两段日产。只试算，不派工、不改计划。</div>
      </form>
    </details>
  </section>`
};

const NodeAnswer = {
  components: { NodeTransfer },
  props: ["n", "latest", "busy"],
  emits: ["ask", "offer"],
  computed: {
    calc() { return this.n.calc; },
    comparison() {
      const s = this.calc;
      if (!s.delayed) return [];
      const cuts = [...s.options];
      if (s.minimum?.cut && !cuts.some(r => r.cut === s.minimum.cut)) cuts.push(s.minimum);
      const rows = [{...s.base, label:"原条件"}];
      if (s.arrival?.kind !== "pending") rows.push({...s.delayed, label:"不赶工"});
      const trials = rows.concat(cuts.sort((a,b) => a.cut-b.cut).map(r => ({...r, label:"缩短 " + r.cut + "%"})));
      // 试算仍以排程日期为界，表中另对照 P6 原目标，沿用未取整的偏差。
      return trials.map(r => ({...r, gap: +(r.delta + (this.n.target_gap || 0)).toFixed(4)}));
    }
  },
  methods: { go },
  template: `<article class="jr node-answer">
    <strong>{{ n.heading }}</strong>
    <div v-if="n.notes?.length" class="jr-step small"><div v-for="note in n.notes" :key="note">{{ note }}</div></div>
    <template v-if="calc.transfer">
      <div class="small muted">{{ n.basis }}</div>
      <node-transfer :tr="calc.transfer" :node="n" :latest="latest" :busy="busy" @ask="$emit('ask',$event)" @offer="$emit('offer',$event)"></node-transfer>
    </template>
    <component :is="calc.transfer ? 'details' : 'div'">
    <summary v-if="calc.transfer">查看交面、实绩及单段赶工对照</summary>
    <div class="jr-summary">{{ n.lead }}</div>
    <div v-if="!calc.transfer" class="small muted">{{ n.basis }}</div>
    <div class="jr-step small">
      <div v-for="e in n.evidence" :key="e.code"><b>{{ e.name }}</b>　{{ e.progress }} · {{ e.resource }}</div>
      <div><b>开工条件</b>　{{ n.gates }}</div>
    </div>
    <div v-if="calc.delayed" class="jr-step">
      <b>{{ calc.arrival_text }} 本段试算开工日 {{ calc.delayed.start }}</b>
      <div class="jr-state">{{ calc.action }}</div>
      <table class="jr-comparison"><thead><tr><th>本段工期</th><th>所需日产</th><th>节点日期</th><th>{{ n.target_gap === null ? '对照试算日' : '对照目标' }}</th><th>全线完工</th></tr></thead>
        <tbody><tr v-for="r in comparison" :key="r.label" :class="{'node-min': r.cut && calc.minimum?.cut === r.cut}">
          <td>{{ r.label }}</td><td>{{ r.demand }}</td><td>{{ r.finish }}</td>
          <td>{{ r.gap > 0 ? '晚 ' + r.gap + ' 天' : r.gap < 0 ? '早 ' + -r.gap + ' 天' : n.target_gap === null ? '同日' : '按期' }}</td><td>{{ r.project }}</td>
        </tr></tbody></table>
    </div>
    <div class="small muted">{{ calc.note }}</div>
    </component>
    <details><summary>查看交接路径和其他紧前作业</summary><div class="small">{{ n.path }}</div><div class="small">{{ n.links }}</div></details>
    <div class="row wrap mt">
      <template v-if="latest && calc.delayed">
        <button v-if="!calc.transfer" class="btn sm" :disabled="busy" @click="$emit('ask','从哪个施工段调多少人、多少台设备，既能保住这个节点，又不会影响其他节点？')">从哪段调人和设备</button>
        <button v-if="calc.transfer" class="btn sm" :disabled="busy" @click="$emit('ask','取消借调')">取消借调</button>
        <button class="btn sm" :disabled="busy" @click="$emit('ask','清空全部假设，回到原计划')">清空假设</button>
        <button v-if="calc.slip || calc.arrival?.kind === 'pending'" class="btn sm" :disabled="busy" @click="$emit('ask','如果设备按时到场呢？')">设备按时到场呢</button>
        <button class="btn sm" :disabled="busy" @click="$emit('ask', calc.slip === 7 ? '那设备晚到3天呢？' : '那设备晚到7天呢？')">设备晚到 {{ calc.slip === 7 ? 3 : 7 }} 天呢</button>
        <button class="btn sm" :disabled="busy" @click="$emit('ask','按最新情况再算')">按最新情况再算</button>
      </template>
      <button class="btn sm" @click="go('planck',{node:n.milestone_code, batch:n.import_id})">查看节点倒查</button>
    </div>
  </article>`
};

// 借调复盘沿用提交时的原案，现场记录与当时的假设分列。
const TransferSnapshot = {
  props: ["item"],
  computed: {
    tr() { return this.item.transfer; },
    p() { return this.tr.proposal; },
    o() { return this.p.option; },
  },
  template: `<section class="jr small jr-step">
    <b>{{ p.milestone_code }} · {{ p.heading }}</b>
    <div>原试算 {{ tr.reference }} · 方案第 {{ tr.version }} 版 · 程序验算</div>
    <div class="jr-summary" role="status">{{ tr.status }}</div>
    <p v-if="tr.blocks.length && tr.status!==tr.blocks.join('。')" role="status" class="banner warn">{{ tr.blocks.join("。") }}</p>
    <div v-for="(m,i) in item.measures" :key="m.activity_code">{{ i ? '调出' : '调入' }} {{ m.activity_code }} · {{ m.name }}</div>
    <div>拟借 {{ o.people }} 人、{{ o.machines }} 台，{{ o.start }} 至 {{ o.end }} 共 {{ o.days }} 个工作日，拟于 {{ o.return_on }} 归还。</div>
    <div>调入、调出拟定日产分别 {{ o.incoming }}、{{ o.outgoing }} {{ p.unit }}，调出段推迟 {{ o.donor_loss }} 天。</div>
    <div v-if="o.cost?.complete">
      拟增 {{ o.cost.subtotal }} {{ o.cost.currency }} · 预算 {{ o.cost.limit }} {{ o.cost.currency }}。
      <b v-if="o.cost.over" class="move-warning">超预算 {{ o.cost.over_by || '' }}</b>
      <span>仅计借调期增量，不含窝工和机会损失。</span>
    </div>
    <div v-else>{{ o.cost_note || '原试算未核费用。' }}</div>
    <slot></slot>
    <details>
      <summary>查看原方案、报价依据和后续影响</summary>
      <p v-if="o.cost?.complete">{{ o.cost_note }}</p>
      <div>工种 {{ tr.trade }} · 设备机况 {{ tr.machine }}</div>
      <div>调出来源 {{ tr.source }} · 现场核实依据 {{ tr.evidence }}</div>
      <div>{{ o.basis }}</div>
      <div>设备计划到场 {{ p.arrival.planned }} · 假设到场 {{ p.arrival.expected || '待核' }}</div>
      <div v-if="p.handover?.note">{{ p.handover.note }}</div>
      <div>开工条件 · {{ p.gates }}</div>
      <div v-for="e in p.evidence" :key="e.code">{{ e.name }} · {{ e.progress }} · {{ e.resource }}</div>
      <table class="jr-comparison">
        <thead><tr><th>原试算</th><th>不借调</th><th>拟借调</th></tr></thead>
        <tbody>
          <tr><td>目标节点</td><td>{{ p.baseline.finish }}</td><td>{{ o.finish }}</td></tr>
          <tr><td>调入完工</td><td>{{ o.receiver_before }}</td><td>{{ o.receiver_after }}</td></tr>
          <tr><td>调出完工</td><td>{{ o.donor_before }}</td><td>{{ o.donor_after }}</td></tr>
          <tr><td>全线完工</td><td>{{ p.baseline.project }}</td><td>{{ o.project }}</td></tr>
        </tbody>
      </table>
      <div>{{ o.status }} · 节点偏差 {{ o.delta }} 天。另有 {{ o.blocked.length }} 个里程碑、{{ o.works_count }} 项普通作业推迟。</div>
      <div v-for="w in [...o.blocked,...o.works]" :key="w.code">{{ w.code }} {{ w.name }} · {{ w.before }} → {{ w.after }}，推迟 {{ w.loss }} 天</div>
      <div v-if="o.limits?.length">当时限制 · {{ o.limits.join("、") }}</div>
      <div v-if="o.guard">{{ o.guard.text }}</div>
    </details>
    <details v-if="tr.previous?.length">
      <summary>历次原方案与报价 · {{ tr.previous.length }} 版</summary>
      <div class="jr-step" v-for="v in tr.previous" :key="v.reference">
        <b>方案第 {{ v.version }} 版 · 试算 {{ v.reference }} · 记录第 {{ v.revision }} 版</b>
        <div>{{ v.proposal.option.start }} 至 {{ v.proposal.option.end }}，拟 {{ v.proposal.option.return_on }} 归还。</div>
        <div>拟借 {{ v.proposal.option.people }} 人 {{ v.proposal.option.machines }} 台 {{ v.proposal.option.days }} 日。两端日产 {{ v.proposal.option.incoming }}、{{ v.proposal.option.outgoing }} {{ v.proposal.unit }}。</div>
        <div>{{ v.trade }} · {{ v.machine }} · {{ v.source }} · {{ v.evidence }}</div>
        <div>{{ v.proposal.option.cost_note || '当时未报价' }} · {{ v.proposal.option.status }}</div>
      </div>
    </details>
    <details v-if="tr.history.length">
      <summary>核实及修订记录 · {{ tr.history.length }} 条</summary>
      <div class="jr-step" v-for="event in tr.history" :key="event.revision">
        <b>第 {{ event.revision }} 版 · {{ event.day }} · {{ event.actor }}</b>
        <div>{{ event.label }}</div><div>{{ event.evidence }}</div>
      </div>
    </details>
  </section>`
};

const TRANSFER_TASKS = {
  challenge: "质疑方案", verify: "补证核实", ack: "签收行动项", execute: "登记实际",
  absent: "确认未落实", unreturned: "登记未归还", returned: "登记已归还", review: "经理复评", cancel: "撤销待选事项"
};

// 项目复盘只接收服务端已留存方案的编号。未提交的私人会审不出现在清单中。
const RecoveryLedger = {
  components: { TransferSnapshot },
  props: ["source"], emits: ["close"],
  template: `<teleport to="body">
    <div class="modal-bg" @keydown.esc.stop="close">
    <section class="modal work-panel recovery-panel" tabindex="-1" role="dialog" aria-modal="true" :aria-label="offer ? '借调核实 · 项目复盘' : sharing ? '提交项目复盘' : '项目复盘'"
        style="width:680px;overflow-wrap:anywhere;line-height:1.6" ref="panel">
      <div class="row"><h2 class="grow">{{ offer ? '借调核实' : sharing ? '提交项目复盘' : '项目复盘' }}</h2>
        <button v-if="!sharing && !offer && item" class="btn sm" :disabled="busy" @click="refresh">刷新记录</button>
        <button ref="exit" class="btn sm" @click="close" :disabled="busy">关闭</button></div>
      <div class="banner warn" v-if="access.message">{{access.message}}</div>
      <div aria-live="polite" v-if="message" class="small"><b>{{ message }}</b></div>
      <fieldset :disabled="busy" style="margin:0;padding:0;border:none;min-width:0">
        <form v-if="offer" @submit.prevent="submitOffer" class="small">
          <b>试算 {{ offer.option.reference }} · {{ offer.node.milestone_code }} {{ offer.node.heading }}</b>
          <div>调出 {{ offer.option.source_code }} {{ offer.option.source }} → 调入 {{ offer.node.focus_code }} {{ offer.node.calc.transfer.receiver }}</div>
          <div>{{ offer.option.people }} 人、{{ offer.option.machines }} 台 · {{ offer.option.start }} 至 {{ offer.option.end }}，拟于 {{ offer.option.return_on }} 归还</div>
          <div>拟调入、调出段日产分别 {{ offer.option.incoming }}、{{ offer.option.outgoing }} {{ offer.node.calc.transfer.unit }}。调出段推迟 {{ offer.option.donor_loss }} 天。</div>
          <p v-if="!offer.option.ok" class="banner warn">{{ offer.option.status }}。仅保留原案和受阻依据，暂缓借调。</p>
          <div>{{ offer.option.cost_note || '本轮未核费用。' }}</div>
          <p class="muted">原方案、报价与以下依据供本项目经理、工程主管和安全主管查阅。个人对话不共享。提交后不自动派单、不批准施工。</p>
          <label v-if="revisable.length" class="f">提交方式<select class="in" v-model="amend" required>
            <option value="">请选择另存或修订</option>
            <option value="new">另存为独立方案</option>
            <option v-for="v in revisable" :key="v.id" :value="v.id">修订复盘 #{{ v.id }} · 试算 {{ v.reference }} · 方案第 {{ v.version }} 版</option>
          </select></label>
          <p v-if="amend && amend!=='new'" class="banner warn">原方案 {{ revisable.find(v=>v.id===amend)?.label }}。本次将留存旧版，新版须重新核实。</p>
          <label class="f">工种<input class="in" required minlength="2" maxlength="100" v-model.trim="checks.trade"></label>
          <label class="f">设备机况<input class="in" required minlength="2" maxlength="100" v-model.trim="checks.machine"></label>
          <label class="f">调出来源<input class="in" required minlength="2" maxlength="100" v-model.trim="checks.source" placeholder="班组、机组与可调余量的来源"></label>
          <label class="f">现场核实依据<input class="in" required minlength="2" maxlength="100" v-model.trim="checks.evidence" placeholder="填核对经过或凭据编号，不含个人信息"></label>
          <div class="row wrap mt">
            <button type="submit" class="btn primary" :disabled="busy || !checkedOffer">确认提交核实</button>
            <button type="button" class="btn" @click="close">取消</button>
          </div>
        </form>
        <template v-else-if="sharing">
          <p class="small">分享所选稿次的措施、资源假设、风险、试算日期与比选结论，供本项目经理、工程主管和安全主管复盘。个人对话和备注不共享。删除对话后，复盘仍保留。</p>
          <label class="f">选择稿次<select class="in" v-model="plan">
            <option v-for="(p,k) in plans" :value="k" :key="k">{{ titles[k] }}</option>
          </select></label>
        </template>
        <template v-else>
          <p v-if="transfer" class="small muted">经理选定和复评，工程主管核实，责任主管登记实际、归还及效果，安全主管只读。核实不批准施工。</p>
          <p v-else class="small muted">记录人工核实的结果。智能体下次拟案时可引用匹配的措施和结构化反馈。分享与登记均不代表批准施工。</p>
          <div v-if="items.length" class="row wrap">
            <label class="f grow" style="min-width:0">已分享方案<select class="in" :value="cid" @change="selectCase">
              <option v-for="p in items" :value="p.id" :key="p.id">#{{ p.id }} · {{ p.label }} · {{ p.measures.map(m=>m.name).join('、') }} · {{ p.entries.length }} 条反馈</option>
            </select></label>
            <button v-if="more" class="btn sm" @click="canDiscard() && run(()=>loadPage(true))">更多</button>
          </div>
          <p v-else-if="!busy" class="small">还没有复盘方案。项目经理或工程主管可从节点借调试算中“提交核实”，也可在赶工会审后“提交项目复盘”。</p>
          <div v-if="item" class="row wrap small muted">
            <span class="grow">复盘 #{{ item.id }} · 第 {{ item.revision }} 版 · {{ time(item.created_at) }} · 计划批次 {{ item.batch }}{{ item.previous ? ' · 原计划已换版，仅供查阅' : '' }}</span>
            <button v-if="access.writable && item.can_archive && !pending && !meeting" class="btn sm" @click="remove()">撤下方案</button>
          </div>
        </template>
        <transfer-snapshot v-if="transfer" :item="item" :key="item.id">
          <div v-if="canDraftMeeting" class="move-next">
            <button type="button" class="btn primary" @click="prepareMeeting">去例会拟行动项</button>
            <span class="small">尚无本案已确认的行动项。指定工程主管和期限，确认后再选定跟踪。</span>
          </div>
        </transfer-snapshot>
        <div v-for="m in (transfer ? [] : measures)" :key="m.activity_code" class="small" style="padding:9px 0;border-bottom:1px solid var(--line)">
          <b>{{ m.activity_code }} · {{ m.name }} · 拟缩短 {{ m.cut }}%</b>
          <div>{{ m.action }}</div>
          <div>资源假设　{{ m.needs }}</div><div class="muted">核实条件　{{ m.risk }}</div>
        </div>
        <div v-if="sharing" class="row wrap" style="margin-top:16px">
          <span class="small muted grow">分享后可单独登记反馈。</span>
          <button class="btn primary" @click="share">确认分享所选方案</button>
        </div>
        <template v-else-if="item">
          <p v-if="!transfer && item.current_holds?.length" class="banner warn" role="status">当前限制 · {{ item.current_holds.join('。') }}。请先处理原单，暂缓执行。</p>
          <p v-else-if="!transfer && item.changed && !item.tracking" class="banner warn" role="status">原案依据已变化，选定行动项前须重新会审。</p>
          <p v-if="!transfer && item.trial" class="small">原会审程序试算 · 全线 {{ item.trial.project.base }} → {{ item.trial.project.after }}。{{ item.trial.provider==='mock' ? '离线模拟' : '模型' }}{{ item.trial.pick && item.trial.pick!=='hold' ? '优先核查 '+item.trial.pick+' 案' : '未指定优先备选' }}。{{ item.trial.blocks.join('。') }}</p>
          <div v-if="item.tracking" class="jr-step small">
            <b>例会 #{{ item.tracking.meeting_id }} · 行动项 #{{ item.tracking.item_id }}</b>
            <div>{{ item.tracking.owner }} · 期限 {{ item.tracking.due }} · {{ item.previous ? (item.tracking.status==='done' ? '原单已办' : '原单未办结') : (item.tracking.status==='done' ? '行动项已办' : '行动项在办') }}</div>
            <div>经理选定跟踪 {{ time(item.tracking.linked_at) }} · {{ item.tracking.decision }}</div>
            <div v-if="item.tracking.ack_at">责任人签收 {{ time(item.tracking.ack_at) }} · {{ item.tracking.ack }}</div>
            <div v-if="item.tracking.executed_at">执行登记 {{ time(item.tracking.executed_at) }} · {{ item.tracking.execution }}，效果另核</div>
            <div class="row wrap mt" v-if="canWrite">
              <button type="button" class="zb-link" v-if="showActions" @click="openOriginal('meetings',{id:item.tracking.meeting_id})">查例会原件</button>
              <button type="button" class="zb-link" @click="openOriginal('rpt',{seg:'week'})">查看周报</button>
              <button type="button" class="zb-link" @click="openOriginal('meetings',{kind:'meeting_pack'})">查看例会底稿</button>
            </div>
            <div v-if="canWrite" class="tiny muted">按登记日期在对应周期核对复盘 #{{ item.id }}、行动项 #{{ item.tracking.item_id }}。周报由工程主管起草。</div>
          </div>
          <p v-else-if="item.cancelled && !transfer" class="small muted">经理已撤销待选事项，未执行。</p>
          <p v-else-if="pending" class="small muted">已有核实行动项，待经理选定跟踪。尚未登记执行。</p>
          <p v-else-if="!item.cancelled" class="small muted">尚未关联执行单。独立反馈只作人工陈述，不能证明方案已采纳或执行。</p>
          <section v-if="action==='link' && !item.choices.length && !step && !canDraftMeeting" class="jr-step small">
            <template v-if="!meeting">
              <div v-if="pending" role="status">已拟事项当前不可选。请核对原单、责任人和限制，勿重复派发。</div>
              <template v-else>
                <p>还没有匹配本案的已确认例会行动项。拟好后，请指定工程主管、期限和核实内容。</p>
                <button type="button" class="btn sm" @click="prepareMeeting">去例会拟行动项</button>
              </template>
            </template>
            <form v-else ref="meetingForm" tabindex="-1" @submit.prevent="confirmMeeting">
              <b>例会 · 拟行动项</b>
              <div>{{ meeting.raw || meeting.text }}</div>
              <label class="f">例会标题<input class="in" v-model.trim="meeting.title" required maxlength="60"></label>
              <label class="f">责任工程主管<select class="in" required v-model="meeting.owner_id">
                <option value="">请选择责任人</option>
                <option v-for="u in meeting.owners" :key="u.id" :value="u.id">{{ u.name }} · #{{ u.id }}</option>
              </select></label>
              <p v-if="!meeting.owners.length" class="banner warn">本项目没有可选的工程主管，暂不能派发。</p>
              <label class="f">行动期限<input type="date" class="in" :min="today" v-model="meeting.due_date" required></label>
              <label class="f">会议摘要<input class="in" required minlength="4" maxlength="180" placeholder="填写待核事项及要求，不含个人信息" v-model.trim="meeting.note"></label>
              <p>确认后保存本次例会，并通知责任人核实。请回到本复盘核对原文、手动选定。此操作不批准施工。</p>
              <div class="row wrap">
                <button class="btn primary sm" type="submit" :disabled="busy || !meeting.owners.length">确认例会并派发核实</button>
                <button class="btn sm" type="button" @click="meeting=null;error=''">取消</button>
              </div>
            </form>
          </section>
          <details v-else-if="action && !step" class="jr-step small" :open="action==='link'" :key="item.id+'-'+action">
            <summary>{{ actionTitle }}</summary>
            <form ref="trackingForm" @submit.prevent="track">
              <template v-if="action==='link'">
                <p>只选本案已确认的行动项。请按编号、作业和内容核对，选定跟踪不会重复派单或批准施工。</p>
                <label class="f">原行动项<select class="in" required v-model="taskId">
                  <option value="">请选择已确认事项</option>
                  <option v-for="t in item.choices" :key="t.id" :value="t.id">例会 #{{ t.meeting }} · 行动项 #{{ t.id }} · {{ t.owner }} · {{ t.due }} · {{ t.text }}</option>
                </select></label>
                <div v-for="t in item.choices" :key="t.id" v-show="!taskId || t.id===taskId" class="jr-step">
                  <b>例会 #{{ t.meeting }} · 行动项 #{{ t.id }} · {{ t.owner }} · {{ t.due }}</b>
                  <div>{{ t.text }}</div>
                </div>
              </template>
              <label class="f">依据或凭证编号（仅管理三岗可见）<input class="in" v-model.trim="proof" required minlength="4" maxlength="180"></label>
              <button class="btn sm primary" type="submit" :disabled="busy || (action==='link' && !taskId)">{{ actionTitle }}</button>
            </form>
          </details>
          <section v-if="tasks.length && !meeting" class="jr-step small">
            <div class="row wrap">
              <button v-for="k in tasks" :key="k" type="button" class="btn sm" :aria-pressed="step===k" @click="openStep(k)">{{ labels[k] }}</button>
            </div>
            <form v-if="step" :key="step" ref="stepForm" @submit.prevent="submitStep" class="mt">
              <b>{{ labels[step] }} · 复盘 #{{ cid }}<span v-if="item.tracking"> · 行动项 #{{ item.tracking.item_id }}</span></b>
              <p v-if="step==='challenge'">说明需要重新核查的资源、价格或现场条件。</p>
              <p v-if="step==='verify'">请按可调余量填写，并在依据中核对工种、设备机况、调出面、交面及报价。缺资源时如实填 0。</p>
              <p v-if="step==='ack'">签收只确认收到核实事项，不代表施工获准或已经借调。</p>
              <p v-if="step==='execute'">仅登记已发生的事实。请对照到场和产出记录填写，费用未知时留空，不能核为有效。</p>
              <p v-if="step==='execute' && firstArrival>lastArrival" class="banner warn">当前没有可登记的实到日期。请在原借调窗口内实际到场后核实，不能早于签收或晚于今天。</p>
              <p v-if="step==='absent'">核实资源未落实后，不计作已执行。请说明未落实的原因。</p>
              <p v-if="step==='review'">请对照执行、归还、两段产出、费用和目标，记录本轮结论与下期安排。未落实，或已归还且有成效反馈时，此次复评将办结原行动项。</p>
              <p v-if="step==='cancel'" class="banner warn">将撤销本复盘已确认、尚未选定的核实行动项。请核对原件并说明原因。</p>
              <label v-if="step==='execute'" class="f">实到日期<input type="date" class="in" required :min="firstArrival" :max="lastArrival" v-model="facts.day"></label>
              <label v-if="step==='returned'" class="f">归还日期<input type="date" class="in" required :min="actualDay" :max="today" v-model="facts.day"></label>
              <div v-if="step==='verify' || step==='execute'" class="row wrap">
                <label class="f grow">{{ step==='verify' ? '可调人数' : '实到人数' }}<input class="in" type="number" required min="0" max="10000" v-model.number="facts.people"></label>
                <label class="f grow">{{ step==='verify' ? '可调台数' : '实到台数' }}<input class="in" type="number" required min="0" max="10000" v-model.number="facts.machines"></label>
              </div>
              <template v-if="step==='execute'">
                <label class="f">调入段实际日产（{{ transfer.proposal.unit }}）<input class="in" type="number" required min="0" max="10000000000" step="any" v-model.number="facts.incoming"></label>
                <label class="f">调出段实际日产（{{ transfer.proposal.unit }}）<input class="in" type="number" required min="0" max="10000000000" step="any" v-model.number="facts.outgoing"></label>
                <label class="f">实际费用（{{ transfer.proposal.option.cost?.currency || '依原报价币种' }}，未核留空）<input class="in" type="number" min="0" max="1000000000000" step="0.01" v-model.number="facts.amount"></label>
              </template>
              <label class="f">本次核实依据或原因<textarea rows="2" class="in" v-model.trim="facts.evidence" minlength="4" maxlength="180" required placeholder="填写凭据或核查经过，不含个人信息"></textarea></label>
              <div class="row wrap">
                <button type="submit" class="btn primary sm" :disabled="busy || (step==='execute' && firstArrival>lastArrival)">{{ step==='absent' ? '提交未落实记录' : '确认'+labels[step] }}</button>
                <button type="button" class="btn sm" @click="step='';facts={};error=''">取消</button>
              </div>
            </form>
          </section>
          <h3>人工反馈 · {{ item.entries.length }} 条</h3>
          <div v-for="e in item.entries" :key="e.id" class="small" style="margin-bottom:10px">
            <div class="row wrap"><b class="grow">E{{ e.id }} · {{ kinds[e.kind] }}　{{ e.reason || e.code }} {{ e.resource }}</b>
              <span class="muted">{{ e.day }} · {{ e.role === 'manager' ? '项目经理' : '工程主管' }}</span>
              <button v-if="access.writable && e.can_revoke" @click="remove(e)" class="btn sm">撤回</button></div>
            <div>{{ e.evidence }}</div>
          </div>
          <form v-if="canWrite && !item.previous && choices.length && !meeting && !step" @submit.prevent="record">
            <div class="row wrap">
              <label class="f grow" style="min-width:145px">登记反馈<select class="in" required v-model="kind" @change="code='';resource='';reason=''">
                <option value="">请选择核实结果</option>
                <option v-for="k in choices" :key="k" :value="k">{{ kinds[k] }}</option>
              </select></label>
              <label class="f grow" v-if="kind" style="min-width:145px">核实日期<input type="date" required class="in" :max="today" v-model="day"></label>
            </div>
            <template v-if="kind">
              <label v-if="kind==='reject'" class="f">整案否决原因<select class="in" required v-model="reason">
                <option value="">请选择原因</option><option v-for="(v,k) in reasons" :key="k" :value="k">{{ v }}</option>
              </select></label>
              <label v-else class="f">原措施<select class="in" v-model="code" required @change="resource=''">
                <option value="">请选择作业</option><option v-for="m in (transfer ? measures.slice(0,1) : measures)" :key="m.activity_code" :value="m.activity_code">{{ m.activity_code }} · {{ m.name }}</option>
              </select></label>
              <label v-if="kind==='available' || kind==='missing'" class="f">资源名称 · 与原措施用词一致
                <input class="in" required minlength="2" maxlength="24" v-model.trim="resource" placeholder="从资源假设或施工安排中摘取名称"></label>
              <label class="f">核实依据或原因 · 上述三岗可查，原文不发送给模型
                <textarea class="in" required minlength="4" maxlength="180" rows="2" v-model.trim="evidence" placeholder="请填写核实经过或记录编号，不含个人信息"></textarea></label>
              <div class="row wrap"><span class="grow small muted">登记或撤回后，原会审需重新核查。</span>
                <button type="submit" class="btn primary">确认登记</button></div>
            </template>
          </form>
          <p v-else-if="item.previous || !canWrite" class="small muted">本记录仅供查阅。</p>
        </template>
      </fieldset>
      <div v-if="error" class="small" role="alert">{{ error }}
        <button v-if="!sharing && !offer && !item" class="btn sm" @click="refresh">刷新记录</button></div>
    </section>
    </div></teleport>`,
  data() {
    const currentDay = today();
    return { offer:this.source.offer, revisable:[], amend:"", checkedOffer:false, checks:{ trade:"", machine:"", source:"", evidence:"" },
      meeting:null, labels:TRANSFER_TASKS, step:"", facts:{}, sharing: !!this.source.hid, busy: false, error: "", message: "", items: [], more: false,
      titles: { draft:"初稿", revision:"修订稿", A:"备选 A", B:"备选 B" }, plan:"draft", cid:0,
      proof:"", taskId:"", kinds:{}, reasons:{}, kind:"", reason:"", code:"", resource:"", evidence:"", today:currentDay, day:currentDay };
  },
  computed: {
    access: warningAccess,
    canWrite() { return this.access.writable && ["manager","eng_sup"].includes(roleOf()); },
    showActions() { return can("dispatch") && featOn("cmd"); },
    pending() { return this.item?.pending || this.item?.transfer?.pending; },
    transfer() { return this.item?.transfer; },
    tasks() {
      if (!this.item || this.item.previous || !this.canWrite) return [];
      if (this.transfer) return this.transfer.actions.filter(k=>Object.hasOwn(this.labels,k));
      return this.pending && !this.item.tracking && roleOf()==="manager" ? ["cancel"] : [];
    },
    actualDay() { return this.transfer.history.find(e=>e.action==="execute")?.actual_day; },
    firstArrival() {
      const start = this.transfer.proposal.option.start, ack = this.item.tracking?.ack_at?.slice(0,10);
      return ack && ack > start ? ack : start;
    },
    lastArrival() {
      const end = this.transfer.proposal.option.end;
      return end < this.today ? end : this.today;
    },
    choices() {
      if (this.transfer) return this.transfer.actions.filter(k=>["reject","effective","ineffective"].includes(k));
      return Object.keys(this.kinds).filter(k=>k==="reject" ? roleOf()==="manager" && !this.item?.tracking :
        !this.item?.tracking || this.item.tracking.executed_at || !["effective","ineffective"].includes(k));
    },
    action() {
      if (!this.access.writable) return "";
      const p=this.item, t=p?.tracking;
      if (this.transfer) return !p.previous && this.transfer.actions.includes("link") ? "link" : "";
      if (!p || p.previous || p.cancelled || !p.trial || (!t && p.changed) || (p.current_holds?.length && (!t || t.ack_at))) return "";
      if (!t) return roleOf()==="manager" && !p.entries.length && !p.trial.blocks.length ? "link" : "";
      return !t.mine || t.executed_at ? "" : t.ack_at ? "execute" : "ack";
    },
    canDraftMeeting() {
      return this.transfer && this.action === "link" && !this.item.choices.length && !this.step && !this.pending && !this.meeting;
    },
    actionTitle() { return {link:"选定跟踪事项",ack:"签收行动项",execute:"登记执行依据"}[this.action]; },
    plans() {
      const p = this.source.proposal;
      return { draft:p.rounds[0], ...(p.rounds[1] ? {revision:p.rounds[1]} : {}), ...p.negotiation?.options };
    },
    item() { return this.items.find(p=>p.id===this.cid); },
    measures() { return this.sharing ? this.plans[this.plan].trial.measures : this.item?.measures || []; },
  },
  beforeUnmount(){this.endFocus?.()},
  mounted() {
    this.endFocus=focusPanel(this.$refs.panel);
    if (this.offer) this.run(async()=>{
      this.revisable = await GET("/api/recovery-offers/"+this.offer.option.reference);
      this.checkedOffer = true;
    });
    else if (!this.sharing) this.run(()=>this.loadPage(false,this.source.target || 0));
  },
  methods: {
    time: fmtDT,
    close() {
      if (this.busy || !this.canDiscard()) return;
      this.locate(0);
      this.$emit("close");
    },
    canDiscard() {
      return !(this.evidence || this.proof || this.facts.evidence || this.meeting?.note || this.offer && Object.values(this.checks).some(Boolean))
        || confirm("放弃未保存的复盘依据？");
    },
    locate(id) {
      // 只改变刷新定位，保留背后的问答，不再次提交 URL 中的问题。
      const url = new URL(location.href);
      if (!this.$refs.panel?.isConnected || !url.hash.startsWith("#/agents?")) return;
      const params = new URLSearchParams(url.hash.split("?")[1]);
      if (params.get("tab") !== "ask") return;
      params.delete("q");
      if (id) params.set("ledger", id); else params.delete("ledger");
      url.hash = "/agents?" + params.toString().replaceAll("+", "%20");
      history.replaceState(history.state, "", url);
    },
    refresh() {
      if (this.canDiscard()) this.run(()=>this.loadPage(false,this.cid));
    },
    selectCase(event) {
      if (!this.canDiscard()) { event.target.value = this.cid; return; }
      this.cid = Number(event.target.value);
      this.reset();
      this.message = "";
      this.locate(this.cid);
    },
    prepareMeeting() {
      this.run(async()=>{
        const draft = await GET("/api/meetings/recovery/"+this.cid);
        if (draft.revision !== this.item.revision) throw new Error("原复盘已变化，请刷新后核对。");
        this.meeting = {...draft, owner_id:"", due_date:"", note:""};
      });
    },
    confirmMeeting() {
      this.run(async()=>{
        const { revision, owner_id, due_date, title, note } = this.meeting;
        const result = await POST("/api/meetings/recovery/"+this.cid, { revision, owner_id, due_date, title, note });
        this.meeting = null;
        this.message = "已保存例会 #"+result.meeting_id+"、行动项 #"+result.item_id+"。请核对原文后手动选定。";
        await this.loadPage(false,this.cid);
        window.dispatchEvent(new Event("zb-recovery-change"));
      });
    },
    submitOffer() {
      this.run(async()=>{
        const [history_id,ordinal] = this.offer.option.reference.split("/").map(Number);
        const v = this.revisable.find(x=>x.id===this.amend);
        const revision = v ? {case_id:v.id,revision:v.revision} : {};
        const data = await POST("/api/recovery-offers", { history_id, ordinal, ...this.checks, ...revision });
        this.offer = null;
        this.cid = data.id;
        this.message = data.duplicate ? "已定位原方案，请核对留存内容。" : "已提交项目复盘，尚未派单。";
        await this.loadPage(false,data.id);
      });
    },
    openOriginal(route, params) {
      if (!this.busy && this.canDiscard()) go(route, params);
    },
    async openStep(action) {
      if (this.step && this.facts.evidence && !confirm("放弃未提交的核实内容？")) return;
      this.error = this.message = "";
      this.step = action;
      this.facts = {evidence:""};
      await this.$nextTick();
      this.$refs.stepForm?.scrollIntoView({block:"nearest"});
    },
    submitStep() {
      this.run(async()=>{
        const action = this.step;
        const body = {revision:this.item.revision, action, ...this.facts};
        if (action==="execute" && (body.amount==null || body.amount==="")) body.amount=null;
        if (this.item.tracking) body.item_id = this.item.tracking.item_id;
        await POST("/api/recovery-experience/"+this.cid+"/track", body);
        this.message=this.labels[action]+"已保存，请核对原单。";
        window.dispatchEvent(new Event("zb-recovery-change"));
        await this.loadPage(false,this.cid);
      });
    },
    reset() {
      this.step = "";
      this.facts = {};
      this.proof = this.taskId = this.kind = this.reason = this.code = this.resource = this.evidence = this.error = "";
      this.day = this.today;
      this.meeting = null;
    },
    async run(work) {
      if (this.busy) return;
      this.busy = true; this.message = this.error = "";
      try { await work(); }
      catch (e) { this.error = e.message; }
      finally {
        this.busy = false;
        await this.$nextTick();
        if (this.$refs.panel) {
          this.$refs.panel.scrollTop = this.error ? this.$refs.panel.scrollHeight : 0;
          if (!this.error && this.meeting) {
            this.$refs.meetingForm?.focus({preventScroll:true});
            this.$refs.meetingForm?.scrollIntoView({block:"start"});
          }
        }
      }
    },
    track() {
      this.run(async()=>{
        await POST("/api/recovery-experience/"+this.cid+"/track", {revision:this.item.revision, action:this.action, item_id:this.taskId || null, evidence:this.proof});
        this.message=this.actionTitle+"已保存，请核对原单。";
        window.dispatchEvent(new Event("zb-recovery-change"));
        await this.loadPage(false,this.cid);
      });
    },
    async loadPage(more=false, target=0) {
      const before = more ? this.items[this.items.length-1].id : 0;
      const data = await GET("/api/recovery-experience?before="+before);
      this.items = more ? this.items.concat(data.items) : data.items;
      this.more = data.more; this.reasons = data.reasons; this.kinds = data.kinds;
      this.today = data.today || today();
      this.reset();
      this.cid = target || (more ? data.items[0]?.id : this.items[0]?.id) || 0;
      if (target && !this.item && this.more) return this.loadPage(true,target);
      if (target && !this.item) this.error="未找到指定复盘，请核对项目和访问权限。";
      if (this.item) this.locate(this.cid);
    },
    share() {
      this.run(async()=>{
        const data = await POST("/api/agent-reviews/"+this.source.hid+"/share-plan", { plan:this.plan });
        this.sharing = false;
        this.message = data.duplicate ? "相同方案已分享，已打开原记录。" : "已分享所选方案。";
        await this.loadPage(false,data.id);
      });
    },
    record() {
      this.run(async()=>{
        const { kind, day, code, reason, resource, evidence } = this;
        await POST("/api/recovery-experience/"+this.cid, { revision:this.item.revision, kind, day, code, reason, resource, evidence });
        this.message = "反馈已登记。重新拟案时将核对最新记录。";
        window.dispatchEvent(new Event("zb-recovery-change"));
        await this.loadPage(false,this.cid);
      });
    },
    remove(entry) {
      if (!window.confirm(entry ? "撤回这条反馈？后续拟案将不再引用它。" : "撤下这套尚无反馈的方案？")) return;
      this.run(async()=>{
        const url = "/api/recovery-experience/"+this.cid+(entry ? "/entries/"+entry.id : "");
        await DEL(url+"?revision="+this.item.revision);
        this.message = entry ? "已撤回该条反馈。" : "方案已撤下。";
        if (entry) window.dispatchEvent(new Event("zb-recovery-change"));
        await this.loadPage(false,entry ? this.cid : 0);
      });
    },
  },
};

// 调查反馈由现场角色分别登记。读取任务不触发模型。
const InvestigationTasks = {
  emits:["close","changed"],
  template:`<teleport to="body"><div class="modal-bg" @keydown.esc.stop="close">
    <section ref="panel" tabindex="-1" class="modal work-panel" role="dialog" aria-modal="true" aria-label="调查任务"
        style="width:720px;line-height:1.65;overflow-wrap:anywhere">
      <div class="row"><h2 class="grow">调查任务</h2>
        <button class="btn sm" :disabled="busy" @click="load()">刷新</button>
        <button class="btn sm" ref="exit" :disabled="busy" @click="close">关闭</button></div>
      <p role="status" v-if="message" class="small">{{ message }}</p>
      <div class="small muted">当前计划 · 未结束 {{ items.filter(x=>x.state!=='closed').length }} 项。查看和登记不调用模型。</div>
      <p v-if="!enabled && !busy" class="small">主动调查已关闭，后台暂停新建和复评。</p>
      <p v-if="!busy && !items.length && !error" class="small">本批次还没有调查任务。启用主动调查后，系统会根据完整会审自动建立核查计划。</p>
      <fieldset :disabled="busy" v-if="items.length" style="margin:10px 0 0;padding:0;border:none;min-width:0">
        <label class="f">选择调查任务<select class="in" v-model="id" @change="reset">
          <option v-for="t in items" :key="t.id" :value="t.id">#{{t.id}} · {{t.name}} · {{t.title}}</option>
        </select></label>
        <template v-if="task">
          <div class="small muted">{{task.source}}会审 #{{task.inquiry}} · {{time(task.created)}} · {{task.code}}</div>
          <p><b>{{ task.title }}</b>　{{ task.question }}</p>
          <div v-if="task.findings?.length" class="row wrap small">
            <b>同作业在办单</b>
            <button v-for="f in task.findings" :key="f.id" class="btn sm" type="button" @click="openFinding(f.id)">
              {{f.area}} #{{f.id}} · {{f.state}}
            </button>
          </div>
          <div v-if="task.previous.length" class="small">同版未达预期记录　{{ task.previous.join('、') }}</div>
          <div v-if="task.alternative" class="small work-alternative">
            <b>{{ task.alternative.source }}复评 #{{ task.alternative.run_id }} · {{ task.alternative.label }}</b>
            <div>{{ task.alternative.proposal }}</div><div>采用前核实　{{ task.alternative.verify }}</div>
            <div class="muted">仅供人工比较，未批准实施。核实后请更新相关专业反馈。</div>
          </div>
          <p v-else-if="task.state==='review'" class="small">下次巡查有额度时优先复评，最多新增 1 次外部请求。相同事实不重复付费。</p>
          <p v-else-if="task.state==='failed'" class="small">复评未完成，未采纳建议。相同条件不重复请求，请核对新证据。</p>
          <p v-else-if="task.state==='check'" class="small">进度或复盘等依据已变化。请先巡查，按新依据重新核实。</p>
          <div class="small" v-for="c in task.checks" :key="c.area" style="border-top:1px solid var(--line);padding:9px 0">
            <div class="row wrap"><b class="grow">{{ c.priority ? '优先 · ' : '' }}{{ c.label }}　{{ c.status }}</b>
              <button v-if="c.writable" class="btn sm" @click="start(c.area)">登记{{c.label}}反馈</button></div>
            <div>{{ c.question }}</div>
          </div>
          <details v-if="task.events.length" :key="task.id" class="small jr-evidence-list">
            <summary>历史依据 · {{task.events.length}} 条</summary>
            <div v-for="e in task.events" style="margin:6px 0">
              <b>{{e.area}} · {{e.outcome}} {{e.measure}}</b>　{{time(e.at)}} · {{e.role}}{{ e.historical ? ' · 旧依据' : '' }}
              <div>{{e.evidence}}</div>
            </div>
          </details>
          <button v-if="task.can_close" class="btn mt" @click="start('close')">结束跟踪</button>
          <form v-if="area" class="mt" @submit.prevent="record">
            <label v-if="area!=='close'" class="f">{{ areaName }}核实结果
              <select class="in" required v-model="outcome" @change="measure=''">
                <option value="">请选择</option>
                <option v-for="(label,key) in outcomes" :key="key" :value="key">{{label}}</option>
              </select>
            </label>
            <label v-if="outcome==='ineffective'" class="f">未达预期的措施
              <select class="in" v-model="measure" required><option value="">请选择原措施</option>
                <option v-for="(label,key) in measures" :key="key" :value="key">{{label}}</option>
              </select>
            </label>
            <label class="f">{{ area==='close' ? '结束跟踪依据' : '核实依据或待补内容' }} · 管理三岗可见，原文不发给模型
              <textarea ref="note" class="in" v-model.trim="note" minlength="4" maxlength="180" required placeholder="填写凭证编号或核实经过，不含个人信息"></textarea>
            </label>
            <div class="row wrap"><span class="grow muted small">仅更新任务，不改变审批或计划。</span>
              <button type="button" class="btn" @click="reset">取消</button>
              <button class="btn primary" type="submit">{{ area==='close' ? '确认结束跟踪' : '确认登记' }}</button></div>
          </form>
        </template>
      </fieldset>
      <div v-if="error" role="alert" class="small">{{ error }}</div>
    </section>
  </div></teleport>`,
  data:()=>({items:[],id:Number(store.route.params.investigation)||0,outcomes:{},measures:{},busy:false,error:"",message:"",enabled:true,area:"",outcome:"",measure:"",note:""}),
  computed:{
    task(){ return this.items.find(t=>t.id===this.id); },
    areaName(){ return this.task?.checks.find(t=>t.area===this.area)?.label; }
  },
  mounted(){this.endFocus=focusPanel(this.$refs.panel);this.load()},
  beforeUnmount(){this.endFocus?.()},
  methods:{
    time:fmtDT,
    close(){if(!this.busy && (!this.note || confirm("放弃尚未登记的核实依据？")))this.$emit("close");},
    openFinding(id){
      if(this.busy || (this.note && !confirm("放弃尚未登记的核实依据？")))return;
      this.$emit("close");
      go("finding",{id});
    },
    reset(){this.area=this.outcome=this.measure=this.note=this.error=this.message="";},
    start(area){
      this.reset();this.area=area;if(area==="close")this.outcome="close";
      this.$nextTick(()=>{this.$refs.panel.scrollTop=this.$refs.panel.scrollHeight;});
    },
    async load(saved=false){
      if(!saved && this.note && !confirm("刷新将放弃未提交的核实依据，继续？"))return;
      this.busy=true;
      try{
        const data=await GET("/api/investigation-tasks");
        this.items=data.items;this.enabled=data.enabled;this.outcomes=data.outcomes;this.measures=data.measures;
        this.reset();
        if (!this.task && this.id) {this.error="当前计划已无这条调查，请核对作业后重新选择。";this.id=0;}
        else if (!this.task) this.id=this.items[0]?.id||0;
        if(saved)this.message="已登记，任务状态已更新。";
        this.$refs.panel.scrollTop=0;
      }catch(e){this.error=e.message;}finally{this.busy=false;}
    },
    async record(){
      if(this.busy||!this.task)return;
      this.busy=true;
      try{
        await POST("/api/investigation-tasks/"+this.id,{revision:this.task.revision,area:this.area==="close"?"":this.area,
          outcome:this.outcome,measure:this.measure,evidence:this.note});
        this.$emit("changed");await this.load(true);
      }catch(e){this.error=e.message;}finally{this.busy=false;}
    }
  }
};

const Ask = {
  components: { JointReview, ResourceLens, NodeAnswer, RecoveryLedger, InvestigationTasks },
  props: ["agent"],
  template: `<div class="ra-askp">
  <recovery-ledger v-if="ledger" :source="ledger" @close="ledger=null"></recovery-ledger>
  <investigation-tasks v-if="investigations" @close="investigations=false"></investigation-tasks>
  <section class="zb-card ra-chatc"><div class="zb-ch"><ic n="message"></ic><h2>对话</h2><span class="zb-n" v-if="msgs.length">{{ msgs.length }}</span><span class="grow"></span>
      <button v-if="canPin()" class="btn sm" @click="investigations=true">调查任务</button>
      <button v-if="canPin()" class="btn sm" @click="ledger={}">项目复盘</button>
      <span class="zb-src" :title="scopeLine">查询范围</span><span class="ra-scope" :title="scopeLine">{{ scopeLine }}</span></div>
  <div class="zb-body"><div class="chat col">
    <template v-for="(m, i) in msgs" :key="i"><div class="q">{{ m.q }}</div>
      <div class="a jr-box" v-if="m.a && (m.a.review || m.a.hist && m.a.joint)">
        <joint-review :answer="m.a" :latest="m.a.history_id === activeReview" @open="openRef" @ask="askAgain" @resume="askAgain('继续协商', $event)" @share="ledger=$event"></joint-review></div>
      <div class="a jr-box" v-else-if="m.a && m.a.node">
        <node-answer :n="m.a.node" :latest="i === msgs.length - 1" :busy="busy" @ask="askAgain" @offer="ledger={offer:$event}"></node-answer></div>
      <div class="a" :class="{ 'rs-answer': m.a.resource }" v-else-if="m.a">
        <resource-lens v-if="m.a.resource" :answer="m.a" :busy="busy" @ask="askAgain" @open="openRef"></resource-lens>
        <template v-else><span v-for="(seg, j) in split(m.a.answer)" :key="j"><span v-if="seg.ref" class="ref" role="link" tabindex="0" :title="'查看出处 ' + seg.ref" @keydown.enter.prevent="openRef(seg.ref)" @click="openRef(seg.ref)">{{ seg.ref }}</span><template v-else>{{ seg.t }}</template></span>
        </template><div class="tiny muted mt" v-if="m.a.hist">历史回答 · {{ m.a.hist }} · {{ m.a.oldName }}<span v-if="!m.a.chat">，追问将重新查询</span>
          <button type="button" v-if="i===msgs.length-1 && !unavailable && !m.a.chat && /^资源比选(?:\s|$)/.test(m.q) && samples.includes('资源比选')" :disabled="busy" class="btn sm" @click="resumeResources(m)">按最新数据试算</button>
        </div>
        <div class="tiny muted mt" v-else-if="m.a.chat">通用对话，未检索项目记录。可直接问项目情况或用 @名称 指定智能体。</div>
        <div class="tiny muted mt" v-else>{{ m.a.agent_name }}<span v-if="m.a.continued"> · 已结合上次提问重新查询</span> · 检索 {{ m.a.facts_count }} 条记录<span v-if="m.a.plan.date_from && m.a.plan.need.includes('logs')"> · 日志 {{ m.a.plan.date_from }} 至 {{ m.a.plan.date_to }}</span><span v-if="m.a.degraded"> · 已降级，请核对出处</span></div>
        <button v-if="m.a.comparison_batch" class="btn sm mt" @click="go('planck',{view:'cmp'})">核对当前两期计划</button>
        <div v-if="m.a.choices" class="row wrap mt"><button class="btn sm" v-for="c in m.a.choices" :key="c.ref" @click="askAgain(c.milestone_code ? c.milestone_code + (c.continuation ? ' ' + c.continuation : m.a.transfer_question ? ' 节点资源调配' : ' 节点怎么保住？') : c.query || '协同研判 ' + c.ref)">{{ c.subject }} · {{ c.ref }}</button></div>
        <div v-for="w in (m.a.watches || [])" :key="w.history_id" class="mt small">
          <button class="btn sm" @click="go('agents', { tab: 'ask', hist: w.history_id })">查看 {{ w.subject }}</button>
          <span v-if="w.note">　个人备注 · {{ w.note }}</span>
        </div>
        <button v-if="m.a.tracking_id" class="btn sm mt" @click="go('agents', { tab: 'ask', hist: m.a.tracking_id })">查看跟踪清单</button>
        <button v-if="m.a.patrol && i === msgs.length - 1" class="btn sm mt" :disabled="busy || patrolling" @click="runPatrol">{{ patrolling ? '正在巡查，模型会审可能需要一些时间…' : '立即巡查' }}</button>
        <div class="row wrap mt ask-pin" v-if="canPin() && !m.a.node_question && !m.a.watches && !m.a.joint && !m.a.tracking_id && !m.a.chat && !m.a.hist && !m.a.out_of_scope"><button class="btn sm" :disabled="!!m.pinned" @click="pin(m, '')"><ic n="pin"></ic>{{ m.pinned ? '已固定' : '固定' }}</button>
          <select class="in" :value="m.sub || ''" @change="pin(m, $event.target.value)" title="订阅后按周期自动重跑并通知">
            <option value="">{{ m.sub ? '取消订阅' : '订阅更新' }}</option><option value="daily">每天</option><option value="mon">每周一</option><option value="fri">每周五</option></select>
          <span class="tiny muted" v-if="m.sub">已订阅，按周期自动更新并通知</span></div></div>
      <div class="a" v-else-if="m.err" role="alert" style="color:var(--red)"><div>{{ m.err }}</div>
        <button v-if="m.stalePlan" class="btn sm mt" @click="go('planck',{view:'cmp'})">核对当前两期计划</button>
        <button v-else class="btn ghost sm" @click="q = m.q">重新编辑</button></div>
      <div class="a thinking" v-else><div class="spinner"></div>{{ /研判|联合排查|会诊|拆解任务/.test(m.q) ? '正在拆解任务，分专业核查并汇总依据…' : '检索中' }}</div></template>
    <div class="ra-samples" v-if="!msgs.length && !busy"><div class="tiny muted">可以这样问：</div><button class="zb-chip" v-for="s in samples" :key="s" @click="q = s; send()"><ic n="search"></ic>{{ s }}</button></div>
  </div></div></section>
  <div class="bottom-bar ra-askbar"><input class="in grow" v-model="q" @keydown.enter="!$event.isComposing && send()" :placeholder="placeholder" aria-label="输入问题或追问"><button class="btn primary" @click="send" :disabled="!q.trim() || busy">发送</button></div></div>`,
  async mounted() {
    const p = store.route.params;
    // 先去掉本次转问参数，再发出任何异步请求。失败、回退或刷新都不能重放。
    const launch = p.q && !p.hist && /[?&]q=/.test(location.hash);
    if (launch) this.setAskLocation();
    this.busy = true;
    try {
      if (p.hist) {
        const h = (await GET("/api/my-asks?history_id=" + encodeURIComponent(p.hist))).items.find(x => String(x.id) === String(p.hist));
        if (!h) { this.unavailable = "记录不存在或已删除，请重新选择智能体"; toast(this.unavailable, true); return; }
        this.$emit("active", h.mode === "custom" ? { custom: +h.agent, name: h.agent_name }
          : h.mode === "chat" ? { chat: true, name: "通用对话" } : { key: h.agent, name: h.agent_name || "工笔" });
        this.msgs.push({ q: h.question, a: { answer: h.answer, hist: fmtDT(h.created_at), history_id: h.id, joint: !!h.joint, oldName: h.mode === "chat" ? "通用对话" : h.agent_name || h.agent || "问工笔", action_target: h.action_target, chat: h.mode === "chat" } });
        await this.$nextTick();
      }
      if (this.agent && this.agent.custom) {
        const c = (await GET("/api/my-agents")).items.find(x => x.id === this.agent.custom);
        if (c) this.$emit("active", { custom: c.id, base: c.base, name: c.name });
        else this.unavailable = "原智能体已删除，历史回答仅供回看。请换个智能体。";
      }
    } catch (e) { this.unavailable = e.message; toast(e.message, true); }
    finally { this.busy = false; }
    if (launch && this.$el.isConnected && store.route.params === p) {
      this.q = p.q;
      this.send(null, p.plan_batch);
    }
  },
  data: () => ({ q: "", msgs: [], busy: false, patrolling: false, unavailable: "", ledger: /^[1-9]\d*$/.test(store.route.params.ledger) ? {target:Number(store.route.params.ledger)} : null, investigations:false }),
  computed: {
    activeReview() {
      const entry = [...this.msgs].reverse().find(m => m.a && (m.a.review || m.a.hist && m.a.joint));
      return entry && entry.a.history_id;
    },
    base() { return this.agent && (this.agent.custom ? this.agent.base : this.agent.key); },
    samples() {
      const list = ASK_SAMPLES[this.base] || ASK_DEFAULT_SAMPLES;
      if (["manager","eng_sup"].includes(roleOf()) && (!this.base || ["progress","analyst"].includes(this.base)))
        return [...list, "上周哪个分包人日投入最多、工效最低？", "资源比选"];
      return list;
    },
    placeholder() {
      if (this.unavailable) return this.unavailable;
      if (this.busy) return "正在处理，可先输入下一问";
      if (this.agent && this.agent.chat) return "继续对话，输入 @智能体名 可查询项目";
      if (!this.msgs.length) return "例：" + this.samples[0];
      const last = this.msgs[this.msgs.length - 1].a;
      if (last?.node?.calc?.transfer) return "可调整借调天数，或追问「设备晚到7天呢」";
      if (last?.node?.calc?.handover?.unit === "m") return "可追问前段累计完成多少米的假设，或问「设备晚到7天呢」";
      if (last?.node) return "追问「设备晚到7天呢」「那压缩15%呢」或「按最新情况再算」";
      if (last?.resource?.quote) return "追问「那预算改为3000元呢」或「每天最多8人1台」";
      if (last?.resource) return "追问「哪些不可比」「那本周呢」或选择作业试算";
      if (last?.review?.investigation?.proposal) return "追问「协商结果如何」「还有哪些疑点」或「哪些是自主判断」";
      if (last?.review?.investigation?.scenarios?.length) return "追问「哪个方案更好」「那改成15%呢」或「核查依据是什么」";
      if (last && (last.review || last.joint || last.tracking_id)) return "追问「还剩几项未闭环」「谁负责」或「影响哪些节点」";
      return AI_INPUT.commander() ? "继续追问，或输入「把这条派给…」核对动作卡" : "继续追问，或用 @名称 切换智能体";
    },
    scopeLine() {
      if (this.unavailable) return this.unavailable;
      if (this.agent && this.agent.chat) return "通用对话，未检索项目记录";
      const last = [...this.msgs].reverse().find(m => m.a && m.a.scope);
      return last ? last.a.scope : ASK_SCOPE[this.base] || "按问题查询有权查看的项目记录";
    },
  },
  methods: {
    go,
    async resumeResources(m){
      if(this.busy || this.unavailable)return;
      const draft=this.q;
      this.q="资源比选";
      await this.send(m.a.history_id);
      if(!this.q)this.q=draft;
    },
    askAgain(q, priorId = null) { if (!this.busy) { this.q = q; this.send(priorId); } },
    async runPatrol() {
      if (this.busy || this.patrolling) return;
      this.patrolling = true;
      try {
        await POST("/api/agent-patrol/run", {});
        if (!this.$el.isConnected) return;
        const draft = this.q;
        this.q = "查看后台巡查清单";
        await this.send();
        if (!this.q) this.q = draft;
      } catch (e) { toast(e.message, true); } finally { this.patrolling = false; }
    },
    setAskLocation(id = null) {
      const params = new URLSearchParams({tab:"ask"});
      if (id) params.set("hist", String(id));
      else {
        const p = store.route.params;
        for (const k of ["agent", "custom", "chat", "base"]) if (p[k]) params.set(k, p[k]);
      }
      const hash = "#/agents?" + params.toString();
      if (window.zbFlow?.replaceHash) window.zbFlow.replaceHash(hash);
      else history.replaceState(history.state, "", hash);
    },
    async send(priorId = null, planBatch = null) {
      const route = store.route, source = location.hash;
      const q = this.q.trim(); if (!q || this.busy) return;
      const addressed = /^[@＠]/.test(q);
      if (this.unavailable && !addressed) { toast(this.unavailable, true); return; }
      const last = [...this.msgs].reverse().find(x => x.a);
      this.busy = true;
      let m;
      try {
        if (!planBatch && AI_INPUT.commander() && looksLikeAction(q)) {
          const r = await POST("/api/ai/intent", { text: q });
          if (!this.$el.isConnected || this.q.trim() !== q) return;
          if (r.confident && r.intent !== "ask") {
            let text = q;
            if (/这条|该条|这项|该项|这件|这单|这个隐患|该隐患/.test(q) && !/F\d+/i.test(q)) {
              const id = last && last.a.action_target;
              if (!id) { toast("请明确写出一条整改单编号，如 F12，再核对动作卡", true); return; }
              text = q.replace(/这条|该条|这项|该项|这件|这单|这个隐患|该隐患/, id);
            }
            openAction(r.intent, text); this.q = ""; return;
          }
        }
        this.q = "";
        m = reactive({ q, a: null, err: "" }); this.msgs.push(m);
        const negotiating = Number.isInteger(priorId) || /自主拟案|多轮协商|继续协商|借鉴|历史经验|项目复盘|赶工经验|赶工复盘|哪些资源.*(落实|到位)|哪些(赶工)?措施.*有效|经理否决/.test(q) ||
          ((last?.a?.joint || last?.a?.tracking_id) && /协商|备选|比选|重拟|取舍|分歧|自主判断|预设规则/.test(q));
        if (!planBatch && this.agent && this.agent.chat && !addressed && !negotiating && !last?.a?.node_question && !isProjectQuestion(q) && !(last?.a?.resource && /^(那|请|再|只|预算|每天最多|限|哪些不可比|依据)/.test(q))) {
          const history = this.msgs.filter(x => x.a && x.a.chat).slice(-8).map(x => ({ q: x.q.slice(0, 1500), a: (x.a.answer || "").slice(0, 1500) }));
          m.a = { ...(await POST("/api/chat", { message: q, history })), chat: true };
        } else {
          const a = this.agent || {};
          m.a = await POST("/api/ask", { question: q, agent: a.custom || a.chat ? null : a.key, custom: a.custom,
            plan_batch: planBatch, previous_id: Number.isInteger(priorId) ? priorId : last && !last.a.chat ? last.a.history_id : null });
          this.unavailable = "";
          this.$emit("active", { key: m.a.agent, base: m.a.agent, custom: m.a.custom, name: m.a.agent_name || "工笔" });
        }
        if (m.a.history_id && this.$el?.isConnected && store.route === route && location.hash === source) {
          this.setAskLocation(m.a.history_id);
        }
        window.dispatchEvent(new Event("zb-asked"));
      } catch (e) {
        if (m) {
          m.err = e.message;
          m.stalePlan = !!planBatch && e.status === 409 && e.code !== "context_changed";
        } else toast(e.message, true);
      } finally {
        this.busy = false;
        if (m && this.$el && this.$el.isConnected) this.$nextTick(() => {
          if (!this.$el || !this.$el.isConnected) return;
          const entry = this.$el.querySelector(".chat > :last-child");
          const transfer = entry?.querySelector(".node-move");
          if (transfer) {
            entry.scrollIntoView({block:"start"});
          } else if (entry && entry.getBoundingClientRect().bottom > window.innerHeight - 68)
            entry.scrollIntoView({ block: m.a?.resource ? "start" : "center" });
        });
      }
    },
    split(text) {
      const out = []; let last = 0; const re = /\[([A-Za-z]+\d+)\]/g; let r;
      while ((r = re.exec(text))) { if (r.index > last) out.push({ t: text.slice(last, r.index) }); out.push({ ref: r[1] }); last = re.lastIndex; }
      if (last < text.length) out.push({ t: text.slice(last) });
      return out;
    },
    canPin() { return ["manager", "eng_sup", "safety_sup"].includes(roleOf()); },
    // 固定到首页 / 订阅（x_nudge 的“我的看板”显示）；分包单位与领导不开放
    async pin(m, schedule) {
      if (!m.a) return;
      try {
        const p = await POST("/api/nudge/pins", { question: m.a.effective_question || m.q, schedule, agent: m.a.agent, custom: m.a.custom });
        if (p.last_error) { toast("已固定，刷新失败，" + p.last_error, true); return; }
        m.pinned = true; m.sub = p.schedule;
        toast(schedule ? `已订阅（${p.schedule_name}），结果将通知并显示于首页看板` : "已固定到首页看板");
        if (typeof NUDGE !== "undefined") NUDGE.bump();
      } catch (e) { toast(e.message, true); }
    },
    openRef(ref) { if (/^L\d+$/.test(ref)) go("log", { id: ref.slice(1) }); else if (/^W\d+$/.test(ref)) go("alert", { id: ref.slice(1) }); else if (/^F\d+$/.test(ref)) go("finding", { id: ref.slice(1) }); else if (/^R\d+$/.test(ref)) go("report", { id: ref.slice(1) }); else if (/^C\d+$/.test(ref)) go("contract", { id: ref.slice(1) }); else go("progress", { tab: "plan", q: ref }); },
  },
};

// ---------------------------------------------------------------------------- 成效
const MetricsSources = {
  props: { rows: Array, canReview: Boolean, simulation: Boolean },
  emits: ["close", "changed"],
  template: `<zb-drawer wide title="成效数据来源" @close="close">
    <div class="ra-sources">
      <div class="banner warn" v-if="canReview && !access.writable">{{access.message}} 来源记录仅可查阅。</div>
      <div v-if="canReview && !item" class="seg" role="group" aria-label="来源核对">
        <button type="button" :class="{on:!review}" :aria-pressed="!review" @click="review=false">来源分布</button>
        <button type="button" :class="{on:review}" :aria-pressed="review" @click="openReview">逐条核验</button>
      </div>
      <template v-if="!review">
        <p class="small">每行按来源拆分运营总量，同一记录只计一次。实测还需满足计时、模型和处置条件。规则反馈和人工对照单独统计。</p>
        <table class="t ra-rt ra-distribution" aria-label="各类记录来源分布">
          <thead><tr><th>记录</th><th class="right">总量</th><th class="right" v-for="(label,key) in labels" :key="key">{{ label }}</th></tr></thead>
          <tbody><tr v-for="r in rows" :key="r.label"><td class="ra-rt-h">{{ r.label }}</td><td class="right" data-l="总量"><b>{{ r.total }}</b></td>
            <td class="right" v-for="(label,key) in labels" :key="key" :data-l="label">{{ r[key] ?? '—' }}</td></tr></tbody>
        </table>
      </template>
      <template v-else-if="!item">
        <p class="small">按原始凭据核验记录。先核对同批次的模型调用和关联原单，再核对日志、分类等产出。历史补录和试填不能转为现场新用。</p>
        <form class="ra-lookup" @submit.prevent="read(1)">
          <select class="in" v-model="kind" aria-label="记录类型" :disabled="loading" @change="query='';read(1)">
            <option v-for="(label,k) in kinds" :key="k" :value="k">{{ label }}</option>
          </select>
          <input class="in" inputmode="numeric" v-model.trim="query" :disabled="loading" :placeholder="kind === 'classify' ? '随手记编号' : '编号（可选）'" aria-label="按编号筛选" @input="page=null;err=null">
          <button type="submit" class="btn" :disabled="loading">查询</button>
        </form>
        <div class="small muted" v-if="kind === 'classify'">分类按随手记编号查询，须先核验随手记及模型调用。</div>
        <load-state v-if="loading || err" compact :loading="loading" :error="err" @retry="read(1)"></load-state>
        <template v-else-if="page">
          <div v-for="r in page.items" :key="r.id" class="ra-source-row">
            <div class="ra-source-header"><b>{{ kinds[kind] }} #{{ r.id }}</b><span class="chip">{{ labels[r.source] || r.source }}</span>
              <button type="button" class="zb-link" v-if="access.writable" @click="edit(r)">核对来源<ic n="chevron"></ic></button></div>
            <div class="ra-source-meta"><span>业务日 {{ r.business_date || '—' }}</span><span>录入 {{ fmtDT(r.recorded_at) || '—' }}</span>
              <span>录入人编号 {{ r.actor_id ?? '—' }}</span><span v-if="r.run_id">模型调用 #{{ r.run_id }}</span></div>
            <div class="ra-source-meta" v-if="kind === 'log'"><span>版本 {{ r.version }}</span>
              <span>提交 {{ fmtDT(r.submitted_at) || '—' }}</span><span>修改率 {{ r.edit_ratio == null ? '—' : pct(r.edit_ratio) }}</span>
              <span>审核人编号 {{ r.approved_by ?? '—' }} · {{ fmtDT(r.approved_at) || '—' }}</span></div>
            <div class="ra-source-meta" v-if="kind === 'run'"><span>{{ r.task }} · {{ r.provider }}</span>
              <span>请求 {{ r.request_count ?? '—' }} 次</span><span>{{ r.ok ? '成功' : '失败' }}{{ r.degraded ? ' · 规则降级' : '' }}</span></div>
            <div class="ra-source-meta" v-if="r.first_feedback"><span>首判 {{ r.first_feedback === 'confirmed' ? '属实' : '误报' }}</span>
              <span>反馈人编号 {{ r.first_actor }} · {{ fmtDT(r.first_time) }}</span></div>
            <div class="ra-source-meta" v-if="r.batch || r.evidence"><span>批次 {{ r.batch || '—' }}</span><span>凭据 {{ r.evidence || '—' }}</span></div>
            <div class="ra-source-meta" v-if="r.reviewed_at">核验人编号 {{ r.reviewed_by ?? '—' }} · {{ fmtDT(r.reviewed_at) }}</div>
            <div class="small" v-if="r.reason">{{ r.reason }}</div>
          </div>
          <div class="zb-empty" v-if="!page.total">当前条件下没有记录。</div>
          <nav class="zb-pg" v-if="page.total" aria-label="来源记录分页">
            <span>共 {{ page.total }} 条</span><span class="grow"></span>
            <button class="zb-pg-b" :disabled="page.page <= 1" @click="read(page.page - 1)">上一页</button>
            <span>{{ page.page }} / {{ Math.ceil(page.total / page.size) }}</span>
            <button class="zb-pg-b" :disabled="page.page * page.size >= page.total" @click="read(page.page + 1)">下一页</button>
          </nav>
        </template>
      </template>
      <div v-else class="ra-source-edit">
        <button class="zb-link" :disabled="saving" @click="back">返回核验列表</button>
        <div class="ra-source-header"><b>{{ kinds[kind] }} #{{ item.id }}</b><span class="chip">{{ labels[item.source] || item.source }}</span></div>
        <div class="ra-source-meta"><span>业务日 {{ item.business_date || '—' }}</span><span>录入 {{ fmtDT(item.recorded_at) || '—' }}</span>
          <span>录入人编号 {{ item.actor_id ?? '—' }}</span><span v-if="item.run_id">模型调用 #{{ item.run_id }}</span></div>
        <div class="ra-source-meta" v-if="item.batch || item.evidence"><span>原批次 {{ item.batch || '—' }}</span><span>原凭据 {{ item.evidence || '—' }}</span></div>
        <div class="small" v-if="item.reason">{{ item.reason }}</div>
        <form v-if="!check" @submit.prevent="prepare">
          <label class="field"><span class="f">核验结果</span><select class="in" required v-model="change.source">
            <option value="" disabled>请选择</option>
            <option v-if="allowField" value="field">现场核验（含手工对照）</option>
            <option value="trial">试填</option><option value="historical">历史补录</option><option v-if="allowField && item.reviewed_at" value="unknown">撤销核验</option>
          </select></label>
          <label class="field"><span class="f">批次编号</span><input required maxlength="48" class="in" autocomplete="off" v-model.trim="change.batch"></label>
          <label class="field"><span class="f">凭据编号</span><input required maxlength="96" class="in" autocomplete="off" v-model.trim="change.evidence"></label>
          <p class="small muted">只填可追溯的编号，可使用中英文、数字、点、短横线、下划线和斜线。勿填原文、姓名、密钥或文件路径。</p>
          <button type="submit" class="btn">核对变更</button>
        </form>
        <div v-else>
          <p>确认对{{ kinds[kind] }} #{{ item.id }} 执行“{{ actions[change.source] }}”。</p>
          <div class="ra-source-meta"><span>批次 {{ change.batch }}</span><span>凭据 {{ change.evidence }}</span></div>
          <p v-if="change.source === 'trial' || change.source === 'historical'" class="banner warn">标记为试填或历史补录后，此记录将无法再转为现场实测。</p>
          <p class="small">系统会保留业务原文，保存核验记录并重新统计。手写日志等人工对照单列。</p>
          <div class="ra-form"><button type="button" class="btn" :disabled="saving" @click="check=false;err=null">返回修改</button>
            <button type="button" class="btn primary" :disabled="saving" @click="save">{{ saving ? '保存中…' : '确认变更' }}</button></div>
        </div>
        <p v-if="err" role="alert" class="banner warn">{{ err.message || err }}</p>
      </div>
    </div></zb-drawer>`,
  data: () => ({
    labels: { field: "现场核验", historical: "历史补录", trial: "试填", mock: "离线模拟", simulation: "项目仿真", unknown: "来源未知", rule: "规则", manual: "人工" },
    actions: { field: "现场核验", historical: "标记为历史补录", trial: "标记为试填", unknown: "撤销核验" },
    kinds: { note: "随手记", log: "日志", media: "照片", report: "周/月报", run: "模型调用", alert: "预警", finding: "事项",
      classify: "随手记分类", ticket: "票据", mapping: "清单映射", event: "问答与基线" },
    review: false, kind: "note", query: "", page: null, err: null, loading: false,
    item: null, change: null, check: false, saving: false,
  }),
  computed: {
    access: warningAccess,
    allowField() { return !this.simulation && !["historical", "trial", "mock", "simulation"].includes(this.item.source); },
  },
  methods: {
    fmtDT, pct,
    close() { if (!this.saving) this.$emit("close"); },
    openReview() { if (!this.review) { this.review = true; this.read(1); } },
    async read(page) {
      if (this.loading || !this.canReview) return;
      if (this.query && (!/^[1-9]\d*$/.test(this.query) || !Number.isSafeInteger(+this.query))) { this.err = "请输入正整数编号"; return; }
      this.err = null;
      this.loading = true;
      try {
        const query = new URLSearchParams({ kind: this.kind, page });
        if (this.query) query.set("id", this.query);
        this.page = await GET("/api/metrics/sources?" + query);
      } catch (e) { this.err = e; this.page = null; }
      finally { this.loading = false; }
    },
    edit(item) {
      this.item = item;
      this.change = { source: "", batch: "", evidence: "" };
      this.check = false;
      this.err = null;
    },
    back() { this.item = null; this.read(this.page.page); },
    prepare() {
      const code = /^[a-zA-Z0-9\u4e00-\u9fff._\/-]+$/;
      if (!code.test(this.change.batch) || !code.test(this.change.evidence)) { this.err = "请检查批次和凭据编号的格式。"; return; }
      this.err = null;
      this.check = true;
    },
    async save() {
      if (!this.canReview || !this.access.writable || !this.check || this.saving) return;
      this.saving = true;
      this.err = null;
      try {
        await POST("/api/metrics/sources", { kind: this.kind, id: this.item.id, revision: this.item.revision, ...this.change });
        toast("已保存来源核验");
        this.$emit("changed");
        this.back();
      } catch (e) { this.err = e; }
      finally { this.saving = false; }
    },
  },
};

const Metrics = {
  components: { MetricsSources },
  // 概览和智能体表读取同一次响应，切换统计范围时不重新拼接另一时刻的数据。
  provide() { return { metricsSnapshot: () => this.m }; },
  template: `<div v-if="m" class="ra-met">
  <section class="zb-card ra-mk-card"><div class="zb-ch"><ic n="clock"></ic><h2>现场实测</h2>
    <span v-if="m.as_of" class="tiny muted" :title="m.as_of">截至 {{ fmtDT(m.as_of) }}</span><span class="grow"></span>
    <div class="ra-measure-actions"><button class="btn sm" @click="side = 'sources'">{{ canBase ? '来源分布与核验' : '来源分布' }}</button>
    <a class="btn sm" v-if="canBase" href="/api/metrics/export.csv" download><ic n="download"></ic>导出 CSV</a></div></div>
  <div class="zb-body">
    <div class="ra-sim" v-if="sim"><ic n="info"></ic><span>仿真项目仅供演示，全部记录排除在实测之外。</span></div>
    <div class="ra-measure-note" v-else>实测只统计来源已核验的样本。历史补录、试填、模拟和未知来源仅列入运营总量。现有计时不足以计算净节时和实际成本。</div>
    <div class="ra-mk" v-if="!sim">
    <div class="ra-mk-i"><b>{{ fmtN(dl.week_minutes.median, 2) }}<small> 分钟</small></b><span>{{ dl.cadence === 'week' ? '每人每周记录耗时' : '每份日志耗时' }}中位数（n={{ dl.week_minutes.n }}）<template v-if="dl.cadence === 'week'"> · 随手记中位数 {{ fmtN(dl.note_seconds.median) }} 秒/条</template></span></div>
    <div class="ra-mk-i"><b>{{ fmtN(dl.baseline_week_minutes, 2) }}<small> 分钟</small></b><span>手工对照{{ dl.cadence === 'week' ? '每周' : '每份' }}耗时（n={{ dl.manual_minutes.n }}）<template v-if="dl.cadence === 'week'"> · 手写日志 {{ fmtN(dl.manual_minutes.median, 2) }} 分钟 × {{ dl.workdays_per_week }} 天</template></span></div>
    <div class="ra-mk-i"><b>{{ pct(dl.time_saving) }}</b><span>记录耗时节省比例<template v-if="dl.time_saving === null"> · {{ dl.time_saving_note }}</template></span></div>
    <div class="ra-mk-i" v-if="'on_time_rate' in dl"><b>{{ dl.submitted >= 5 ? pct(dl.on_time_rate) : '—' }}</b><span>按时确认率（{{ sample(dl.on_time_count, dl.submitted) }}） · 随手记 {{ dl.notes }} 条</span></div>
    <div class="ra-mk-i"><b>{{ dl.edit_ratio.n >= 5 && dl.edit_ratio.median !== null ? pct(dl.edit_ratio.median) : '—' }}</b><span>AI 草稿修改率中位数（<template v-if="dl.edit_ratio.n < 5">样本不足，</template>n={{ dl.edit_ratio.n }}） · 人工改稿 {{ dl.edited_count }} 份</span></div>
    <div class="ra-mk-i"><b>{{ dl.edit_ratio.n >= 5 && dl.adopted_rate !== null ? pct(dl.adopted_rate) : '—' }}</b><span>草稿采纳率（修改率≤30%，{{ sample(dl.adopted_count, dl.edit_ratio.n) }}）</span></div>
    <div class="ra-mk-i"><b>{{ fmtN(m.reports.gen_seconds.median, 2) }}<small> 秒</small></b><span>周/月报生成用时中位数（实测计时 n={{ m.reports.gen_seconds.n }} 份） · 已核验 {{ m.reports.verified_count }} 份</span></div>
    <div class="ra-mk-i"><b>{{ fbN >= 5 && m.alerts.feedback_precision !== null ? pct(m.alerts.feedback_precision) : '—' }}</b><span>规则预警反馈命中率（<template v-if="fbN < 5">样本不足，</template>n={{ fbN }}） · 首判属实 {{ m.alerts.confirmed }} / 误报 {{ m.alerts.false_alarm }}</span></div>
    <div class="ra-mk-i"><b>{{ m.usage.active_users }}<small> 人</small></b><span>实测活跃用户 · 现场照片 {{ m.usage.photos }} 张</span></div>
    <div class="ra-mk-i"><b>{{ dl.manual_submitted }}<small> 份</small></b><span>已核验手工对照日志 · 计时 {{ dl.manual_minutes.n }} 份</span></div>
  </div>
  <div class="ra-operations"><b>运营总量</b><span>活跃 {{ op.usage.active_users }} 人</span><span>照片 {{ op.usage.photos }} 张</span>
    <span>随手记 {{ op.daily_log.notes }} 条</span><span>{{ dl.cadence === 'week' ? '周确认' : '日志提交' }} {{ op.daily_log.submitted }} 份</span>
    <span>手工对照 {{ op.daily_log.manual_submitted }} 份</span><span>人工改稿 {{ op.daily_log.edited_count }} 份</span><span>周/月报共 {{ m.reports.count }} 份，计时 {{ op.reports.gen_seconds.n }} 份（中位数 {{ fmtN(op.reports.gen_seconds.median, 2) }} 秒）</span>
    <span>当前数据缺口 {{ op.alerts.data_gaps_now ?? '—' }} 项，历史 {{ op.alerts.data_gaps_history }} 条，不计入预警命中率</span>
  </div>
  <div class="ra-mk-f"><div class="ra-bt">历史回测：<template v-if="bt">{{ btLine }} <a :href="bt.link">查看</a></template>
    <template v-else>还没有真实项目数据的回测，这里不显示回测数字。<a v-if="canBacktest" href="#/backtest">去上传多期 XER</a></template></div>
    <button class="zb-link" @click="side = 'ai'">大模型调用 {{ m.ai_runs.length }} 类<ic n="chevron"></ic></button><button class="zb-link" @click="side = 'base'">人工对照基线 {{ m.baselines.length }} 条<ic n="chevron"></ic></button>
    <details class="defs"><summary class="small zb-link">口径说明</summary><div class="ra-defs-pop"><div v-for="(v, k) in m.definitions" :key="k">{{ k }}：{{ v }}</div></div></details></div></div></section>
  <slot></slot>
  <metrics-sources v-if="side === 'sources'" :rows="m.sources" :can-review="canBase" :simulation="sim" @close="side = ''" @changed="load"></metrics-sources>
  <zb-drawer v-if="side === 'ai'" :title="'大模型调用 · ' + m.ai_runs.length + ' 类'" wide @close="side = ''"><template #head><span class="zb-src">运营留痕</span></template>
    <zb-paged :items="m.ai_runs" :size="12" :m-size="6" :fit="false" tag="table" cls="t ra-rt" unit="类"><template #head><thead><tr><th>用途</th><th v-if="multiProvider">模型来源</th><th class="right">次数</th><th class="right">成功</th><th class="right">平均耗时</th></tr></thead></template>
    <template #default="{ item: r }"><tr><td class="ra-rt-h"><span :title="r.label ? null : '内部调用类型，尚无中文名'">{{ r.label || r.kind }}</span></td><td v-if="multiProvider" data-l="来源">{{ providerName(r.provider) }}</td><td class="right" data-l="次数">{{ r.n }}</td><td class="right" data-l="成功">{{ r.ok }}</td><td class="right" data-l="平均耗时">{{ fmtN(r.avg_latency_s) }} 秒</td></tr></template>
      <template #empty><div class="zb-empty">还没有大模型调用记录。</div></template></zb-paged>
    <div class="small mt"><template v-if="!multiProvider && m.ai_runs.length">模型来源均为{{ providerName(m.ai_runs[0].provider) }}。 </template>本表保留各来源的原始记录，实测成功率见智能体表。</div></zb-drawer>
  <zb-drawer v-if="side === 'base'" :title="'人工对照基线 · ' + m.baselines.length + ' 条'" wide @close="side = ''"><template #head><span class="zb-src">人工填报</span></template>
    <div class="tiny muted">记录同岗位手工作业的实际用时。此处显示最近 30 条填报记录，周报用时单列，不加到手写日志基线。<template v-if="!canBase">由系统管理员录入。</template></div>
      <div class="ra-form mt" v-if="canBase"><select class="in" v-model="b.kind"><option value="report_week">手工编周报</option><option value="report_month">手工编月报</option><option value="log_collect">收集汇总日志</option><option value="p6_update">手工更新P6进度</option></select>
        <input class="in ra-num" type="number" aria-label="用时（分钟）" v-model.number="b.minutes" placeholder="分钟"><input class="in ra-who" aria-label="填报人" maxlength="40" v-model="b.who" placeholder="填报人">
        <label class="ra-baseline-day small">业务日（选填）<input class="in" type="date" v-model="b.sample_date"></label>
        <input class="in grow" aria-label="说明" maxlength="300" v-model="b.note" placeholder="说明"><button class="btn" :disabled="saving" @click="addBase">{{ saving ? '记录中…' : '记录' }}</button></div>
      <zb-paged class="mt" v-if="m.baselines.length" :items="m.baselines" :size="12" :m-size="6" :fit="false" tag="table" cls="t ra-rt">
        <template #head><thead><tr><th>基线</th><th>用时</th><th>填报</th><th>业务日</th><th>录入时间</th></tr></thead></template>
        <template #default="{ item: x }"><tr><td class="ra-rt-h">{{ kinds[x.kind.replace('baseline.', '')] }} <span v-if="x.id">#{{ x.id }}</span></td><td data-l="用时">{{ x.minutes }} 分钟</td><td class="small" data-l="填报">{{ x.who }} {{ x.note }}</td><td data-l="业务日">{{ x.sample_date || '—' }}</td><td class="tiny muted" data-l="录入时间">{{ fmtDT(x.at) }}</td></tr></template></zb-paged>
      <div class="zb-empty" v-else>还没有手工汇总或更新记录。手写日志计时由技术员在记录页提交。</div></zb-drawer></div>
  <load-state v-else :loading="!err" :error="err" @retry="load"></load-state>`,
  data: () => ({ m: null, err: null, side: "", saving: false, request: 0, b: { kind: "report_week", minutes: null, who: "", note: "", sample_date: "" },
    kinds: { report_week: "手工编周报", report_month: "手工编月报", log_collect: "收集汇总日志", p6_update: "手工更新P6进度" },
    kindName: { "log.draft": "日志生成", "alert.explain": "预警分析", "report.week": "周报", "report.month": "月报", "qa.plan": "问答规划", "qa.answer": "问答回答", "ai.test": "连通测试" } }),
  computed: {
    dl() { return this.m.daily_log; },
    op() { return this.m.operations; },
    sim() { return isSim() || this.m.ai_adoption.simulation; },
    fbN() { return (this.m.alerts.confirmed || 0) + (this.m.alerts.false_alarm || 0); },   // 预警人员反馈样本数（确认属实 + 误报）
    canBase: () => roleOf() === "admin",   // 人工对照基线只有系统管理员能录（后端 metrics_ops），其他岗位不放假按钮
    multiProvider() { return new Set((this.m.ai_runs || []).map((r) => r.provider)).size > 1; },
    // 历史回测只留一行：只引用“真实项目数据”的最新一次（后端 metrics_brief），完整内容在 #/backtest（同一信息只一个完整展示位）
    bt() { return this.m.backtest || null; },
    canBacktest: () => roleOf() === "eng_sup",
    btLine() {
      if (this.bt.first_decisions) {
        const c=this.bt.first_decisions.node;
        return (this.bt.source_name || "真实项目数据")+" · 回测 #"+this.bt.id+" · 历史节点首报 · 命中 "+c.tp+" · 误报 "+c.fp+" · 漏报 "+c.fn+" · 正确未报 "+c.tn+" · 待核 "+c.unknown+" · 未核现场送达";
      }
      const b = this.bt, kn = b.precision_n ? `（${b.precision_k}/${b.precision_n}）` : "";
      const prec = b.precision !== null && b.precision !== undefined ? `${(b.precision * 100).toFixed(1)}%${kn}` : (b.precision_n ? `样本不足${kn}` : "无预警样本");
      const out = [`回测于 ${String(b.at || "").slice(5, 10)}（${b.source_note || "真实数据，不在仿真时间线内"}）`, `${b.periods} 期`, `样本 ${b.samples}`, `命中率 ${prec}`];
      if (b.recall !== null && b.recall !== undefined) out.push(`召回率 ${(b.recall * 100).toFixed(1)}%`);
      out.push(`数据缺口 ${b.data_gaps} 个不计入`);
      if (b.weak) out.push("只有 2 期，弱口径");
      return out.join(" · ");
    },
  },
  mounted() { this.load(); },
  methods: {
    fmtN, pct, fmtDT,
    sample(k, n) { return n ? (n < 5 ? "样本不足，" : "") + k + "/" + n + " 份" : "还没有合格样本"; },
    providerName(id) {
      return { jiaorong: "交融", deepseek: "DeepSeek", mock: "离线模拟", disabled: "已关闭" }[id] || id;
    },
    async load() {
      this.err = null;
      const request = ++this.request;
      try {
        const m = await GET("/api/metrics");
        if (!m?.operations?.ai_adoption || !Array.isArray(m.sources)) throw new Error("缺少分来源统计，请核对服务版本后重试。");
        if (m.project_id !== store.me?.project?.id) throw new Error("当前项目已变更，请刷新后重新核对。");
        if (request === this.request) this.m = m;
      } catch (e) {
        if (request === this.request) { this.m = null; this.err = e; }
      }
    },
    async addBase() {
      if (this.saving) return;
      if (!(this.b.minutes > 0 && this.b.minutes < 1440)) { toast("用时须大于 0 且小于 1440 分钟", true); return; }
      this.saving = true;
      try {
        await POST("/api/metrics/baseline", { ...this.b, sample_date: this.b.sample_date || null });
        this.b.minutes = null; this.b.note = ""; this.b.sample_date = "";
        toast("已记录");
        await this.load();
      }
      catch (e) { toast(e.message, true); }
      finally { this.saving = false; }
    },
  },
};

/// 设置页当前分区：催办规则（x_nudge.js 的 NudgeRules，挂在本页底部插槽）按它决定显示，只在“催办规则”分区出现
const SETTINGS_UI = reactive({ sec: "" });
const Settings = {
  template: `<div class="ra-set"><page-head :page="isAdmin ? 'settings_admin' : 'settings_user'"><template #meta>{{ isAdmin ? '系统配置：改的是规则与模板，不涉及业务审批、报表生成与发布' : '本人账号设置' }}</template>
    <template #actions><div class="seg"><button v-for="t in secs" :key="t[0]" :disabled="saving" :class="{on: sec === t[0]}" @click="changeSec(t[0])">{{ t[1] }}</button></div></template></page-head>
  <div class="banner warn" v-if="settingError" role="alert">{{settingError}} <button class="btn ghost sm" v-if="loadFailed" @click="load">重新读取</button></div>
  <section class="zb-card ra-sec" v-if="sec === 'ai'"><div class="zb-ch"><ic n="bot"></ic><h2>AI 模型</h2><span class="grow"></span><a class="zb-link" v-if="isAdmin" @click="go('aimgr')">模型与额度 <ic n="chevron"></ic></a></div>
    <div class="zb-body"><div class="ra-kv"><span>状态</span><b :style="{color: ai.ready ? 'var(--green)' : 'var(--red)'}">{{ ai.ready ? '就绪' : '未就绪' }}</b><span class="small">{{ ai.label }}<span v-if="ai.reason" style="color:var(--red)"> · {{ ai.reason }}</span></span></div>
    <div class="ra-kv"><span>模型</span><span class="small">视觉模型 {{ ai.vision_model || '—' }} · 文本模型 {{ ai.text_model || '—' }}</span></div>
    <div class="zb-btns mt" v-if="isAdmin"><button class="btn" :disabled="testing" @click="test">{{ testing ? '测试中…' : '连通测试' }}</button><span class="small">{{ testResult }}</span></div></div></section>
  <section class="zb-card ra-sec" v-if="isAdmin && sec === 'project'"><div class="zb-ch"><ic n="building"></ic><h2>项目</h2></div>
    <div class="zb-body"><div class="ra-fg"><label class="field"><span class="f">项目名称</span><input class="in" v-model="pname"></label>
      <label class="field"><span class="f">P6 日历每周工作天数</span><input class="in ra-num" type="number" min="5" max="7" v-model.number="wpw"></label>
      <label class="field"><span class="f">记录节奏</span><select class="in" v-model="cadence"><option value="week">随手记 + 按周确认</option><option value="day">每日提交日志</option></select></label></div>
    <label class="ra-ck"><input type="checkbox" v-model="dailyLog"> 自动整理每日施工日志</label>
    <div class="ra-sub"><label class="field"><span class="f">智能体综合巡查周期</span>
      <select class="in" v-model.number="patrolHours" :disabled="patrolHours === null" aria-label="智能体综合巡查周期">
        <option :value="24">每天一次（24 小时）</option><option :value="48">每两天一次（48 小时）</option>
        <option :value="12">每 12 小时</option><option :value="6">每 6 小时</option><option :value="0">仅手动巡查</option>
      </select></label>
      <div class="small muted">{{ patrolHours === null ? '巡查设置未加载，请刷新重试。' : !patrolOn ? '本实例未开启后台调度，保存周期后仍可手动巡查。' : patrolHours ? '服务运行时按上次自动巡查时间计算，首次启动自动核查。' : '只在管理人员点击“立即巡查”时核查。' }}不改变进度预警和整改提醒的频率。</div></div>
    <div class="ra-sub">
      <label class="ra-ck"><input type="checkbox" v-model="patrolAI" :disabled="patrolHours===null"> 启用智能体主动调查</label>
      <div class="small muted">按巡查周期或手动触发。新会审最多 5 次请求，任务复评最多 1 次，二者共用额度。额度不足时只更新本地记录。不会自动派单。</div>
      <div v-if="budget">
        <div class="row wrap" style="margin-top:10px">
          <label class="grow f" style="min-width:160px">主动调查每日请求上限
            <input class="in" type="number" min="0" max="100" step="1" v-model.number="budget.patrol_limit"></label>
          <label class="grow f" style="min-width:160px">全项目每日请求上限
            <input class="in" type="number" min="-1" max="100000" step="1" v-model.number="budget.limit"></label>
        </div>
        <div class="small">今日外部请求 {{ budget.used }} 次，其中主动调查 {{ budget.patrol_used }} 次。</div>
        <div class="small muted">0 暂停相应外部请求。全项目填 -1 则沿用原模型池和个人额度。新会审至少需剩余 5 次。语音分段、失败、重试和修复按实际请求计数，离线模拟不计。次数不等于金额。</div>
      </div>
      <div class="small muted" v-else>请求额度尚未加载，保存其他设置不影响原额度。</div>
    </div>
    <label class="ra-ck" title="关注/粉丝、收藏、转发、私信、划重点；点赞、评论、Agent 点评与公告不受影响"><input type="checkbox" v-model="socialEnabled"> 开启现场圈社交层（默认关闭）</label>
    <div class="zb-btns mt"><button class="btn primary" :disabled="saving || loadFailed || !settingsReady" @click="saveTh">{{saving?'保存中…':'保存'}}</button></div>
    <div class="ra-sub" v-if="claimRule"><h3>索赔通知期限</h3><div class="ra-fg"><label class="field"><span class="f">索赔通知天数</span><input class="in ra-num" type="number" min="1" max="365" v-model.number="claimRule.days"></label>
      <label class="field"><span class="f">依据</span><input class="in" v-model="claimRule.basis" :placeholder="'默认 ' + claimRule.default + ' 天，' + claimRule.clause"></label></div>
      <div class="zb-btns"><button class="btn" @click="saveClaimRule">保存</button><span class="tiny muted">索赔通知期限 = 知悉日 + 通知天数，按合同条款填写</span></div></div></div></section>
  <section class="zb-card ra-sec" v-if="isAdmin && sec === 'feat'"><div class="zb-ch"><ic n="layers"></ic><h2>增强能力</h2><span class="zb-n">{{ feats.filter((f) => f.enabled).length }}/{{ feats.length }}</span><help-tip>默认全部启用。隐藏后：对应入口不再出现在导航里，首页待办里也不再出现它的条目；已有数据不删除，旧链接（如通知里的链接）仍可直接打开，随时可重新启用。</help-tip></div>
    <div class="zb-body">
    <label class="feat-row ra-feat" v-for="f in feats" :key="f.key"><input type="checkbox" v-model="f.enabled"> <b>{{ f.name }}</b> <span class="small muted">{{ f.desc }}</span></label>
    <div class="zb-btns mt"><button class="btn primary" :disabled="saving || loadFailed || !settingsReady" @click="saveTh">{{saving?'保存中…':'保存'}}</button></div></div></section>
  <template-editor ref="tpl" v-if="isAdmin && sec === 'tpl'"></template-editor>
  <section class="zb-card ra-sec" v-if="isAdmin && sec === 'th'"><div class="zb-ch"><ic n="alert"></ic><h2>预警阈值</h2></div>
    <div class="zb-body"><div v-if="access.message" class="banner warn">{{access.message}}</div><div v-if="thresholdIssue" class="banner warn">{{thresholdIssue}}。<template v-if="access.writable">请逐项核对后确认，旧判定依据会保留。</template></div><p class="small muted mb">按当前项目保存。橙色浮时消耗比例填写小数，如 0.5 代表 50%。</p><div class="ra-fg"><label class="field" v-for="(v, k) in th" :key="k"><span class="f">{{ thName[k] || k }}</span><input class="in" type="number" step="any" required v-model.number="th[k]" :disabled="!access.writable" :aria-invalid="th[k]===''">
      <span class="small cc-feedback" v-if="th[k]===''">请填写数值</span>
      <small v-else class="muted">{{k==='orange_float_ratio'?Math.round(th[k]*10000)/100+'% · ':''}}默认 {{defaults[k]}}</small></label></div>
    <div class="zb-btns mt" v-if="access.writable"><button class="btn" @click="th={...savedTh}" :disabled="saving||!thDiff">还原</button>
      <button class="btn primary" @click="saveTh" :disabled="saving||(!thDiff && !thresholdIssue)||!thValid||loadFailed">{{saving?'保存中…':thresholdIssue?'重新核定阈值':'保存阈值'}}</button></div></div></section>
  <section class="zb-card ra-sec" v-if="sec === 'pw'"><div class="zb-ch"><ic n="user"></ic><h2>修改密码</h2></div><div class="zb-body"><div class="ra-fg">
    <label class="field"><span class="f">原密码</span><input class="in" type="password" v-model="pw.old" autocomplete="current-password"></label>
    <label class="field"><span class="f">新密码（至少 6 位）</span><input class="in" type="password" v-model="pw.new" autocomplete="new-password"></label></div>
    <div class="zb-btns"><button class="btn primary" @click="changePw">修改</button></div></div></section></div>`,
  data: () => ({ sec:"ai",settingError:"",saving:false,loadFailed:false,settingsReady:false,thresholdIssue:"",th:{},defaults:{},savedTh:{},feats: [], testing: false, testResult: "", pw: { old: "", new: "" }, pname: "", wpw: 7, cadence: "week", dailyLog: true, socialEnabled: false, claimRule: null, budget: null, patrolAI: false, patrolHours: null, patrolOn: false,
    thName: { critical_float_days: "关键作业浮时上限(天)", red_slip_days: "红色：关键作业滞后≥(天)", orange_float_ratio: "橙色：浮时消耗比例≥", orange_min_days: "橙色：最少滞后(天)",
      yellow_slip_days: "黄色：滞后≥(天)", start_grace_days: "应开未开宽限(天)", stale_days: "关键作业无进度(天)", risk_lookback_days: "日志风险回看(天)" } }),
  computed: { ai() { return store.me.ai; }, isAdmin() { return store.me.user.role === "admin"; },
    access: warningAccess,
    thDiff(){return Object.keys(this.th).some(k=>this.th[k]!==this.savedTh[k])},
    thValid(){return Object.keys(this.th).length>0 && Object.values(this.th).every(Number.isFinite)},
    secs() { return this.isAdmin ? [["ai", "AI 模型"], ["project", "项目"], ["feat", "增强能力"], ["tpl", "报表模板"], ["th", "预警阈值"], ...(featOn("nudge") ? [["nudge", "催办规则"]] : []), ["pw", "我的密码"]] : [["ai", "AI 模型"], ["pw", "我的密码"]]; } },
  watch: { sec: { handler(v) { SETTINGS_UI.sec = v; }, immediate: true } },
  mounted() { this.load(); },
  unmounted() { SETTINGS_UI.sec = ""; },
  methods: {
    go,
    changeSec(k){
      if(this.sec===k || this.saving || this.$refs.tpl?.busy)return;
      if(this.$refs.tpl?.modified && !confirm("离开将放弃当前报表模板的修改，继续？"))return;
      if(!this.loadFailed)this.settingError="";
      this.sec=k;
    },
    async load() {
      this.settingsReady=false;this.settingError="";this.loadFailed=false;
      try{
      if (this.isAdmin) {
        const t=await GET("/api/project/thresholds");this.th=t.values;this.savedTh={...t.values};this.defaults=t.defaults;this.thresholdIssue=t.source_issue || "";
         this.feats = await GET("/api/project/features"); this.claimRule = { ...(await GET("/api/claims/notice-rule").catch(() => null) || {}), basis: "" }; if (!this.claimRule.days) this.claimRule = null; }
      if (this.isAdmin) {
        const patrol = await GET("/api/agent-patrol/settings", { quiet: true }).catch(() => null);
        this.budget = await GET("/api/agent-patrol/budget", { quiet:true }).catch(()=>null);
        if (patrol) { this.patrolHours = patrol.hours; this.patrolOn = patrol.scheduler; this.patrolAI = patrol.ai === true; }
      }
      const cfg = store.me.project.config || {};
      this.pname = store.me.project.name; this.wpw = cfg.workdays_per_week || 7; this.cadence = cfg.cadence === "day" ? "day" : "week"; this.dailyLog = cfg.daily_log !== false; this.socialEnabled = !!cfg.social_enabled;
      this.settingsReady=true;
      }catch(e){this.settingError="配置读取失败 · "+e.message;this.loadFailed=true}
    },
    async saveTh() {
      if(this.saving || !this.settingsReady || this.loadFailed)return;
      const scope=this.sec;
      if(scope==="th" && (!this.access.writable || !this.thValid))return;
      this.saving=true;this.settingError="";
      try {
      if (this.sec === "project" && this.budget) {
        const {limit,patrol_limit} = this.budget;
        if (!Number.isInteger(limit) || limit < -1 || limit > 100000 || !Number.isInteger(patrol_limit) || patrol_limit < 0 || patrol_limit > 100)
          return toast("请求上限须为整数，全项目 -1 至 100000，主动调查 0 至 100",true);
      }
      const body={name:""};
      // 接口约定名称传空沿用项目原名。只提交当前分区，不把别处的草稿一并保存。
      if(scope==="th")body.thresholds={...this.th};
      else if(scope==="feat")body.features=Object.fromEntries(this.feats.map(f=>[f.key,f.enabled]));
      else if(scope==="project"){
        if(!this.pname.trim())throw Error("请填写项目名称");
        if(!(this.wpw>=5 && this.wpw<=7))throw Error("每周工作天数应在 5 至 7 天之间");
        Object.assign(body,{name:this.pname,workdays_per_week:this.wpw,cadence:this.cadence,
          daily_log:this.dailyLog,social_enabled:this.socialEnabled,patrol_hours:this.patrolHours,
          patrol_ai:this.patrolHours!==null?this.patrolAI:undefined,
          ai_daily_requests:this.budget?.limit,patrol_daily_requests:this.budget?.patrol_limit});
      }else return;
      await PUT("/api/project",body);
      if(scope==="th"){this.savedTh={...body.thresholds};this.thresholdIssue="";}
      await loadMe();
      if(scope==="feat")this.feats=await GET("/api/project/features");
      toast("已保存"+this.secs.find(t=>t[0]===scope)[1]);
    }catch(e){this.settingError=e.message;this.$nextTick(()=>this.$el.querySelector('[role=alert]')?.scrollIntoView({block:'center'}))}
    finally{this.saving=false}
    },
    async saveClaimRule() { try { const r = await PUT("/api/claims/notice-rule", { days: this.claimRule.days, basis: this.claimRule.basis }); this.claimRule.days = r.days; toast("已保存"); } catch (e) { toast(e.message, true); } },
    async test() {
      this.testing = true; this.testResult = "";
      try { const r = await POST("/api/ai/test"); this.testResult = `连通 ${r.provider === 'mock' ? '模拟' : r.model} ${r.latency_ms}ms`; }
      catch (e) { this.testResult = "失败：" + e.message; } finally { this.testing = false; }
    },
    async changePw() { try { await PUT("/api/me/password", this.pw); this.pw = { old: "", new: "" }; toast("密码已修改"); } catch (e) { toast(e.message, true); } },
  },
};

// 消息卡按钮：有跳转目标按类型给“去回复/去确认/去处理”；预警消息维持原逻辑（管理岗“查看预警”），技术员改为“去说明原因”直达首页随手记。
// 所链事项已处理（state=done）的只写“查看”，不再催人“去处理”
function noticeAction(n, role) {
  if (n && n.unavailable) return null;
  const k = n && n.link;
  // 旧通知可能同时带 alert_id 和项目部的详情链接，先按接收岗位决定可办理动作。
  if(k?.route==="alert" || (n?.alert_id && !k?.route)){
    if(role==="sub_safety" || (role==="tech" && n.state))return null;
    if(role==="tech")return { label:"去说明原因",route:"home",params:{},focus:"note" };
  }
  if (role==="admin") return k?.route==="audit" ? {label:"核对调用",route:"audit",params:{...k.params, notice:n.id}} : null;
  if (role==="leader" && k?.route) return {label:"查阅原件",route:k.route,params:k.params};
  if (k && k.route) {
    const a = { label: n.state ? "查看" : { circle: "去回复", week: "去确认" }[k.route] || "去处理", route: k.route, params: k.params || {} };
    if (k.focus) a.focus = k.focus;
    return a;
  }
  if (n && n.alert_id) return role === "tech" ? { label: "去说明原因", route: "home", params: {}, focus: "note" } : { label: "查看预警", route: "alert", params: { id: n.alert_id } };
  return null;
}

// 消息页（S-5、F-07）：按时间倒序、可翻更早的；整张卡可点，点开即已读；所链事项已处理的标“已处理”、预警已解除的标“已解除”（灰标，后端已计为已读）
const NOTICE_PAGE = 100;
const NOTICE_PS = 10;   // 电脑每页条数
const NOTICE_MPS = 5;   // 手机每页条数
const NOTICE_WD = "日一二三四五六";
const noticeDayShift = (d, k) => { const t = new Date(d + "T00:00:00Z"); if (isNaN(t)) return ""; t.setUTCDate(t.getUTCDate() + k); return t.toISOString().slice(0, 10); };
const noticeDayLabel = (d) => { const t = new Date(d + "T00:00:00Z"); return isNaN(t) ? (d || "日期不明") : d.slice(5) + " 周" + NOTICE_WD[t.getUTCDay()]; };
const Notices = {
  // 10-10 一屏化：消息是按日分组的记录流，放进一个面板用 zb-paged 内部分页（电脑每页 NOTICE_PS 条、手机 NOTICE_MPS 条），
  // 每页开头和换日处出日期标题（标题跟随当前页内容）；“更早的消息”向服务器取数后并入同一分页器，页面高度不变。
  // 正文最多 2 行，超出点“全文”在抽屉里看；整张卡点开即已读并跳到消息链接。
  template: `<div class="ra-nts"><page-head page="notices"><template #meta>{{ loaded ? (unreadN ? '未读 ' + unreadN + ' 条 · ' : '') + '按日期分组，新消息在前' : '' }}</template><template #actions><button class="btn sm" v-if="loaded && unreadN" :disabled="busy" @click="readAll">{{ busy ? '处理中' : access.writable ? '全部标为已读' : '仅标记非预警消息已读' }}</button></template></page-head>
    <div v-if="!access.writable" class="banner warn">{{access.message}} 在这里查看预警不会替正式收件人签收。</div>
    <load-state :loading="!loaded && !err" :error="err" @retry="load">
    <section class="zb-card ra-nt-box" v-if="items.length"><zb-paged :items="items" :size="NOTICE_PS" :m-size="NOTICE_MPS" :fit="240" ref="noticePages" cls="ra-nt-list"><template #default="{ item: n, i }">
    <h3 class="ra-nt-dh" v-if="dayHead(i)"><span>{{ dayLabel(n) }}</span><small>{{ dayN[dayOf(n)] }} 条</small></h3>
    <div :data-notice="n.id" :class="['ra-nt', 'act', {read: !!n.read_at}]" @click="open(n)">
      <div class="ra-nt-h"><span class="chip" v-if="n.latest_text">{{n.latest_text}}</span><span class="chip" v-if="n.state_text && (!n.latest_text || n.state==='cleared')">{{ n.current_log_status === 'approved' ? '当前已核定' : n.current_log_status === 'submitted' ? '已重报，待核定' : n.state_text }}</span><span class="chip blue" v-if="!n.read_at">未读</span>
        <b class="ra-nt-t">{{ n.title }}</b><span class="tiny muted nowrap">{{ fmtDT(n.created_at) }}</span></div>
      <zb-clamp class="small ra-nt-b" :text="n.body" :lines="2" pre :title="n.title"></zb-clamp>
      <div class="ra-nt-a" v-if="!noticeAction(n, role)"><button class="btn sm" type="button" @click.stop="open(n)">{{n.unavailable?'查看状态':'看通知原文'}}</button></div>
      <div class="ra-nt-a" v-else-if="noticeAction(n, role)"><button type="button" class="small zb-link" v-if="noticeAction(n, role).route === 'alert'" @click.stop="open(n)">{{ noticeLabel(n) }} <ic n="chevron"></ic></button>
        <button :class="['btn', 'sm', n.state ? '' : 'primary']" v-else @click.stop="open(n)">{{ noticeLabel(n) }}</button></div></div></template></zb-paged>
    <div class="ra-nt-more" v-if="more"><span class="tiny muted">已取最近 {{ items.length }} 条</span><button class="zb-link ra-more" :disabled="busy" @click="loadMore">{{ busy ? '加载中' : '更早的消息' }}<ic n="chevron"></ic></button></div></section>
    <empty-state v-if="loaded && !items.length" reason="没有消息。预警、派单和催办的通知会出现在这里。" :action="{label: '回到首页', fn: toHome}"></empty-state></load-state>
    <zb-drawer v-if="full" :title="full.title" @close="full = null"><div class="small muted mb">{{ fmtDT(full.created_at) }}</div><div class="pre">{{ full.body || '（这条消息没有正文）' }}</div>
      <p v-if="!full.unavailable && role==='sub_safety' && (full.alert_id || full.link?.route==='alert')" class="small muted mt">进度预警由项目部跟进，本岗可查阅通知原文。</p>
      <div v-if="full.unavailable" class="banner mt">原记录已移除或不在当前可见范围。办理状态请以最新任务为准。
        <button type="button" class="btn sm mt" @click="go(role==='sub_safety'?'ledger':homeOf())">{{role==='sub_safety'?'查本单位台账':'回到首页'}}</button>
      </div></zb-drawer></div>`,
  data: () => ({ items: [], loaded: false, err: null, more: false, busy: false, narrow: window.innerWidth < 861, NOTICE_PS, NOTICE_MPS, full: null, restoreCount: 0, restoreId: Number(store.route.params.notice)||null }),
  mounted() { this.load(); this.onR = () => { this.narrow = window.innerWidth < 861; }; window.addEventListener("resize", this.onR); },
  unmounted() { window.removeEventListener("resize", this.onR); },
  computed: {
    role: () => roleOf(),
    access: warningAccess,
    // 未读数与铃铛同源：全部未读（服务器数），不是已取到的这一页里的未读（验收 I7）
    unreadN() { return store.me ? store.me.unread || 0 : this.items.filter((n) => !n.read_at).length; },
    // 每天的条数（按已取到的消息算）
    dayN() { const m = {}; for (const n of this.items) { const d = this.dayOf(n); m[d] = (m[d] || 0) + 1; } return m; },
  },
  methods: {
    noticeLabel(n) {
      const a = noticeAction(n, this.role);
      if (a.route === "audit" && this.role === "admin" && a.params?.run)
        return n.state === "cleared" ? "查原失败与恢复依据" : "核查失败原因";
      if (n.state) return "查看结果";
      if (a.route === "circle") return a.params.dm ? "查看私信" : a.params.g ? "进入讨论" : "查看动态";
      return {alert:"查看预警", finding:"查看整改", log:"查看日志", report:"查看报表", progress:"查看进度", safety:"查看隐患", quality:"查看质量问题", letters:"查看函件"}[a.route] || a.label;
    },
    go, fmtDT, noticeAction, runAction, toHome() { go(homeOf()); },
    dayOf(n) { return String((n && n.created_at) || "").slice(0, 10); },
    // 日期标题：服务器日期为准（今天 / 昨天 / 月-日 周几）
    dayLabel(n) { const d = this.dayOf(n), td = today(); return d === td ? "今天" : d === noticeDayShift(td, -1) ? "昨天" : noticeDayLabel(d); },
    // 每页第一条和换日处出标题
    dayHead(i) { const k = this.narrow ? NOTICE_MPS : NOTICE_PS; return i % k === 0 || this.dayOf(this.items[i - 1]) !== this.dayOf(this.items[i]); },
    async load() {
      this.err = null;
      try {
        const rows = [], seen = new Set();
        // 先按原来已加载的范围取数，再挂载分页器。期间有新通知时按原单定位。
        let offset = 0, more = true;
        do {
          const part = await GET(`/api/notifications?limit=${NOTICE_PAGE}&offset=${offset}`);
          for (const n of part) if (!seen.has(n.id)) { rows.push(n); seen.add(n.id); }
          more = part.length >= NOTICE_PAGE;
          offset += part.length;
        } while (more && (offset < this.restoreCount || (this.restoreId && !seen.has(this.restoreId) && offset < this.restoreCount + NOTICE_PAGE)));
        this.items = rows; this.more = more; this.restoreCount = rows.length;
        const at = rows.findIndex(n=>n.id===this.restoreId);
        if (at >= 0) this.$nextTick(()=>{
          const pager = this.$refs.noticePages;
          if (pager) pager.p = Math.floor(at / pager.n) + 1;
          if (store.route.params.notice) this.$nextTick(()=>{
            const button = this.$el.querySelector?.('[data-notice="' + rows[at].id + '"] .ra-nt-a button');
            button?.focus();
          });
        });
        this.restoreId = null;
        const u = await GET("/api/notifications/unread"); if (store.me) store.me.unread = u.unread;   // 读取时已结清的已计入服务器数
      }
      catch (e) { this.err = e; } finally { this.loaded = true; }
    },
    async loadMore() {
      this.busy = true;
      try {
        const r = await GET(`/api/notifications?limit=${NOTICE_PAGE}&offset=${this.items.length}`);
        const have = new Set(this.items.map((x) => x.id));
        this.items.push(...r.filter((x) => !have.has(x.id)));   // 原地追加：分页器停在当前页，新取的排在后面几页
        this.more = r.length >= NOTICE_PAGE; this.restoreCount = this.items.length; this.settle(r);
      } catch (e) { toast(errText(e), true); } finally { this.busy = false; }
    },
    // 读取时被计为已读（所链事项已处理/预警已解除）的条数，从红点里减掉
    settle(rows) {
      const n = (rows || []).filter((x) => x && x.settled).length;
      if (n && store.me) store.me.unread = Math.max(0, (store.me.unread || 0) - n);
    },
    // 点开：未读的先标已读（不等服务器），有跳转目标的再去处理
    open(n) {
      const a = noticeAction(n, this.role);
      if (!n.read_at && (!n.alert_id || this.access.writable)) {
        n.read_at = new Date().toISOString();
        POST(`/api/notifications/${n.id}/read`).then((r) => { if (store.me && r && typeof r.unread === "number") store.me.unread = r.unread; }).catch(() => { n.read_at = null; toast("未能标为已读，请联网后重试", true); });
      }
      if (a) { this.restoreId = n.id; runAction(a); }
      else this.full = n;   // 没有跳转目标的（公告、系统提醒）：就地看全文，不只标已读（验收 I8）
    },
    async readAll() {
      if (this.busy) return;
      this.busy = true;
      try { await POST("/api/notifications/read"); await this.load(); }
      catch (e) { toast(errText(e), true); } finally { this.busy = false; }
    },
  },
};
