/* 技术员手机端：说一说 + 拍一拍 → AI 写好 → 点选回答 → 提交。尽量不打字、不选清单。 */

const TechHome = {
  components: { SimBanner, VoiceButton },
  template: `<div v-if="d"><sim-banner></sim-banner>
  <div class="row between mb"><div><h1>{{ store.me.user.name }}，你好</h1><div class="small muted">{{ d.today }} · {{ store.me.user.company ? store.me.user.company + ' · ' : '' }}{{ store.me.user.wbs_scope || '全部工点' }}</div></div></div>
  <div class="banner warn" v-if="d.prev_week">上周进度还没确认 → <a @click="go('week', {date: d.prev_week_date})">去确认</a></div>
  <div class="card"><h2>随手记 <span class="tiny muted">想到就说一句，不用整理</span></h2>
    <voice-button @text="saveVoice"></voice-button>
    <div class="row mt"><input class="in grow" v-model="text" placeholder="或打字：如 3号墩承台浇完了，泵车下午坏了" @keyup.enter="saveText">
      <button class="btn primary" :disabled="!text.trim() || busy" @click="saveText">记</button>
      <label class="btn">📷<input type="file" accept="image/*" multiple hidden @change="savePhoto"></label></div>
    <div class="mt" v-if="d.notes.length"><div class="readrow row" v-for="n in d.notes" :key="n.id">
      <span class="tiny muted nowrap">{{ n.time }}</span><span class="grow small">{{ n.text || '（照片）' }}</span>
      <img v-for="m in n.media" :key="m" :src="'/api/media/' + m + '/thumb'" style="width:34px;height:34px;object-fit:cover;border-radius:4px" @click="store.viewer = '/api/media/' + m + '/file'">
      <button class="btn ghost sm" @click="del(n)">✕</button></div></div>
    <div class="tiny muted mt" v-else>今天还没有记录。人员机械和昨天一样就不用说。</div></div>
  <div class="card mt" v-if="d.daily_log"><div class="row between"><h2>今日施工日志 <span class="tiny muted">现场记录Agent 自动整理</span></h2>
      <button class="btn sm" v-if="d.notes.length" :disabled="org" @click="organize">{{ org ? '整理中…' : '现在整理' }}</button></div>
    <div class="small" v-if="d.day_log"><a @click="go('log', {id: d.day_log.id})">查看今日日志 →</a> <span class="tiny muted">{{ d.day_log.drafted_at ? '更新于 ' + fmtDT(d.day_log.drafted_at).slice(11) : '待整理' }}</span></div>
    <div class="tiny muted" v-else>随手记后自动生成；晚上 8 点统一整理。随本周确认一并提交，无需每天单独提交。</div></div>
  <div class="card mt" style="cursor:pointer" @click="go('week')"><div class="row between"><h2>本周进度确认</h2><span :class="['chip', STATUS_CHIP[d.week.status]]">{{ STATUS[d.week.status] }}</span></div>
    <div class="row mt" style="gap:4px"><div v-for="w in d.week.days" :key="w.date" class="grow" style="text-align:center">
      <div :style="{height: '8px', borderRadius: '4px', background: w.notes || w.log_id ? 'var(--brand)' : '#e2e6ec'}"></div><div class="tiny muted">{{ '一二三四五六日'[new Date(w.date).getDay() === 0 ? 6 : new Date(w.date).getDay() - 1] }}</div></div></div>
    <div class="tiny muted mt">{{ d.week.start }} ~ {{ d.week.end }} · 每周确认一次（约3分钟），确认后进度回填 P6</div></div>
  <div class="card mt" v-if="d.tasks.length"><h2>待办 {{ d.tasks.length }}</h2>
    <div class="readrow row" v-for="t in d.tasks.slice(0, 5)" :key="t.id" @click="go('finding', {id: t.id})" style="cursor:pointer">
      <span :class="['chip', LEVEL_F[t.level]]">{{ t.agent_name.replace('Agent', '') }}</span><span class="grow">{{ t.title }}</span>
      <span class="tiny" :style="{color: t.overdue ? 'var(--red)' : ''}">{{ t.overdue ? '已超期' : t.due_date || '' }}</span></div></div>
</div><div v-else class="empty">加载中…</div>`,
  data: () => ({ d: null, text: "", busy: false, org: false, t0: 0, store, STATUS, STATUS_CHIP, LEVEL_F }),
  async mounted() { await this.load(); this.t0 = Date.now(); },
  methods: {
    go, fmtDT,
    async load() { this.d = await GET("/api/tech/home"); if (this.d.prev_week) this.d.prev_week_date = new Date(new Date(this.d.week.start).getTime() - 86400000).toISOString().slice(0, 10); },
    async add(body) {
      this.busy = true;
      try { await POST("/api/notes", body); toast("已记下"); await this.load(); setTimeout(() => this.load(), 4000); }
      catch (e) { toast(e.message, true); } finally { this.busy = false; this.t0 = Date.now(); }
    },
    saveVoice(t) { this.add({ text: t, source: "voice", seconds: 15 }); },
    saveText() { if (!this.text.trim()) return; const secs = Math.min(300, (Date.now() - this.t0) / 1000); this.add({ text: this.text, source: "text", seconds: secs }); this.text = ""; },
    async savePhoto(ev) {
      const files = [...ev.target.files]; ev.target.value = ""; if (!files.length) return;
      const fd = new FormData(); files.forEach((f) => fd.append("files", f));
      try { const ms = await POST("/api/media", fd); await this.add({ text: this.text, media_ids: ms.map((m) => m.id), source: "photo", seconds: 8 }); this.text = ""; }
      catch (e) { toast(e.message, true); }
    },
    async del(n) { try { await DEL(`/api/notes/${n.id}`); this.d.notes = this.d.notes.filter((x) => x.id !== n.id); } catch (e) { toast(e.message, true); } },
    async organize() { this.org = true; try { const l = await POST("/api/logs/organize", {}); go("log", { id: l.id }); } catch (e) { toast(e.message, true); } finally { this.org = false; } },
  },
};

