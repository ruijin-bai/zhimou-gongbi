/* 技术员手机端：说一说 + 拍一拍 → AI 写好 → 点选回答 → 提交。尽量不打字、不选清单。 */

const TechHome = {
  components: { SimBanner },
  template: `<div v-if="d"><sim-banner></sim-banner>
  <div class="row between mb"><div><h1>{{ store.me.user.name }}，你好</h1><div class="small muted">{{ today() }} · {{ store.me.user.wbs_scope || '全部工点' }}</div></div></div>
  <div class="card" @click="go('capture')" style="cursor:pointer">
    <div class="row"><div class="mic" style="width:54px;height:54px;font-size:22px;display:flex;align-items:center;justify-content:center">🎙</div>
      <div class="grow"><h2 style="margin:0">{{ d.today_log ? (d.today_log.status === 'draft' ? '继续今天的日志' : '今日日志：' + STATUS[d.today_log.status]) : '说一说今天的施工' }}</h2>
        <div class="small muted">{{ d.today_log && d.today_log.open_questions ? 'AI 有 ' + d.today_log.open_questions + ' 个问题等你点选' : '语音 + 照片，AI 自动写成日志并回填 P6' }}</div></div><span>›</span></div></div>
  <div class="grid g2 mt">
    <div class="card" style="cursor:pointer" @click="go('snap')"><div style="font-size:24px">🦺</div><b>随手拍隐患</b><div class="tiny muted">安全Agent 自动识别并派单</div></div>
    <div class="card" style="cursor:pointer" @click="go('tasks')"><div style="font-size:24px">📌</div><b>我的待办 {{ d.tasks.length }}</b><div class="tiny muted">整改、质控提醒</div></div>
  </div>
  <div class="card mt" v-if="d.tasks.length"><h2>待办</h2>
    <div class="readrow row" v-for="t in d.tasks.slice(0, 5)" :key="t.id" @click="go('finding', {id: t.id})" style="cursor:pointer">
      <span :class="['chip', LEVEL_F[t.level]]">{{ t.agent_name.replace('Agent', '') }}</span><span class="grow">{{ t.title }}</span>
      <span :class="['tiny', t.overdue ? '' : 'muted']" :style="{color: t.overdue ? 'var(--red)' : ''}">{{ t.overdue ? '已超期' : t.due_date || '' }}</span></div></div>
  <div class="card mt"><h2>近7天</h2><div class="row wrap">
    <span v-for="w in d.week" :key="w.log_date" :class="['chip', STATUS_CHIP[w.status]]">{{ w.log_date.slice(5) }} {{ STATUS[w.status] }}</span>
    <span class="muted small" v-if="!d.week.length">暂无</span></div></div></div><div v-else class="empty">加载中…</div>`,
  data: () => ({ d: null, store, STATUS, STATUS_CHIP, LEVEL_F }),
  async mounted() { this.d = await GET("/api/tech/home"); },
  methods: { go, today },
};

