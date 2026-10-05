/* 智眸工笔 B 版前端：Vue 3（免构建），哈希路由。 */
const { createApp, reactive, ref, computed, onMounted, onUnmounted, watch, nextTick } = Vue;

// ---------------------------------------------------------------------------- 基础
const store = reactive({ me: null, route: { name: "", params: {} }, toast: null, viewer: null });

function toast(msg, err = false) {
  store.toast = { msg, err };
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (store.toast = null), err ? 5000 : 2500);
}

async function api(method, url, body, opts = {}) {
  const init = { method, headers: { "x-zb": "1" }, credentials: "same-origin" };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) { init.body = JSON.stringify(body); init.headers["Content-Type"] = "application/json"; }
  const res = await fetch(url, init);
  if (res.status === 401 && !opts.quiet) { store.me = null; go("login"); throw new Error("请先登录"); }
  if (opts.raw) return res;
  let data = null;
  try { data = await res.json(); } catch (_) { data = null; }
  if (!res.ok) {
    let msg = data && data.detail ? data.detail : `请求失败（${res.status}）`;
    if (Array.isArray(msg)) msg = msg.map((m) => m.msg).join("；");
    const e = new Error(msg); e.status = res.status; throw e;
  }
  return data;
}
const GET = (u, o) => api("GET", u, undefined, o);
const POST = (u, b, o) => api("POST", u, b === undefined ? {} : b, o);
const PUT = (u, b) => api("PUT", u, b);
const DEL = (u) => api("DELETE", u);