// 日志采集：语音优先
const TechLog = {
  components: { VoiceButton, SrcChips, SimBanner },
  template: `<div v-if="log"><sim-banner></sim-banner>
  <div class="row between mb"><h1>{{ isWeek ? '本周进度确认' : log.log_date + ' 施工日志' }}</h1><span :class="['chip', STATUS_CHIP[log.status]]">{{ STATUS[log.status] }}</span></div>
  <div class="small muted mb" v-if="isWeek">{{ log.log_date }} ~ {{ log.period_end }} · 汇总本周每日日志与随手记，核对后提交即回填 P6</div>
  <div class="banner info" v-if="!isWeek && log.auto && weeklyMode">由随手记自动整理，随本周确认一并提交；可直接修改。<a v-if="log.week_log_id" @click="go('log', {id: log.week_log_id})">去本周确认 →</a></div>
  <div class="banner warn" v-if="log.status === 'returned'">审核退回：{{ log.review_note }}</div>
  <div class="banner warn" v-if="store.me.ai.provider === 'mock'">离线模拟模型：草稿不代表真实识别能力</div>
  <div class="card" v-if="isWeek"><h2>本周记录</h2>
    <div class="readrow row" v-for="(d, i) in log.days" :key="d.date"><span class="chip" :class="d.log_id ? 'blue' : ''">{{ d.log_id ? 'D' + dayRef(d) : '周' + '一二三四五六日'[i] }}</span>
      <span class="tiny muted nowrap">{{ d.date.slice(5) }}</span><span class="grow small">{{ d.summary || (d.notes ? d.notes + ' 条随手记' : '无记录') }}</span>
      <a class="small" v-if="d.log_id" @click="go('log', {id: d.log_id})">查看</a></div>
    <template v-if="editable"><div class="mt"><voice-button @text="addVoice"></voice-button></div>
      <textarea class="in mt" rows="2" v-model="voice" @input="dirty = true" placeholder="补充说明（可选）：本周漏记的、需要更正的"></textarea></template></div>
  <template v-if="editable && !isWeek">
    <div class="card"><h2>① 说一说</h2>
      <voice-button @text="addVoice"></voice-button>
      <textarea class="in mt" rows="4" v-model="voice" @input="dirty = true" placeholder="例：3号墩承台钢筋绑扎完成六成，钢筋工12人；钢筋还差8吨没到；明天继续绑扎支模。人和机械跟昨天一样可以不说。"></textarea>
      <div class="tiny muted mt">只需说：干了什么、完成多少、遇到什么问题、明天干什么。人员机械与昨天相同可不说，AI 自动沿用。</div></div>
    <div class="card"><div class="row between"><h2>② 拍一拍 <span class="muted small">可选</span></h2><span class="tiny muted">照片用于形象进度与安全识别</span></div>
      <div class="photos mt">
        <div class="photo" v-for="(p, i) in log.photos" :key="p.id"><img :src="p.thumb" @click="store.viewer = p.url"><span class="tag">P{{ i + 1 }}</span>
          <button class="x" @click="removePhoto(p)">×</button><span class="cap">{{ safetyText(p) }}</span></div>
        <label class="photo add"><span class="plus">📷</span><span>{{ uploading ? '上传中…' : '拍照' }}</span><input type="file" accept="image/*" multiple hidden @change="upload"></label></div></div>
  </template>
  <button v-if="editable" class="btn ai big block mt" :disabled="drafting || (!isWeek && !voice.trim() && !log.photos.length)" @click="draft">
    {{ drafting ? 'AI 正在' + (isWeek ? '汇总本周' : '写日志') + '… ' + sec + 's' : isWeek ? (log.has_ai_draft ? '重新汇总' : 'AI 汇总本周') : (log.has_ai_draft ? '③ 重新生成' : '③ AI 写成日志') }}</button>

  <details class="card mt" v-if="openQs.length && editable"><summary><b>AI 有 {{ openQs.length }} 个小疑问</b> <span class="tiny muted">选答，不答也可直接提交</span></summary>
    <div class="qcard" v-for="q in openQs" :key="q.i"><div>{{ q.question }}</div>
      <div class="opts"><button v-for="o in q.options" :key="o" class="opt" @click="answer(q.i, o)">{{ o }}</button>
        <button class="opt" @click="other(q.i)">其他…</button></div></div>
    <div class="tiny muted mt">全部回答后，AI 会按你的回答自动修正日志。</div></details>

  <template v-if="log.has_ai_draft || !editable">
    <div class="card mt" v-if="log.hazards && log.hazards.length"><h2>🦺 安全Agent 在照片中发现 {{ log.hazards.length }} 项隐患</h2>
      <div class="readrow" v-for="h in log.hazards" :key="h.id" @click="go('finding', {id: h.id})" style="cursor:pointer"><span :class="['chip', LEVEL_F[h.level]]">{{ h.level_name }}</span> {{ h.title }}</div></div>
    <div class="card mt"><div class="row between"><h2>日志预览</h2><button class="btn sm" v-if="editable" @click="toggleEdit">{{ editing ? '完成修改' : '修改' }}</button></div>
      <div class="small mt"><b>{{ c.summary }}</b></div>
      <div v-for="sec in SECTIONS" :key="sec.key" class="sec" v-show="(c[sec.key] || []).length || editing">
        <div class="sec-h"><h3>{{ secTitle(sec) }}</h3><div class="grow"></div>
          <button class="btn ghost sm" v-if="editing && (sec.key === 'labor' || sec.key === 'machinery')" @click="carry">同昨日</button>
          <button class="btn ghost sm" v-if="editing" @click="addRow(sec)">＋</button></div>
        <div v-for="(row, i) in c[sec.key]" :key="i" :class="['item', rowFlag(sec.key, i)]">
          <template v-if="editing">
            <template v-for="col in sec.cols" :key="col.k">
              <select v-if="col.type === 'act'" :class="['in', col.grow ? 'wide' : '']" v-model="row[col.k]" @change="dirty = true"><option value="">（未挂接）</option>
                <option v-for="a in actOptions(row[col.k])" :key="a.code" :value="a.code">{{ a.code }} {{ a.name }}</option></select>
              <select v-else-if="col.type === 'sel'" class="in" v-model="row[col.k]" @change="dirty = true"><option v-for="o in col.opts" :key="o">{{ o }}</option></select>
              <input v-else :class="['cell', col.type === 'num' ? 'num' : '', col.grow ? 'wide' : '']" :placeholder="col.label" :value="row[col.k]"
                @input="setCell(row, col, $event.target.value)" :inputmode="col.type === 'num' ? 'decimal' : 'text'">
            </template><button class="btn ghost sm del" @click="c[sec.key].splice(i, 1); dirty = true">✕</button>
          </template>
          <div v-else class="grow small">{{ readable(sec.key, row) }} <src-chips :sources="row.sources" :photos="log.photos"></src-chips></div>
        </div></div>
      <div class="sec" v-if="c.notes"><h3>其他</h3><div class="small">{{ c.notes }}</div></div>
    </div>
    <div class="card mt checks" v-if="warns.length"><b>规则提示 {{ warns.length }}</b>
      <div class="check" v-for="(w, i) in warns" :key="i"><span>{{ w.level === 'error' ? '⛔' : '⚠️' }}</span><span>{{ w.message }}</span></div></div>
  </template>
  <div class="bottom-bar" v-if="editable && log.has_ai_draft && (isWeek || !weeklyMode)">
    <span class="small muted grow">用时 {{ Math.floor(active / 60) }}分{{ active % 60 }}秒</span>
    <button class="btn primary big" :disabled="submitting" @click="submit">{{ submitting ? '提交中…' : '确认提交' }}</button></div>
</div><div v-else class="empty">{{ err || '准备今日日志…' }}</div>`,
  data: () => ({ log: null, c: {}, voice: "", dirty: false, drafting: false, sec: 0, uploading: false, submitting: false, editing: false,
    active: 0, timer: null, err: "", store, STATUS, STATUS_CHIP, SECTIONS, LEVEL_F }),
  computed: {
    editable() { return this.log && this.log.editable; },
    isWeek() { return this.log && this.log.period === "week"; },
    weeklyMode() { return ((store.me.project || {}).config || {}).cadence !== "day"; },
    openQs() { return (this.log.qa || []).map((q, i) => ({ ...q, i })).filter((q) => !q.answer); },
    warns() { return (this.log.checks || []).filter((x) => x.level !== "info"); },
  },
  async mounted() {
    try {
      const id = store.route.params.id;
      const week = store.route.name === "week";
      const l = id ? await GET(`/api/logs/${id}`) : await POST("/api/logs", { log_date: store.route.params.date || today(), mode: "ai", period: week ? "week" : "day" });
      this.apply(l);
      this.active = lsGet(`zb_active_${l.id}`, 0);
    } catch (e) { this.err = e.message; }
    this.timer = setInterval(() => { if (this.editable && document.visibilityState === "visible") { this.active++; if (this.active % 5 === 0) lsSet(`zb_active_${this.log.id}`, this.active); } }, 1000);
    this.poll = setInterval(() => this.refreshPhotos(), 8000);
  },
  unmounted() { clearInterval(this.timer); clearInterval(this.poll); },
  methods: {
    go,
    apply(l) { this.log = l; this.c = clone(l.content); this.voice = l.voice_text; this.dirty = false; },
    addVoice(t) { this.voice = (this.voice ? this.voice + "。" : "") + t; this.dirty = true; },
    safetyText(p) { return { pending: "安全识别中…", hazard: "⚠ 发现隐患", clear: "✓ 未见隐患", failed: "识别失败" }[p.safety_status] || ""; },
    async refreshPhotos() {
      if (!this.log || !this.log.photos.some((p) => p.safety_status === "pending")) return;
      const l = await GET(`/api/logs/${this.log.id}`); this.log = { ...this.log, photos: l.photos, hazards: l.hazards };
    },
    async toggleEdit() {
      if (this.editing) { try { await this.save(); if (this.dirty === false) toast("已保存"); } catch (e) { toast(e.message, true); } }
      this.editing = !this.editing;
    },
    secTitle(sec) { return this.isWeek ? ({ tomorrow: "下周计划", progress: "本周完成工程量（回填P6）", labor: "人员投入（日均）", machinery: "机械投入（日均）" }[sec.key] || sec.title) : sec.title; },
    dayRef(d) { return this.log.days.filter((x) => x.log_id && x.date <= d.date).length || "-"; },
    readable(key, r) {
      const a = (code) => { if (!code) return ""; const x = this.log.activities.find((v) => v.code === code); return `［${code}${x ? " " + x.name : ""}］`; };
      if (key === "works") return `${r.part || ""}${r.process ? " " + r.process : ""}：${r.desc} ${a(r.activity_code)}`;
      if (key === "progress") return `${a(r.activity_code)} ${r.qty !== null && r.qty !== undefined ? (this.isWeek ? "本周完成 " : "完成 ") + r.qty + (r.unit || "") : ""}${r.pct !== null && r.pct !== undefined ? "，累计 " + r.pct + "%" : ""} ${r.note || ""}`;
      if (key === "labor") return `${r.trade} ${r.count ?? "?"} 人`;
      if (key === "machinery") return `${r.name} ${r.count ?? "?"} 台 · ${r.status || ""}`;
      if (key === "materials") return `${r.name} ${r.action || ""} ${r.qty ?? ""}${r.unit || ""}`;
      if (key === "issues") return `[${r.type}/${r.severity}] ${r.desc}${r.measure ? "；措施：" + r.measure : ""} ${a(r.activity_code)}`;
      if (key === "tomorrow") return `${r.desc} ${a(r.activity_code)}`;
      return "";
    },
    rowFlag(sec, i) { const c = this.log.checks.filter((x) => x.section === sec && x.index === i); return c.some((x) => x.level === "error") ? "err" : c.some((x) => x.level === "warn") ? "flag" : ""; },
    actOptions(cur) { const list = this.log.activities.slice(); if (cur && !list.find((a) => a.code === cur)) list.unshift({ code: cur, name: "" }); return list; },
    setCell(row, col, v) { if (col.type === "num") { const n = v.trim() === "" ? null : Number(v); if (!Number.isNaN(n)) row[col.k] = n; } else row[col.k] = v; this.dirty = true; },
    addRow(sec) { (this.c[sec.key] = this.c[sec.key] || []).push(blankRow(sec)); this.dirty = true; },
    async save() {
      if (!this.dirty) return;
      const l = await PUT(`/api/logs/${this.log.id}`, { content: this.c, version: this.log.version, voice_text: this.voice });
      this.log = l; this.dirty = false;
    },
    async upload(ev) {
      const files = [...ev.target.files]; ev.target.value = ""; if (!files.length) return;
      this.uploading = true;
      try {
        for (let i = 0; i < files.length; i += 4) { const fd = new FormData(); fd.append("log_id", this.log.id); files.slice(i, i + 4).forEach((f) => fd.append("files", f)); await POST("/api/media", fd); }
        const l = await GET(`/api/logs/${this.log.id}`); this.log = { ...this.log, photos: l.photos };
      } catch (e) { toast(e.message, true); } finally { this.uploading = false; }
    },
    async removePhoto(p) { const l = await DEL(`/api/logs/${this.log.id}/photos/${p.id}`); this.log = { ...this.log, photos: l.photos }; },
    async draft() {
      this.drafting = true; this.sec = 0; const t = setInterval(() => this.sec++, 1000);
      try { await this.save(); this.apply(await POST(`/api/logs/${this.log.id}/draft`, { voice_text: this.voice })); }
      catch (e) { toast(e.message, true); } finally { clearInterval(t); this.drafting = false; }
    },
    async answer(i, v) {
      try {
        const l = await POST(`/api/logs/${this.log.id}/answer`, { index: i, answer: v });
        this.log = { ...this.log, qa: l.qa };
        if (!this.openQs.length) { toast("已回答，AI 正在更新日志"); await this.draft(); }
      } catch (e) { toast(e.message, true); }
    },
    other(i) { const v = prompt("请简单说明："); if (v && v.trim()) this.answer(i, v.trim()); },
    async carry() { try { await this.save(); this.apply(await POST(`/api/logs/${this.log.id}/carry`)); toast("已沿用昨日人员机械"); } catch (e) { toast(e.message, true); } },
    async submit() {
      this.submitting = true;
      try { await this.save(); this.apply(await POST(`/api/logs/${this.log.id}/submit`, { version: this.log.version, active_seconds: this.active }));
        lsDel(`zb_active_${this.log.id}`); toast(this.isWeek ? "本周已确认：每日日志一并提交，进度已回填 P6" : "已提交，进度已回填 P6，审核Agent 正在预审"); }
      catch (e) { toast(e.message, true); } finally { this.submitting = false; }
    },
  },
};

