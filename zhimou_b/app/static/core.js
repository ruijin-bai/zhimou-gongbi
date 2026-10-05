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

const can = (cap) => !!(store.me && store.me.can && store.me.can.includes(cap));
const roleOf = () => (store.me ? store.me.user.role : "");
const ORG_NAME = { sub: "分包单位", harbour: "港湾", system: "系统" };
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
      :title="title(s)" @click.stop="open(s)">{{ s === 'PLAN' ? '计划' : s === 'V' ? '口述' : s === 'Y' ? '昨日' : s === 'N' ? '随手记' : s }}</span></span>`,
  methods: {
    title(s) { return SRC_NAME[s] || (/^D\d/.test(s) ? `本周第${s.slice(1)}份每日日志` : s === "N" ? "随手记原文" : `照片 ${s}`); },
    open(s) { const i = /^P(\d+)$/.exec(s); if (i && this.photos && this.photos[+i[1] - 1]) store.viewer = this.photos[+i[1] - 1].url; },
  },
};

const LevelChip = { props: ["level"], template: `<span :class="['chip', level]">{{ LEVEL[level] || level }}</span>`, data: () => ({ LEVEL }) };

// ---------------------------------------------------------------------------- 登录
const Login = {
  template: `<div class="login-wrap"><form class="login" @submit.prevent="submit">
    <h1>智眸·工笔</h1><div class="sub">分包现场记录 · 港湾协同管控 · 一线说一句拍一张</div>
    <div class="field"><label class="f">账号</label><input class="in" v-model.trim="u" autocomplete="username" autofocus></div>
    <div class="field"><label class="f">密码</label><input class="in" type="password" v-model="p" autocomplete="current-password"></div>
    <button class="btn primary big block mt2" :disabled="busy">{{ busy ? '登录中…' : '登录' }}</button>
    <div v-if="dev.length" class="mt2 devbox">
      <div class="tiny muted" style="margin-bottom:8px">开发态一键登录：点角色直接进入（服务端 ZB_DEV_LOGIN=1 时显示）</div>
      <div v-for="g in devGroups" :key="g.org" class="devgrp"><div class="tiny muted">{{ ORG_NAME[g.org] }}</div>
        <div class="row wrap" style="gap:6px"><button type="button" :class="['btn', 'rolebtn', 'r-' + a.role]" v-for="a in g.items" :key="a.id" :disabled="busy" @click="quick(a)"
          :title="a.username + (a.company ? ' · ' + a.company : '')"><b>{{ a.role_name }}</b><span class="tiny muted">{{ a.name }}</span></button></div></div></div>
    <div class="tiny muted mt" style="text-align:center">内部数据仅经中国交建交融大模型处理</div></form></div>`,
  data: () => ({ u: "", p: "", busy: false, dev: [], ORG_NAME }),
  computed: { devGroups() { return ["sub", "harbour", "system"].map((org) => ({ org, items: this.dev.filter((a) => a.org === org) })).filter((g) => g.items.length); } },
  async created() {
    try { this.dev = await GET("/api/dev/accounts", { quiet: true }); } catch { this.dev = []; }
    // 开发态免登录：自动以上次选的账号（默认第一个，即管理员）进入；点「退出登录」后停止自动登录，直到再点一次角色按钮。
    let skip = false, last = "";
    try { skip = !!sessionStorage.getItem("zb_no_auto"); last = localStorage.getItem("zb_dev_user") || ""; } catch (_) { /* 无存储时照常自动登录 */ }
    if (this.dev.length && !skip) this.quick(this.dev.find((a) => String(a.id) === last) || this.dev[0]);
  },
  methods: {
    async quick(a) {
      this.busy = true;
      try {
        await POST("/api/dev/login", { user_id: a.id }); await loadMe();
        try { sessionStorage.removeItem("zb_no_auto"); localStorage.setItem("zb_dev_user", String(a.id)); } catch (_) { /* 忽略 */ }
        go(homeOf());
      } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
    async submit() {
      this.busy = true;
      try { await POST("/api/login", { username: this.u, password: this.p }); await loadMe(); go(homeOf()); }
      catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
  },
};

async function loadMe() { store.me = await GET("/api/me", { quiet: true }); }


// ---------------------------------------------------------------------------- 角色与格式
const isLeader = () => store.me && store.me.user.role === "leader";
const isTech = () => store.me && store.me.user.role === "tech";
function homeOf() { return (store.me && store.me.home) || "work"; }
const isSubOrg = () => !!(store.me && store.me.user.org === "sub");
const isSim = () => !!(store.me && store.me.project && store.me.project.config && store.me.project.config.simulation);
function money(v, cur) {
  if (v === null || v === undefined) return "—";
  const a = Math.abs(v);
  const s = a >= 1e8 ? (v / 1e8).toFixed(2) + "亿" : a >= 1e4 ? (v / 1e4).toFixed(1) + "万" : (+v).toFixed(0);
  return s + (cur ? " " + cur : "");
}
const probClass = (p) => (p === null || p === undefined ? "" : p >= 0.8 ? "green" : p >= 0.6 ? "yellow" : "red");
const probText = (p) => (p === null || p === undefined ? "—" : `${Math.round(p * 100)}%`);
const LEVEL_F = { high: "red", medium: "orange", low: "yellow", info: "blue" };

// ---------------------------------------------------------------------------- 图表（内联 SVG，带悬停提示）
const BarChart = {
  props: { items: Array, height: { type: Number, default: 160 }, fmt: { type: Function, default: (v) => fmtN(v) }, dark: Boolean, target: String },
  template: `<div class="chart" style="position:relative">
    <svg :viewBox="'0 0 ' + W + ' ' + height" width="100%" :height="height" preserveAspectRatio="none" @mouseleave="hover = -1">
      <line :x1="0" :x2="W" :y1="base" :y2="base" :stroke="dark ? '#3a4656' : '#d9dee5'" stroke-width="1"/>
      <g v-for="(it, i) in items" :key="i">
        <rect :x="x(i)" :y="0" :width="bw + gap" :height="height" fill="transparent" @mouseenter="hover = i"/>
        <path v-if="it.value" :d="barPath(i, it.value)" :fill="it.muted ? (dark ? '#4b5a6c' : '#b8c7d9') : (dark ? '#3987e5' : '#2a78d6')" :opacity="hover === -1 || hover === i ? 1 : .55"/>
        <line v-if="it.target" :x1="x(i) - 2" :x2="x(i) + bw + 2" :y1="y(it.target)" :y2="y(it.target)" :stroke="dark ? '#e6e9ee' : '#18212f'" stroke-width="2"/>
      </g>
    </svg>
    <div class="row between tiny muted" style="margin-top:2px"><span>{{ items.length ? items[0].label : '' }}</span><span>{{ items.length ? items[items.length - 1].label : '' }}</span></div>
    <div v-if="hover >= 0 && items[hover]" class="tip" :style="{left: Math.min(78, hover / Math.max(1, items.length) * 100) + '%'}">
      <b>{{ items[hover].label }}</b><div>{{ items[hover].name || '实际' }}：{{ items[hover].value === null || items[hover].value === undefined ? '无数据' : fmt(items[hover].value) }}</div>
      <div v-if="items[hover].target">{{ target || '计划' }}：{{ fmt(items[hover].target) }}</div></div>
  </div>`,
  data: () => ({ hover: -1, W: 600 }),
  computed: {
    max() { return Math.max(1, ...this.items.map((i) => Math.max(i.value || 0, i.target || 0))) * 1.08; },
    base() { return this.height - 1; },
    gap() { return 2; },
    bw() { return Math.max(2, this.W / Math.max(1, this.items.length) - this.gap); },
  },
  methods: {
    x(i) { return i * (this.bw + this.gap); },
    y(v) { return this.base - (v / this.max) * (this.height - 6); },
    barPath(i, v) {
      const x = this.x(i), w = this.bw, y = this.y(v), r = Math.min(4, w / 2, this.base - y);
      return `M${x},${this.base} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${this.base} Z`;
    },
  },
};

const SimBanner = { template: `<div class="banner warn" v-if="isSim()">仿真项目：以下为按真实周产值记录生成的仿真数据，仅用于演示，不计入应用成效。</div>`, methods: { isSim } };

// ---------------------------------------------------------------------------- 语音输入（交融 ASR，降级为输入法语音）
const VoiceButton = {
  emits: ["text"],
  template: `<div class="voice">
    <button type="button" :class="['mic', rec ? 'on' : '', busy ? 'busy' : '']" @click="toggle" :disabled="busy">
      <span class="mic-i">{{ busy ? '…' : rec ? '■' : '🎙' }}</span></button>
    <div class="small">{{ hint }}</div>
    <input ref="file" type="file" accept="audio/*" capture hidden @change="pick"></div>`,
  data: () => ({ rec: null, chunks: [], busy: false, sec: 0, t: null }),
  computed: {
    can() { return window.isSecureContext && navigator.mediaDevices && window.MediaRecorder; },
    asr() { return store.me && store.me.ai && store.me.ai.asr; },
    hint() {
      if (!this.asr) return "可点输入框，用手机输入法的话筒说话";
      if (this.busy) return "交融正在转写…";
      if (this.rec) return `正在录音 ${this.sec}s，再点一下结束`;
      return this.can ? "点一下开始说，说完再点一下" : "点一下录音（系统录音机）";
    },
  },
  methods: {
    async toggle() {
      if (!this.asr) { toast("未配置交融语音识别模型：请点输入框，用输入法语音"); return; }
      if (!this.can) { this.$refs.file.click(); return; }
      if (this.rec) { this.rec.stop(); return; }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        this.chunks = []; this.sec = 0;
        const r = new MediaRecorder(stream);
        r.ondataavailable = (e) => e.data.size && this.chunks.push(e.data);
        r.onstop = () => { stream.getTracks().forEach((t) => t.stop()); clearInterval(this.t); this.rec = null; this.send(new Blob(this.chunks, { type: r.mimeType || "audio/webm" })); };
        r.start(); this.rec = r; this.t = setInterval(() => { this.sec++; if (this.sec >= 180) r.stop(); }, 1000);
      } catch (e) { toast("无法使用麦克风：" + e.message, true); }
    },
    pick(ev) { const f = ev.target.files[0]; ev.target.value = ""; if (f) this.send(f, f.name); },
    async send(blob, name) {
      this.busy = true;
      try {
        const fd = new FormData(); fd.append("file", blob, name || (blob.type.includes("mp4") ? "voice.m4a" : "voice.webm"));
        const r = await POST("/api/asr", fd); this.$emit("text", r.text);
      } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
  },
};