function go(name, params = {}) {
  const q = Object.entries(params).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
  location.hash = `#/${name}${q ? "?" + q : ""}`;
}
function parseRoute() {
  const h = location.hash.replace(/^#\/?/, "");
  const [name, qs] = h.split("?");
  const params = {};
  (qs || "").split("&").filter(Boolean).forEach((p) => { const [k, v] = p.split("="); params[k] = decodeURIComponent(v || ""); });
  store.route = { name: name || "", params };
}
window.addEventListener("hashchange", parseRoute);

const isMgr = () => store.me && ["manager", "admin"].includes(store.me.user.role);
const fmtDT = (s) => (s ? s.replace("T", " ").slice(0, 16) : "");
const fmtN = (v, d = 1) => (v === null || v === undefined || v === "" ? "—" : (+v).toFixed(d).replace(/\.0+$/, ""));
const pct = (v) => (v === null || v === undefined ? "—" : `${fmtN(v * 100)}%`);
const today = () => (store.me ? store.me.today : new Date().toISOString().slice(0, 10));
const LEVEL = { red: "红色", orange: "橙色", yellow: "黄色" };
const STATUS = { draft: "草稿", submitted: "待审核", approved: "已审核", returned: "已退回", none: "未填" };
const STATUS_CHIP = { draft: "", submitted: "blue", approved: "green", returned: "red", none: "orange" };
const ALERT_STATUS = { open: "待处理", confirmed: "已确认", false_alarm: "误报", closed: "已关闭" };
const ISSUE_TYPES = ["安全", "质量", "材料", "设备", "人员", "天气", "图纸", "外部", "其他"];
const SRC_NAME = { V: "口述", PLAN: "P6计划", Y: "昨日日志" };
const clone = (o) => JSON.parse(JSON.stringify(o));
function lsGet(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (_) { return d; } }
function lsSet(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (_) { /* 隐私模式忽略 */ } }
function lsDel(k) { try { localStorage.removeItem(k); } catch (_) { /* ignore */ } }

// ---------------------------------------------------------------------------- 日志栏目定义
const SECTIONS = [
  { key: "works", title: "施工内容", cols: [
    { k: "part", label: "部位", w: 110 }, { k: "process", label: "工序", w: 120 }, { k: "desc", label: "内容", grow: true },
    { k: "activity_code", label: "P6作业", type: "act", w: 130 }] },
  { key: "progress", title: "完成工程量（回填P6进度）", cols: [
    { k: "activity_code", label: "P6作业", type: "act", grow: true }, { k: "qty", label: "今日完成量", type: "num" },
    { k: "unit", label: "单位", w: 60 }, { k: "pct", label: "累计%", type: "num" }, { k: "note", label: "备注", w: 120 }] },
  { key: "labor", title: "人员投入", cols: [{ k: "trade", label: "工种", grow: true }, { k: "count", label: "人数", type: "num" }] },
  { key: "machinery", title: "机械投入", cols: [{ k: "name", label: "机械", grow: true }, { k: "count", label: "台数", type: "num" }, { k: "status", label: "状态", w: 80 }] },
  { key: "materials", title: "材料", cols: [{ k: "name", label: "材料", grow: true }, { k: "action", label: "类别", w: 70 }, { k: "qty", label: "数量", type: "num" }, { k: "unit", label: "单位", w: 60 }] },
  { key: "issues", title: "质量安全及问题", cols: [
    { k: "type", label: "类型", type: "sel", opts: ISSUE_TYPES, w: 76 }, { k: "severity", label: "等级", type: "sel", opts: ["高", "中", "低"], w: 60 },
    { k: "desc", label: "问题", grow: true }, { k: "measure", label: "措施", w: 160 }, { k: "activity_code", label: "影响作业", type: "act", w: 120 }] },
  { key: "tomorrow", title: "次日计划", cols: [{ k: "desc", label: "计划", grow: true }, { k: "activity_code", label: "P6作业", type: "act", w: 130 }] },
];
function blankRow(sec) {
  const r = { sources: [] };
  sec.cols.forEach((c) => (r[c.k] = c.type === "num" ? null : c.type === "sel" ? c.opts[0] : ""));
  if (sec.key === "issues") { r.type = "其他"; r.severity = "中"; }
  return r;
}

// ---------------------------------------------------------------------------- 通用组件
const SrcChips = {
  props: ["sources", "photos"],
  template: `<span><span v-for="s in sources || []" :key="s" :class="['src', s.startsWith('P') && s !== 'PLAN' ? '' : s]"
      :title="title(s)" @click.stop="open(s)">{{ s === 'PLAN' ? '计划' : s === 'V' ? '口述' : s === 'Y' ? '昨日' : s }}</span></span>`,
  methods: {
    title(s) { return SRC_NAME[s] || `照片 ${s}`; },
    open(s) { const i = /^P(\d+)$/.exec(s); if (i && this.photos && this.photos[+i[1] - 1]) store.viewer = this.photos[+i[1] - 1].url; },
  },
};

const LevelChip = { props: ["level"], template: `<span :class="['chip', level]">{{ LEVEL[level] || level }}</span>`, data: () => ({ LEVEL }) };

// ---------------------------------------------------------------------------- 登录
const Login = {
  template: `<div class="login-wrap"><form class="login" @submit.prevent="submit">
    <h1>智眸·工笔</h1><div class="sub">现场影像驱动的施工日志与P6进度预警平台</div>
    <div class="field"><label class="f">账号</label><input class="in" v-model.trim="u" autocomplete="username" autofocus></div>
    <div class="field"><label class="f">密码</label><input class="in" type="password" v-model="p" autocomplete="current-password"></div>
    <button class="btn primary big block mt2" :disabled="busy">{{ busy ? '登录中…' : '登录' }}</button>
    <div class="tiny muted mt" style="text-align:center">内部数据仅经中国交建交融大模型处理</div></form></div>`,
  data: () => ({ u: "", p: "", busy: false }),
  methods: {
    async submit() {
      this.busy = true;
      try { await POST("/api/login", { username: this.u, password: this.p }); await loadMe(); go(isMgr() ? "dash" : "today"); }
      catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
  },
};

async function loadMe() { store.me = await GET("/api/me", { quiet: true }); }

// ---------------------------------------------------------------------------- 日志编辑/查看
const LogEditor = {
  components: { SrcChips },
  props: ["id"],
  template: `<div v-if="log">
  <div class="row between wrap mb">
    <div class="row wrap"><h1>{{ log.mode === 'manual' ? '手工对照日志' : '施工日志' }} · {{ log.log_date }}</h1>
      <span :class="['chip', STATUS_CHIP[log.status]]">{{ STATUS[log.status] }}</span>
      <span class="chip" v-if="!editable">{{ log.author.name }}</span></div>
    <div class="row small muted" v-if="editable"><span>用时 {{ mmss(active) }}</span><span v-if="saving">保存中…</span><span v-else-if="dirty">未保存</span><span v-else>已保存</span></div>
  </div>
  <div class="banner warn" v-if="log.mode === 'manual'">手工对照模式：不使用AI，按同一模板手工填写，系统只计时，用于与AI日志做同口径耗时对比。</div>
  <div class="banner warn" v-if="log.status === 'returned'">审核退回：{{ log.review_note }}</div>
  <div class="banner warn" v-if="store.me.ai.provider === 'mock' && log.mode === 'ai'">当前为离线模拟模型，仅供开发测试，草稿不代表真实识别能力。</div>

  <div class="grid g2 stack">
    <div class="card">
      <div class="row between"><h2>现场照片 <span class="muted small">{{ log.photos.length }} 张</span></h2>
        <span class="tiny muted">AI 最多读取前 8 张</span></div>
      <div class="photos mt">
        <div class="photo" v-for="(p, i) in log.photos" :key="p.id"><img :src="p.thumb" loading="lazy" @click="store.viewer = p.url">
          <span class="tag">P{{ i + 1 }}</span><button class="x" v-if="editable" @click="removePhoto(p)" title="移除">×</button>
          <span class="cap" v-if="caption(i)">{{ caption(i) }}</span></div>
        <label class="photo add" v-if="editable"><span class="plus">＋</span><span>{{ uploading ? '上传中…' : '拍照/选图' }}</span>
          <input type="file" accept="image/*" multiple hidden @change="upload"></label>
      </div>
      <div class="field mt" v-if="editable && log.mode === 'ai'"><label class="f">口述（可用手机输入法的语音输入）</label>
        <textarea class="in" rows="4" v-model="voice" @input="dirty = true; scheduleSave()" placeholder="例：3号墩承台钢筋绑扎完成约60%，钢筋工12人，汽车吊1台；钢筋还差8吨未到场；明天继续绑扎并支模。"></textarea></div>
      <div class="small mt pre" v-else-if="log.voice_text"><b>口述：</b>{{ log.voice_text }}</div>
      <div class="row mt">
        <input class="in" style="max-width:220px" v-if="editable" v-model="weather" @input="dirty = true; scheduleSave()" placeholder="天气，如：晴 32℃">
        <span class="small" v-else-if="log.weather">天气：{{ log.weather }}</span>
        <div class="grow"></div>
        <button class="btn ai big" v-if="editable && log.mode === 'ai'" :disabled="drafting" @click="draft">{{ drafting ? 'AI 生成中…' : (log.has_ai_draft ? '重新生成' : 'AI 生成日志') }}</button>
      </div>
    </div>
    <div class="col">
      <div class="card thinking" v-if="drafting"><div class="spinner"></div><div><b>交融大模型正在联合理解 {{ log.photos.length }} 张照片、口述与 P6 计划…</b>
        <div class="small muted">已用 {{ draftSec }} 秒，通常 15~60 秒</div></div></div>
      <div :class="['checks', flags.length ? '' : 'ok']" v-if="log.has_ai_draft || log.status !== 'draft'">
        <div class="row between"><b>{{ flags.length ? '需要你确认的 ' + flags.length + ' 处' : '规则校验通过' }}</b>
          <span class="tiny muted" v-if="log.ai_run">{{ log.ai_run.provider === 'mock' ? '模拟' : log.ai_run.model }} · {{ (log.ai_run.latency_ms / 1000).toFixed(1) }}s</span></div>
        <div class="check" v-for="(c, i) in log.checks" :key="i"><span class="lv">{{ c.level === 'error' ? '⛔' : c.level === 'warn' ? '⚠️' : 'ℹ️' }}</span>
          <span><span class="muted small" v-if="secTitle(c.section)">[{{ secTitle(c.section) }}{{ c.index !== null && typeof c.index === 'number' ? ' 第' + (c.index + 1) + '条' : '' }}]</span> {{ c.message }}</span></div>
      </div>
      <div class="card" v-if="!log.has_ai_draft && log.mode === 'ai' && log.status === 'draft' && !drafting">
        <h2>三步完成今日日志</h2>
        <div class="small mt">① 上传今天的现场照片（多张）<br>② 口述关键数量、人员机械、问题和明日计划<br>③ 点 <b>AI 生成日志</b>，只核对标黄的地方后提交</div>
        <div class="tiny muted mt">AI 会把内容挂接到 P6 作业，提交后进度自动回填并参与关键路径预警。</div>
      </div>
      <div class="card" v-if="log.activities.length && editable">
        <div class="row between"><h3>今日相关 P6 作业</h3><span class="tiny muted">{{ log.activities.length }} 项</span></div>
        <div class="small mt" style="max-height:180px;overflow:auto">
          <div v-for="a in log.activities" :key="a.code" class="row"><span :class="['chip', a.is_critical ? 'red' : '']">{{ a.is_critical ? '关键' : '非关键' }}</span>
            <b>{{ a.code }}</b><span class="grow">{{ a.name }}</span><span class="tiny muted nowrap">{{ a.early_start }}~{{ a.early_finish }}</span></div>
        </div>
      </div>
    </div>
  </div>

  <div class="card mt" v-if="content && (log.has_ai_draft || log.mode === 'manual' || log.status !== 'draft')">
    <div class="field"><label class="f">当日概述</label>
      <input class="in" v-if="editable" v-model="content.summary" @input="touch"><div v-else>{{ content.summary }}</div></div>
    <div class="sec" v-for="sec in SECTIONS" :key="sec.key">
      <div class="sec-h"><h3>{{ sec.title }}</h3><span class="muted small">{{ (content[sec.key] || []).length }}</span><div class="grow"></div>
        <button class="btn ghost sm" v-if="editable" @click="addRow(sec)">＋ 添加</button></div>
      <div class="empty small" style="padding:6px" v-if="!(content[sec.key] || []).length">无</div>
      <div v-for="(row, i) in content[sec.key]" :key="i" :class="['item', rowFlag(sec.key, i), editable ? 'edit' : '']">
        <template v-if="editable">
          <template v-for="c in sec.cols" :key="c.k">
            <select v-if="c.type === 'act'" :class="['in', c.grow ? 'wide' : '']" :style="colStyle(c)" v-model="row[c.k]" @change="touch">
              <option value="">（未挂接）</option>
              <option v-for="a in actOptions(row[c.k])" :key="a.code" :value="a.code">{{ a.code }} {{ a.name }}</option></select>
            <select v-else-if="c.type === 'sel'" class="in" :style="colStyle(c)" v-model="row[c.k]" @change="touch">
              <option v-for="o in c.opts" :key="o">{{ o }}</option></select>
            <input v-else :class="['cell', c.type === 'num' ? 'num' : '', c.grow ? 'wide' : '']" :style="colStyle(c)" :placeholder="c.label"
              :value="row[c.k]" @input="setCell(row, c, $event.target.value)" :inputmode="c.type === 'num' ? 'decimal' : 'text'">
          </template>
          <src-chips :sources="row.sources" :photos="log.photos"></src-chips>
          <button class="btn ghost sm del" @click="delRow(sec, i)" title="删除">✕</button>
        </template>
        <template v-else>
          <div class="grow small">
            <template v-for="c in sec.cols" :key="c.k"><span v-if="row[c.k] !== null && row[c.k] !== ''" :class="c.grow ? '' : 'muted'">
              {{ c.type === 'act' ? actLabel(row[c.k]) : row[c.k] }}{{ c.k === 'pct' ? '%' : '' }}{{ c.grow ? '' : ' · ' }}</span></template>
          </div><src-chips :sources="row.sources" :photos="log.photos"></src-chips>
        </template>
      </div>
    </div>
    <div class="field sec"><label class="f">其他记事</label>
      <textarea class="in" v-if="editable" v-model="content.notes" @input="touch" rows="2"></textarea><div v-else class="pre small">{{ content.notes || '无' }}</div></div>
  </div>

  <div class="card mt" v-if="!editable">
    <div class="small muted">提交：{{ fmtDT(log.submitted_at) || '—' }} · 编写用时 {{ log.edit_seconds ? mmss(log.edit_seconds) : '—' }}
      <span v-if="log.edit_ratio !== null"> · 相对AI草稿修改率 {{ pct(log.edit_ratio) }}</span>
      <span v-if="log.reviewer"> · 审核：{{ log.reviewer }} {{ fmtDT(log.reviewed_at) }}</span></div>
    <div class="row mt wrap" v-if="log.reviewable">
      <input class="in grow" v-model="note" placeholder="审核意见（退回必填）">
      <button class="btn" @click="review('return')">退回修改</button><button class="btn primary" @click="review('approve')">审核通过</button></div>
  </div>

  <div class="bottom-bar" v-if="editable">
    <span class="small muted grow">{{ flags.length ? '还有 ' + flags.length + ' 处需确认' : '可以提交' }}</span>
    <button class="btn" @click="saveNow">保存</button>
    <button class="btn primary" :disabled="submitting || (!log.has_ai_draft && log.mode === 'ai')" @click="submit">{{ submitting ? '提交中…' : '确认提交' }}</button>
  </div>
</div>
<div v-else class="empty">加载中…</div>`,
  data: () => ({ log: null, content: null, voice: "", weather: "", dirty: false, saving: false, drafting: false, draftSec: 0,
    uploading: false, submitting: false, active: 0, note: "", timer: null, saveT: null, store, SECTIONS, STATUS, STATUS_CHIP }),
  computed: {
    editable() { return this.log && this.log.editable; },
    flags() { return (this.log ? this.log.checks : []).filter((c) => c.level !== "info"); },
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
    mmss(s) { s = Math.round(s); return `${Math.floor(s / 60)}分${String(s % 60).padStart(2, "0")}秒`; },
    async load() {
      const l = await GET(`/api/logs/${this.id}`);
      this.apply(l, true);
      this.active = lsGet(`zb_active_${this.id}`, 0);
    },
    apply(l, withContent) {
      this.log = l;
      if (withContent) { this.content = clone(l.content); this.voice = l.voice_text; this.weather = l.weather; this.dirty = false; }
    },
    caption(i) { const n = (this.content && this.content.photo_notes || []).find((x) => x.photo === `P${i + 1}`); return n ? n.caption : ""; },
    secTitle(k) { const s = SECTIONS.find((x) => x.key === k); return s ? s.title : k === "photos" ? "照片" : ""; },
    rowFlag(sec, i) {
      const c = this.log.checks.filter((x) => x.section === sec && x.index === i);
      return c.some((x) => x.level === "error") ? "err" : c.some((x) => x.level === "warn") ? "flag" : "";
    },
    colStyle(c) { return c.grow ? "flex:1;min-width:120px" : `width:${c.w || 80}px;flex-shrink:0`; },
    actOptions(cur) {
      const list = this.log.activities.slice();
      if (cur && !list.find((a) => a.code === cur)) list.unshift({ code: cur, name: "(不在今日窗口)" });
      return list;
    },
    actLabel(code) { if (!code) return ""; const a = this.log.activities.find((x) => x.code === code); return a ? `${code} ${a.name}` : code; },
    setCell(row, c, v) {
      if (c.type === "num") { const n = v.trim() === "" ? null : Number(v); row[c.k] = Number.isNaN(n) ? row[c.k] : n; }
      else row[c.k] = v;
      this.touch();
    },
    touch() { this.dirty = true; this.scheduleSave(); },
    addRow(sec) { (this.content[sec.key] = this.content[sec.key] || []).push(blankRow(sec)); this.touch(); },
    delRow(sec, i) { this.content[sec.key].splice(i, 1); this.touch(); },
    scheduleSave() { clearTimeout(this.saveT); this.saveT = setTimeout(() => this.saveNow(), 1500); },
    async saveNow() {
      if (!this.editable || !this.dirty || this.saving) return;
      this.saving = true;
      try {
        const l = await PUT(`/api/logs/${this.id}`, { content: this.content, version: this.log.version, weather: this.weather, voice_text: this.voice });
        this.log = { ...l }; this.dirty = false;
      } catch (e) { toast(e.message, true); if (e.status === 409) await this.load(); }
      finally { this.saving = false; }
    },
    async upload(ev) {
      const files = [...ev.target.files]; ev.target.value = "";
      if (!files.length) return;
      this.uploading = true;
      try {
        for (let i = 0; i < files.length; i += 4) {
          const fd = new FormData(); fd.append("log_id", this.id);
          files.slice(i, i + 4).forEach((f) => fd.append("files", f));
          await POST("/api/media", fd);
        }
        const l = await GET(`/api/logs/${this.id}`); this.log = { ...l, checks: this.log.checks };
      } catch (e) { toast(e.message, true); } finally { this.uploading = false; }
    },
    async removePhoto(p) { const l = await DEL(`/api/logs/${this.id}/photos/${p.id}`); this.log = { ...l, checks: this.log.checks }; },
    async draft() {
      if (this.log.has_ai_draft && !confirm("重新生成会覆盖当前内容，确定吗？")) return;
      await this.saveNow();
      this.drafting = true; this.draftSec = 0;
      const t = setInterval(() => this.draftSec++, 1000);
      try { const l = await POST(`/api/logs/${this.id}/draft`, { voice_text: this.voice, weather: this.weather }); this.apply(l, true); toast("草稿已生成，请核对标黄处"); }
      catch (e) { toast(e.message, true); } finally { clearInterval(t); this.drafting = false; }
    },
    async submit() {
      const errs = this.log.checks.filter((c) => c.level === "error");
      if (errs.length && !confirm(`还有 ${errs.length} 处错误提示，仍要提交吗？`)) return;
      this.submitting = true;
      try {
        this.dirty = true; await this.saveNow();
        const l = await POST(`/api/logs/${this.id}/submit`, { version: this.log.version, active_seconds: this.active });
        lsDel(`zb_active_${this.id}`); this.apply(l, true); toast("已提交，进度已回填 P6 作业");
      } catch (e) { toast(e.message, true); } finally { this.submitting = false; }
    },
    async review(action) {
      try { const l = await POST(`/api/logs/${this.id}/review`, { action, note: this.note }); this.apply(l, true); toast(action === "approve" ? "已审核通过" : "已退回"); }
      catch (e) { toast(e.message, true); }
    },
  },
};

const TodayLog = {
  components: { LogEditor },
  props: ["mode"],
  template: `<log-editor v-if="id" :id="id" :key="id"></log-editor><div v-else class="empty">{{ err || '准备今日日志…' }}</div>`,
  data: () => ({ id: null, err: "" }),
  async mounted() {
    try { const l = await POST("/api/logs", { log_date: store.route.params.date || today(), mode: this.mode || "ai" }); this.id = l.id; }
    catch (e) { this.err = e.message; }
  },
};

const LogList = {
  template: `<div>
  <div class="row between wrap mb"><h1>{{ isMgr() ? '日志审核' : '我的日志' }}</h1>
    <div class="row wrap"><div class="seg"><button v-for="s in tabs" :key="s[0]" :class="{on: status === s[0]}" @click="status = s[0]; load()">{{ s[1] }}</button></div>
      <button class="btn" v-if="!isMgr()" @click="go('manual')">手工对照计时</button></div></div>
  <div class="card scroll-x" style="padding:0">
    <table class="t"><thead><tr><th>日期</th><th v-if="isMgr()">技术员</th><th>概述</th><th>照片</th><th>需确认</th><th>用时</th><th>修改率</th><th>状态</th></tr></thead>
    <tbody><tr v-for="l in items" :key="l.id" class="click" @click="go('log', {id: l.id})">
      <td class="nowrap">{{ l.log_date }}</td><td v-if="isMgr()" class="nowrap">{{ l.author }}</td><td>{{ l.summary || '（未生成）' }}</td>
      <td>{{ l.photos }}</td><td><span :class="['chip', l.flags ? 'orange' : 'green']">{{ l.flags }}</span></td>
      <td class="nowrap">{{ l.edit_seconds ? (l.edit_seconds / 60).toFixed(1) + '分' : '—' }}</td><td>{{ l.edit_ratio === null ? '—' : pct(l.edit_ratio) }}</td>
      <td><span :class="['chip', STATUS_CHIP[l.status]]">{{ STATUS[l.status] }}</span></td></tr>
      <tr v-if="!items.length"><td colspan="8" class="empty">暂无日志</td></tr></tbody></table></div></div>`,
  data: () => ({ items: [], status: "", STATUS, STATUS_CHIP }),
  computed: { tabs() { return isMgr() ? [["submitted", "待审核"], ["approved", "已审核"], ["returned", "已退回"], ["", "全部"]] : [["", "全部"], ["draft", "草稿"], ["submitted", "待审核"], ["returned", "退回"]]; } },
  created() { this.status = isMgr() ? "submitted" : ""; },
  mounted() { this.load(); },
  methods: { go, isMgr, pct, async load() { this.items = await GET(`/api/logs?status=${this.status}`); } },
};

// ---------------------------------------------------------------------------- 工作台
const Dashboard = {
  components: { LevelChip },
  template: `<div v-if="d">
  <div class="row between wrap mb"><h1>项目工作台</h1><span class="muted small">{{ d.day }}<span v-if="d.p6"> · P6 数据日期 {{ d.p6.data_date }}</span></span></div>
  <div class="banner info" v-if="!d.p6">尚未导入 P6 计划。请到「P6计划」导入 .xer，日志才能挂接作业并启用关键路径预警。</div>
  <div class="grid g4">
    <div class="kpi"><div class="v">{{ submitted }}/{{ d.tech_count }}</div><div class="l">今日已交日志</div></div>
    <div class="kpi" @click="go('logs')" style="cursor:pointer"><div class="v">{{ d.pending_review }}</div><div class="l">待审核</div></div>
    <div class="kpi red" @click="go('alerts')" style="cursor:pointer"><div class="v">{{ d.alerts.red || 0 }}</div><div class="l">红色预警</div></div>
    <div class="kpi orange" @click="go('alerts')" style="cursor:pointer"><div class="v">{{ (d.alerts.orange || 0) + (d.alerts.yellow || 0) }}</div><div class="l">橙/黄预警</div></div>
  </div>
  <div class="grid g2 stack mt">
    <div class="card"><h2>今日日志</h2>
      <table class="t"><tbody><tr v-for="r in d.roster" :key="r.id" :class="{click: r.log_id}" @click="r.log_id && go('log', {id: r.log_id})">
        <td>{{ r.name }}</td><td class="muted small">{{ r.scope || '全部' }}</td>
        <td><span :class="['chip', STATUS_CHIP[r.status]]">{{ STATUS[r.status] }}</span></td><td class="small muted">{{ fmtDT(r.submitted_at).slice(11) }}</td></tr>
        <tr v-if="!d.roster.length"><td class="empty">尚无技术员账号</td></tr></tbody></table>
      <div class="mt"><div class="tiny muted">近14天提交情况</div>
        <div class="bars mt"><div v-for="t in d.trend" :key="t.log_date" :title="t.log_date + ' ' + t.done + '/' + d.tech_count">
          <i :style="{height: (d.tech_count ? Math.min(100, t.done / d.tech_count * 100) : 0) + '%'}"></i></div></div></div>
    </div>
    <div class="card"><div class="row between"><h2>需关注的作业</h2><a class="small" @click="go('alerts')">全部预警 →</a></div>
      <div class="empty small" v-if="!d.watch.length">{{ d.p6 ? '当前没有触发阈值的作业' : '—' }}</div>
      <table class="t" v-else><thead><tr><th>作业</th><th>判定</th><th class="right">滞后</th><th class="right">浮时</th></tr></thead>
        <tbody><tr v-for="w in d.watch" :key="w.code" class="click" @click="go('plan', {q: w.code})">
          <td><b>{{ w.code }}</b> {{ w.name }}</td><td><level-chip :level="w.level"></level-chip> <span class="small">{{ w.rule }}</span></td>
          <td class="right">{{ fmtN(w.slip) }}天</td><td class="right">{{ fmtN(w.float) }}天</td></tr></tbody></table>
      <div class="row mt"><button class="btn" @click="go('ask')">问工笔</button><button class="btn" @click="go('reports')">生成周报</button></div>
    </div>
  </div></div><div v-else class="empty">加载中…</div>`,
  data: () => ({ d: null, STATUS, STATUS_CHIP }),
  computed: { submitted() { return this.d.roster.filter((r) => ["submitted", "approved"].includes(r.status)).length; } },
  async mounted() { this.d = await GET("/api/dashboard"); },
  methods: { go, fmtDT, fmtN },
};

// ---------------------------------------------------------------------------- 预警
const AlertCard = {
  components: { LevelChip },
  props: ["a", "full"],
  emits: ["changed"],
  template: `<div :class="['card', 'alert-card', a.level]">
  <div class="row between wrap"><div class="row wrap"><level-chip :level="a.level"></level-chip><span class="chip">{{ a.rule_name }}</span>
    <span :class="['chip', a.status === 'open' ? 'orange' : a.status === 'confirmed' ? 'blue' : '']">{{ ALERT_STATUS[a.status] }}</span></div>
    <span class="tiny muted">判定日 {{ a.as_of }} · W{{ a.id }}</span></div>
  <h3 class="mt" style="cursor:pointer" @click="go('alert', {id: a.id})">{{ a.title }}</h3>
  <div class="grid g4 mt small">
    <div><div class="muted tiny">计划应完成</div><b>{{ fmtN(f.planned_pct) }}%</b></div>
    <div><div class="muted tiny">实际（{{ f.actual_source }}）</div><b>{{ fmtN(f.actual_pct) }}%</b></div>
    <div><div class="muted tiny">滞后 / 总浮时</div><b>{{ fmtN(f.slip_days) }} / {{ fmtN(f.total_float_d) }} 天</b></div>
    <div><div class="muted tiny">预测完成</div><b>{{ f.forecast_finish || '—' }}</b> <span class="tiny muted">计划 {{ f.early_finish }}</span></div>
  </div>
  <div class="lvl-bar mt"><i :style="{width: Math.min(100, f.planned_pct || 0) + '%', background: '#cdd9e6'}"></i>
    <i :style="{width: Math.min(100, f.actual_pct || 0) + '%', background: a.level === 'red' ? 'var(--red)' : a.level === 'orange' ? 'var(--orange)' : '#d6b300'}"></i></div>
  <div class="small mt" v-if="f.milestones && f.milestones.length">可能影响里程碑：<span v-for="m in f.milestones" :key="m.code" class="chip red" style="margin-right:4px">{{ m.name }} {{ m.planned }}</span></div>
  <div class="small mt" v-if="f.risk_signals">日报风险信号：<span v-for="r in f.risk_signals" :key="r.log_id + r.desc"><a @click="go('log', {id: r.log_id})">L{{ r.log_id }}</a> {{ r.type }}：{{ r.desc }}；</span></div>
  <div class="ai-box mt" v-if="a.explanation">
    <div class="hd">交融大模型分析</div><div><b>{{ a.explanation.judgement }}</b></div>
    <div class="small mt" v-for="(c, i) in a.explanation.causes" :key="i">原因{{ i + 1 }}（{{ c.type }}）：{{ c.cause }}
      <a v-for="e in c.evidence" :key="e" class="src" @click="e.startsWith('L') && go('log', {id: e.slice(1)})">{{ e }}</a></div>
    <div class="small mt" v-if="a.explanation.impact">影响：{{ a.explanation.impact }}</div>
    <div class="small mt" v-for="(m, i) in a.explanation.measures" :key="'m' + i">措施{{ i + 1 }}：{{ m.action }} <span class="muted">（{{ m.owner }}，{{ m.due }}）</span></div>
    <div class="tiny muted mt" v-if="a.explanation.data_gaps.length">信息缺口：{{ a.explanation.data_gaps.join('；') }}</div>
  </div>
  <div class="small mt muted" v-if="a.feedback_note">反馈：{{ a.feedback_note }}</div>
  <div class="row wrap mt" v-if="isMgr()">
    <button class="btn sm" :disabled="busy" @click="explain">{{ busy ? '分析中…' : (a.explanation ? '重新分析' : 'AI 分析原因') }}</button>
    <template v-if="a.status === 'open'"><button class="btn sm primary" @click="fb('confirmed')">确认属实</button>
      <button class="btn sm" @click="fb('false_alarm')">误报</button><button class="btn sm" @click="fb('closed')">已处置关闭</button></template>
  </div></div>`,
  data: () => ({ busy: false, ALERT_STATUS }),
  computed: { f() { return this.a.detail || {}; } },
  methods: {
    go, isMgr, fmtN,
    async explain() { this.busy = true; try { this.$emit("changed", await POST(`/api/alerts/${this.a.id}/explain`)); } catch (e) { toast(e.message, true); } finally { this.busy = false; } },
    async fb(status) {
      const note = status === "false_alarm" ? prompt("误报原因（用于优化阈值）：") : (prompt("处置说明（可空）：") ?? null);
      if (note === null) return;
      try { this.$emit("changed", await POST(`/api/alerts/${this.a.id}/feedback`, { status, note })); toast("已记录反馈"); } catch (e) { toast(e.message, true); }
    },
  },
};

const Alerts = {
  components: { AlertCard },
  template: `<div>
  <div class="row between wrap mb"><h1>进度预警</h1>
    <div class="row wrap"><div class="seg"><button v-for="s in tabs" :key="s[0]" :class="{on: status === s[0]}" @click="status = s[0]; load()">{{ s[1] }}</button></div>
      <template v-if="isMgr()"><input type="date" class="in" style="width:150px" v-model="asOf"><button class="btn primary" :disabled="busy" @click="detect">{{ busy ? '判定中…' : '运行判定' }}</button></template></div></div>
  <div class="banner info" v-if="stats && (stats.confirmed + stats.false_alarm)">人工反馈命中率 {{ pct(stats.precision) }}（确认 {{ stats.confirmed }} / 误报 {{ stats.false_alarm }}）· {{ stats.definition }}</div>
  <div class="tiny muted mb">判定规则：挣值进度法计算滞后天数，与 P6 总浮时比较；滞后超过浮时即影响关键路径（红色）。阈值可在「设置」调整。新预警自动推送并由交融大模型分析原因。</div>
  <alert-card v-for="a in items" :key="a.id" :a="a" @changed="replace"></alert-card>
  <div class="empty card" v-if="!items.length">暂无预警</div></div>`,
  data: () => ({ items: [], status: "open", asOf: "", busy: false, stats: null }),
  computed: { tabs: () => [["open", "待处理"], ["confirmed", "已确认"], ["false_alarm", "误报"], ["closed", "已关闭"], ["", "全部"]] },
  mounted() { this.asOf = today(); this.load(); },
  methods: {
    isMgr, pct,
    async load() { this.items = await GET(`/api/alerts?status=${this.status}`); this.stats = await GET("/api/alerts/stats"); },
    replace(a) { const i = this.items.findIndex((x) => x.id === a.id); if (i >= 0) this.items.splice(i, 1, a); },
    async detect() {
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
  components: { AlertCard },
  props: ["id"],
  template: `<div v-if="a"><div class="row mb"><a @click="back">← 返回</a></div>
    <alert-card :a="a" @changed="load"></alert-card>
    <div class="card"><h2>相关日志证据</h2>
      <div v-for="l in a.logs" :key="l.log_id" class="small" style="padding:4px 0"><a @click="go('log', {id: l.log_id})">L{{ l.log_id }}</a> {{ l.date }} {{ l.author }}：{{ l.items.concat(l.general).join('；') }}</div>
      <div class="empty small" v-if="!a.logs.length">近14天没有与该作业相关的日志记录</div></div>
    <div class="card"><div class="row between"><h2>推送记录</h2><button class="btn sm" v-if="isMgr()" @click="renotify">重新推送</button></div>
      <table class="t"><tbody><tr v-for="(n, i) in a.notifications" :key="i"><td>{{ n.name }}</td><td class="small muted">{{ fmtDT(n.created_at) }}</td><td class="small">{{ channels(n.channels_json) }}</td></tr></tbody></table></div>
  </div>`,
  data: () => ({ a: null }),
  mounted() { this.load(); },
  methods: {
    go, isMgr, fmtDT,
    back() { history.back(); },
    async load() { this.a = await GET(`/api/alerts/${this.id}`); },
    channels(j) { const c = JSON.parse(j); const n = { inapp: "站内", email: "邮件", webhook: "群机器人" }; const s = { sent: "已发", skipped: "未配置" };
      return Object.entries(c).map(([k, v]) => `${n[k] || k}:${s[v] || v}`).join("  "); },
    async renotify() { await POST(`/api/alerts/${this.id}/notify`); toast("已重新推送"); this.load(); },
  },
};

// ---------------------------------------------------------------------------- P6 计划
const Plan = {
  components: { LevelChip },
  template: `<div>
  <div class="row between wrap mb"><h1>P6 计划与进度</h1>
    <div class="row wrap" v-if="isMgr()"><a class="btn" href="/api/p6/export-progress">导出进度更新表(回写P6)</a></div></div>
  <div class="card" v-if="isMgr()"><h2>导入 P6 计划</h2>
    <div class="row wrap"><input type="file" accept=".xer,.xlsx" @change="file = $event.target.files[0]">
      <label class="small">数据日期 <input type="date" class="in" style="width:160px;display:inline-block" v-model="dataDate"></label>
      <button class="btn primary" :disabled="!file || busy" @click="upload">{{ busy ? '导入中…' : '导入' }}</button></div>
    <div class="tiny muted mt">支持 P6 导出的 .xer（推荐，含逻辑关系与浮时）或 Excel。XER 自带数据日期可不填。每次导入形成新批次，日志与预警以最新批次为准（一数一源）。</div>
    <div class="small mt" v-if="imports.length">当前：<b>{{ imports[0].file_name }}</b> · 数据日期 {{ imports[0].data_date }} · {{ imports[0].activity_count }} 项作业 / {{ imports[0].relation_count }} 条逻辑关系 · {{ fmtDT(imports[0].imported_at) }} {{ imports[0].imported_by }}</div>
  </div>
  <div class="card"><div class="row wrap mb"><input class="in" style="max-width:240px" v-model="q" placeholder="搜索代码/名称/WBS" @keyup.enter="load">
    <div class="seg"><button v-for="s in tabs" :key="s[0]" :class="{on: only === s[0]}" @click="only = s[0]; load()">{{ s[1] }}</button></div>
    <span class="muted small">{{ items.length }} 项</span></div>
    <div class="scroll-x"><table class="t"><thead><tr><th>作业</th><th>WBS</th><th>计划</th><th class="right">总浮时</th><th class="right">P6完成</th><th class="right">日志累计</th><th class="right">今日应完成</th><th>判定</th></tr></thead>
      <tbody><tr v-for="a in items" :key="a.code"><td><span v-if="a.is_critical" class="chip red">关键</span> <b>{{ a.code }}</b> {{ a.name }}</td>
        <td class="small muted">{{ a.wbs_path }}</td><td class="small nowrap">{{ a.early_start }} ~ {{ a.early_finish }}</td>
        <td class="right">{{ fmtN(a.total_float_d) }}</td><td class="right">{{ fmtN(a.phys_pct) }}%</td>
        <td class="right">{{ a.log_pct === null ? '—' : fmtN(a.log_pct) + '%' }}<div class="tiny muted" v-if="a.log_qty">{{ fmtN(a.log_qty, 2) }}{{ a.log_unit }}</div></td>
        <td class="right">{{ a.plan_pct === null ? '—' : fmtN(a.plan_pct) + '%' }}</td>
        <td><level-chip v-if="a.level" :level="a.level"></level-chip><span class="small" v-if="a.slip"> 滞后{{ fmtN(a.slip) }}天</span><span v-if="a.act_finish" class="chip green">已完成</span></td></tr>
      <tr v-if="!items.length"><td colspan="8" class="empty">{{ loaded ? '无数据' : '加载中…' }}</td></tr></tbody></table></div></div></div>`,
  data: () => ({ items: [], imports: [], q: "", only: "", file: null, dataDate: "", busy: false, loaded: false }),
  computed: { tabs: () => [["", "全部"], ["critical", "关键作业"], ["alert", "触发预警"], ["active", "进行中"]] },
  mounted() { this.q = store.route.params.q || ""; this.load(); },
  methods: {
    isMgr, fmtN, fmtDT,
    async load() {
      const r = await GET(`/api/p6/activities?q=${encodeURIComponent(this.q)}&only=${this.only}`);
      this.items = r.items; this.loaded = true;
      this.imports = await GET("/api/p6/imports");
    },
    async upload() {
      this.busy = true;
      try {
        const fd = new FormData(); fd.append("file", this.file); if (this.dataDate) fd.append("data_date", this.dataDate);
        const r = await POST("/api/p6/import", fd);
        toast(`导入 ${r.activities} 项作业、${r.relations} 条关系，关键作业 ${r.critical} 项`); await loadMe(); this.load();
      } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
  },
};

// ---------------------------------------------------------------------------- 报表
const Reports = {
  template: `<div><div class="row between wrap mb"><h1>周报 / 月报</h1></div>
  <div class="card" v-if="isMgr()"><h2>一键生成</h2>
    <div class="row wrap"><div class="seg"><button :class="{on: kind === 'week'}" @click="kind = 'week'">周报</button><button :class="{on: kind === 'month'}" @click="kind = 'month'">月报</button></div>
      <label class="small">包含日期 <input type="date" class="in" style="width:160px;display:inline-block" v-model="ref"></label>
      <button class="btn ai" :disabled="busy" @click="gen">{{ busy ? '生成中 ' + sec + 's…' : '生成' }}</button></div>
    <div class="tiny muted mt">表格数字由系统从已提交日志与 P6 统计；交融大模型只写文字，叙述中出现统计里没有的数字会被“数字守卫”标出。</div></div>
  <div class="card scroll-x" style="padding:0"><table class="t"><thead><tr><th>类型</th><th>周期</th><th>状态</th><th>数字核验</th><th>生成用时</th><th>生成时间</th></tr></thead>
    <tbody><tr v-for="r in items" :key="r.id" class="click" @click="go('report', {id: r.id})"><td>{{ r.kind === 'week' ? '周报' : '月报' }}</td>
      <td>{{ r.period_start }} ~ {{ r.period_end }}</td><td><span :class="['chip', r.status === 'published' ? 'green' : '']">{{ r.status === 'published' ? '已发布' : '草稿' }}</span></td>
      <td><span :class="['chip', r.warnings ? 'orange' : 'green']">{{ r.warnings ? r.warnings + ' 处待核' : '通过' }}</span></td>
      <td>{{ r.gen_seconds }}s</td><td class="small muted">{{ fmtDT(r.created_at) }}</td></tr>
      <tr v-if="!items.length"><td colspan="6" class="empty">暂无报表</td></tr></tbody></table></div></div>`,
  data: () => ({ items: [], kind: "week", ref: "", busy: false, sec: 0 }),
  mounted() { this.ref = today(); this.load(); },
  methods: {
    go, isMgr, fmtDT,
    async load() { this.items = await GET("/api/reports"); },
    async gen() {
      this.busy = true; this.sec = 0; const t = setInterval(() => this.sec++, 1000);
      try { const r = await POST("/api/reports", { kind: this.kind, ref_date: this.ref }); go("report", { id: r.id }); }
      catch (e) { toast(e.message, true); } finally { clearInterval(t); this.busy = false; }
    },
  },
};

const ReportView = {
  props: ["id"],
  template: `<div v-if="r"><div class="row between wrap mb"><div class="row"><a @click="go('reports')">←</a><h1>{{ f.project }} {{ r.kind === 'week' ? '周报' : '月报' }}</h1></div>
    <div class="row"><a class="btn" :href="'/api/reports/' + r.id + '/docx'">下载 Word</a>
      <template v-if="isMgr() && r.status !== 'published'"><button class="btn" @click="save('draft')">保存</button><button class="btn primary" @click="save('published')">审核发布</button></template></div></div>
  <div class="muted small mb">{{ r.period_start }} ~ {{ r.period_end }} · 依据日志 {{ f.logs.count }} 份（应报 {{ f.logs.expected }}，当日及次日内提交 {{ f.logs.on_time }}）· 照片 {{ f.photos }} 张 · 生成用时 {{ r.gen_seconds }}s</div>
  <div class="banner warn" v-if="r.number_check.length">数字守卫：叙述中以下数字未在统计事实中出现，请核实或删除 —— <b v-for="n in r.number_check" :key="n.field + n.number">{{ names[n.field] }}「{{ n.number }}」 </b></div>
  <div class="card"><div class="ai-box"><div class="hd">交融大模型起草 · 人工审核</div>
    <div class="field" v-for="k in keys" :key="k"><label class="f">{{ names[k] }}</label>
      <textarea class="in" rows="3" v-model="nar[k]" :readonly="r.status === 'published' || !isMgr()"></textarea></div>
    <div class="field"><label class="f">需协调事项（每行一条）</label><textarea class="in" rows="2" v-model="coord" :readonly="r.status === 'published' || !isMgr()"></textarea></div></div></div>
  <div class="card scroll-x"><h2>进度完成情况（系统统计）</h2><table class="t"><thead><tr><th>作业</th><th>本期完成量</th><th class="right">期末累计</th><th class="right">期末计划</th><th class="right">偏差</th></tr></thead>
    <tbody><tr v-for="p in f.progress" :key="p.code"><td><span v-if="p.critical" class="chip red">关键</span> <b>{{ p.code }}</b> {{ p.name }}</td>
      <td>{{ p.qty.map(q => fmtN(q.qty, 2) + q.unit).join('、') || '—' }}</td><td class="right">{{ fmtN(p.end_pct) }}%</td><td class="right">{{ fmtN(p.plan_pct) }}%</td>
      <td :class="['right', p.gap < 0 ? '' : '']" :style="{color: p.gap < 0 ? 'var(--red)' : ''}">{{ fmtN(p.gap) }}</td></tr></tbody></table></div>
  <div class="grid g2 stack mt"><div class="card"><h2>人员机械（日均）</h2>
      <div class="small" v-for="x in f.labor" :key="'l' + x.name">{{ x.name }}：{{ x.avg }} 人</div><div class="small" v-for="x in f.machinery" :key="'m' + x.name">{{ x.name }}：{{ x.avg }} 台</div></div>
    <div class="card"><h2>问题记录</h2><div class="small" v-for="(i, n) in f.issues" :key="n"><a @click="go('log', {id: i.log_id})">L{{ i.log_id }}</a> {{ i.date }} {{ i.type }}/{{ i.severity }}：{{ i.desc }}</div>
      <div class="empty small" v-if="!f.issues.length">无</div></div></div>
  <div class="card"><h2>进度预警</h2><div class="small" v-for="a in f.alerts" :key="a.id"><a @click="go('alert', {id: a.id})">W{{ a.id }}</a> {{ a.level_name }} {{ a.title }}（{{ a.status_name }}）</div>
    <div class="empty small" v-if="!f.alerts.length">无</div></div></div>`,
  data: () => ({ r: null, nar: {}, coord: "", keys: ["overview", "progress", "issues", "risks", "next_plan"],
    names: { overview: "一、总体情况", progress: "二、进度完成情况", issues: "三、质量安全及主要问题", risks: "四、进度风险与关键路径", next_plan: "五、下期工作重点" } }),
  computed: { f() { return this.r.facts; } },
  async mounted() { this.apply(await GET(`/api/reports/${this.id}`)); },
  methods: {
    go, isMgr, fmtN,
    apply(r) { this.r = r; this.nar = { ...r.narrative }; this.coord = (r.narrative.coordination || []).join("\n"); },
    async save(status) {
      try { this.apply(await PUT(`/api/reports/${this.id}`, { narrative: { ...this.nar, coordination: this.coord.split("\n").filter((x) => x.trim()) }, status }));
        toast(status === "published" ? "已发布" : "已保存"); } catch (e) { toast(e.message, true); }
    },
  },
};

// ---------------------------------------------------------------------------- 问工笔
const Ask = {
  template: `<div><h1 class="mb">问工笔</h1>
  <div class="tiny muted mb">用自然语言查询项目日志、P6 进度与预警。回答只依据系统记录，并标注出处；查不到会直说。</div>
  <div class="chat col">
    <template v-for="(m, i) in msgs" :key="i"><div class="q">{{ m.q }}</div>
      <div class="a" v-if="m.a"><span v-for="(seg, j) in split(m.a.answer)" :key="j"><span v-if="seg.ref" class="ref" @click="openRef(seg.ref)">{{ seg.ref }}</span><template v-else>{{ seg.t }}</template></span>
        <div class="tiny muted mt">检索 {{ m.a.facts_count }} 条记录<span v-if="m.a.plan.date_from"> · {{ m.a.plan.date_from }}~{{ m.a.plan.date_to }}</span><span v-if="m.a.plan.keywords.length"> · 关键词 {{ m.a.plan.keywords.join('、') }}</span></div></div>
      <div class="a thinking" v-else-if="m.err" style="color:var(--red)">{{ m.err }}</div>
      <div class="a thinking" v-else><div class="spinner"></div>检索并分析中…</div></template>
    <div class="row wrap" v-if="!msgs.length"><button class="btn sm" v-for="s in samples" :key="s" @click="q = s; send()">{{ s }}</button></div>
  </div>
  <div class="bottom-bar"><input class="in grow" v-model="q" @keyup.enter="send" placeholder="例如：上周关键作业为什么滞后？"><button class="btn primary" @click="send" :disabled="!q.trim()">发送</button></div></div>`,
  data: () => ({ q: "", msgs: [], samples: ["本周有哪些关键作业滞后，原因是什么？", "最近记录了哪些设备故障？", "上周现场投入了多少人？"] }),
  methods: {
    async send() {
      const q = this.q.trim(); if (!q) return; this.q = "";
      const m = reactive({ q, a: null, err: "" }); this.msgs.push(m);
      try { m.a = await POST("/api/ask", { question: q }); } catch (e) { m.err = e.message; }
    },
    split(text) {
      const out = []; let last = 0; const re = /\[([A-Za-z]+\d+)\]/g; let r;
      while ((r = re.exec(text))) { if (r.index > last) out.push({ t: text.slice(last, r.index) }); out.push({ ref: r[1] }); last = re.lastIndex; }
      if (last < text.length) out.push({ t: text.slice(last) });
      return out;
    },
    openRef(ref) { if (/^L\d+$/.test(ref)) go("log", { id: ref.slice(1) }); else if (/^W\d+$/.test(ref)) go("alert", { id: ref.slice(1) }); else go("plan", { q: ref }); },
  },
};

// ---------------------------------------------------------------------------- 成效
const Metrics = {
  template: `<div v-if="m"><h1 class="mb">应用成效（系统自动记录）</h1>
  <div class="banner info">所有数字来自系统日志，口径见页底。样本不足时不计算节省比例。</div>
  <div class="grid g4">
    <div class="kpi"><div class="v">{{ fmtN(dl.ai_minutes.median) }}<small class="small">分</small></div><div class="l">AI日志编写耗时中位数（n={{ dl.ai_minutes.n }}）</div></div>
    <div class="kpi"><div class="v">{{ fmtN(dl.manual_minutes.median) }}<small class="small">分</small></div><div class="l">手工对照耗时中位数（n={{ dl.manual_minutes.n }}）</div></div>
    <div class="kpi green"><div class="v">{{ dl.time_saving === null ? '—' : pct(dl.time_saving) }}</div><div class="l">{{ dl.time_saving === null ? dl.time_saving_note : '日志编写时间节省' }}</div></div>
    <div class="kpi"><div class="v">{{ pct(dl.on_time_rate) }}</div><div class="l">当日提交率（{{ dl.submitted }} 份）</div></div>
    <div class="kpi"><div class="v">{{ dl.edit_ratio.median === null ? '—' : pct(dl.edit_ratio.median) }}</div><div class="l">AI草稿修改率中位数</div></div>
    <div class="kpi"><div class="v">{{ pct(dl.adopted_rate) }}</div><div class="l">草稿采纳率（修改率≤30%）</div></div>
    <div class="kpi"><div class="v">{{ fmtN(m.reports.gen_seconds.median) }}<small class="small">秒</small></div><div class="l">周/月报生成用时（{{ m.reports.count }} 份）</div></div>
    <div class="kpi"><div class="v">{{ m.alerts.feedback_precision === null ? '—' : pct(m.alerts.feedback_precision) }}</div><div class="l">预警反馈命中率（确认{{ m.alerts.confirmed }}/误报{{ m.alerts.false_alarm }}）</div></div>
  </div>
  <div class="grid g2 stack mt">
    <div class="card"><h2>P6 预警历史回测</h2>
      <div v-if="m.backtest" class="small"><div class="grid g3"><div class="kpi"><div class="v">{{ pct(m.backtest.accuracy) }}</div><div class="l">准确率</div></div>
        <div class="kpi"><div class="v">{{ pct(m.backtest.precision) }}</div><div class="l">预警命中率</div></div><div class="kpi"><div class="v">{{ pct(m.backtest.recall) }}</div><div class="l">召回率</div></div></div>
        <div class="mt">样本 {{ m.backtest.samples }}：TP {{ m.backtest.tp }} / FP {{ m.backtest.fp }} / FN {{ m.backtest.fn }} / TN {{ m.backtest.tn }} · {{ m.backtest.mode === 'three-period' ? '三期' : '两期' }}模式 · {{ fmtDT(m.backtest.at) }}</div>
        <div class="tiny muted" v-for="f in m.backtest.files" :key="f.file">{{ f.file }}（数据日期 {{ f.data_date }}）</div>
        <div class="defs mt"><div v-for="(v, k) in m.backtest.definitions" :key="k">{{ k }}：{{ v }}</div><div v-if="m.backtest.note">{{ m.backtest.note }}</div></div></div>
      <div v-else class="empty small">尚未回测</div>
      <div class="row wrap mt"><input type="file" multiple accept=".xer" @change="bt = [...$event.target.files]"><button class="btn primary" :disabled="bt.length < 2 || busy" @click="backtest">{{ busy ? '回测中…' : '上传多期 XER 回测' }}</button></div>
      <div class="tiny muted mt">上传同一项目连续 3 期以上的 P6 更新（.xer），以前两期判定、后一期验证，检验关键路径预警准确率（规定动作要求≥75%）。</div></div>
    <div class="card"><h2>人工对照基线</h2>
      <div class="tiny muted">记录同一岗位不用系统时的实际用时（如手工汇总周报、收集进度更新P6），与系统数据对比。</div>
      <div class="row wrap mt"><select class="in" style="width:150px" v-model="b.kind"><option value="report_week">手工编周报</option><option value="report_month">手工编月报</option><option value="log_collect">收集汇总日志</option><option value="p6_update">手工更新P6进度</option></select>
        <input class="in" style="width:90px" type="number" v-model.number="b.minutes" placeholder="分钟"><input class="in" style="width:100px" v-model="b.who" placeholder="填报人">
        <input class="in grow" v-model="b.note" placeholder="说明（样本、日期）"><button class="btn" @click="addBase">记录</button></div>
      <table class="t mt"><tbody><tr v-for="(x, i) in m.baselines" :key="i"><td>{{ kinds[x.kind.replace('baseline.', '')] }}</td><td>{{ x.minutes }} 分</td><td class="small">{{ x.who }} {{ x.note }}</td><td class="tiny muted">{{ fmtDT(x.at) }}</td></tr></tbody></table></div>
  </div>
  <div class="card mt"><h2>交融大模型调用</h2><table class="t"><thead><tr><th>用途</th><th>模型来源</th><th class="right">次数</th><th class="right">成功</th><th class="right">平均耗时</th></tr></thead>
    <tbody><tr v-for="r in m.ai_runs" :key="r.kind + r.provider"><td>{{ kindName[r.kind] || r.kind }}</td><td>{{ r.provider === 'jiaorong' ? '交融' : '模拟' }}</td><td class="right">{{ r.n }}</td><td class="right">{{ r.ok }}</td><td class="right">{{ r.avg_latency_s }}s</td></tr></tbody></table>
    <div class="small mt">活跃用户 {{ m.usage.active_users }} 人 · 现场照片 {{ m.usage.photos }} 张</div></div>
  <div class="card mt defs"><b>数据口径</b><div v-for="(v, k) in m.definitions" :key="k">{{ k }}：{{ v }}</div></div></div>`,
  data: () => ({ m: null, bt: [], busy: false, b: { kind: "report_week", minutes: null, who: "", note: "" },
    kinds: { report_week: "手工编周报", report_month: "手工编月报", log_collect: "收集汇总日志", p6_update: "手工更新P6进度" },
    kindName: { "log.draft": "日志生成", "alert.explain": "预警分析", "report.week": "周报", "report.month": "月报", "qa.plan": "问答规划", "qa.answer": "问答回答", "ai.test": "连通测试" } }),
  computed: { dl() { return this.m.daily_log; } },
  mounted() { this.load(); },
  methods: {
    fmtN, pct, fmtDT,
    async load() { this.m = await GET("/api/metrics"); },
    async backtest() {
      this.busy = true;
      try { const fd = new FormData(); this.bt.forEach((f) => fd.append("files", f)); const r = await POST("/api/p6/backtest", fd);
        toast(`回测 ${r.samples} 个样本，准确率 ${pct(r.accuracy)}`); this.load(); } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
    async addBase() {
      try { await POST("/api/metrics/baseline", this.b); this.b.minutes = null; this.b.note = ""; toast("已记录"); this.load(); } catch (e) { toast(e.message, true); }
    },
  },
};

// ---------------------------------------------------------------------------- 设置
const Settings = {
  template: `<div><h1 class="mb">设置</h1>
  <div class="card"><h2>交融大模型</h2>
    <div class="small">状态：<b :style="{color: ai.ready ? 'var(--green)' : 'var(--red)'}">{{ ai.ready ? '就绪' : '未就绪' }}</b> · {{ ai.label }}
      <span v-if="ai.reason" style="color:var(--red)"> · {{ ai.reason }}</span></div>
    <div class="small muted">视觉模型 {{ ai.vision_model }} · 文本模型 {{ ai.text_model }}（在服务器 .env 中配置，密钥不在界面显示）</div>
    <button class="btn mt" v-if="isAdmin" :disabled="testing" @click="test">{{ testing ? '测试中…' : '连通测试' }}</button> <span class="small">{{ testResult }}</span></div>
  <div class="card" v-if="isAdmin"><h2>预警阈值</h2>
    <div class="grid g3"><div v-for="(v, k) in th" :key="k"><label class="f">{{ thName[k] || k }}</label><input class="in" type="number" step="0.1" v-model.number="th[k]"></div></div>
    <button class="btn primary mt" @click="saveTh">保存阈值</button></div>
  <div class="card"><div class="row between"><h2>账号</h2><button class="btn" v-if="isAdmin" @click="edit({role: 'tech', active: true, wbs_scope: '', email: ''})">新增账号</button></div>
    <div class="scroll-x"><table class="t"><thead><tr><th>账号</th><th>姓名</th><th>角色</th><th>负责范围(WBS/作业前缀)</th><th>邮箱</th><th>状态</th><th></th></tr></thead>
      <tbody><tr v-for="u in users" :key="u.id"><td>{{ u.username }}</td><td>{{ u.name }}</td><td>{{ roles[u.role] }}</td><td class="small">{{ u.wbs_scope || '全部' }}</td>
        <td class="small">{{ u.email }}</td><td>{{ u.active ? '启用' : '停用' }}</td><td><button class="btn sm" v-if="isAdmin" @click="edit(u)">编辑</button></td></tr></tbody></table></div></div>
  <div class="card"><h2>修改我的密码</h2><div class="row wrap"><input class="in" style="width:180px" type="password" v-model="pw.old" placeholder="原密码">
    <input class="in" style="width:180px" type="password" v-model="pw.new" placeholder="新密码（≥6位）"><button class="btn" @click="changePw">修改</button></div></div>
  <div class="modal-bg" v-if="form" @click.self="form = null"><div class="modal"><h2>{{ form.id ? '编辑账号' : '新增账号' }}</h2>
    <div class="field mt"><label class="f">账号</label><input class="in" v-model.trim="form.username" :disabled="!!form.id"></div>
    <div class="field"><label class="f">姓名</label><input class="in" v-model.trim="form.name"></div>
    <div class="field"><label class="f">角色</label><select class="in" v-model="form.role"><option value="tech">技术员</option><option value="manager">项目部（审核/预警）</option><option value="admin">管理员</option></select></div>
    <div class="field"><label class="f">负责范围（WBS名称或作业代码前缀，逗号分隔；空=全部）</label><input class="in" v-model="form.wbs_scope"></div>
    <div class="field"><label class="f">邮箱（接收预警）</label><input class="in" v-model.trim="form.email"></div>
    <div class="field"><label class="f">{{ form.id ? '重置密码（不改留空）' : '初始密码' }}</label><input class="in" type="password" v-model="form.password"></div>
    <label class="small" v-if="form.id"><input type="checkbox" v-model="form.active"> 启用</label>
    <div class="row mt2"><div class="grow"></div><button class="btn" @click="form = null">取消</button><button class="btn primary" @click="saveUser">保存</button></div></div></div></div>`,
  data: () => ({ users: [], th: {}, form: null, testing: false, testResult: "", pw: { old: "", new: "" }, roles: { tech: "技术员", manager: "项目部", admin: "管理员" },
    thName: { critical_float_days: "关键作业浮时上限(天)", red_slip_days: "红色：关键作业滞后≥(天)", orange_float_ratio: "橙色：浮时消耗比例≥", orange_min_days: "橙色：最少滞后(天)",
      yellow_slip_days: "黄色：滞后≥(天)", start_grace_days: "应开未开宽限(天)", stale_days: "关键作业无进度(天)", risk_lookback_days: "日志风险回看(天)" } }),
  computed: { ai() { return store.me.ai; }, isAdmin() { return store.me.user.role === "admin"; } },
  mounted() { this.load(); },
  methods: {
    async load() { this.users = await GET("/api/users"); this.th = (await GET("/api/project/thresholds")).values; },
    edit(u) { this.form = { ...u, password: "" }; },
    async saveUser() {
      try { if (this.form.id) await PUT(`/api/users/${this.form.id}`, this.form); else await POST("/api/users", this.form); this.form = null; toast("已保存"); this.load(); }
      catch (e) { toast(e.message, true); }
    },
    async saveTh() { try { await PUT("/api/project", { name: store.me.project.name, thresholds: this.th }); toast("阈值已保存"); } catch (e) { toast(e.message, true); } },
    async test() {
      this.testing = true; this.testResult = "";
      try { const r = await POST("/api/ai/test"); this.testResult = `✓ ${r.provider === 'mock' ? '模拟' : r.model} ${r.latency_ms}ms`; }
      catch (e) { this.testResult = "✗ " + e.message; } finally { this.testing = false; }
    },
    async changePw() { try { await PUT("/api/me/password", this.pw); this.pw = { old: "", new: "" }; toast("密码已修改"); } catch (e) { toast(e.message, true); } },
  },
};

const Notices = {
  template: `<div><div class="row between mb"><h1>消息</h1><button class="btn sm" @click="readAll">全部已读</button></div>
    <div class="card" v-for="n in items" :key="n.id" :style="{opacity: n.read_at ? .7 : 1}"><div class="row between"><b>{{ n.title }}</b><span class="tiny muted">{{ fmtDT(n.created_at) }}</span></div>
      <div class="small pre mt">{{ n.body }}</div><a class="small" v-if="n.alert_id" @click="go('alert', {id: n.alert_id})">查看预警 →</a></div>
    <div class="empty card" v-if="!items.length">暂无消息</div></div>`,
  data: () => ({ items: [] }),
  async mounted() { this.items = await GET("/api/notifications"); },
  methods: { go, fmtDT, async readAll() { await POST("/api/notifications/read"); store.me.unread = 0; this.items = await GET("/api/notifications"); } },
};

// ---------------------------------------------------------------------------- 根组件
const NAV_TECH = [["today", "📷", "今日日志"], ["logs", "📋", "我的日志"], ["ask", "💬", "问工笔"], ["notices", "🔔", "消息"]];
const NAV_MGR = [["dash", "🏠", "工作台"], ["logs", "📋", "日志审核"], ["alerts", "🚨", "进度预警"], ["plan", "📅", "P6计划"], ["reports", "📄", "周/月报"],
  ["ask", "💬", "问工笔"], ["metrics", "📈", "应用成效"], ["notices", "🔔", "消息"], ["settings", "⚙️", "设置"]];

const Root = {
  components: { Login, LogEditor, TodayLog, LogList, Dashboard, Alerts, AlertDetail, Plan, Reports, ReportView, Ask, Metrics, Settings, Notices },
  template: `<div>
  <login v-if="!store.me && store.route.name === 'login'"></login>
  <div v-else-if="store.me" class="shell">
    <aside class="side"><div class="logo">智眸·工笔<small>{{ store.me.project ? store.me.project.name : '' }}</small></div>
      <nav><a v-for="n in nav" :key="n[0]" :class="{on: active === n[0]}" @click="go(n[0])"><span>{{ n[1] }}</span>{{ n[2] }}
        <span class="badge-dot" v-if="n[0] === 'notices' && store.me.unread">{{ store.me.unread }}</span></a></nav>
      <div class="foot">{{ store.me.user.name }} · {{ roleName }}<br><span v-if="store.me.ai.provider === 'mock'" style="color:#ffb74d">离线模拟模型</span>
        <span v-else>交融大模型 {{ store.me.ai.ready ? '已连接' : '未就绪' }}</span><br><a style="color:#8fa6bf" @click="logout">退出登录</a></div></aside>
    <div class="grow">
      <div class="topbar"><span class="t">智眸·工笔 <span class="tiny" style="opacity:.7">{{ store.me.user.name }}</span></span><a style="color:#cfdbe8" class="small" @click="logout">退出</a></div>
      <main class="main" :key="routeKey">
        <today-log v-if="r.name === 'today'"></today-log>
        <today-log v-else-if="r.name === 'manual'" mode="manual"></today-log>
        <log-editor v-else-if="r.name === 'log'" :id="r.params.id"></log-editor>
        <log-list v-else-if="r.name === 'logs'"></log-list>
        <dashboard v-else-if="r.name === 'dash'"></dashboard>
        <alerts v-else-if="r.name === 'alerts'"></alerts>
        <alert-detail v-else-if="r.name === 'alert'" :id="r.params.id"></alert-detail>
        <plan v-else-if="r.name === 'plan'"></plan>
        <reports v-else-if="r.name === 'reports'"></reports>
        <report-view v-else-if="r.name === 'report'" :id="r.params.id"></report-view>
        <ask v-else-if="r.name === 'ask'"></ask>
        <metrics v-else-if="r.name === 'metrics'"></metrics>
        <settings v-else-if="r.name === 'settings'"></settings>
        <notices v-else-if="r.name === 'notices'"></notices>
      </main></div>
    <nav class="tabbar"><a v-for="n in nav.slice(0, 5)" :key="n[0]" :class="{on: active === n[0]}" @click="go(n[0])"><span class="i">{{ n[1] }}</span>{{ n[2] }}</a></nav>
  </div>
  <div v-if="store.toast" :class="['toast', store.toast.err ? 'err' : '']">{{ store.toast.msg }}</div>
  <div class="viewer" v-if="store.viewer" @click="store.viewer = null"><img :src="store.viewer"></div></div>`,
  data: () => ({ store }),
  computed: {
    r() { return store.route; },
    routeKey() { return store.route.name + JSON.stringify(store.route.params); },
    nav() { return isMgr() ? NAV_MGR : NAV_TECH; },
    active() { const n = store.route.name; return { log: "logs", manual: "logs", alert: "alerts", report: "reports" }[n] || n; },
    roleName() { return { tech: "技术员", manager: "项目部", admin: "管理员" }[store.me.user.role]; },
  },
  methods: { go, async logout() { await POST("/api/logout"); store.me = null; go("login"); } },
};

(async function boot() {
  parseRoute();
  try { await loadMe(); } catch (_) { store.me = null; }
  if (!store.me) go("login");
  else if (!store.route.name || store.route.name === "login") go(isMgr() ? "dash" : "today");
  createApp(Root).mount("#app");
})();