// 随手拍隐患
const SafetySnap = {
  template: `<div><h1 class="mb">随手拍隐患</h1>
  <div class="card"><div class="small muted">拍下现场照片，安全Agent 自动识别隐患、定级并派发整改。</div>
    <label class="btn ai big block mt">📷 拍照上报<input type="file" accept="image/*" multiple hidden @change="upload"></label>
    <div class="thinking" v-if="busy"><div class="spinner"></div>安全Agent 识别中…</div></div>
  <div class="card mt" v-for="f in found" :key="f.id" @click="go('finding', {id: f.id})" style="cursor:pointer">
    <span :class="['chip', LEVEL_F[f.level]]">{{ f.level_name }}</span> <b>{{ f.title }}</b><div class="small mt">整改：{{ f.body.measure }}</div></div>
  <div class="card mt empty" v-if="done && !found.length">未识别到明显隐患</div></div>`,
  data: () => ({ busy: false, found: [], done: false, LEVEL_F }),
  methods: {
    go,
    async upload(ev) {
      const files = [...ev.target.files]; ev.target.value = ""; if (!files.length) return;
      this.busy = true; this.done = false;
      try {
        const fd = new FormData(); fd.append("purpose", "safety"); files.forEach((f) => fd.append("files", f));
        const ms = await POST("/api/media", fd); const ids = new Set(ms.map((m) => m.id));
        for (let k = 0; k < 30; k++) {
          await new Promise((r) => setTimeout(r, 2000));
          const all = await GET("/api/findings?agent=safety&status=active&mine=1");
          this.found = all.filter((f) => ids.has(f.ref_id));
          if (this.found.length || k > 20) break;
        }
        this.done = true;
      } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
  },
};

// 我的待办 / 发现详情（技术员、安全员整改，港湾各岗位复核共用）
const TaskList = {
  template: `<div><div class="row between wrap mb"><h1>{{ isTech() ? '我的待办' : '整改单' }}</h1>
      <div class="seg" v-if="!isTech()"><button v-for="s in segs" :key="s[0]" :class="{on: seg === s[0]}" @click="seg = s[0]">{{ s[1] }} {{ count(s[0]) }}</button></div></div>
    <div class="card task-card" v-for="t in shown" :key="t.id" @click="go('finding', {id: t.id})" style="cursor:pointer">
      <div class="task"><img v-if="t.ref_type === 'media'" :src="'/api/media/' + t.ref_id + '/thumb'"><div class="grow">
      <div class="row wrap"><span :class="['chip', LEVEL_F[t.level]]">{{ t.agent_name }}</span><span class="chip">{{ t.status_name }}</span><div class="grow"></div>
        <span class="tiny" :style="{color: t.overdue ? 'var(--red)' : ''}">{{ t.overdue ? '已超期 ' : '' }}{{ t.due_date }}</span></div>
      <div class="mt"><b>{{ t.title }}</b></div><div class="tiny muted" v-if="!isTech()">责任人：{{ t.assignee || '未指派' }}</div></div></div></div>
    <div class="empty card" v-if="!shown.length">没有待办 👍</div></div>`,
  data: () => ({ items: [], seg: "all", LEVEL_F }),
  computed: {
    segs: () => [["all", "全部"], ["over", "超期"], ["todo", "待整改"], ["review", "待复核"]],
    shown() { return this.items.filter((t) => this.match(t, this.seg)); },
  },
  async mounted() { this.items = await GET(isTech() ? "/api/findings?status=active&mine=1" : "/api/findings?status=active"); },
  methods: {
    go, isTech,
    match(t, k) { return k === "all" || (k === "over" && t.overdue) || (k === "todo" && ["open", "rejected"].includes(t.status)) || (k === "review" && t.status === "rectifying"); },
    count(k) { return this.items.filter((t) => this.match(t, k)).length; },
  },
};

// 派单：从可选人员里选责任人（分包单位账号只会看到本单位人员）
const AssignBox = {
  props: ["finding"],
  emits: ["changed"],
  template: `<div class="row wrap"><select class="in" style="width:auto;min-width:170px" v-model="sel"><option :value="0" disabled>改派给…</option>
      <option v-for="a in people" :key="a.id" :value="a.id">{{ a.name }}（{{ a.company }} · {{ a.role_name }}）</option></select>
    <button class="btn" :disabled="!sel || sel === finding.assignee_id || busy" @click="go">派单</button></div>`,
  data() { return { people: [], sel: 0, busy: false }; },
  async mounted() { this.people = await (AssignBox._p || (AssignBox._p = GET("/api/assignees"))); this.sel = this.finding.assignee_id || 0; },
  methods: { async go() { this.busy = true; try { const f = await PUT(`/api/findings/${this.finding.id}/assignee`, { assignee_id: this.sel }); toast("已派单，对方会收到消息"); this.$emit("changed", f); } catch (e) { toast(e.message, true); } finally { this.busy = false; } } },
};

const FindingDetail = {
  components: { AssignBox },
  props: ["id"],
  template: `<div v-if="f"><div class="row mb"><a @click="back">← 返回</a></div>
  <div class="card"><div class="row wrap"><span :class="['chip', LEVEL_F[f.level]]">{{ f.level_name }}</span><span class="chip">{{ f.agent_name }}</span>
      <span class="chip">{{ f.status_name }}</span><span class="tiny muted">S{{ f.id }} · {{ fmtDT(f.created_at) }}</span></div>
    <h2 class="mt">{{ f.title }}</h2>
    <div class="small" v-if="f.body.measure">整改措施：{{ f.body.measure }}</div><div class="small muted" v-if="f.body.basis">依据：{{ f.body.basis }}</div>
    <div class="small" v-if="f.assignee">责任人：{{ f.assignee }} · 期限 {{ f.due_date }} <b v-if="f.overdue" style="color:var(--red)">已超期</b></div>
    <div v-if="f.body.points"><div class="small mt" v-for="(p, i) in f.body.points" :key="i">□ [{{ p.stage }}] {{ p.item }} <span class="muted">（{{ p.record }}）</span></div></div>
    <div v-if="f.body.checks"><div class="small mt" v-for="(c, i) in f.body.checks" :key="i">· {{ c.message }}</div></div>
    <a v-if="f.ref_type === 'log' && !isSubOrg()" class="small" @click="go('log', {id: f.ref_id})">查看日志 L{{ f.ref_id }} →</a>
    <div class="grid g2 mt" v-if="f.photo || f.rectify_photo">
      <div v-if="f.photo"><div class="tiny muted">发现时</div><img :src="f.photo.url" style="width:100%;border-radius:8px" @click="store.viewer = f.photo.url"></div>
      <div v-if="f.rectify_photo"><div class="tiny muted">整改后</div><img :src="f.rectify_photo.url" style="width:100%;border-radius:8px" @click="store.viewer = f.rectify_photo.url"></div></div>
    <div class="ai-box mt" v-if="f.verify"><div class="hd">安全Agent 整改复核</div>
      <b>{{ f.verify.resolved === true ? '✓ 已消除' : f.verify.resolved === false ? '✗ 未消除' : '待人工复核' }}</b>
      <div class="small">{{ f.verify.reason }}</div><div class="small" v-if="f.verify.remaining">仍存在：{{ f.verify.remaining }}</div></div>
    <div class="row wrap mt" v-if="!isLeader()">
      <label class="btn ai" v-if="canRectify">📷 上传整改照片<input type="file" accept="image/*" hidden @change="rectify"></label>
      <button class="btn primary" v-if="f.status !== 'resolved' && canClose" @click="setStatus('resolved')">{{ f.agent === 'safety' ? '人工确认闭环' : '已完成' }}</button>
      <button class="btn" v-if="f.status === 'rectifying' && canJudge" @click="setStatus('open', true)">退回重改</button>
      <button class="btn" v-if="canJudge && f.status !== 'dismissed' && f.status !== 'resolved'" @click="setStatus('dismissed')">误报/忽略</button>
      <button class="btn" v-if="canJudge && ['resolved', 'dismissed'].includes(f.status)" @click="setStatus('open')">重新打开</button>
      <button class="btn" v-if="can('nudge') && f.assignee_id && active" @click="nudge">🔔 催办</button>
    </div>
    <div class="mt" v-if="can('dispatch') && active"><div class="tiny muted mb">派单 / 改派</div><assign-box :finding="f" @changed="load"></assign-box></div>
    <div class="thinking" v-if="busy"><div class="spinner"></div>安全Agent 正在对比整改前后照片…</div>
    <div class="small muted mt" v-if="f.feedback_note">处理说明：{{ f.feedback_note }}</div></div></div>`,
  data: () => ({ f: null, busy: false, store, LEVEL_F }),
  computed: {
    active() { return ["open", "rectifying", "rejected"].includes(this.f.status); },
    // 安全事项由安全主管确认，质量/数据事项由工程主管确认；分包单位只提交整改
    canJudge() { return can(this.f.agent === "safety" ? "site_safety" : "site_quality"); },
    canClose() { return this.f.agent === "safety" ? can("site_safety") : (can("site_quality") || isSubOrg()); },
    canRectify() { return this.f.agent === "safety" && ["open", "rejected"].includes(this.f.status) && (isSubOrg() || can("site_safety")); },
  },
  mounted() { this.load(); },
  methods: {
    go, can, isLeader, isSubOrg, fmtDT, back() { history.back(); },
    async load() { this.f = await GET(`/api/findings/${this.id}`); },
    async rectify(ev) {
      const file = ev.target.files[0]; ev.target.value = ""; if (!file) return;
      this.busy = true;
      try { const fd = new FormData(); fd.append("purpose", "rectify"); fd.append("files", file); const [m] = await POST("/api/media", fd);
        await POST(`/api/findings/${this.id}/rectify`, { media_id: m.id }); await this.load(); }
      catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
    async setStatus(s, back) {
      const note = s === "dismissed" ? prompt("原因（用于改进 Agent）：") : back ? prompt("退回原因（会随整改单通知责任人）：") : "";
      if (note === null) return;
      if (back && !note.trim()) { toast("请写明退回原因", true); return; }
      try { await POST(`/api/findings/${this.id}/status`, { status: s, note: note || "" }); await this.load(); toast("已更新"); } catch (e) { toast(e.message, true); }
    },
    async nudge() { const t = prompt("催办说明（可空）：", ""); if (t === null) return; try { await POST(`/api/findings/${this.id}/nudge`, { text: t }); toast("已催办，对方会收到消息"); } catch (e) { toast(e.message, true); } },
  },
};