// 日志采集：语音优先
const TechLog = {
  components: { VoiceButton, SrcChips, SimBanner },
  template: `<div v-if="log"><sim-banner></sim-banner>
  <div class="row between mb"><h1>{{ log.log_date }} 施工日志</h1><span :class="['chip', STATUS_CHIP[log.status]]">{{ STATUS[log.status] }}</span></div>
  <div class="banner warn" v-if="log.status === 'returned'">审核退回：{{ log.review_note }}</div>
  <div class="banner warn" v-if="store.me.ai.provider === 'mock'">离线模拟模型：草稿不代表真实识别能力</div>
  <template v-if="editable">
    <div class="card"><h2>① 说一说</h2>
      <voice-button @text="addVoice"></voice-button>
      <textarea class="in mt" rows="4" v-model="voice" @input="dirty = true" placeholder="例：3号墩承台钢筋绑扎完成六成，钢筋工12人；钢筋还差8吨没到；明天继续绑扎支模。人和机械跟昨天一样可以不说。"></textarea>
      <div class="tiny muted mt">只需说：干了什么、完成多少、遇到什么问题、明天干什么。人员机械与昨天相同可不说，AI 自动沿用。</div></div>
    <div class="card"><div class="row between"><h2>② 拍一拍 <span class="muted small">可选</span></h2><span class="tiny muted">照片用于形象进度与安全识别</span></div>
      <div class="photos mt">
        <div class="photo" v-for="(p, i) in log.photos" :key="p.id"><img :src="p.thumb" @click="store.viewer = p.url"><span class="tag">P{{ i + 1 }}</span>
          <button class="x" @click="removePhoto(p)">×</button><span class="cap">{{ safetyText(p) }}</span></div>
        <label class="photo add"><span class="plus">📷</span><span>{{ uploading ? '上传中…' : '拍照' }}</span><input type="file" accept="image/*" multiple hidden @change="upload"></label></div></div>
    <button class="btn ai big block" :disabled="drafting || (!voice.trim() && !log.photos.length)" @click="draft">
      {{ drafting ? 'AI 正在写日志… ' + sec + 's' : (log.has_ai_draft ? '③ 重新生成' : '③ AI 写成日志') }}</button>
  </template>

  <div class="card mt" v-if="openQs.length && editable"><h2>AI 想确认 {{ openQs.length }} 件事 <span class="tiny muted">点选即可</span></h2>
    <div class="qcard" v-for="q in openQs" :key="q.i"><div>{{ q.question }}</div>
      <div class="opts"><button v-for="o in q.options" :key="o" class="opt" @click="answer(q.i, o)">{{ o }}</button>
        <button class="opt" @click="other(q.i)">其他…</button></div></div>
    <div class="tiny muted mt">全部回答后，AI 会按你的回答自动修正日志。</div></div>

  <template v-if="log.has_ai_draft || !editable">
    <div class="card mt" v-if="log.hazards && log.hazards.length"><h2>🦺 安全Agent 在照片中发现 {{ log.hazards.length }} 项隐患</h2>
      <div class="readrow" v-for="h in log.hazards" :key="h.id" @click="go('finding', {id: h.id})" style="cursor:pointer"><span :class="['chip', LEVEL_F[h.level]]">{{ h.level_name }}</span> {{ h.title }}</div></div>
    <div class="card mt"><div class="row between"><h2>日志预览</h2><button class="btn sm" v-if="editable" @click="editing = !editing">{{ editing ? '完成修改' : '修改' }}</button></div>
      <div class="small mt"><b>{{ c.summary }}</b></div>
      <div v-for="sec in SECTIONS" :key="sec.key" class="sec" v-show="(c[sec.key] || []).length || editing">
        <div class="sec-h"><h3>{{ sec.title }}</h3><div class="grow"></div>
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
  <div class="bottom-bar" v-if="editable && log.has_ai_draft">
    <span class="small muted grow">用时 {{ Math.floor(active / 60) }}分{{ active % 60 }}秒</span>
    <button class="btn primary big" :disabled="submitting" @click="submit">{{ submitting ? '提交中…' : '确认提交' }}</button></div>
</div><div v-else class="empty">{{ err || '准备今日日志…' }}</div>`,
  data: () => ({ log: null, c: {}, voice: "", dirty: false, drafting: false, sec: 0, uploading: false, submitting: false, editing: false,
    active: 0, timer: null, err: "", store, STATUS, STATUS_CHIP, SECTIONS, LEVEL_F }),
  computed: {
    editable() { return this.log && this.log.editable; },
    openQs() { return (this.log.qa || []).map((q, i) => ({ ...q, i })).filter((q) => !q.answer); },
    warns() { return (this.log.checks || []).filter((x) => x.level !== "info"); },
  },
  async mounted() {
    try {
      const id = store.route.params.id;
      const l = id ? await GET(`/api/logs/${id}`) : await POST("/api/logs", { log_date: store.route.params.date || today(), mode: "ai" });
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
    readable(key, r) {
      const a = (code) => { if (!code) return ""; const x = this.log.activities.find((v) => v.code === code); return `［${code}${x ? " " + x.name : ""}］`; };
      if (key === "works") return `${r.part || ""}${r.process ? " " + r.process : ""}：${r.desc} ${a(r.activity_code)}`;
      if (key === "progress") return `${a(r.activity_code)} ${r.qty !== null && r.qty !== undefined ? "完成 " + r.qty + (r.unit || "") : ""}${r.pct !== null && r.pct !== undefined ? "，累计 " + r.pct + "%" : ""} ${r.note || ""}`;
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
      if (this.openQs.length && !confirm(`还有 ${this.openQs.length} 个问题没回答，仍要提交吗？`)) return;
      this.submitting = true;
      try { await this.save(); this.apply(await POST(`/api/logs/${this.log.id}/submit`, { version: this.log.version, active_seconds: this.active }));
        lsDel(`zb_active_${this.log.id}`); toast("已提交，进度已回填 P6，审核Agent 正在预审"); }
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

// 我的待办 / 发现详情（技术员整改、项目部复核共用）
const TaskList = {
  template: `<div><h1 class="mb">我的待办</h1>
    <div class="card" v-for="t in items" :key="t.id" @click="go('finding', {id: t.id})" style="cursor:pointer">
      <div class="row"><span :class="['chip', LEVEL_F[t.level]]">{{ t.agent_name }}</span><span class="chip">{{ t.status_name }}</span><div class="grow"></div>
        <span class="tiny" :style="{color: t.overdue ? 'var(--red)' : ''}">{{ t.overdue ? '已超期 ' : '' }}{{ t.due_date }}</span></div>
      <div class="mt"><b>{{ t.title }}</b></div></div>
    <div class="empty card" v-if="!items.length">没有待办 👍</div></div>`,
  data: () => ({ items: [], LEVEL_F }),
  async mounted() { this.items = await GET("/api/findings?status=active&mine=1"); },
  methods: { go },
};

const FindingDetail = {
  props: ["id"],
  template: `<div v-if="f"><div class="row mb"><a @click="back">← 返回</a></div>
  <div class="card"><div class="row wrap"><span :class="['chip', LEVEL_F[f.level]]">{{ f.level_name }}</span><span class="chip">{{ f.agent_name }}</span>
      <span class="chip">{{ f.status_name }}</span><span class="tiny muted">S{{ f.id }} · {{ fmtDT(f.created_at) }}</span></div>
    <h2 class="mt">{{ f.title }}</h2>
    <div class="small" v-if="f.body.measure">整改措施：{{ f.body.measure }}</div><div class="small muted" v-if="f.body.basis">依据：{{ f.body.basis }}</div>
    <div class="small" v-if="f.assignee">责任人：{{ f.assignee }} · 期限 {{ f.due_date }} <b v-if="f.overdue" style="color:var(--red)">已超期</b></div>
    <div v-if="f.body.points"><div class="small mt" v-for="(p, i) in f.body.points" :key="i">□ [{{ p.stage }}] {{ p.item }} <span class="muted">（{{ p.record }}）</span></div></div>
    <div v-if="f.body.checks"><div class="small mt" v-for="(c, i) in f.body.checks" :key="i">· {{ c.message }}</div></div>
    <a v-if="f.ref_type === 'log'" class="small" @click="go('log', {id: f.ref_id})">查看日志 L{{ f.ref_id }} →</a>
    <div class="grid g2 mt" v-if="f.photo || f.rectify_photo">
      <div v-if="f.photo"><div class="tiny muted">发现时</div><img :src="f.photo.url" style="width:100%;border-radius:8px" @click="store.viewer = f.photo.url"></div>
      <div v-if="f.rectify_photo"><div class="tiny muted">整改后</div><img :src="f.rectify_photo.url" style="width:100%;border-radius:8px" @click="store.viewer = f.rectify_photo.url"></div></div>
    <div class="ai-box mt" v-if="f.verify"><div class="hd">安全Agent 整改复核</div>
      <b>{{ f.verify.resolved === true ? '✓ 已消除' : f.verify.resolved === false ? '✗ 未消除' : '待人工复核' }}</b>
      <div class="small">{{ f.verify.reason }}</div><div class="small" v-if="f.verify.remaining">仍存在：{{ f.verify.remaining }}</div></div>
    <div class="row wrap mt" v-if="!isLeader()">
      <label class="btn ai" v-if="f.agent === 'safety' && ['open', 'rejected'].includes(f.status)">📷 上传整改照片<input type="file" accept="image/*" hidden @change="rectify"></label>
      <button class="btn primary" v-if="f.status !== 'resolved' && (f.agent !== 'safety' || isMgr())" @click="setStatus('resolved')">{{ f.agent === 'safety' ? '人工确认闭环' : '已完成' }}</button>
      <button class="btn" v-if="isMgr() && f.status !== 'dismissed'" @click="setStatus('dismissed')">误报/忽略</button>
      <button class="btn" v-if="isMgr() && ['resolved', 'dismissed'].includes(f.status)" @click="setStatus('open')">重新打开</button>
    </div><div class="thinking" v-if="busy"><div class="spinner"></div>安全Agent 正在对比整改前后照片…</div>
    <div class="small muted mt" v-if="f.feedback_note">处理说明：{{ f.feedback_note }}</div></div></div>`,
  data: () => ({ f: null, busy: false, store, LEVEL_F }),
  mounted() { this.load(); },
  methods: {
    go, isMgr, isLeader, fmtDT, back() { history.back(); },
    async load() { this.f = await GET(`/api/findings/${this.id}`); },
    async rectify(ev) {
      const file = ev.target.files[0]; ev.target.value = ""; if (!file) return;
      this.busy = true;
      try { const fd = new FormData(); fd.append("purpose", "rectify"); fd.append("files", file); const [m] = await POST("/api/media", fd);
        await POST(`/api/findings/${this.id}/rectify`, { media_id: m.id }); await this.load(); }
      catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
    async setStatus(s) {
      const note = s === "dismissed" ? prompt("原因（用于改进 Agent）：") : "";
      if (note === null) return;
      try { await POST(`/api/findings/${this.id}/status`, { status: s, note: note || "" }); await this.load(); toast("已更新"); } catch (e) { toast(e.message, true); }
    },
  },
};
