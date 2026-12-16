/* 项目部（电脑端）：项目经理只关注 进度 / 质量 / 安全，不审核日志。项目首页 = 统一待办（todo.js：页头、概览条、待办表、需要关注），只放“要我决定的事”，其余按 进度 / 质量 / 安全 / 产值（只读） / 报表 / 智能应用 归集；Agent 卡片墙在“智能体与成效”页。 */

// 项目经理首页（RJ 10-10 采用 09_V8）：x_pmhome.js 的 PmHome；工程主管、安全主管首页在 x_enghome.js（D 线程）
const Workbench = {
  components: { PmHome },
  template: `<pm-home></pm-home>`,
};

// 质量 / 安全 看板
// 首页指标卡的筛选口径，与 services/todo.py 的首页数字同源：今日新增＝今天发现（按发现日）的已确认事项；超期、高风险＝待处理中的；本周闭环＝本周一起闭环的
const fbToday = () => (store.me && store.me.today) || new Date().toISOString().slice(0, 10);
const fbMonday = () => { const d = new Date(fbToday() + "T00:00:00"); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const FB_ONLY = {
  qualityLate: { name: "已超期的质量问题", status: "active", test: (f) => f.kind !== "qc_reminder" && !!f.overdue },
  reminders: { name: "待执行质控提醒", status: "active", test: (f) => f.kind === "qc_reminder" },
  open: { name: "未闭环（不含质控提醒）", status: "active", test: (f) => f.kind !== "qc_reminder" },   // 首页“质量未闭环 N”点进来看到的就是这 N 条（验收 I5）
  new: { name: "今日新增", status: "", test: (f) => (f.created_at || "").slice(0, 10) === fbToday() },
  overdue: { name: "超期", status: "active", test: (f) => !!f.overdue },
  high: { name: "高风险", status: "active", test: (f) => f.level === "high" },
  week: { name: "本周闭环", status: "resolved", test: (f) => (f.resolved_at || "").slice(0, 10) >= fbMonday() },
};
const FindingBoard = {
  components: { FindingDetail, ListDigest },
  props: ["agent", "page"],
  template: `<div :class="['rs-board', 'rs-' + agent, {'rs-hubbed': hubAct}]"><page-head :page="page">
    <template #actions><div class="hub-act"><div class="seg rs-seg"><button v-for="s in displayTabs" :key="s[0]" :class="{on: status === s[0]}" @click="setStatus(s[0])">{{ s[1] }}<em class="rs-segn" v-if="cnt[s[0]] != null">{{ cnt[s[0]] }}</em></button></div>
      <button class="btn sm ghost" v-if="loaded && items.length > 1" @click="dgOpen = true">{{ agent === 'safety' ? '隐患' : '质量' }}小结</button>
      <button class="btn sm" v-if="agent === 'safety' && can('site_safety')" :disabled="!!busy" @click="rescan">{{ busy === 'scan' ? 'AI 识别中…' : '重新识别' }}</button>
      <button class="btn sm" v-if="agent === 'quality' && can('site_quality')" :disabled="!!busy" @click="qc">{{ busy === 'qc' ? 'AI 生成中…' : '生成质控提醒' }}</button></div></template></page-head>
  <div class="tiny muted mb" v-if="busy" role="status">{{ busy === 'scan' ? 'AI 正在逐张识别照片，照片多时要几分钟，可以先做别的' : 'AI 正在按工序生成质控提醒，请稍候' }}</div>
  <load-state :loading="!loaded" :error="err" @retry="load"></load-state>
  <zb-drawer v-if="dgOpen && loaded && items.length > 1" :wide="true" :title="agent === 'safety' ? '隐患小结' : '质量小结'" @close="dgOpen = false">
  <list-digest :kind="agent === 'safety' ? 'safety' : 'quality'" :title="agent === 'safety' ? '隐患小结' : '质量小结'" :lead="dg.lead"
    key-title="需要先处理" :key-hint="agent === 'safety' ? '高风险且已超期' : '已超期'" :keys="dg.keys" :groups="dg.groups">
    <template #acts="{ g }"><div class="ad-acts" v-if="can('nudge') && g.nudge.length"><button class="btn sm" :disabled="!!nbusy" @click="nudgeAll(g)">{{ nbusy === g.k ? '催办中…' : '催办这 ' + g.nudge.length + ' 项的责任人' }}</button>
      <help-tip text="逐条发催办，和在单条事项上点“催办”一样"></help-tip></div></template></list-digest></zb-drawer>
  <div v-if="loaded && (items.length||query||lane||fresh)" class="work-find">
    <div class="work-search"><ic n="search"></ic><input type="search" v-model="query" placeholder="找编号、部位、责任人或内容" aria-label="在当前台账中查找"></div>
    <div class="work-filters" v-if="status==='active' || status===''">
      <button type="button" v-for="t in lanes" :key="t.key" :aria-pressed="lane===t.key" @click="switchLane(t.key)">{{t.title}} <b>{{t.n}}</b></button>
    </div>
    <button class="zb-link" v-if="query||lane" @click="query=lane=''">清除筛选</button>
    <button type="button" :class="['btn','sm','work-refresh',fresh?'primary':'ghost']" @click="reloadBoard">{{fresh?'有新变化 · 刷新台账':'刷新台账'}}</button>
    <span class="tiny muted" role="status" v-if="syncFault">{{syncFault}}</span>
    <span class="tiny muted" v-if="items.length>=300">仅查当前载入的 {{items.length}} 项</span>
  </div>
  <div class="rs-only-m" v-if="loaded && (!split || !items.length) && onlyName"><button type="button" class="zb-chip rs-only" @click="clearOnly">只看{{ onlyName }} · {{ items.length }} 项 ×</button></div>
  <div class="fb-split rs-split" v-if="loaded && split && matching.length"><div class="zb-card rs-list"><div class="zb-ch"><ic :n="agent === 'safety' ? 'shield' : 'search'"></ic><h2>{{ listTitle }}</h2><span class="zb-n">{{ matching.length }}</span><span class="tiny muted" v-if="status === 'cand'">来自 {{ photoN }} 张照片</span><button type="button" class="zb-chip rs-only" v-if="onlyName" @click="clearOnly" title="取消筛选">只看{{ onlyName }} ×</button></div>
      <zb-paged :items="matching" :size="8" :fit="200" unit="项" cls="rs-list-b"><template #default="{ item: f }"><div :class="['rs-li', {on: f.id === sel}]" role="button" tabindex="0" :aria-current="f.id === sel ? 'true' : null" @click="sel = f.id" @keyup.enter="sel = f.id">
        <ev-photo size="s" :src="thumbOf(f)" :full="fullOf(f)" v-if="thumbOf(f)"></ev-photo>
        <div class="rs-li-b"><b><span :class="['chip', LEVEL_F[f.level]]">{{ f.level_name }}</span>{{ f.title }}</b>
          <div class="tiny muted rs-li-m"><span>{{ f.assignee || '未指派' }} · {{ f.reopened ? '已重开' : f.returned ? '已退回' : f.status==='rectifying'?'待复核':srcName(f) }}</span><b v-if="!f.candidate && f.due_date" :class="{'tc-over': f.overdue}">{{ f.overdue ? '超期 ' : '期限 ' }}{{ (f.due_date || '—').slice(5) || '—' }}</b></div></div></div></template></zb-paged></div>
    <div class="fb-detail rs-fd-pane" @input="edited=true" v-fit="240"><finding-detail :id="sel" :embed="true" @changed="afterHandling"></finding-detail></div></div>
  <zb-paged v-else-if="loaded && matching.length" :items="matching" :size="8" :m-size="4" unit="项" cls="fb-grid rs-cards"><template #default="{ item: f }"><div class="zb-card rs-card" role="button" tabindex="0" @click="go('finding', {id: f.id})" @keyup.enter="go('finding', {id: f.id})">
    <ev-photo size="s" :src="thumbOf(f)" :full="fullOf(f)" v-if="thumbOf(f)"></ev-photo>
    <div class="rs-li-b"><div class="row wrap"><span :class="['chip', LEVEL_F[f.level]]">{{ f.level_name }}</span><span class="chip">{{ f.status_name }}</span>
        <span :class="['tiny', {'tc-over': f.overdue}]">{{ f.overdue ? '超期' : '期限' }} {{ (f.due_date || '—').slice(5) || '—' }}</span></div>
      <b class="rs-card-t">{{ f.title }}</b><div class="tiny muted">{{ f.assignee || '未指派' }} · {{ srcName(f) }}</div></div></div></template></zb-paged>
  <div class="zb-card rs-empty" v-if="loaded && !matching.length"><div class="zb-ch"><ic :n="agent === 'safety' ? 'shield' : 'search'"></ic><h2>{{ listTitle }}</h2></div>
    <div class="zb-empty" v-if="query||lane">当前条件下没有记录。<button type="button" class="zb-link" @click="query=lane=''">清除筛选</button></div>
    <div class="zb-empty" v-else><b>{{ emptyTitle }}</b><p>{{ emptyReason }}</p><a class="zb-link" v-if="status !== 'active'" @click="setStatus('active')">看待处理的 →</a>
      <a class="zb-link" v-else-if="agent === 'safety' && isSubOrg()" @click="go('shome')">去随手拍 →</a></div></div>
  <ai-note :page="agent === 'safety' ? 'safety' : 'quality'"></ai-note></div>`,
  // 首页指标卡带 ?only= 进来（今日新增 / 超期 / 高风险 / 本周闭环）：先按对应状态取数，再按与首页同一口径就地筛选（RJ 10-10：指标卡各自指向明细）
  data: () => { const o = FB_ONLY[store.route.params.only] ? store.route.params.only : ""; return { query:"", lane:"", fresh:false, edited:false, syncFault:"", only: o, scopeIds: roleOf() === "manager" && o === "high" && store.route.params.ids ? store.route.params.ids.split(",").map(Number) : null, items: [], activeItems: [], candidateN: 0, loaded: false, err: null, busy: "", status: o ? FB_ONLY[o].status : "active", LEVEL_F, wide: false, sel: null, nbusy: "", dgOpen: false, cnt: {}, hubAct: false }; },
  computed: {
    // 小结（2026-10-08）：只用本页列表已有字段归类——等级、是否超期、类别（标题冒号前）、责任人、来源；数字都是条数，不另算口径
    dg() {
      const its = this.items, word = this.agent === "safety" ? "隐患" : "问题", cat = (f) => (String(f.title).split(/[：:]/)[1] ? String(f.title).split(/[：:]/)[0] : f.kind === "reported" ? "日志上报" : "其他");
      const st = { active: "待处理", resolved: "已闭环", dismissed: "已忽略" }[this.status] || "";
      const lv = (k) => its.filter((f) => f.level === k).length, over = its.filter((f) => f.overdue).length;
      const bits = [["high", "高"], ["medium", "中"], ["low", "低"]].filter(([k]) => lv(k)).map(([k, t]) => `${t} ${lv(k)}`);
      const isKey = (f) => (this.agent === "safety" ? f.level === "high" && f.overdue : f.overdue);
      const keys = its.filter(isKey).map((f) => ({ id: f.id, title: f.title, tag: f.level_name, tone: LEVEL_F[f.level],
        why: [f.assignee || "未指派", f.due_date ? "期限 " + f.due_date.slice(5) : ""].filter(Boolean).join(" · "), route: "finding", params: { id: f.id } }));
      const by = {};
      for (const f of its.filter((x) => !isKey(x))) (by[cat(f)] = by[cat(f)] || []).push(f);
      const groups = Object.entries(by).sort((a, b) => b[1].length - a[1].length).map(([c, fs]) => {
        const people = [...new Set(fs.map((f) => f.assignee || "未指派"))], o = fs.filter((f) => f.overdue).length;
        const src = fs.every((f) => f.kind === "reported") ? "都来自日志上报" : fs.every((f) => f.kind !== "reported" && f.kind !== "qc_reminder") ? "都是 AI 发现、已确认" : "";
        return { k: c, title: `${fs.length} 项“${c}”`, tag: fs.some((f) => f.level === "high") ? "含高风险" : "中低", tone: fs.some((f) => f.level === "high") ? "red" : "orange",
          text: [`责任人 ${people.slice(0, 3).join("、")}${people.length > 3 ? " 等" : ""}`, o ? `其中 ${o} 项已超期` : "都在期限内", src].filter(Boolean).join("，"),
          nudge: fs.filter((f) => f.overdue && f.assignee_id && ["open", "rejected"].includes(f.status)) };
      });
      const lead = `共 ${its.length} 项${st}${word}（${bits.join(" · ")}）` + (over ? `，其中 ${over} 项已超期` : "") +
        (keys.length ? `；${keys.length} 项${this.agent === "safety" ? "高风险且已超期" : "已超期"}，需要先处理` : "") + (groups.length ? `；其余按类别归成 ${groups.length} 组` : "") + "。";
      return { lead, keys, groups };
    },
    // 宽屏（≥1100px）左列表右详情：右侧就是隐患详情本身（同一组件、同一套操作），窄屏仍是卡片，点开进详情页
    split() { return this.wide; },
    searched(){
      const q=this.query.trim().toLowerCase();
      return !q?this.items:this.items.filter(f=>["S"+f.id, f.title, f.assignee, f.activity_code, f.body?.desc, f.body?.part].join(" ").toLowerCase().includes(q));
    },
    lanes(){
      return [["review","待复核",f=>f.status==="rectifying"],["back","已退回",f=>f.returned],["reopen","已重开",f=>f.reopened],["over","已超期",f=>f.overdue]]
        .map(([key,title,test])=>({key,title,test,n:this.searched.filter(test).length}));
    },
    matching(){
      const filter=this.lanes.find(l=>l.key===this.lane);
      return filter ? this.searched.filter(filter.test) : this.searched;
    },
    // 安全（RJ 10-11）：AI 识别出的隐患先是“候选”，确认后才进台账；安全页加“AI 候选”页签，与首页待办、候选卡同一来源，在这里也能逐条确认派单
    tabs() { return (this.agent === "safety" && this.canCand ? [["cand", "AI 候选"]] : []).concat([["", "全部"], ["active", "待处理"], ["resolved", "已闭环"], ["dismissed", "已忽略"]]); },
    displayTabs() { return this.tabs.filter(([k]) => k === this.status || k === "" || k === "active" || this.cnt[k] !== 0); },
    canCand() { return !!store.me && ["safety_sup", "sub_safety", "manager"].includes(store.me.user.role); },   // “全部”排第一（RJ 10-09），默认仍看待处理
    // 候选确认在详情与待办共用同一批处理组件。
    candHere: () => ["safety_sup", "sub_safety"].includes(roleOf()),
    // 隐患流程各阶段的真实数量（候选 / 确认派单 / 整改 / 复查闭环），当前步骤 = 第一个有数量的阶段
    stepCounts() { return this.agent === "safety" ? hazardCounts(this.activeItems, this.candidateN) : []; },
    stepNow() { return this.stepCounts.findIndex((n) => n > 0); },
    emptyTitle() {
      if (this.onlyName) return this.onlyName + " · 没有符合条件的记录";
      const st = { "": "全部", active: "待处理", resolved: "已闭环", dismissed: "已忽略" }[this.status] || "";
      return `${st}：没有${this.agent === "safety" ? "隐患" : "质量问题或质控提醒"}`;
    },
    emptyReason() {
      if (this.onlyName) return "清除筛选后可查看该分类的完整台账。";
      if (this.status && this.status !== "active") return "这个分类下还没有记录。";
      if (this.agent === "safety") return "照片识别出的新隐患先作为 AI 候选，经安全员或安全主管确认后才进入台账。";
      return "质量问题与质控提醒闭环后在“已闭环”里查看。" + (can("site_quality") ? "质控提醒可在页头“生成质控提醒”按工序生成。" : "");
    },
    // 页头一行：本页范围（分包岗位只看本单位，接口按单位过滤）
    scopeText() { const u = store.me && store.me.user; return isSubOrg() ? `本单位：${(u && u.company) || "—"}` : "全项目"; },
    onlyName() { return this.scopeIds ? "经理首页所列高风险事项" : this.only ? FB_ONLY[this.only].name : ""; },
    photoN() { return new Set(this.matching.map((f) => (f.ref_type || "") + ":" + (f.ref_id || f.id))).size; },
    listTitle() { return this.status === "cand" ? "AI 候选隐患（待确认）" : (this.agent === "safety" ? "隐患" : "质量事项") + ({ "": "（全部）", active: "（待处理）", resolved: "（已闭环）", dismissed: "（已忽略）" }[this.status] || ""); },
  },
  mounted() { this.mq = window.matchMedia("(min-width: 1100px)"); this.wide = this.mq.matches; this.onMq = (e) => { this.wide = e.matches; }; this.mq.addEventListener("change", this.onMq); this.load();
    this.onHub = () => { this.hubAct = zbHubOn(); }; this.onHub(); window.addEventListener("resize", this.onHub);
    this.poll=setInterval(this.checkBoard,30000);
    window.addEventListener("focus",this.checkBoard);
  },
  unmounted() { if (this.mq) this.mq.removeEventListener("change", this.onMq); window.removeEventListener("resize", this.onHub); clearInterval(this.poll);window.removeEventListener("focus",this.checkBoard); },
  watch: { sel(){this.edited=false}, matching(v) { if (!v.some(f => f.id === this.sel)) this.sel = v[0]?.id || null; } },
  methods: {
    go, can, isSubOrg, homeOf,
    // 回到后台打开的台账只探测变动，不销毁正在填写的派单或复核内容。
    async checkBoard(){
      if(!this.loaded || this.fresh || document.hidden || this.checking || !["active",""].includes(this.status))return;
      const seq=this.seq;
      this.checking=true;
      try{
        let rows=await GET("/api/findings?agent="+this.agent+"&status="+this.status,{quiet:true});
        if(this.seq!==seq || !this.$el?.isConnected)return;
        if(this.only)rows=rows.filter(FB_ONLY[this.only].test);
        if(this.scopeIds)rows=rows.filter(f=>this.scopeIds.includes(f.id));
        const sig=list=>JSON.stringify(list.map(x=>[x.id,x.status,x.updated_at,x.assignee_id,x.returned,x.reopened,x.overdue,x.revision]));
        this.fresh=sig(this.items)!==sig(rows);this.syncFault="";
      }catch(_){if(this.seq===seq)this.syncFault="暂未同步，显示上次结果"}
      finally{this.checking=false}
    },
    switchLane(k){
      if(this.edited && !confirm("切换筛选将清除未提交的修改，继续？"))return;
      this.lane=this.lane===k?"":k;
      this.autoCand=this.autoAll=true;
      this.load();
    },
    reloadBoard(){
      if ((this.edited||this.$el.querySelector(".cand-form")) && !confirm("刷新将清除尚未提交的派单选择，继续刷新？"))return;
      this.load();
    },
    async afterHandling(id) {
      const index=this.matching.findIndex(f=>f.id===id);
      this.autoCand=this.autoAll=true;
      await this.load();
      if(this.loaded && !this.matching.some(f=>f.id===id) && index>=0)this.sel=this.matching[Math.min(index,this.matching.length-1)]?.id || null;
    },
    setStatus(s) { this.lane = ""; this.status = s; this.only = ""; this.scopeIds = null; this.autoCand = this.autoAll = true; this.load(); },
    clearOnly() { this.only = ""; this.scopeIds = null; this.load(); },
    // 快速切换分类时只认最后一次请求的结果（先发后到的旧结果不覆盖当前列表）
    async load() {
      const n = (this.seq = (this.seq || 0) + 1);
      this.err = null; this.loaded = false; this.edited=false; this.fresh=false;this.syncFault="";
      let items;
      const url = (k) => k === "cand" ? `/api/findings?agent=${this.agent}&candidates=only` : `/api/findings?agent=${this.agent}&status=${k}`;
      // 同一次刷新中，列表、分类数字和流程进度复用同一份请求。
      const requests = new Map();
      const read = (key, quiet = true) => {
        if (!requests.has(key)) requests.set(key, GET(url(key), { quiet }));
        return requests.get(key);
      };
      try { items = await read(this.status, false); } catch (e) { if (n === this.seq) this.err = e; return; }
      // 打开安全页时：台账里没有待处理隐患、但有 AI 候选，直接切到“AI 候选”，不显示空列表
      if (this.agent === "safety" && this.canCand && this.status === "active" && !items.length && !this.autoCand && !this.only) {
        this.autoCand = true; try { const c = await read("cand"); if (c.length && n === this.seq) { this.status = "cand"; items = c; } } catch (_) { /* 取不到就照常显示 */ }
      }
      // 通用（RJ 10-12）：首次进入时“待处理”为空就切到“全部”，不让人一进来看到空屏
      if (this.status === "active" && !items.length && !this.autoAll && !this.only) {
        this.autoAll = true; try { const all = await read(""); if (all.length && n === this.seq) { this.status = ""; items = all; } } catch (_) { /* 照常显示 */ }
      }
      if (n !== this.seq) return;
      this.items = this.only ? items.filter(FB_ONLY[this.only].test) : items;
      if (this.scopeIds) this.items = this.items.filter(f => this.scopeIds.includes(f.id));
      this.loaded = true;
      this.loadCounts(n, read);
    },
    async loadCounts(n, read) {
      this.cnt = {};
      await Promise.all(this.tabs.map(async ([key]) => {
        try {
          const rows = await read(key);
          if (n !== this.seq) return;
          this.cnt[key] = rows.length;
          if (this.agent === "safety") {
            if (key === "active") this.activeItems = rows;
            if (key === "cand") this.candidateN = rows.length;
          }
        } catch (_) { /* 某一分类读取失败时省略该项数字，其余分类仍可用 */ }
      }));
    },
    srcName(f) { return f.kind === "reported" ? "日志上报" : f.kind === "qc_reminder" ? "质控提醒" : (f.body && f.body.source === "扫码") ? "扫码上报" : "AI 发现"; },
    thumbOf(f) { return f.ref_type === "media" ? `/api/media/${f.ref_id}/thumb` : ""; },
    fullOf(f) { return f.ref_type === "media" ? `/api/media/${f.ref_id}/file` : ""; },
    // 批量催办：对组内每条超期且已指派的事项调用原来的催办接口（与单条“催办”相同，后端照常留痕、通知责任人）
    async nudgeAll(g) {
      this.nbusy = g.k; let ok = 0;
      try { for (const f of g.nudge) { await POST(`/api/findings/${f.id}/nudge`, { text: "" }); ok++; } toast(`已催办 ${ok} 项`); }
      catch (e) { toast((ok ? `已催办 ${ok} 项，` : "") + e.message, true); } finally { this.nbusy = ""; }
    },
    async rescan() { await this.ai("scan", async () => { const r = await POST("/api/safety/rescan"); toast(`识别 ${r.scanned} 张，新增候选隐患 ${r.created.length}`); }); },
    async qc() { await this.ai("qc", async () => { const r = await POST("/api/quality/reminders"); toast(`新增质控提醒 ${r.created} 条`); }); },
    // 调 AI 的按钮：进行中禁用并写明在做什么，防止重复点（S-7）
    async ai(kind, fn) {
      if (this.busy) return;
      this.busy = kind;
      try { await fn(); this.load(); } catch (e) { toast(e.message, true); } finally { this.busy = ""; }
    },
  },
};

// 质量、安全与进度同级，各自独立成页
const QualityHub = {
  components: { FindingBoard },
  template: `<finding-board agent="quality" page="quality"></finding-board>`,
};

const SafetyHub = {
  components: { FindingBoard },
  template: `<finding-board agent="safety" page="safety"></finding-board>`,
};

// 进度：预测 / 预警 / P6
// 预测与赶工（10-10 改版）：态势（三个模拟完工日期，标明是模拟预测、不是实际日期）→ 节点 → 赶工方案（“查看赶工方案”：有真实方案就地展开查阅，
// 没有写“尚未生成”并在原处给生成动作，不假装已有结果）→ 预测关键路径、工效偏低 → 雨季与节假日。写按钮只给 progress_ops（领导只读，后端同样 403）。
// 一屏化（10-10）：电脑一屏——方法说明收进“预测方法”小问号；节点至多 3 个（其余“查看全部”抽屉）；关键路径面板内滚动；赶工方案全文、雨季与节假日明细进抽屉。
// 总览和节点抽屉共用经理首页的批次、代码、目标日核对，保留每条已确认预警的交接推算。
function forecastDifferences(alerts, batch, milestones) {
  const cp = { forecast_import_id: batch, milestones }, byCode = new Map();
  for (const a of alerts || []) {
    if (a.status !== "confirmed") continue;
    for (const n of a.detail?.node_impacts || []) {
      if (!pmNodeDifference(a, n, cp, batch)) continue;
      if (!byCode.has(n.code)) byCode.set(n.code, []);
      byCode.get(n.code).push({ id: a.id, date: n.projected, day: a.as_of });
    }
  }
  return byCode;
}
const Forecast = {
  template: `<div class="rp-fc">
  <div class="rp-bar" v-if="loaded && f && !f.none"><span class="rp-meta"><span class="chip">模拟预测</span>计算于 {{ fmtDT(f.created_at) }} · {{ f.iterations }} 次模拟 · P6 批次 #{{ f.import_id }} · P6 数据日期 {{ f.data_date || '—' }}<b class="tc-over" v-if="f.stale_p6"> · 预测已过期，仅供回看。当前批次 {{ currentBatch ? '#' + currentBatch : '待核' }}（{{ f.current_data_date || '日期待核' }}），{{can('progress_ops') ? '请重新预测' : '待项目部重新预测'}}</b>
      <help-tip v-if="loaded" label="预测方法" :text="methodNote"></help-tip></span><span class="grow"></span>
    <button class="btn sm" v-if="hasPlan && can('progress_ops')" :disabled="busy" @click="run"><ic n="refresh"></ic>{{ busy ? '计算中' : '重新预测' }}</button></div>
  <empty-state v-if="loadError" :reason="loadError" :action="{label:'重新读取',fn:loadForecast}"></empty-state>
  <empty-state v-else-if="loaded && (!f || f.none)" :reason="emptyReason" :action="emptyAction"></empty-state>
  <p v-else-if="!loaded" class="small muted" role="status">正在核对当前计划和预测…</p>
  <template v-else-if="loaded">
    <section class="zb-card fc-fin"><div class="fc-fin-i"><span class="fc-fin-ic"><ic n="calendar"></ic></span><div><small>预测完工（确定性）<help-tip text="按日志实测进度和工效，沿 P6 逻辑关系推算出的单一完工日期，没有考虑工效波动。"></help-tip></small><b>{{ f.project_finish.forecast || '—' }}</b><em>按当前剩余工期推算</em></div></div>
      <div class="fc-fin-i"><span class="fc-fin-ic"><ic n="target"></ic></span><div><small>完工 P50<help-tip text="按工效波动做多次模拟：一半的模拟结果早于这个日期，一半晚于，可理解为“五五开”的完工日。"></help-tip></small><b>{{ f.project_finish.p50 || '—' }}</b><em>{{ f.iterations }} 次模拟的中位</em></div></div>
      <div class="fc-fin-i"><span class="fc-fin-ic"><ic n="flag"></ic></span><div><small>完工 P80<help-tip text="100 次模拟里约 80 次不晚于这个日期，比 P50 稳妥，可作对外承诺的参考。"></help-tip></small><b>{{ f.project_finish.p80 || '—' }}</b><em>80% 把握不晚于此日</em></div></div></section>
    <div class="fc-main">
    <section class="zb-card fc-wbs-l"><div class="zb-ch"><ic n="folder"></ic><h2>里程碑节点偏差情况</h2><span class="zb-n">{{ f.milestones.length }}</span><help-tip text="节点按所收尾的工程归到 WBS 一级。WBS 行的进度条是该工程 P6 作业按原定工期加权的完成百分比；节点行的进度条是模拟预测的按期概率。点“详情”看计划、预测、控制日期与时间轴。"></help-tip></div>
      <div class="fc-wbs-b"><template v-for="g in msGroups" :key="g.name">
        <button type="button" class="fc-wr g zb-fold fc-group" :aria-expanded="!fold[g.name]" @click="fold = { ...fold, [g.name]: !fold[g.name] }">
          <span class="fc-wn"><ic n="chevron" :class="['zb-car', {rot: !fold[g.name]}]"></ic><ic n="folder"></ic><b>{{ g.name }}</b><small>{{ g.items.length }} 个节点</small></span>
          <span class="fc-wbar" aria-hidden="true" :class="{empty:wbsPct[g.name]==null}"><i v-if="wbsPct[g.name]!=null" :style="{width:wbsPct[g.name]+'%'}"></i></span>
          <span class="fc-wp">完成率 {{ wbsPct[g.name] == null ? '—' : wbsPct[g.name] + '%' }}</span>
        </button>
        <div class="fc-wr fc-node" v-for="m in (fold[g.name] ? [] : g.items)" :key="m.code">
          <div class="fc-node-facts">
            <act-name :c="m.code" :n="m.name" :s="m.short_name"></act-name>
            <div class="fc-node-line"><b :class="{'tc-over':m.slip_days>0}">{{ deviation(m) }}</b>
              <span :class="['fc-wp',probClass(m.on_time_prob)]">按期概率 {{ m.prob_label || probText(m.on_time_prob) }}</span>
              <span v-if="m.on_time_prob!=null" :class="['fc-wbar','prob',probClass(m.on_time_prob)]" aria-hidden="true"><i :style="{width:m.on_time_prob*100+'%'}"></i></span>
            </div>
            <div class="fc-node-line muted"><span>目标 {{ m.p6_date || '未登记' }}</span><span>模拟 P50 {{ m.p50 || '—' }}</span></div>
          </div>
          <span class="fc-wd"><button type="button" class="zb-link" @click="curMs = m" aria-haspopup="dialog">详情<ic n="chevron"></ic></button></span>
        </div></template></div></section>
    <div class="fc-low">
      <section class="zb-card fc-cp"><div class="zb-ch"><ic n="trend"></ic><h2>预测关键路径</h2><help-tip text="按确定性预测完成日排列。右侧标出预计比 P6 计划晚（+）或早（−）的天数，标签给出预测依据。"></help-tip>
          <span class="zb-n">{{ f.critical_path.length }}</span></div>
        <div class="fc-cp-b"><zb-paged :items="f.critical_path" :size="10" :m-size="3" unit="项" tag="ol" cls="fc-tl" :fit="150"><template #default="{ item: c }">
          <li :key="c.code" :class="{node: msCodes.includes(c.code)}"><span class="fc-d">{{ c.forecast_finish }}</span><span class="fc-pt"></span>
            <span class="fc-t"><b><act-name :c="c.code" :n="c.name" :s="c.short_name"></act-name></b><small class="fc-wbs" v-if="wbs[c.code]" :title="wbs[c.code]">{{ wbsShort(wbs[c.code]) }}</small></span><span class="fc-x"><span class="chip blue" v-if="msCodes.includes(c.code)">节点</span><span class="chip" v-else>{{ c.basis }}</span><span>{{ daysDelta(c.slip_days) }}</span></span></li></template></zb-paged></div></section>
      <section class="zb-card rp-rec" id="fc-recovery"><div class="zb-ch"><ic n="sparkles"></ic><h2>赶工方案</h2>
          <help-tip text="措施由 AI 提出；“工期×0.8”表示该作业工期压缩到原来的 80%；提前天数由系统按 P6 逻辑关系（CPM，关键路径法）重新计算，不是 AI 估计。是否采用由人决定。"></help-tip>
          <span class="chip orange" v-if="hasRec && recStale" title="方案生成后预测已重新计算">基于旧预测</span></div>
        <div class="zb-body">
          <template v-if="!hasRec"><div class="zb-empty rp-none"><b>尚未生成</b>：当前没有赶工方案。<template v-if="!can('progress_ops')">由项目经理或工程主管生成后，在这里查阅。</template></div>
            <div class="zb-btns" v-if="can('progress_ops')"><button class="btn sm" :disabled="rbusy" @click="recover"><ic n="sparkles"></ic>{{ rbusy ? '生成中 · 已 ' + rsec + ' 秒' : '生成赶工方案' }}</button></div>
            <div class="tiny muted" v-if="can('progress_ops')">按当前预测提出措施，系统按 CPM 复算提前天数</div></template>
          <template v-else>
            <p v-if="rec.holds?.length" role="status">仅供试算 · {{ rec.holds.join("。") }}</p><div class="rp-rec-l"><span :class="['zb-src', {ai: recSrc.startsWith('AI')}]">{{ recSrc }}</span><div class="rp-rec-dg">{{ rec.diagnosis }}</div></div>
            <!-- 赶工方案铺满卡片（RJ 10-12）：措施逐条列出，点一条展开工期系数、代价、风险与系统复算的提前天数；组合效果在最后 -->
            <div class="rp-rec-ms"><div :class="['rp-rec-m', {open: recOpen[i]}]" v-for="(m, i) in rec.verified.measures" :key="i">
                <button type="button" class="rp-rec-mh" @click="recOpen = { ...recOpen, [i]: !recOpen[i] }"><span class="rp-rec-no">{{ i + 1 }}</span>
                  <span class="rp-rec-mt"><b><act-name :c="m.activity_code" :s="m.activity_short"></act-name></b> {{ m.action }}</span>
                  <span class="chip green" v-if="maxGain(m) > 0">提前 {{ fmtN(maxGain(m)) }} 天</span><ic n="chevron" :class="['zb-car', {rot: recOpen[i]}]"></ic></button>
                <div class="rp-rec-md" v-if="recOpen[i]">工期×{{ m.duration_factor }}<template v-if="m.cost"> · 代价：{{ m.cost }}</template><template v-if="m.risk"> · 风险：{{ m.risk }}</template>
                  <div><span class="chip green" v-for="(g, c) in m.gain" :key="c" v-show="g > 0">{{ tName(c) }} 提前 {{ fmtN(g) }} 天</span></div></div></div>
              <div class="rp-rec-tg" v-if="rec.verified.targets && rec.verified.targets.length"><small>组合效果（系统复算）</small>
                <span v-for="t in rec.verified.targets" :key="t.code" class="chip blue">{{ t.short_name || t.name }} {{ t.base }} → {{ t.after }}（{{ gainText(t.gain_days) }}）</span></div></div>
            <div class="rp-rec-f"><span class="tiny muted">{{ (rec.verified.measures || []).length }} 条措施<template v-if="rec.forecast_at"> · 基于 {{ fmtDT(rec.forecast_at) }} 的预测</template></span><span class="grow"></span>
              <button type="button" class="zb-link" @click="recAll">{{ allOpen ? '全部收起' : '全部展开' }}</button><button type="button" class="zb-link" @click="showRec = true">全文<ic n="chevron"></ic></button></div></template></div></section>
    </div>
    </div>
    <zb-drawer v-if="curMs" :title="curMs.short_name || curMs.name" :wide="true" @close="curMs = null"><template v-for="m in [curMs]" :key="m.code"><section class="rp-ms fc-ms-d">
      <div class="zb-ch"><ic n="flag"></ic><h2><act-name :c="m.code" :n="m.name" :s="m.short_name"></act-name></h2><span class="grow"></span>
        <div :class="['fc-prob', probClass(m.on_time_prob)]"><b>{{ m.prob_label || probText(m.on_time_prob) }}</b><span>{{ m.prob_detail || '按期概率' }}<help-tip text="按期概率＝模拟中这个节点不晚于 P6 计划日期的次数占比。例如 70% 表示 100 次模拟里约 70 次能按期。"></help-tip></span></div></div>
      <div class="small muted">P6 批次 #{{ f.import_id }} · {{ f.stale_p6 ? '预测已过期，仅供回看' : '预测截至 ' + (f.as_of || '—') }}</div>
      <div class="rp-ms-d"><span>P6 计划 <b>{{ m.p6_date || '未登记' }}</b></span><span>确定性预测 <b>{{ m.forecast || '—' }}</b></span>
        <span v-if="m.slip_days != null" class="muted">偏差 {{ m.slip_days > 0 ? '+' + fmtN(m.slip_days) + ' 天' : fmtN(m.slip_days) + ' 天' }}<help-tip text="偏差＝预测日期减 P6 计划日期：正数表示预计晚于计划，负数表示早于计划。"></help-tip></span></div>
      <div class="small">模拟 P50 {{ m.p50 || '—' }} · P80 {{ m.p80 || '—' }}<template v-if="!m.p6_date"> · 缺少目标日，无法判断是否按期</template></div>
      <div v-if="differences.has(m.code)" class="small mt">
        <b class="tc-over">预测有分歧</b> · 交接推算沿紧前作业传递滞后，模拟按剩余工期抽样。需核实进度、剩余工期和交接约束。
        <div v-for="a in differences.get(m.code)" :key="a.id">交接推算 {{ a.date }} · {{ a.day }} 判定
          <button type="button" class="zb-link" @click="go('alert',{id:a.id})">预警 #{{a.id}}</button></div></div>
      <div class="small muted" v-else-if="diffUnavailable">预警未能加载，请刷新后核对交接推算。</div>
      <div class="tiny fc-cd" v-if="cdMap[m.code]">控制日期 {{ cdMap[m.code].deadline }}（{{ cdMap[m.code].type }}）· {{ cdMap[m.code].days_left >= 0 ? '还剩 ' + cdMap[m.code].days_left + ' 天' : '已过 ' + (-cdMap[m.code].days_left) + ' 天' }}
        <template v-if="cdMap[m.code].margin_days !== null"> · 预测余量 <b :class="cdMap[m.code].margin_days < 0 ? 'neg' : 'pos'">{{ cdMap[m.code].margin_days > 0 ? '+' : '' }}{{ cdMap[m.code].margin_days }} 天</b><help-tip text="预测余量＝控制日期减预测日期：正数是还剩的缓冲天数，负数表示按预测已超出控制日期。"></help-tip></template></div>
      <div v-if="m.p6_date && m.forecast && m.p50 && m.p80" class="fc-axis" style="min-height:74px" :aria-label="'P6 计划 ' + m.p6_date + '，预测 ' + m.forecast + '，P50 ' + m.p50 + '，P80 ' + m.p80">
        <div class="fc-bar"></div><div class="fc-band" :style="band(m)"></div><div class="fc-p6" :style="{left: at(m, m.p6_date)}"></div><div class="fc-dot" :style="{left: at(m, m.forecast)}"></div>
        <span class="fc-lb t" :style="{left: at(m, m.p6_date)}"><b>P6 计划</b> {{ m.p6_date.slice(5) }}</span>
        <span v-if="m.p50 === m.p80" class="fc-lb b" :style="{left: at(m, m.p50)}">P50 / P80 {{ m.p50.slice(5) }}</span>
        <template v-else><span :class="['fc-lb', 'b', {l: near(m)}]" :style="{left: at(m, m.p50)}">P50 {{ m.p50.slice(5) }}</span><span :class="['fc-lb', 'b', {r: near(m)}]" :style="{left: at(m, m.p80)}">P80 {{ m.p80.slice(5) }}</span></template></div></section></template></zb-drawer>
    <zb-drawer v-if="showRec && hasRec" title="赶工方案" :wide="true" @close="showRec = false">
      <div class="rp-rec-b"><div class="tiny muted"><span :class="['zb-src', {ai: recSrc.startsWith('AI')}]">{{ recSrc }}</span><template v-if="rec.forecast_at"> · 基于 {{ fmtDT(rec.forecast_at) }} 的预测</template><span class="chip orange" v-if="recStale"> 基于旧预测</span></div>
        <section class="work-gain" v-if="rec.verified.targets?.length" aria-label="组合措施复算">
          <div class="row wrap"><b>{{recGain}}</b>
            <span v-if="rec.verified.project_finish?.after">全线预计 <b>{{rec.verified.project_finish.after}}</b></span>
          </div>
          <div class="work-gain-row" v-for="t in rec.verified.targets" :key="t.code">
            <b>{{ t.short_name || t.name || t.code }}</b><span v-if="t.base && t.base===t.after" class="gain-same">仍为 {{t.base}}</span><span v-else>{{t.base || '待核'}} → {{t.after || '待核'}}</span>
            <span :class="['chip',t.gain_days>0?'green':t.gain_days<0?'red':'']">{{ gainText(t.gain_days) }}</span>
            <button type="button" class="zb-link" v-if="can('progress_ops') && !recStale && t.code && rec.verified.import_id" :aria-label="'倒查'+(t.short_name || t.name || t.code)" @click="traceTarget(t)">查前置作业 <ic n="chevron"></ic></button>
          </div>
        </section>
        <div class="zb-read mt"><b>{{ rec.diagnosis }}</b></div>
        <div class="gain-measure" v-for="(m, i) in rec.verified.measures" :key="i">
          <header><b>{{ i + 1 }}. <act-name :c="m.activity_code" :s="m.activity_short"></act-name></b><span>工期系数 × {{ m.duration_factor }}</span></header>
          <p>{{ m.action }}</p>
          <div v-if="m.without_measure" class="small">全线完工 · 不干预 {{ m.project_finish.base }} · 仅此项 {{ m.project_finish.after }} · 撤去此项 {{ m.without_measure.after }}（少追回 {{ m.gain_at_risk_days }} 天）</div>
          <div v-for="(lost, code) in m.target_loss_days" :key="code" class="small">{{ tName(code) }} · 撤项后 {{ m.without_dates?.[code] }}，少追回 {{ lost }} 天</div>
          <dl><dt>代价</dt><dd>{{ m.cost || '待核实' }}</dd><dt>风险</dt><dd>{{ m.risk || '待核实' }}</dd></dl>
          <span class="chip green" v-for="(g, c) in m.gain" :key="c" v-show="g > 0">{{ tName(c) }} 提前 {{ fmtN(g) }} 天</span></div>
        <div class="tiny muted mt">{{ rec.note }}</div></div>
      <template #foot v-if="can('progress_ops')"><button class="btn sm" :disabled="rbusy" @click="recover"><ic n="refresh"></ic>{{ rbusy ? '生成中 · 已 ' + rsec + ' 秒' : '按当前预测重新生成' }}</button></template></zb-drawer>
    <zb-drawer v-if="showMs" :title="'节点 · ' + f.milestones.length + ' 个'" :wide="true" @close="showMs = false">
      <div class="tiny muted">P6 中节点都挂在“{{ msWbs || '里程碑' }}”下，这里按节点所收尾的工程归到 WBS 一级（项目总体 / 道路工程 / 桥梁工程），组内按 P6 计划日期排。</div>
      <table class="fc-wt"><thead><tr><th>WBS / 节点</th><th>P6 计划</th><th>确定性预测</th><th>偏差</th><th>按期概率</th></tr></thead>
        <tbody v-for="g in msGroups" :key="g.name"><tr class="fc-wt-g"><td colspan="5"><ic n="folder"></ic><b>{{ g.name }}</b><span class="tiny muted">{{ g.items.length }} 个节点<template v-if="g.late"> · {{ g.late }} 个预测晚于计划</template></span></td></tr>
          <tr v-for="m in g.items" :key="m.code" class="fc-wt-r"><td><span class="fc-wt-n"><act-name :c="m.code" :n="m.name" :s="m.short_name"></act-name></span></td><td>{{ m.p6_date || '—' }}</td><td>{{ m.forecast || '—' }}</td>
            <td :class="m.slip_days > 0 ? 'neg' : ''">{{ daysDelta(m.slip_days) }}</td><td><span :class="['fc-prob', probClass(m.on_time_prob)]"><b>{{ m.prob_label || probText(m.on_time_prob) }}</b></span></td></tr></tbody></table></zb-drawer>
    <zb-drawer v-if="showRain && rain && !rain.none" title="雨季与节假日" @close="showRain = false">
      <div class="tiny muted">P6 日历的例外日 · 未来 {{ rain.window_days }} 天</div>
      <div class="rn-cal" v-for="c in rain.calendars" :key="c.clndr_id"><b>{{ c.name }}</b><span class="tiny muted">{{ c.activities }} 项作业</span>
        <span class="chip blue" v-if="c.rainy_months.length">雨季 {{ pkMonths(c.rainy_months) }}</span><span class="tiny muted" v-else>无雨季月</span></div>
      <div class="small mt" v-if="rain.activity_count">未来 {{ rain.window_days }} 天有 {{ rain.activity_count }} 项作业因例外日少工作日：</div>
      <zb-paged :items="rain.activities" :size="10" :m-size="6" unit="项" :fit="false"><template #default="{ item: a }"><div class="readrow" :key="a.code"><span v-if="a.critical" class="chip red">关键</span> <b><act-name :c="a.code" :n="a.name" :s="a.short_name"></act-name></b>
        <span class="tiny muted">{{ a.start }} ~ {{ a.finish }}</span> <span class="chip orange">少 {{ fmtN(a.lost_days) }} 个工作日</span></div></template></zb-paged>
      <div class="tiny muted mt">{{ rain.note }}</div></zb-drawer>
  </template>
  <load-state v-else loading></load-state></div>`,
  data: () => ({ fold: {}, recOpen: {},  f: null, rec: null, busy: false, rbusy: false, rsec: 0, loaded: false, loadError:"", hasPlan: false, cd: null, rain: null, showRec: false, showRain: false, showMs: false, wbs: {}, msWbs: "", curMs: null, wbsPct: {}, narrow: window.innerWidth < 861,
    currentBatch: null, differences: new Map(), diffUnavailable: false }),
  computed: {
    allOpen() { const n = (this.rec && this.rec.verified && this.rec.verified.measures || []).length; return n > 0 && [...Array(n).keys()].every((i) => this.recOpen[i]); },
    // 预测方法与日历口径收进“预测方法”小问号（一屏化：不常驻一行说明）
    methodNote() { const f = this.f || {}; return [f.method, f.calendar_note, f.legacy ? f.legacy.note + "，完工 " + f.legacy.project_finish : ""].filter(Boolean).join(" · "); },
    msTop() { return this.f && this.f.milestones ? this.f.milestones.slice(0, this.narrow ? 2 : 3) : []; },
    // 节点按所收尾的工程归到 WBS 一级：P6 里节点统一挂在“里程碑”下，没有更细的 WBS，只能按节点名称对应（桥梁先判，“临时钢栈桥”“T梁”归桥梁）
    msGroups() {
      const g = { "项目总体": [], "道路工程": [], "桥梁工程": [] };
      for (const m of (this.f && this.f.milestones) || []) {
        const n = m.short_name || m.name || "";
        g[/桥|T梁|桩基/.test(n) ? "桥梁工程" : /路|涵洞|边坡|软土|交通安全/.test(n) ? "道路工程" : "项目总体"].push(m);
      }
      return Object.entries(g).filter(([, v]) => v.length).map(([name, items]) => ({ name, late: items.filter((m) => m.slip_days > 0).length,
        items: items.slice().sort((a, b) => (a.p6_date || "9999").localeCompare(b.p6_date || "9999")) }));
    },
    msCodes() { return this.f && this.f.milestones ? this.f.milestones.map((m) => m.code) : []; },
    cdMap() { return Object.fromEntries(((this.cd && this.cd.rows) || []).map((r) => [r.code, r])); },
    recGain() {
      const targets=this.rec.verified.targets;
      const known=targets.filter(t=>Number.isFinite(t.gain_days));
      const n=known.filter(t=>t.gain_days>0).length;
      if(known.length<targets.length)return "组合复算 · "+known.length+" / "+targets.length+" 个节点有结果";
      return "组合复算 · "+(n ? n+" / "+targets.length+" 个节点提前" : "没有节点提前");
    },
    hasRec() { return !!(this.rec && !this.rec.none && this.rec.verified); },
    // 来源如实写：只有真 AI 才写“AI 提出”；离线模拟模型、系统模板各写各的
    // 当前接的是离线模拟模型时，接口仍记 source=ai，这里按运行模型如实改写（同 main.js 页脚的判断）
    recSrc() { const s = this.rec && this.rec.source, mock = this.rec?.provider === "mock";
      if (s === "ai" && mock) return "离线模拟模型 · 系统按 CPM 复算";
      return s === "ai" ? "AI 提出 · 系统按 CPM 复算" : s === "mock" ? "离线模拟模型 · 系统按 CPM 复算" : s === "template" ? "系统模板 · 按 CPM 复算" : "系统按 CPM 复算"; },
    recStale() { return this.rec?.forecast_id ? this.rec.forecast_id !== this.f?.forecast_id || this.f?.stale_p6 : !!(this.rec && this.rec.forecast_at && this.f && this.f.created_at && this.rec.forecast_at !== this.f.created_at); },
    emptyReason() {
      if (this.busy) return "正在计算本批预测，请稍候…";
      if (this.hasPlan) return can("progress_ops") ? "已导入 P6 计划，尚无预测。请先核对现场进度和剩余工期。" : "已导入 P6 计划，等待项目部运行预测。";
      return can("plan_import") ? "尚无当前计划。请先导入 P6 计划，核对现场进度后再运行预测。" : "尚无当前计划。请工程主管先导入 P6 计划。";
    },
    emptyAction() {
      if (this.busy || !can("progress_ops")) return null;
      return this.hasPlan ? { label: "运行预测", fn: this.run } : !can("plan_import") ? null : { label: "去导入 P6 计划", route: "progress?tab=plan", id: "plan-file" };
    },
  },
  mounted() { this.loadForecast(); },
  methods: {
    async loadForecast() {
      this.loaded = false; this.loadError = "";
      try {
        const [f, rec, plans] = await Promise.all([
          GET("/api/schedule/forecast", {quiet:true}), GET("/api/schedule/recovery", {quiet:true}),
          GET("/api/p6/imports", {quiet:true})
        ]);
        const current = plans.find(p => p.is_current);
        this.hasPlan = !!current;
        this.currentBatch = current?.id;
        this.f = f; this.rec = rec;
        if (f?.import_id && f.import_id !== current?.id) {
          this.f = { ...f, stale_p6:true, current_data_date:current?.data_date };
          this.rec = null;
        }
      } catch (_) {
        this.loadError = "未能读取当前批次和预测，请检查连接后重试。";
        return;
      }
      if (roleOf() === "leader" && this.f?.import_id && !this.f.stale_p6) {
        try {
          const alerts = await GET("/api/alerts?status=confirmed", {quiet:true});
          this.differences = forecastDifferences(alerts, this.f.import_id, this.f.milestones);
        } catch (_) { this.diffUnavailable = true; }
      }
      this.loaded = true;
      if (store.route.params.open === "recovery" && this.hasRec) this.showRec = true;
      this.extras();
    },
    go,
    daysDelta(days) { return Number.isFinite(days) ? (days > 0 ? "+" : "") + fmtN(days) + " 天" : "—"; },
    deviation(m) {
      if (!m.p6_date) return "确定性偏差待核（缺目标日）";
      if (!m.forecast || !Number.isFinite(m.slip_days)) return "确定性偏差待核";
      if (m.slip_days === 0) return "确定性预计与目标同日";
      return "确定性预计" + (m.slip_days > 0 ? "晚 " : "早 ") + fmtN(Math.abs(m.slip_days)) + " 天";
    },
    gainText(n){
      if(!Number.isFinite(n))return "待核";
      return n===0?"无改善":(n>0?"提前 ":"延后 ")+fmtN(Math.abs(n))+" 天";
    },
    traceTarget(t){
      this.showRec=false;
      go("planck",{node:t.code,batch:this.rec.verified.import_id},true);
    },
    maxGain(m) { return Math.max(0, ...Object.values(m.gain || {}).map((g) => +g || 0)); },
    recAll() { const n = (this.rec && this.rec.verified.measures || []).length, open = !this.allOpen; this.recOpen = Object.fromEntries([...Array(n).keys()].map((i) => [i, open])); },
    // 赶工组合里按代码给的里程碑增益：显示中文简称（取自同一方案的目标里程碑）
    tName(c) { const t = ((this.rec && this.rec.verified && this.rec.verified.targets) || []).find((x) => x.code === c); return t ? t.short_name || t.name : c; },
    can, fmtN, fmtDT, probText, probClass, pkMonths: (ms) => (typeof pkMonths === "function" ? pkMonths(ms) : ms.join("、")),
    // 控制节点倒计时、雨季提示（x_plan / routers/plan.py）；拿不到时不显示，不影响预测
    // WBS 层级：去掉阶段（施工/试车/验收移交），保留工程（如桥梁工程）与最后两级，中间省略；完整路径在悬停提示
    wbsShort(p) { const x = p.split(" / ").slice(1); return (x.length > 3 ? [x[0], "…", ...x.slice(-2)] : x).join(" › "); },
    async extras() {
      if (!this.f?.import_id || this.f.stale_p6) return;
      const batch = this.f.import_id;
      GET("/api/p6/activities?q=&only=&import_id=" + batch, { quiet: true }).then((res) => {
        if (batch !== this.f?.import_id || res?.import?.id !== batch) return;
        const m = {};
        for (const r of (res && res.items) || []) m[r.code] = r.wbs_path || "";
        // WBS 一级完成度：按原定工期加权的 P6 完成百分比（项目总体＝全部作业）
        const acc = {}, add = (k, r) => {
          const w = r.orig_dur_d;
          if (!w) return;
          const item = acc[k] ||= { sum:0, weight:0, missing:false };
          if (r.phys_pct == null) { item.missing = true; return; }
          item.sum += w * r.phys_pct; item.weight += w;
        };
        for (const r of (res && res.items) || []) { add("项目总体", r); const top = (r.wbs_path || "").split(" / ")[1] || ""; if (top === "道路工程" || top === "桥梁工程") add(top, r); }
        this.wbsPct = Object.fromEntries(Object.entries(acc).map(([k, v]) => [k, !v.missing && v.weight ? Math.round(v.sum / v.weight * 10) / 10 : null]));
        this.wbs = m;
        const ms = (this.f && this.f.milestones) || [];
        this.msWbs = ms.length ? m[ms[0].code] || "" : "";
      }).catch(() => { this.wbs = {}; });
      try { [this.cd, this.rain] = await Promise.all([GET("/api/plan/countdown"), GET("/api/plan/rain")]); } catch (_) { this.cd = this.rain = null; }
    },
    // 节点时间刻度：每个节点各自取 P6/预测/P50/P80 的最早到最晚，两头各留一周，位置按日期等比例
    span(m) { const ds = [m.p6_date, m.forecast, m.p50, m.p80].filter(Boolean).map((s) => Date.parse(s)); return [Math.min(...ds) - 7 * 864e5, Math.max(...ds) + 7 * 864e5]; },
    at(m, s) { const [lo, hi] = this.span(m); return ((Date.parse(s) - lo) / (hi - lo) * 100).toFixed(2) + "%"; },
    // P50、P80 挨得近（刻度上相距不到 24%）时两个标签分别向左、向右展开，不叠在一起
    near(m) { return Math.abs(parseFloat(this.at(m, m.p80)) - parseFloat(this.at(m, m.p50))) < 24; },
    band(m) { const a = parseFloat(this.at(m, m.p50)), b = parseFloat(this.at(m, m.p80)); return { left: a + "%", width: Math.max(b - a, 1) + "%" }; },
    async run() {
      if (this.busy || !this.hasPlan || !can("progress_ops")) return;
      this.busy = true;
      try {
        await POST("/api/schedule/forecast", {});
        this.showRec = false; this.recOpen = {};
        await this.loadForecast();
      } catch (e) { toast(e.message, true); }
      finally { this.busy = false; }
    },
    // 赶工方案要调用模型，可能要几分钟：按钮上显示已等秒数（验收 I10，不编造预计时长）
    async recover() {
      this.rbusy = true; this.rsec = 0; const t = setInterval(() => { this.rsec++; }, 1000);
      try {
        if (!this.f?.import_id || this.f.stale_p6) throw new Error("请先按当前计划重新预测");
        this.rec = await POST("/api/schedule/recovery", {
          batch:this.f.import_id, forecast_id:this.f.forecast_id, prior:this.rec?.revision || ""
        });
        this.f = await GET("/api/schedule/forecast"); this.recOpen = {}; this.showRec = true;
      } catch (e) { toast(e.message, true); } finally { clearInterval(t); this.rbusy = false; }
    },
  },
};

const ProgressHub = {
  components: { Forecast, Alerts, Plan },
  template: `<div><page-head :page="tab"></page-head>
    <forecast v-if="tab === 'forecast'"></forecast><alerts v-else-if="tab === 'alerts'"></alerts><plan v-else></plan>
    <ai-note v-if="tab !== 'plan'" :page="tab === 'alerts' ? 'alerts' : 'forecast'"></ai-note></div>`,
  data: () => ({ tab: "forecast" }),
  created() { this.tab = store.route.params.tab || "forecast"; },   // 页签在页面上方的导航条里（nav.js），切换即换路由
};

// 产值周图（2026-10-08 换皮第二轮）：每周两根柱——周记录（导入的周产值记录）与系统统计（按日志工程量算，分“核定 / 自报”两层叠放）；
// 计划为虚线；柱顶直接标数；没有数据的周只在底线画一个灰点（如实留空，不补零）。只换画法，数值与口径同 /api/output/overview。
// 横轴从第一周有数据的前一周开始（至少显示 8 周），全空的前段不再占地方。
const OutputChart = {
  props: { series: { type: Array, required: true }, currency: String, fit: Boolean },
  template: `<div class="oc" ref="box">
    <div class="oc-sum" v-if="sums.rec !== null || sums.sys !== null">
      <div v-if="sums.rec !== null"><small>周记录合计（{{ recWeeks }} 周）</small><b>{{ m(sums.rec) }}</b><span>{{ currency }}</span></div>
      <div v-if="sums.sys !== null"><small>系统统计合计<template v-if="split"> · 核定 {{ m(sums.appr) }} / 自报 {{ m(sums.self) }}</template></small><b class="sys">{{ m(sums.sys) }}</b><span>{{ currency }}</span></div>
      <div v-if="trend"><small>最近一周（{{ trend.week }}）比上一周</small><b :class="trend.d >= 0 ? 'up' : 'down'">{{ trend.d >= 0 ? '▲' : '▼' }} {{ Math.abs(trend.pct) }}%</b><span>{{ trend.src }}</span></div></div>
    <div class="oc-legend"><span><i class="k rec"></i>周记录</span><template v-if="split"><span><i class="k appr"></i>系统统计 · 核定</span><span><i class="k self"></i>系统统计 · 自报</span></template><span v-else><i class="k appr"></i>系统统计</span><span v-if="hasPlan"><i class="k plan"></i>更新计划</span><span v-if="base.length"><i class="k base"></i>基准计划</span></div>
    <div class="oc-wrap" :style="{height: H + 'px'}" @mouseleave="hv = -1">
      <svg :width="w" :height="H" role="img" :aria-label="'近 ' + shown.length + ' 周产值'">
        <defs><linearGradient id="ocRec" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2a86d8"/><stop offset="1" stop-color="#0d5ea8"/></linearGradient>
          <linearGradient id="ocAppr" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#22b3a7"/><stop offset="1" stop-color="#0f9e94"/></linearGradient></defs>
        <g class="oc-grid"><template v-for="t in ticks" :key="t.v"><line :x1="L" :x2="w - R" :y1="t.y" :y2="t.y" :class="t.v ? 'g' : 'base'"/><text :x="L - 8" :y="t.y + 4" text-anchor="end">{{ t.v ? m(t.v) : '0' }}</text></template></g>
        <g v-for="(it, i) in shown" :key="it.week">
          <rect v-if="hv === i" :x="sx(i) + 2" :y="T - 6" :width="slot - 4" :height="plotH + 6" rx="6" class="oc-hl"/>
          <template v-if="it.has">
            <path v-if="it.rec" :d="bar(gx(i, 0), y(it.rec), bw)" fill="url(#ocRec)"/>
            <path v-if="it.appr" :d="bar(gx(i, 1), y(it.appr), bw, !it.self)" fill="url(#ocAppr)"/>
            <path v-if="it.self" :d="bar(gx(i, 1), y((it.appr || 0) + it.self), bw, true, y(it.appr || 0) - 2)" class="oc-self"/>
            <text v-if="it.rec && lab(i)" :x="gx(i, 0) + bw / 2" :y="y(it.rec) - 7" text-anchor="middle" class="oc-v">{{ m(it.rec) }}</text>
            <text v-if="it.sys && lab(i)" :x="gx(i, 1) + bw / 2" :y="y(it.sys) - 7" text-anchor="middle" class="oc-v sys">{{ m(it.sys) }}</text></template>
          <circle v-else :cx="sx(i) + slot / 2" :cy="T + plotH" r="3" class="oc-none"><title>{{ it.week }} 无数据</title></circle>
          <text v-if="slot >= 40 || (shown.length - 1 - i) % 2 === 0" :x="sx(i) + slot / 2" :y="H - 8" text-anchor="middle" :class="['oc-x', i === shown.length - 1 ? 'now' : '']">{{ i === shown.length - 1 ? '本周' : it.week.slice(5) }}</text>
          <rect :x="sx(i)" :y="0" :width="slot" :height="H" fill="transparent" @mouseenter="hv = i" @click="hv = i"/></g>
        <polyline v-if="base.length > 1" :points="base.map((p) => p.join(',')).join(' ')" class="oc-plan oc-base"/>
        <circle v-for="(p, i) in base" :key="'b' + i" :cx="p[0]" :cy="p[1]" r="3" class="oc-pt oc-base"/>
        <polyline v-if="plan.length > 1" :points="plan.map((p) => p.join(',')).join(' ')" class="oc-plan"/>
        <circle v-for="(p, i) in plan" :key="'p' + i" :cx="p[0]" :cy="p[1]" r="3.5" class="oc-pt"/></svg>
      <div v-if="hv >= 0 && shown[hv]" class="bc-tip" :style="tip"><b>{{ shown[hv].week }} 这一周</b>
        <template v-if="shown[hv].has"><div v-if="shown[hv].rec !== null"><span>周记录</span>{{ m(shown[hv].rec) }} {{ currency }}</div>
          <div v-if="shown[hv].sys !== null"><span>系统统计</span>{{ m(shown[hv].sys) }} {{ currency }}</div>
          <div v-if="split && shown[hv].sys !== null"><span>　其中核定 / 自报</span>{{ m(shown[hv].appr || 0) }} / {{ m(shown[hv].self || 0) }}</div>
          <div v-if="shown[hv].plan != null"><span>更新计划</span>{{ m(shown[hv].plan) }} {{ currency }}</div>
          <div v-if="shown[hv].base != null"><span>基准计划</span>{{ m(shown[hv].base) }} {{ currency }}</div></template>
        <div v-else><span>无数据</span>—</div></div></div></div>`,
  data: () => ({ hv: -1, w: 700, H: 300, L: 56, R: 12, T: 26 }),
  computed: {
    // 项目经理的接口不给自报/核定拆分（日志审核数据）：只写系统统计合计，不显示“核定 X / 自报 0”这种错误拆分（验收 I6）
    split() { return this.series.some((s) => "system_self" in s); },
    recWeeks() { return this.shown.filter((x) => x.rec !== null).length; },   // 合计写实际有周记录的周数，不按图上显示的周数（D4）
    rows() {
      return this.series.map((s) => {
        const rec = s.record_actual ?? null, sys = s.system ?? null, plan = s.planned ?? null;
        return { week: s.week, rec, sys, base: s.baseline ?? null, appr: s.system_approved ?? (sys !== null && s.system_self === undefined ? sys : null), self: s.system_self || 0, plan, has: rec !== null || sys !== null || plan !== null || s.baseline != null };
      });
    },
    shown() {
      const r = this.rows, first = r.findIndex((x) => x.has || x.plan || x.base);
      if (first < 0) return r.slice(-8);
      return r.slice(Math.max(0, Math.min(first - 1, r.length - 8)));
    },
    plotH() { return this.H - this.T - 28; },
    slot() { return Math.max(24, (this.w - this.L - this.R) / Math.max(1, this.shown.length)); },
    bw() { return Math.max(6, Math.min(34, this.slot * 0.3)); },
    max() {
      const m = Math.max(1, ...this.shown.map((x) => Math.max(x.rec || 0, x.sys || 0, x.plan || 0, x.base || 0)));
      const raw = m * 1.12 / 4, p = Math.pow(10, Math.floor(Math.log10(raw))), n = raw / p;
      return (n <= 1 ? 1 : n <= 1.5 ? 1.5 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 3 ? 3 : n <= 4 ? 4 : n <= 5 ? 5 : n <= 6 ? 6 : n <= 8 ? 8 : 10) * p * 4;   // 刻度取得更细，纵轴顶部不留大片空白
    },
    ticks() { return [0, 1, 2, 3, 4].map((k) => ({ v: this.max / 4 * k, y: this.y(this.max / 4 * k) })); },
    hasPlan() { return this.shown.some((x) => x.plan != null); },
    plan() { return this.shown.map((x, i) => (x.plan != null ? [this.sx(i) + this.slot / 2, this.y(x.plan)] : null)).filter(Boolean); },
    base() { return this.shown.map((x, i) => (x.base != null ? [this.sx(i) + this.slot / 2, this.y(x.base)] : null)).filter(Boolean); },
    sums() {
      const s = (k) => { const v = this.shown.filter((x) => x[k] !== null && x.has); return v.length ? v.reduce((a, x) => a + (x[k] || 0), 0) : null; };
      const sys = s("sys");
      return { rec: s("rec"), sys, appr: sys === null ? null : this.shown.reduce((a, x) => a + (x.sys !== null ? x.appr || 0 : 0), 0), self: sys === null ? null : this.shown.reduce((a, x) => a + (x.sys !== null ? x.self || 0 : 0), 0) };
    },
    // 环比仅比较同币种、同来源的相邻周。缺失值不补零，真实零额保留。
    trend() {
      for (const [k, src] of [["rec", "周记录"], ["sys", "系统统计"]]) {
        const i = this.shown.map((x) => x[k] !== null).lastIndexOf(true);
        if (i < 1 || !(this.shown[i - 1][k] > 0)) continue;
        const a = this.shown[i - 1][k], b = this.shown[i][k];
        return { week: this.shown[i].week.slice(5), d: b - a, pct: Math.round((b - a) / a * 100), src };
      }
      return null;
    },
    tip() { const cx = this.sx(this.hv) + this.slot / 2, flip = cx > this.w * 0.6; return flip ? { right: Math.max(0, this.w - cx + 12) + "px", top: "8px" } : { left: cx + 12 + "px", top: "8px" }; },
  },
  mounted() {
    const el = this.$refs.box, set = () => { if (el && el.clientWidth) this.w = el.clientWidth; this.fitH(); };
    set(); if (window.ResizeObserver) { this._ro = new ResizeObserver(set); this._ro.observe(el); }
    if (this.fit) { this._rs = () => { this._n = 0; this.fitH(); }; window.addEventListener("resize", this._rs); }
  },
  beforeUnmount() { if (this._ro) this._ro.disconnect(); if (this._rs) window.removeEventListener("resize", this._rs); },
  methods: {
    // fit（产值页一屏化）：电脑端图高随页面余量伸缩（140～340），让整页恰好一屏；手机固定 170。只改图高，不改数值。
    fitH() {
      if (!this.fit) return;
      if (window.innerWidth < 861) { this.H = 170; return; }
      if (typeof fitContentBottom !== "function" || (this._n = (this._n || 0) + 1) > 6) return;
      requestAnimationFrame(() => {
        const slack = Math.floor(window.innerHeight - (fitContentBottom() - window.scrollY) - 2);
        const h = Math.max(240, Math.min(420, this.H + slack));   // RJ 10-11：图至少 240 高，柱子更明显；页面允许略超一屏
        if (Math.abs(h - this.H) > 1) { this.H = h; this.$nextTick(() => this.fitH()); }
      });
    },
    m(v) { return v === null || v === undefined ? "—" : money(v, "").replace(/\.0(?=[万亿])/, ""); },
    sx(i) { return this.L + i * this.slot; },
    gx(i, k) { const gap = 3, total = this.bw * 2 + gap; return this.sx(i) + (this.slot - total) / 2 + k * (this.bw + gap); },
    y(v) { return this.T + this.plotH - (v / this.max) * this.plotH; },
    // 柱顶多时只标最高的和最近的，避免满屏数字
    lab(i) { const has = this.shown.map((x, j) => (x.has ? j : -1)).filter((j) => j >= 0); if (has.length <= 8) return true; const top = this.shown.reduce((b, x, j) => (Math.max(x.rec || 0, x.sys || 0) > Math.max(this.shown[b].rec || 0, this.shown[b].sys || 0) ? j : b), has[0]); return i === top || i === has[has.length - 1]; },
    bar(x, y, w, round = true, base) {
      const b = base === undefined ? this.T + this.plotH : base, r = round ? Math.min(5, w / 2, Math.max(0, b - y)) : 0;
      return `M${x},${b} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${b} Z`;
    },
  },
};

// 公司周报十项指标（23 号约定，RJ 10-10）：产值页（mode="page"）与周报（mode="report"）共用这一个组件、同一份数据（/api/output/overview 的 kpi10，
// 或 /api/reports/{id} 的 kpi10：已发布为发布时快照，草稿为实时查询）。名称照用户原名完整显示；缺数显示“—”并写明原因，不补零；
// 分组：上周履约 → 整体进度 → 年度与开累。项目整体完成百分比按产值口径（开累产值 ÷ 清单总产值），总体计划完成百分比来源未核实不计算。
const KPI10_IC = { last_baseline: "file", last_planned: "edit", last_actual: "check", last_diff: "calculator", pct: "target", plan_pct: "chart",
  gap: "sliders", year_plan: "calendar", year_actual: "database", cum: "trend" };
// 环形图（产值页三张卡共用）：rings 从外到内，pct 为 0–100（超出按满圈画，缺数只画底环），颜色用 CSS 变量
const K10Ring = {
  props: { rings: { type: Array, default: () => [] } },
  template: `<svg class="k10-ring" viewBox="0 0 120 120" aria-hidden="true"><g v-for="(r, i) in rings" :key="i">
    <circle cx="60" cy="60" :r="rad(i)" class="k10-ring-t" :stroke-width="sw"></circle>
    <circle v-if="r.pct != null && r.pct > 0" cx="60" cy="60" :r="rad(i)" fill="none" :stroke="r.color" :stroke-width="sw" stroke-linecap="round"
      :stroke-dasharray="arc(i, r.pct) + ' ' + 999" transform="rotate(-90 60 60)"></circle></g></svg>`,
  computed: { sw() { return this.rings.length > 1 ? 10 : 13; } },
  methods: {
    rad(i) { return 52 - this.sw / 2 - i * (this.sw + 4); },
    arc(i, p) { return (2 * Math.PI * this.rad(i)) * Math.max(0, Math.min(100, p)) / 100; },
  },
};
// 实心饼图（RJ 10-11）：slices = [{v, color}]，按数值占比画扇形；全为 0 或缺数只画浅色底圆
const K10Pie = {
  props: { slices: { type: Array, default: () => [] } },
  template: `<svg class="k10-pie" viewBox="0 0 120 120" aria-hidden="true"><circle cx="60" cy="60" r="56" class="k10-pie-bg"></circle>
    <path v-for="(a, i) in arcs" :key="i" :d="a.d" :fill="a.color" stroke="#fff" stroke-width="1.5"></path></svg>`,
  computed: {
    arcs() {
      const xs = this.slices.filter((x) => x.v > 0), tot = xs.reduce((s, x) => s + x.v, 0);
      if (!tot) return [];
      if (xs.length === 1) return [{ d: "M60 4 A56 56 0 1 1 59.99 4 Z", color: xs[0].color }];
      let a0 = -Math.PI / 2; const out = [];
      for (const x of xs) {
        const a1 = a0 + (x.v / tot) * Math.PI * 2, big = a1 - a0 > Math.PI ? 1 : 0;
        const p = (a) => (60 + 56 * Math.cos(a)).toFixed(2) + " " + (60 + 56 * Math.sin(a)).toFixed(2);
        out.push({ d: `M60 60 L${p(a0)} A56 56 0 ${big} 1 ${p(a1)} Z`, color: x.color }); a0 = a1;
      }
      return out;
    },
  },
};
const Kpi10 = {
  components: { K10Ring, K10Pie },
  props: { d: { type: Object, required: true }, mode: { type: String, default: "page" } },
  template: `<div v-if="d.kind === 'none'" class="zb-empty k10-none">{{ d.note }}</div>
  <div v-else-if="mode === 'report'" class="k10r">
    <div class="k10r-meta"><span>所属周 <b>{{ span }}</b></span><span>金额单位 <b>{{ d.unit }}</b></span>
      <span :class="['k10-tag', d.kind]">{{ d.kind === 'snapshot' ? '发布时快照' : '实时查询 · 发布时冻结' }}</span></div>
    <template v-for="(g, gi) in groups" :key="g.name"><div class="k10r-h">{{ '一二三'[gi] }}、{{ g.name }}</div>
      <div :class="['k10r-row', 'n' + g.items.length]"><div v-for="x in g.items" :key="x.key" class="k10r-c"><span class="k10-ic"><ic :n="ic(x.key)"></ic></span>
        <div class="k10r-b"><small>{{ x.label }}</small><div class="k10-v" :class="tone(x)">{{ val(x) }}<em v-if="x.value != null">{{ x.unit === '个百分点' ? '%' : x.unit }}</em></div>
          <i v-if="x.value == null">{{ x.why }}</i><i v-else-if="x.key === 'last_diff'">完成产值 − 更新计划</i></div></div></div></template>
    <div class="k10r-foot">{{ d.basis }} 来源版本 {{ d.source.version }} · 数据截至 {{ d.source.data_date || '—' }}<template v-if="d.kind === 'snapshot'"> · 冻结于 {{ fmtDT(d.at) }}</template></div></div>
  <div v-else class="k10 k10c k10d k10p">
    <section class="zb-card k10-last"><div class="zb-ch"><ic n="database"></ic><h2>上周产值</h2><span class="zb-src">{{ span }}</span></div>
      <div class="k10p-top k10-compare"><div class="k10-bars" aria-hidden="true">
        <div v-for="b in bars" :key="b.key"><span>{{b.name}}</span>
          <div><i v-if="b.v>0" :class="b.key" :style="{width:b.w+'%'}"></i><span v-if="b.v==null">—</span></div>
        </div>
      </div><div class="k10p-big"><b>{{ lastPct == null ? '—' : fmtP(lastPct) }}</b><small>完成 / 更新计划</small></div></div>
      <div class="k10p-l">
        <div class="k10p-i" v-for="b in bars" :key="b.key"><i :class="['dot', b.key]"></i><span class="k10p-n" :title="by[b.k] ? by[b.k].label : b.name">{{ by[b.k] ? by[b.k].label : b.name }}</span><b :class="{ na: b.v == null }">{{ b.v == null ? '—' : fmt(b.v) }}</b></div>
        <div class="k10p-i sum" v-for="x in g('上周产值').filter((y) => y.key === 'last_diff')" :key="x.key"><span class="k10p-n">{{ x.label }}<help-tip v-if="x.note" :text="x.note"></help-tip></span><b :class="tone(x)">{{ val(x) }}</b></div></div></section>
    <section class="zb-card k10-prog"><div class="zb-ch"><ic n="target"></ic><h2>项目整体进度</h2><span class="grow"></span><span class="tiny muted">按产值口径</span></div>
      <div class="k10p-top"><k10-pie :slices="progSlices"></k10-pie><div class="k10p-big"><b>{{ progAct == null ? '—' : fmtP(progAct) }}</b><small>实际完成</small></div></div>
      <div class="k10p-l">
        <div class="k10p-i" v-for="(x, i) in g('整体进度').slice(0, 2)" :key="x.key"><i :class="['dot', i ? 'plan' : 'act']"></i><span class="k10p-n" :title="x.label">{{ x.label }}<help-tip v-if="x.note" :text="x.note"></help-tip></span><b :class="{ na: x.value == null }">{{ x.value == null ? '—' : x.value + '%' }}</b></div>
        <div class="k10p-i sum" v-for="x in g('整体进度').slice(2)" :key="x.key"><span class="k10p-n" :title="x.label">{{ x.label }}<help-tip v-if="x.note" :text="x.note"></help-tip></span><b :class="tone(x)">{{ val(x) }}<em v-if="x.value != null">{{ x.unit === '个百分点' ? '%' : x.unit }}</em></b></div></div></section>
    <section class="zb-card k10-year"><div class="zb-ch"><ic n="calendar"></ic><h2>年度与开累</h2><span class="zb-src">{{ d.year }} 年</span></div>
      <div class="k10p-top"><k10-pie :slices="yearSlices"></k10-pie><div class="k10p-big"><b>{{ d.year_pct == null ? '—' : fmtP(d.year_pct) }}</b><small>年度完成率</small></div></div>
      <div class="k10p-l">
        <div class="k10p-i" v-for="(x, i) in g('年度与开累').slice(0, 2)" :key="x.key"><i :class="['dot', i ? 'year' : 'track']"></i><span class="k10p-n" :title="x.label">{{ x.label }}</span><b :class="{ na: x.value == null }">{{ val(x) }}</b></div>
        <div class="k10p-i sum" v-for="x in g('年度与开累').slice(2)" :key="x.key"><span class="k10p-n" :title="(d.cum_src || '') + ' · 截至 ' + (d.source.data_date || '—')">{{ x.label }}<small>截至 {{ d.source.data_date || '—' }}</small></span><b :class="['big', { na: x.value == null }]">{{ val(x) }}</b></div></div></section>
    <slot name="source"></slot></div>`,
  computed: {
    span() { const p = this.d.period || {}; return p.start ? p.start.slice(5) + "～" + (p.end || "").slice(5) : "—"; },
    by() { return Object.fromEntries((this.d.items || []).map((x) => [x.key, x])); },
    groups() { const out = []; for (const x of this.d.items || []) { let gr = out.find((y) => y.name === x.group); if (!gr) out.push(gr = { name: x.group, items: [] }); gr.items.push(x); } return out; },
    lastPct() { const a = this.by.last_actual, p = this.by.last_planned; return a && p && a.value != null && p.value ? Math.round(a.value / p.value * 1000) / 10 : null; },
    progAct() { return this.by.pct ? this.by.pct.value : null; },
    progPlan() { return this.by.plan_pct ? this.by.plan_pct.value : null; },
    // 上周三项用同一尺度比较，避免超计划完成时被饼图截成满圆；未给出分母时不画完成率。
    progSlices() { const a = this.progAct, p = this.progPlan; if (a == null) return [];
      return [{ v: a, color: "var(--k-act)" }, { v: p != null ? Math.max(0, p - a) : 0, color: "var(--k-plan)" }, { v: Math.max(0, 100 - Math.max(a, p || 0)), color: "var(--k-track)" }]; },
    yearSlices() { const it = this.g("年度与开累"), plan = it[0] && it[0].value, done = it[1] && it[1].value; if (done == null || !(plan > 0)) return [];
      return [{ v: done, color: "var(--k-year)" }, { v: Math.max(0, (plan || 0) - done), color: "var(--k-track)" }]; },
    bars() {
      const rows = [["base", "基准计划", "last_baseline"], ["plan", "更新计划", "last_planned"], ["act", "实际完成", "last_actual"]].map(([key, name, k]) => ({ key, name, k, v: this.by[k] ? this.by[k].value : null }));
      const max = Math.max(0, ...rows.map((r) => r.v || 0));
      return rows.map((r) => ({ ...r, w: r.v == null || !max ? 0 : Math.max(0, r.v / max * 100) }));
    },
  },
  methods: {
    fmtDT,
    g(name) { return (this.d.items || []).filter((x) => x.group === name); },
    ic(k) { return KPI10_IC[k] || "chart"; },
    fmt(v) { return (+v).toLocaleString("zh-CN", { maximumFractionDigits: 2 }); },
    val(x) {
      if (x.value == null) return "—";
      if (x.key === "last_diff" || x.key === "gap") return (x.value > 0 ? "+" : x.value < 0 ? "−" : "") + this.fmt(Math.abs(x.value));
      return this.fmt(x.value);
    },
    tone(x) { return x.value == null ? "na" : (x.key === "last_diff" || x.key === "gap") && x.value ? (x.value > 0 ? "up" : "down") : ""; },
    fmtP(v) { return (Math.round(v * 10) / 10) + "%"; },
    clamp(v) { return v == null ? 0 : Math.max(0, Math.min(100, v)); },
  },
};

// 计划参数录入（工程主管、管理员；output_ops）：合同额只作参考，清单总产值是项目整体完成百分比的分母，年度计划产值。项目经理只读，不出现。
const OutputPlanForm = {
  props: { r: { type: Object, required: true } },
  emits: ["saved", "close"],
  template: `<work-edit title="录入计划参数" :subtitle="'金额单位为 '+(cur||'原币')+'，请填写完整金额'" :busy="busy" :error="problem" :ready="changed"  :dirty-state="edited" @changed="problem=''" @save="save" @close="$emit('close')">
    <div class="field" v-for="item in fields" :key="item.key">
      <label class="f">{{item.label}}</label>
      <input class="in" type="number" inputmode="decimal" min="0" step="any" v-model="f[item.key]" placeholder="未录入">
      <div class="edit-value" v-if="f[item.key]!=='' && Number.isFinite(+f[item.key]) && +f[item.key]>=0">{{moneyText(f[item.key])}} {{cur}}</div>
      <small class="edit-sub" v-if="item.hint">{{item.hint}}</small>
      <small class="edit-sub" v-if="original[item.key]!=='' && f[item.key]===''">{{item.key==='boq'?'留空时仍沿用':'保存后会清空原金额'}} {{moneyText(original[item.key])}} {{cur}}</small>
    </div>
    <p class="edit-sub">每周基准和更新产值计划随周产值记录导入。</p>
    <template #actions><button type="button" class="btn ghost" :disabled="!edited||busy" @click="f={...original};problem=''">还原</button></template>
  </work-edit>`,
  data() { const c = this.r.cumulative; const original={contract:c.contract??"",boq:c.boq_total??"",year:this.r.year.plan??""};return {busy:false,problem:"",original,f:{...original}}; },
  computed: {
    fields(){return [{key:"contract",label:"合同额",hint:"仅作参考"},{key:"boq",label:"清单总产值",hint:"用于计算项目整体完成比例"},{key:"year",label:this.r.year.year+" 年度计划产值"}];},
    cur(){return this.r.currency||"";},
    edited(){return Object.keys(this.f).some(k=>String(this.f[k])!==String(this.original[k]));},
    changed(){return Object.keys(this.f).some(k=>!(k==="boq" && this.f[k]==="") && String(this.f[k])!==String(this.original[k]));}
  },
  methods: {
    moneyText(x){return Number(x).toLocaleString("zh-CN",{maximumFractionDigits:12});},
    async save() {
      if(this.busy||!this.changed)return;
      for(const {key,label} of this.fields){
        const v=this.f[key];
        if(v!=="" && (!Number.isFinite(Number(v)) || (key==="year"?+v<0:+v<=0))){
          this.problem=label+(key==="year"?"不能为负":"须大于 0");return;
        }
      }
      this.busy = true;
      const n = (v) => (v === "" || v === null ? null : Number(v));
      try {
        await PUT("/api/output/plan", { contract_amount: n(this.f.contract), boq_total: n(this.f.boq), year: this.r.year.year, year_plan: n(this.f.year) });
        toast("已保存"); this.$emit("saved");
      } catch (e) { this.problem=e.message; } finally { this.busy = false; }
    },
  },
};

// 进度与产值 · 产值页（设计包 21）：十项指标为主体，下方是真实多期趋势与来源详情。一屏化（10-10）：十项指标收成三张卡一行，周图高度随余量伸缩，
// 数据接入（导入、映射表）与录入计划参数进抽屉，AI 分析截两行、全文在抽屉；只改排布，口径与数值不变。项目经理只读（RJ 10-10）：导入、匹配、确认、录入计划、分析按钮
// 只给 output_ops（工程主管、管理员），后端同样拒绝。
const OutputPage = {
  components: { BarChart, OutputChart, Kpi10, OutputPlanForm },
  template: `<div v-if="o" class="op-page">
  <page-head page="output" title="产值"></page-head>
  <div class="op-bar"><b>公司周报报送口径</b><span class="op-per">{{ o.kpi10.fallback ? "最近已报送周" : "上周" }} {{ per }}</span><span class="tiny muted op-fb" v-if="o.kpi10.fallback" :title="o.kpi10.fallback.note">（{{ o.kpi10.fallback.note }}）</span><span class="chip blue" v-if="sim" title="仿真项目数据，只用于演示，不作成效或试点数据">仿真演示</span>
    <span class="tiny muted">金额单位：{{ o.kpi10.unit }} · 内部统计，不等于业主计量认证</span><span class="grow"></span>
    <div class="zb-btns" v-if="can('output_ops')"><button class="btn ghost sm" @click="showMaps = true">数据接入</button><button class="btn ghost sm" @click="edit = true">录入计划参数</button>
      <button class="btn ai sm" :disabled="abusy" @click="analyze">{{ abusy ? '分析中' : 'AI 产值分析' }}</button></div></div>
  <empty-state v-if="!o.maps_confirmed && can('output_ops')" :reason="mapReason" :action="mapAction"></empty-state>
  <kpi10 :d="o.kpi10" mode="page"></kpi10>
  <div class="small muted" v-if="calc">截至 {{o.kpi10.source.data_date || '—'}} · 开累产值 {{amount(calc.actual, o.kpi10.currency)}} ÷ 清单总产值 {{amount(calc.total, calc.boq_currency)}} = {{calc.pct == null ? '—' : calc.pct+'%'}}<span v-if="calc.why"> · {{calc.why}}</span></div>
  <div :class="['op-low', {solo: !o.analysis}]">
    <section class="zb-card oc-card" id="output-trend"><div class="zb-ch"><ic n="chart"></ic><h2>每周产值</h2><span class="zb-src">近 16 周内有数据的周</span>
        <help-tip :text="split ? '优先取周记录，缺失时按日志工程量统计。按日志统计的产值分两层：自报＝分包提交、待港湾审核；核定＝港湾已审核；合计为两者之和，被退回的不计入。' : '优先取周记录，缺失时按日志工程量统计。周记录为报送值；系统统计按日志工程量 × 清单单价测算（内部统计，非计量认证）。'"></help-tip></div>
      <label v-if="chartCurrencies.length>1" class="small">各币种分别显示，不合计
        <select class="in" style="width:auto" aria-label="周图币种" :value="chartCode" @change="chartChoice=$event.target.value"><option v-for="code in chartCurrencies" :key="code" :value="code">{{code || '币种未注明'}}</option></select></label>
      <output-chart :key="chartCode" :series="chartRows" :currency="chartCode || '币种未注明'" :fit="true"></output-chart>
      <div class="tiny op-split" v-if="split && last.src === '系统统计' && (last.self || last.approved)">上周系统统计：<trust-split :self="last.self" :approved="last.approved" :self-ids="last.selfIds" :approved-ids="last.approvedIds" :fmt="(v) => money(v, '')"></trust-split></div></section>
    <div class="op-side" v-if="o.analysis">
      <section class="zb-card op-ana" v-if="o.analysis"><div class="zb-ch"><ic n="sparkles"></ic><h2>产值分析</h2><span class="zb-src">{{ o.analysis.period_label ? o.analysis.period_label + ' · ' : '' }}{{ fmtDT(o.analysis.at) }}</span></div>
        <zb-clamp :text="o.analysis.summary" :lines="2" title="产值分析"><template #full><b>{{ o.analysis.summary }}</b>
          <div class="tiny muted" v-if="o.analysis.note">{{ o.analysis.note }}</div>
          <div class="small mt" v-if="o.analysis.drivers.length">主要作业：{{ o.analysis.drivers.join('；') }}</div>
          <div class="small" v-for="(a, i) in o.analysis.actions" :key="i">建议{{ i + 1 }}：{{ a }}</div></template></zb-clamp></section></div></div>
  <output-plan-form v-if="edit && can('output_ops')" :r="o.report" @saved="edit=false;load()" @close="edit=false"></output-plan-form>
  <zb-drawer v-if="showMaps && can('output_ops')" title="数据接入" :wide="true" @close="showMaps = false">
    <div id="output-maps">
      <div class="om-tools">
        <button class="btn" id="output-boq" :disabled="mbusy" @click="$refs.boq.click()">导入工程量清单</button>
        <input ref="boq" type="file" accept=".xlsx" hidden @change="imp('boq', $event)">
        <button class="btn" :disabled="mbusy" @click="$refs.records.click()">导入周产值记录</button>
        <input ref="records" type="file" accept=".xlsx" hidden @change="imp('records', $event)">
        <button class="btn ai" :disabled="mbusy" @click="suggest">AI 匹配清单</button>
      </div>
      <div class="tiny muted mt">内部产值 = 工程量 × 映射系数 × 单价。仅统计已确认映射，不用于计量认证或结算。</div>
      <div v-if="maps.length" class="om-filter">
        <input type="search" class="in" v-model.trim="keyword" aria-label="查找清单映射" placeholder="作业名、清单号或子目">
        <select v-model="mapStatus" class="in" aria-label="映射状态"><option value="">全部状态</option><option value="suggested">待确认</option><option value="confirmed">已确认</option><option value="rejected">已否决</option></select>
        <div class="row"><span class="small" role="status">匹配 {{ filteredMaps.length }} / {{ maps.length }} 条</span><span class="grow"></span>
          <button class="btn sm ghost" v-if="mapStatus || keyword" @click="mapStatus=keyword=''">清除筛选</button>
          <button class="btn primary sm" v-if="suggested.length" :disabled="mbusy || mapStale" @click="changeMaps(suggested,'confirmed',true)">确认所筛 {{ suggested.length }} 条</button>
        </div>
      </div>
      <div v-else class="empty">清单 {{ o.boq_items }} 项。{{o.boq_items ? '还没有映射，请先匹配作业。' : '请先导入工程量清单。'}}</div>
      <div v-if="maps.length && !filteredMaps.length" class="empty">没有符合条件的映射，试试其他清单号或状态。</div>
      <zb-paged v-if="filteredMaps.length" :key="mapStatus+'|'+keyword" :items="filteredMaps" :size="10" :m-size="5" unit="条映射" tag="table" cls="t op-maps" :fit="false">
        <template #head><thead><tr><th>P6 作业</th><th>清单子目</th><th>单价 / 单位</th><th>AI 理由</th><th>状态</th><th>操作</th></tr></thead></template>
        <template #default="{ item: m }"><tr :key="m.id">
          <td><b><act-name :c="m.activity_code" :n="m.activity_name" :s="m.activity_short"></act-name></b></td>
          <td><span>{{m.boq_code}}</span> {{ m.boq_name }}</td>
          <td>{{ fmtN(m.unit_price, 2) }} {{m.currency || '币种未注明'}} / {{ m.unit || '—' }} · 系数 {{ m.factor }}</td>
          <td class="tiny muted" v-if="m.reason">AI 理由 · {{ m.reason }}</td><td v-else class="tiny muted">未提供理由</td>
          <td><span :class="['chip', m.status === 'confirmed' ? 'green' : m.status === 'rejected' ? 'red' : 'orange']">{{ {confirmed:'已确认', suggested:'待确认', rejected:'已否决'}[m.status] }}</span></td>
          <td><button class="btn sm" :disabled="mbusy || mapStale" v-if="m.status !== 'confirmed'" @click="changeMaps([m],'confirmed')">{{ m.status==='rejected' ? '重新确认' : '确认' }}</button>
            <button class="btn ghost sm" :disabled="mbusy || mapStale" v-if="m.status !== 'rejected'" @click="changeMaps([m],'rejected')">否决</button></td>
        </tr></template>
      </zb-paged>
    </div>
    <template #foot><span class="om-note small" :class="{bad:mapError}" :role="mapError?'alert':'status'">{{ mbusy || mapError || mapInfo || ('已确认 '+o.maps_confirmed+' 条 · 待确认 '+o.maps_suggested+' 条') }}</span>
      <button v-if="mapError && !mapStale && !mbusy" class="btn sm ghost" @click="mapError=''">知道了</button>
      <button v-if="mapStale" class="btn sm" :disabled="mbusy" @click="reloadMaps">刷新数据</button></template>
  </zb-drawer>
  <ai-note page="output"></ai-note></div>
  <load-state v-else loading :error="err" @retry="load"></load-state>`,
  data: () => ({ o: null, chartChoice: null, maps: [], abusy: false, mbusy: false, err: "", edit: false, showMaps: false, keyword: "", mapStatus: "", mapError: "", mapInfo: "", mapStale: false }),
  computed: {
    calc() { return this.o.kpi10.calculation; },
    chartCurrencies() {
      const rows=this.o.series.filter(w=>[w.system,w.record_actual,w.planned,w.baseline].some(x=>x!=null));
      return [...new Set(rows.map(w=>w.currency || ""))];
    },
    chartCode() {
      const codes=this.chartCurrencies;
      if(codes.includes(this.chartChoice))return this.chartChoice;
      return codes.includes(this.o.currency)?this.o.currency:codes[codes.length-1] || "";
    },
    chartRows() { return this.o.series.map(w=>(w.currency || "")===this.chartCode ? w : {week:w.week}); },
    projName() { return store.me && store.me.project ? store.me.project.name : ""; },
    sim() { return typeof isSim === "function" && isSim(); },
    split() { return this.o.series.some((w) => "system_self" in w); },
    pm() { return store.me.user.role === "manager"; },   // 项目经理不看“数据来源与口径”卡（RJ 10-11），每周产值图占满一行   // 项目经理的接口不给自报/核定拆分
    per() { const p = this.o.kpi10.period || {}; return p.start ? p.start.slice(5) + "～" + (p.end || "").slice(5) : "—"; },
    // 没有已确认的清单映射时，产值算不出来：按真实进度给出下一步（导入清单 → AI 匹配 → 确认）
    mapReason() {
      const pend = this.o.maps_suggested;
      if (pend) return `有 ${pend} 条 AI 建议的清单映射等你确认，确认后才能算产值。`;
      return this.o.boq_items ? "还没有 P6 作业与清单子目的映射，产值暂时算不出来。" : "还没有导入工程量清单，产值暂时算不出来。";
    },
    mapAction() {
      if (this.o.maps_suggested) return { label: "确认清单映射", fn: () => { this.keyword=this.mapStatus=""; this.showMaps = true; } };
      return this.o.boq_items ? { label: "AI 匹配清单", fn: this.suggest } : { label: "导入工程量清单", fn: () => { this.showMaps = true; } };
    },
    last() {
      const w = this.chartRows[this.chartRows.length - 2] || {};
      return { value: w.record_actual ?? w.system, src: w.record_actual !== null && w.record_actual !== undefined ? "周记录" : "系统统计",
               self: w.system_self, approved: w.system_approved, selfIds: w.log_ids_self || [], approvedIds: w.log_ids_approved || [] };
    },
    filteredMaps(){
      const k=this.keyword.toLowerCase();
      return this.maps.filter(m=>(!this.mapStatus||m.status===this.mapStatus) &&
        (!k || [m.boq_code,m.boq_name,m.activity_code,m.activity_name,m.activity_short].join(" ").toLowerCase().includes(k)));
    },
    suggested() { return this.filteredMaps.filter((m) => m.status === "suggested"); },
  },
  mounted() { this.load(); },
  methods: {
    can, money, fmtN, fmtDT,
    amount(n,code) { return n == null ? "—" : Number(n).toLocaleString("zh-CN",{maximumFractionDigits: 2})+" "+(code || "币种未注明"); },
    async load() {
      this.err = "";
      try {
        const [o,maps]=await Promise.all([GET("/api/output/overview"),GET("/api/output/maps")]);
        this.o=o;this.maps=maps;this.mapStale=false;
        return true;
      }catch(e){
        if(!this.o)this.err=e.message;
        else {this.mapStale=true; this.mapError="刷新失败，仍显示上次数据。"+e.message; if(!this.showMaps)toast(this.mapError,true);}
        return false;
      }
    },
    async reloadMaps(){
      this.mbusy="正在刷新…";this.mapError="";
      try{await this.load()}finally{this.mbusy=false}
    },
    async mapJob(label,fn,inDialog=false){
      if(this.mbusy)return;
      this.mbusy=label;this.mapError=this.mapInfo="";
      try{
        this.mapInfo=await fn();
        if(await this.load())toast(this.mapInfo);
        else this.mapError=this.mapInfo+"。"+this.mapError;
      }catch(e){this.mapError=e.message;if(e.status===409)this.mapStale=true;if(inDialog)throw e;}
      finally{this.mbusy=false}
    },
    async imp(kind, ev) {
      const f=ev.target.files[0];ev.target.value="";if(!f)return;
      const fd=new FormData();fd.append("file",f);
      await this.mapJob("正在导入 "+f.name,async()=>{
        const r=await POST(`/api/output/${kind}`,fd);
        this.keyword=this.mapStatus="";
        return "已导入 "+(r.items??r.rows)+" 条 · "+f.name+(r.review?" · 清单已变化，"+r.review+" 条映射待重新确认":"");
      });
    },
    async suggest(){
      await this.mapJob("正在匹配清单…",async()=>{
        const r=await POST("/api/output/map/suggest");
        if(r.suggested){this.keyword="";this.mapStatus="suggested"}
        return "AI 建议 "+r.suggested+" 条映射";
      });
    },
    changeMaps(rows,status,bulk=false){
      const m=rows[0],ids=rows.map(m=>m.id),reject=status==="rejected";
      const subject=bulk ? "本次筛选中的 "+ids.length+" 条待确认映射（含其他页）" : m.boq_code+" · "+m.boq_name+" ← "+m.activity_code;
      const ok=reject?"确认否决":bulk?"确认这 "+ids.length+" 条":"确认映射";
      decideAt({title:reject?"否决这条映射？":"将映射计入内部产值？",subject,ok,confirmOnly:true,
        help:reject?"这条映射将不参与内部产值统计。可在已否决列表中重新确认。":"请核对作业、清单子目和单价。确认后将参与内部产值统计。",
        save:()=>this.mapJob("正在更新映射…",async()=>{
          const versions=Object.fromEntries(rows.map(row=>[row.id,row.version]));
          const r=await POST("/api/output/maps",{ids,status,versions});
          if(r.updated!==ids.length)return "已更新 "+r.updated+" / "+ids.length+" 条，请核对剩余记录";
          return (reject?"已否决 ":"已确认 ")+(bulk?ids.length+" 条映射":m.boq_code);
        },true)
      });
    },
    async analyze() { this.abusy = true; try { await POST("/api/output/analyze"); this.load(); } catch (e) { toast(e.message, true); } finally { this.abusy = false; } },
  },
};

// 智能体按“替谁做什么”分组展示（只分组，数字全部取自 /api/agents，不改统计口径）
const AGENT_GROUPS = [
  { name: "现场记录与资料", does: "把口述和照片整理成日志，审核数据质量，归集验收资料与材料票据，让人只确认有问题的部分。", keys: ["scribe", "dq", "records", "material"] },
  { name: "安全与质量", does: "盯照片里的隐患、工序的质控点和开工放行条件，发现问题就提醒并跟踪整改。", keys: ["safety", "quality", "gate"] },
  { name: "进度与产值", does: "判断进度风险、给出赶工方案，建立清单映射并核算产值，数字由系统统计复算。", keys: ["progress", "output"],
    without: { output: { name: "进度", does: "判断进度风险、给出赶工方案，数字由系统统计复算。" } } },
  { name: "简报与报表", does: "把各智能体的结果汇成每日简报、周报月报，并沉淀部位档案与索赔证据。", keys: ["brief", "report", "archivist"] },
  { name: "协同与问答", does: "回答有出处的提问，把一句话指令转成派单，按链条催办，并在现场圈里点评和接力。", keys: ["analyst", "dispatch", "chaser", "circle"] },
];

/// 智能体中心（10-10 改版：每组一张 zb-card，组内是智能体小卡；徽标统一中港蓝；采纳数写明是人员处置计数与样本数，样本不足显示“—（样本不足）”）
const AgentsCenter = {
  props: ["compact"],
  // 10-10 一屏化：各分组放进一个面板（电脑端面板内滚动，分组标题吸顶）；卡片职责 2 行；手机每个智能体一行，点开在抽屉里看职责、输入输出与人员反馈并可提问。
  template: `<div v-if="d" class="ra-agents">
  <div class="zb-card ra-pen" v-if="penEmpty"><div class="ra-pen-one"><ic n="chart"></ic><b>AI 渗透率</b><span>{{ penNote }}</span></div></div>
  <section class="zb-card" v-else><div class="zb-ch"><ic n="chart"></ic><h2>AI 渗透率</h2><span class="grow"></span><span class="zb-src">运营统计 · 含未核验记录，不作成效</span></div>
    <div class="zb-body"><div class="ra-pen-g"><div v-for="(v, k) in d.penetration" :key="k" class="ra-pen-i"><b>{{ v.rate === null || v.rate === undefined ? '—' : pct(v.rate) }}</b>
      <span>{{ k }}<template v-if="v.note">（{{ v.note }}）</template><template v-else>（{{ v.ai }}/{{ v.n }}）</template></span></div></div>
    <details class="tiny muted mt"><summary>口径说明</summary>{{ d.definition }}</details></div></section>
  <section class="zb-card ra-ag-box"><div class="ra-ag-scroll" v-fit="220">
  <div class="ra-ag-sec" v-for="g in groups" :key="g.name"><div class="zb-ch ra-ag-gh"><ic :n="GROUP_IC[g.name] || 'bot'"></ic><h2>{{ g.name }}</h2><span class="zb-n">{{ g.active.length }}</span><span class="ra-does" :title="g.does">{{ g.does }}</span></div>
  <div class="ra-ag-grid"><div :class="['ra-ag', {askable: askable(a)}]" v-for="a in g.active" :key="a.key"
      @click="pick(a)" :title="askable(a) ? '点开向' + a.name + '提问' : null">
    <div class="ra-ag-h"><span class="ra-ag-ic"><ic :n="a.icon"></ic></span><b>{{ a.name }}</b><span class="grow"></span><button class="zb-chip ra-ask" v-if="askable(a)" @click.stop="ask(a)"><ic n="message"></ic>提问</button></div>
    <div class="ra-ag-d" :title="a.duty">{{ a.duty }}</div>
    <div class="ra-ag-io" :title="'输入：' + a.inputs + '；输出：' + a.outputs">输入：{{ a.inputs }}<br>输出：{{ a.outputs }}</div>
    <div class="ra-ag-f"><span :title="a.last ? '最近运行 ' + fmtDT(a.last) : ''">近 7 天 {{ a.runs_7d }} 次</span>
      <span class="chip orange" v-if="a.findings.open">待处理 {{ a.findings.open }}</span><span class="chip" v-if="a.findings.resolved">闭环 {{ a.findings.resolved }}</span></div>
    <div class="ra-ag-fb" v-if="a.feedback" title="采纳=人确认并处置闭环（预警为确认属实）；驳回=人标记误报或忽略并写原因。只统计人已处置的事项，是人员反馈计数，不是准确率。">
      <span>运营反馈 {{ a.feedback.decided }} 件：采纳 {{ a.feedback.adopted }} · 驳回 {{ a.feedback.rejected }}</span>
      <span class="ra-rate" v-if="a.feedback.rate !== null">运营采纳率 {{ pct(a.feedback.rate) }}（{{ a.feedback.adopted }}/{{ a.feedback.decided }}）</span><span class="ra-rate muted" v-else>运营采纳率 —（样本不足）</span></div>
    <div class="ra-ag-rs" v-if="a.feedback && a.feedback.reasons.length"><span class="muted">驳回原因（人填写）：</span><span class="reason" v-for="r in a.feedback.reasons" :key="r.text">{{ r.text }} ×{{ r.n }}</span></div>
    </div></div></div>
  <details class="ra-idle" v-if="idle.length"><summary class="zb-ch ra-ag-gh"><ic n="clock"></ic><h2>尚未运行的智能体</h2><span class="zb-n">{{ idle.length }}</span><span class="grow"></span><span class="zb-link">展开</span></summary>
    <div class="ra-ag-grid"><div :class="['ra-ag', 'idle', {askable: askable(a)}]" v-for="a in idle" :key="a.key" @click="pick(a)"><div class="ra-ag-h"><span class="ra-ag-ic"><ic :n="a.icon"></ic></span><b>{{ a.name }}</b><span class="grow"></span><button class="zb-chip ra-ask" v-if="askable(a)" @click.stop="ask(a)"><ic n="message"></ic>提问</button></div>
      <div class="ra-ag-d">{{ a.duty }}</div><div class="ra-ag-f"><span>所属：{{ a.group }}</span></div></div></div></details></div></section>
  <zb-drawer v-if="cur" :title="cur.name" @close="cur = null"><div class="ra-ag-dw">
    <p class="zb-read">{{ cur.duty }}</p>
    <div class="small"><b>输入</b>：{{ cur.inputs || '—' }}</div><div class="small"><b>输出</b>：{{ cur.outputs || '—' }}</div>
    <div class="small muted">近 7 天 {{ cur.runs_7d || 0 }} 次<template v-if="cur.last"> · 最近运行 {{ fmtDT(cur.last) }}</template><template v-if="cur.group"> · 所属：{{ cur.group }}</template></div>
    <div v-if="cur.findings && (cur.findings.open || cur.findings.resolved)"><span class="chip orange" v-if="cur.findings.open">待处理 {{ cur.findings.open }}</span> <span class="chip" v-if="cur.findings.resolved">闭环 {{ cur.findings.resolved }}</span></div>
    <div class="ra-ag-fb" v-if="cur.feedback"><span>运营反馈 {{ cur.feedback.decided }} 件：采纳 {{ cur.feedback.adopted }} · 驳回 {{ cur.feedback.rejected }}</span>
      <span class="ra-rate" v-if="cur.feedback.rate !== null">运营采纳率 {{ pct(cur.feedback.rate) }}（{{ cur.feedback.adopted }}/{{ cur.feedback.decided }}）</span><span class="ra-rate muted" v-else>运营采纳率 —（样本不足）</span>
      <span class="tiny muted">只统计人已处置的事项，是人员反馈计数，不是准确率。</span></div>
    <div class="ra-ag-rs" v-if="cur.feedback && cur.feedback.reasons.length"><span class="muted">驳回原因（人填写）：</span><span class="reason" v-for="r in cur.feedback.reasons" :key="r.text">{{ r.text }} ×{{ r.n }}</span></div></div>
    <template #foot v-if="askable(cur)"><button class="btn primary" @click="ask(cur)"><ic n="message"></ic>向{{ cur.name }}提问</button></template></zb-drawer>
  </div><load-state v-else loading :error="err" @retry="load"></load-state>`,
  data: () => ({ d: null, err: null, cur: null, GROUP_IC: { "现场记录与资料": "edit", "安全与质量": "shield", "进度与产值": "trend", "进度": "trend", "简报与报表": "file", "协同与问答": "message", "其他": "bot" } }),
  computed: {
    // 渗透率各项都没有数（如仿真项目一律不计）时，整张卡收成一行，不铺满屏的“—”
    penEmpty() { return Object.values(this.d.penetration || {}).every((v) => v.rate === null || v.rate === undefined); },
    penNote() { const n = Object.values(this.d.penetration || {}).map((v) => v.note).find(Boolean); return n || "还没有可统计的记录"; },
    allGroups() {
      const by = Object.fromEntries(this.d.agents.map((a) => [a.key, a])), used = new Set();
      const gs = AGENT_GROUPS.map((g) => {
        const alt = Object.entries(g.without || {}).find(([k]) => !by[k]);   // 接口按岗位剔除了某 Agent（如项目经理不看产值）时换用对应的分组名
        return { name: alt ? alt[1].name : g.name, does: alt ? alt[1].does : g.does, list: g.keys.map((k) => { used.add(k); return by[k]; }).filter(Boolean) };
      });
      const rest = this.d.agents.filter((a) => !used.has(a.key));
      if (rest.length) gs.push({ name: "其他", does: "尚未归入上述分组的智能体。", list: rest });
      return gs.filter((g) => g.list.length).map((g) => ({ ...g, active: g.list.filter((a) => a.runs > 0), idle: g.list.filter((a) => !a.runs) }));
    },
    // 主区只平铺运行过的智能体；从未运行（调用次数 0）的统一收进页底折叠区
    groups() { return this.allGroups.filter((g) => g.active.length); },
    idle() { return this.allGroups.flatMap((g) => g.idle.map((a) => ({ ...a, group: g.name }))); },
  },
  mounted() { this.load(); },
  methods: {
    pct, fmtDT,
    async load() { this.err = null; try { this.d = await GET("/api/agents"); } catch (e) { this.err = e; } },
    // 能不能问由后端按岗位给出（qa.can_ask：有问答范围、且本岗位看得到它的数据）；点卡片进入问工笔页，只查这个智能体的数据
    askable(a) { return !!a.askable; },
    ask(a) { if (this.askable(a)) go("agents", { tab: "ask", agent: a.key, name: a.name }); },
    // 电脑端点能提问的卡片直接进问答；手机（卡片只剩一行）和不能提问的卡片在抽屉里看详情
    pick(a) { if (window.innerWidth >= 861 && this.askable(a)) this.ask(a); else this.cur = a; },
  },
};

/// AI 产出被人采纳情况（应用成效页下半部分）：只用系统已有记录；样本不足 / 无记录如实标注。采纳、驳回是人员处置计数，不是准确率
const AdoptionTable = {
  inject: ["metricsSnapshot"],
  template: `<section class="zb-card ra-sec" v-if="a"><div class="zb-ch"><ic n="check-circle"></ic><h2>{{ raw ? '智能体运营总量' : 'AI 调用与人工采纳' }}</h2><span class="zb-n">{{ a.agents.length }}</span>
    <help-tip>成功数按调用记录统计。采纳和驳回只计已处置的产出，未处置的建议不进入分母。实测样本少于 {{ a.min_samples }} 时不显示百分比。</help-tip>
    <span class="grow"></span>
    <div class="seg" role="group" aria-label="智能体统计范围"><button type="button" :class="{on:!raw}" :aria-pressed="!raw" @click="raw=false">现场实测</button><button type="button" :class="{on:raw}" :aria-pressed="raw" @click="raw=true">运营总量</button></div>
    <details class="defs ra-defs"><summary class="small zb-link">口径说明</summary><div class="ra-defs-pop"><div v-for="(v, k) in a.definitions" :key="k">{{ k }}：{{ v }}</div></div></details></div>
    <div class="zb-body">
    <div class="ra-measure-note"><span v-if="raw">以下仅供运营核对，按成功数 / 调用数、采纳或驳回数 / 处置数列示，不能作为实测成效。</span>
      <span v-else>采纳率反映人员处置，不能衡量模型准确率。规则预警的反馈单独统计。</span>
      <span v-if="a.idle.length" class="tiny muted" :title="a.idle.join('、')">另有 {{ a.idle.length }} 个智能体在此范围内无记录</span></div>
    <empty-state compact class="mt" v-if="!a.agents.length" :reason="raw ? '还没有调用或人工处置记录。' : '还没有符合实测条件的记录。可切换到运营总量核对原始计数。'"></empty-state>
    <zb-paged v-else :key="raw" :items="a.agents" :size="10" :m-size="2" :fit="100" tag="table" cls="t ra-rt ra-adp" unit="个智能体"><template #head><thead><tr><th>智能体</th><th class="right">调用</th><th class="right">{{ raw ? '成功 / 调用' : '成功率' }}</th><th class="right">降级/修复/补跑</th>
      <th class="right">采纳</th><th class="right">驳回</th><th class="right">{{ raw ? '修改样本' : '修改率' }}</th><th>驳回原因（人填写）</th></tr></thead></template>
    <template #default="{ item: r }"><tr>
      <td class="ra-rt-h"><b>{{ r.name }}</b><span class="chip orange" v-if="raw && r.mock" style="margin-left:6px">含模拟 {{ r.mock }}</span></td>
      <td class="right" data-l="调用">{{ r.calls }}</td>
      <td class="right" :data-l="raw ? '成功 / 调用' : '成功率'">{{ cell(r.success) }}</td>
      <td class="right" data-l="降级/修复/补跑">{{ r.calls ? (r.degraded + ' / ' + r.repaired + ' / ' + r.regen) : '—' }}</td>
      <td class="right" data-l="采纳">{{ cell(r.adoption) }}</td>
      <td class="right" data-l="驳回">{{ cell(r.rejection) }}</td>
      <td v-if="raw" class="right" data-l="修改样本">{{ r.edit_ratio ? r.edit_ratio.n : '—' }}</td>
      <td v-else class="right" data-l="修改率">{{ !r.edit_ratio ? '—' : r.edit_ratio.median === null ? '—（样本不足，n=' + r.edit_ratio.n + '）' : pct(r.edit_ratio.median) + '（n=' + r.edit_ratio.n + '）' }}</td>
      <td class="small" data-l="驳回原因"><span v-if="!r.reasons.length" class="muted">—</span><span class="reason" v-for="x in r.reasons" :key="x.text">{{ x.text }} ×{{ x.n }}</span></td></tr>
      <tr class="ra-rt-sub" v-if="r.sources.length || r.confirm_only.length"><td colspan="8" class="tiny muted">
        <span v-for="s in r.sources" :key="s.label" style="margin-right:14px">{{ s.label }}：{{ s.adopted }} / {{ s.rejected }}</span>
        <span v-for="s in r.confirm_only" :key="s.label" style="margin-right:14px">{{ s.label }}：{{ s.done }} / {{ s.offered }}</span></td></tr></template></zb-paged>
    </div></section>`,
  data: () => ({ raw: false }),
  computed: {
    a() { const m = this.metricsSnapshot(); return (this.raw ? m.operations : m).ai_adoption; },
  },
  methods: {
    pct,
    cell(x) {
      if (!x?.n) return "—";
      const count = `${x.k}/${x.n}`;
      if (this.raw) return count;
      return x.rate == null || x.n < this.a.min_samples ? `—（样本不足，${count}）` : `${pct(x.rate)}（${count}）`;
    },
  },
};

// 智能体页顶部（RJ 10-11，参照浏览器首页）：大提问栏 → 下面一排专业智能体快捷方式 → 自己添加的智能体 → “添加智能体”。
// 自定义智能体只属于本人（routers/myagents.py）：选一个专业智能体决定检索范围（可不选＝全部记录），再写回答要求；点开就是向它提问
// 对话记录侧栏（RJ 10-11，仿 ChatGPT）：智能体页和对话页共用；按“今天 / 昨天 / 近 7 天 / 更早”列出自己问过的问题，点开回看当时的回答，悬停可删除
const AgentSide = {
  template: `<aside class="al-side" :class="{'al-browse':browse}">
    <button type="button" class="al-new" @click="newChat"><ic n="plus"></ic>新对话</button>
    <button type="button" v-if="hist.length || loadError" class="al-browse-toggle" :aria-expanded="browse" @click="browse=!browse">
      <ic n="clock"></ic>{{ browse?'收起记录':'对话记录' }}<span v-if="hist.length">{{hist.length}}</span>
    </button>
    <label class="al-filter" v-if="hist.length>4 || term"><ic n="search"></ic><input type="search" aria-label="查找对话" v-model.trim="term" placeholder="按问题查找"></label>
    <div class="al-sl"><template v-for="g in histGroups" :key="g.name"><div class="al-sg">{{ g.name }}</div>
      <div :class="['al-si', {on: curHist === h.id}]" v-for="h in g.items" :key="h.id" role="button" tabindex="0" @click="openHist(h)" @keyup.enter.self="openHist(h)" :title="h.question + ' · ' + (h.agent_name || agentName(h.agent)) + ' · ' + fmtDT(h.created_at)">
        <ic :n="h.mode === 'chat' ? 'message' : 'sparkles'"></ic><span>{{ h.question }}</span><button type="button" class="al-sx" @click.stop="remove=h" :aria-label="'删除 ' + h.question"><ic n="x"></ic></button></div></template>
      <div class="al-se" v-if="loadError" role="alert">读取对话失败。<button type="button" class="zb-link" @click="load">重试</button></div>
      <div class="al-se" v-else-if="!hist.length">提问后，可在这里继续对话。</div>
      <div class="al-se" v-else-if="!histGroups.length">没有匹配的问题。<button type="button" class="zb-link" @click="term=''">清空筛选</button></div>
    </div>
    <zb-drawer v-if="remove" title="删除对话记录" @close="remove=null">
      <b>{{remove.question}}</b><p>删除后不能从历史记录重新打开。已办理的事项仍保留在原台账。</p>
      <template #foot><button type="button" class="btn" @click="remove=null">保留记录</button>
        <button type="button" class="btn danger" @click="delHist(remove);remove=null">确认删除</button></template>
    </zb-drawer>
    </aside>`,
  data: () => ({ hist: [], pros: [], browse:false, remove:null, term:"", loadError:false }),
  computed: {
    histGroups() {
      const day = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return d.toISOString().slice(0, 10); };
      const t0 = day(0), t1 = day(1), t7 = day(7), gs = [["今天", []], ["昨天", []], ["近 7 天", []], ["更早", []]];
      for (const h of this.hist) { if(this.term && !String(h.question).toLowerCase().includes(this.term.toLowerCase()))continue;const d = (h.created_at || "").slice(0, 10); gs[d >= t0 ? 0 : d >= t1 ? 1 : d >= t7 ? 2 : 3][1].push(h); }
      return gs.filter((g) => g[1].length).map(([name, items]) => ({ name, items }));
    },
    curHist() { return Number((store.route.params || {}).hist || 0); },
  },
  async mounted() {
    this.load(); this.onAsk = () => setTimeout(() => this.load(), 300); window.addEventListener("zb-asked", this.onAsk);
    try { const d = await GET("/api/agents", { quiet: true }); this.pros = d.agents || []; } catch (_) { this.pros = []; }
  },
  unmounted() { window.removeEventListener("zb-asked", this.onAsk); },
  methods: {
    fmtDT,
    async load() { try { this.hist = (await GET("/api/my-asks", { quiet: true })).items;this.loadError=false; } catch (_) { this.loadError=true; } },
    agentName(k) { if (k === "chat") return "通用对话"; const a = this.pros.find((x) => x.key === k); return a ? a.name : "全部记录"; },
    openHist(h) {
      this.browse=false;
      const target = h.mode === "custom" ? { custom: h.agent } : h.mode === "chat" ? { chat: 1 } : h.agent ? { agent: h.agent } : {};
      go("agents", { tab: "ask", hist: h.id, name: h.agent_name || this.agentName(h.agent), ...target });
    },
    newChat() { this.browse=false;go("agents"); setTimeout(() => { const el = document.querySelector(".al-bar input"); if (el) el.focus(); }, 200); },
    async delHist(h) { try { await DEL(`/api/my-asks/${h.id}`); this.hist = this.hist.filter((x) => x.id !== h.id); if (h.joint) window.dispatchEvent(new Event("zb-review-removed")); if (this.curHist === h.id) go("agents"); } catch (e) { toast(e.message, true); } },
  },
};
const AgentLaunch = {
  components: { InvestigationTasks, VoiceButton },
  template: `<section class="al">
    <div class="al-question">
    <div class="al-bar"><ic n="sparkles"></ic><input ref="question" v-model="q" @keydown.enter="!$event.isComposing && ask()" :placeholder="commander ? '问项目、下指令或 @智能体' : '问项目或 @智能体'" aria-label="向智能体提问" :list="q.startsWith('@') ? 'agent-names' : null">
      <datalist id="agent-names"><option v-for="a in [...mine, ...pros]" :value="'@' + a.name + ' '">{{ a.descr || a.duty }}</option></datalist>
      <voice-button @text="text => { q = (q + ' ' + text).trim(); $refs.question.focus() }"></voice-button>
      <button type="button" class="al-go" :disabled="!q.trim() || routing" @click="ask" aria-label="提问"><ic n="arrow-up"></ic></button></div>
    <div class="al-examples" v-if="!q.trim() && examples.length">
      <button type="button" v-for="ex in examples" :key="ex" @click="q = ex; $refs.question.focus()">{{ ex }}</button>
    </div>
    <div class="al-examples" v-if="intentOptions.length"><span>请选择办理方式</span>
      <button type="button" v-for="opt in intentOptions" :key="opt.intent" @click="pickIntent(opt.intent)">{{ opt.label }}</button></div>
    <div class="small muted al-intent" v-else-if="q.trim()" role="status">{{ intentHint }}</div>
    </div>
    <investigation-tasks v-if="showTasks" @close="showTasks=false" @changed="refreshRadar"></investigation-tasks>
    <div v-if="radar" class="jr-alerts zb-nofill">
      <div class="row wrap" v-if="radar.patrol">
        <div class="small grow" style="min-width:0;overflow-wrap:anywhere">
          {{ radar.patrol.summary }}
          <div v-if="radar.recovery_changes?.length" class="small">近七日跟踪 · 复盘#{{ radar.recovery_changes[0].case }} · {{ radar.recovery_changes[0].status }} <button class="zb-link" @click="go('agents',{tab:'ask',ledger:String(radar.recovery_changes[0].case)})">查原单</button></div>
          <div class="muted" v-if="radar.patrol.hours && radar.patrol.scheduler">每 {{ radar.patrol.hours }} 小时自动巡查<span v-if="radar.patrol.next_at"> · 下次预计 {{ radar.patrol.next_at.slice(5,16).replace('T',' ') }}</span></div>
          <div v-if="radar.patrol.latest" class="muted">最近变化 · {{ radar.patrol.latest.subject }} · {{ radar.patrol.latest.ref }} {{ radar.patrol.latest.change }}</div>
        </div>
        <button class="btn sm" @click="go('agents', { tab: 'ask', q: '查看后台巡查清单' })">查看巡查清单</button>
      </div>
      <section v-if="inquiry" class="small" aria-label="主动调查" style="overflow-wrap:anywhere;border-top:1px solid var(--line);padding:10px 0;line-height:1.65">
        <div class="row wrap">
          <b>主动调查{{ inquiry.source ? ' · ' + inquiry.source : '' }}</b>
          <span class="grow muted" v-if="inquiry.at">{{ inquiry.at.slice(0,16).replace('T',' ') }}<template v-if="inquiry.total != null"> · 已查看 {{ inquiry.sample }} / {{ inquiry.total }} 项未完作业</template></span>
          <button class="btn sm" @click="showTasks=true">调查任务</button>
          <button type="button" class="btn sm" @click="rescan" :disabled="rescanning || inquiry.status==='running'">{{ rescanning ? '正在巡查…' : '立即巡查' }}</button>
        </div>
        <b>{{ inquiry.summary }}</b>
        <template v-if="inquiry.status === 'ready'">
          <div>调查假设　{{ inquiry.question }}</div>
          <div>会审建议　{{ inquiry.next }}</div>
          <details class="jr-evidence-list" :key="inquiry.id">
            <summary>查看取证和三专业意见</summary>
            <div>选题 #{{ inquiry.choice_id }} · {{ inquiry.code }} · 同作业在办 {{ inquiry.issues }} 项<span v-if="inquiry.refs.length"> · 引用 {{ inquiry.refs.join('、') }}</span></div>
            <ol><li v-for="e in inquiry.evidence" :key="e.tool"><b>{{ e.label }}</b>　{{ e.text }}</li></ol>
            <div class="jr-step" v-for="r in inquiry.reviews" :key="r.area">
              <b>{{ r.area }} · {{ r.stance }}</b>　{{ r.question }}
              <div class="muted">{{ r.source }} #{{ r.run_id }} · 依据 {{ r.basis.join('、') }}</div>
            </div>
            <div>综合会审 · {{ inquiry.source_merge }} #{{ inquiry.merge_id }}　{{ inquiry.next }}</div>
          </details>
        </template>
        <details v-if="inquiry.tracking.length" class="jr-evidence-list">
          <summary>持续跟踪 · {{ inquiry.tracking.length }} 项作业</summary>
          <div v-for="record in inquiry.tracking" :key="record.code" class="jr-step">
            <b>{{ record.name }}</b>　{{ record.note }}
            <div class="muted" v-if="record.checked_at">最近核查 {{ record.checked_at.slice(0,16).replace('T',' ') }}</div>
            <details v-if="record.history.length">
              <summary>查看核查记录</summary>
              <ol><li v-for="h in record.history"><b>{{ h.at.slice(0,16).replace('T',' ') }}</b> · {{ h.facts.progress }}
                <div>在办 {{ h.facts.issues.length }} 项　{{ h.facts.issues.join('、') }}</div>
                <div v-for="f in h.facts.feedback">{{ f }}</div>
              </li></ol>
            </details>
          </div>
        </details>
        <div class="muted">仅提供待核线索，不自动派单或修改计划。记录变化不能单独证明措施有效。</div>
      </section>
      <div class="jr-lead" v-if="subject">
        <div class="jr-topics">
          <label v-if="radar.hot.length>1"><span>建议协同研判</span>
            <select :value="subject.ref" aria-label="选择研判事项" @change="topic=$event.target.value">
              <option v-for="t in radar.hot" :key="t.ref" :value="t.ref">{{t.subject}} · {{t.ref}}</option>
            </select>
          </label>
          <b v-else>建议协同研判 · {{subject.subject}}</b>
          <div class="small muted">{{ subject.reason }}</div>
        </div>
        <div class="row wrap"><button class="btn sm primary" @click="consult(subject)">协同研判</button>
          <button class="btn sm" @click="go('agents', {tab: 'ask', q:'深度研判 ' + subject.ref})">深度研判</button></div>
      </div>
      <div class="row wrap" v-if="radar.watches && radar.watches.length">
        <b class="small">我关注的作业</b><button v-for="w in radar.watches" class="zb-chip" :key="w.history_id" @click="go('agents', { tab: 'ask', hist: w.history_id })">
          {{ w.subject }} · {{ w.invalid ? '需重新核实' : w.changed + ' 项变化，新增 ' + w.extra + ' 项' }}</button>
      </div>
      <div class="row wrap" v-if="radar.tracked.length">
        <b class="small">持续跟踪</b><button class="zb-chip" v-for="s in radar.tracked.slice(0, 3)" :key="s.history_id" @click="go('agents', { tab: 'ask', hist: s.history_id })">
          {{ s.subject }} · {{ s.complete ? '已处理' : s.pending + ' 待处理' }}{{ s.changed ? ' · ' + s.changed + ' 项变化' : '' }}{{ s.extra || s.missing ? ' · 需核实' : '' }}</button>
      </div>
    </div>
    <div class="al-directory" v-if="pros.length || mine.length">
      <b>专业智能体</b><span>{{ pros.length + mine.length }}</span>
      <label><ic n="search"></ic><input type="search" v-model.trim="skill" aria-label="查找智能体" placeholder="按名称或职责查找"></label>
    </div>
    <div class="al-empty" v-if="skill && !filteredPros.length && !filteredMine.length">没有找到匹配项。<button type="button" class="zb-link" @click="skill=''">查看全部</button></div>
    <div class="al-tiles zb-nofill">
      <button type="button" class="al-t" v-for="a in filteredPros" :key="a.key" @click="go('agents', { tab: 'ask', agent: a.key, name: a.name })" :title="a.duty">
        <span class="al-ic"><ic :n="a.icon"></ic></span><span class="al-tx"><b>{{ a.name }}</b><small>{{ a.duty }}</small></span></button>
      <div class="al-t mine" v-for="c in filteredMine" :key="'c' + c.id" @click="open(c)" @keydown.enter.self="open(c)" @keydown.space.self.prevent="open(c)" :title="c.descr || c.name" role="button" tabindex="0">
        <span class="al-ic c"><ic :n="c.icon"></ic></span><span class="al-tx"><b>{{ c.name }}</b><small>{{ c.descr || baseName(c.base) }}</small></span>
        <button type="button" class="al-ed" @click.stop="edit(c)" :aria-label="'编辑' + c.name"><ic n="edit"></ic></button></div>
      <button type="button" class="al-t add" v-if="!skill && mine.length < max" @click="edit(null)"><span class="al-ic add"><ic n="plus"></ic></span><span class="al-tx"><b>添加智能体</b><small>按自己的关注点定制</small></span></button></div>
    <work-edit v-if="f" :title="f.id?'编辑智能体':'添加智能体'" subtitle="仅本人使用，可按常办的工作定制。" :busy="busy" :error="saveError"
      :dirty-state="draftAgent!==JSON.stringify(f)" @close="f=null" @changed="saveError=''" @save="save">
      <div class="al-f">
      <div class="agent-sample"><span class="al-ic c"><ic :n="f.icon"></ic></span>
        <div><b>{{f.name.trim()||'我的智能体'}}</b><small>{{f.descr || baseName(f.base)}}</small></div></div>
      <label>名称<input class="in" v-model="f.name" maxlength="20" required placeholder="如：进度速报"></label>
      <label>一句话说明<input class="in" v-model="f.descr" maxlength="60" placeholder="如：三句话说清本周进度"></label>
      <label>基于哪个专业智能体<select class="in" v-model="f.base"><option value="">全部记录</option><option v-for="a in pros" :key="a.key" :value="a.key">{{ a.name }}</option></select>
        <small class="muted">决定回答时检索哪些记录</small></label>
      <label>回答要求<textarea class="in" rows="4" v-model="f.instructions" maxlength="500" placeholder="如：先给结论，再列三条依据；金额用万美元"></textarea>
        <small class="muted">只影响表达方式和侧重点，回答仍只依据系统记录并标出处</small></label>
      <div class="al-icons" aria-label="智能体图标"><button type="button" v-for="i in icons" :key="i" :class="{on:f.icon===i}" :aria-pressed="f.icon===i" @click="f.icon=i" :aria-label="iconNames[i]||i" :title="iconNames[i]||i"><ic :n="i"></ic></button></div>
      <button type="button" v-if="f.id" class="btn ghost" :disabled="busy" @click="del">删除智能体</button></div>
    </work-edit></section>`,
  watch: { q() { this.intentOptions = []; } },
  data: () => ({ q: "", topic:"", skill:"", intentOptions: [], pros: [], mine: [], max: 12, icons: [],iconNames:{sparkles:"星光",bot:"助手",chart:"图表",shield:"安全",helmet:"安全帽",calendar:"日历",file:"文书",search:"查找",trend:"趋势",book:"台账"},draftAgent:"",f: null, busy: false, routing: false, saveError: "", radar: null, radarSeq: 0, rescanning: false, showTasks: !!store.route.params.investigation && ["manager","eng_sup"].includes(roleOf()) }),
  computed: {
    subject(){ const hot=this.radar?.hot || [];return hot.find(x=>String(x.ref)===this.topic)||hot[0]; },
    filteredPros(){return this.pros.filter(a=>(a.name+" "+a.duty).toLowerCase().includes(this.skill.toLowerCase()));},
    filteredMine(){return this.mine.filter(a=>(a.name+" "+(a.descr||this.baseName(a.base))).toLowerCase().includes(this.skill.toLowerCase()));},
    inquiry() { return this.radar?.inquiry; },
    commander() { return AI_INPUT.commander(); },
    examples() {
      if (roleOf() === "manager") return ["哪些节点有延期风险？","哪些隐患需要我协调？","质量问题有哪些超期？"];
      if (roleOf() === "eng_sup") return ["哪些作业影响关键节点？","比较各分包的工效","哪些开工条件还未满足？"];
      return [];
    },
    intentHint() {
      if (this.routing) return "正在判断问题类型…";
      if (this.commander && looksLikeAction(this.q)) return "先核对指令，确认后才执行";
      return isProjectQuestion(this.q) ? "将查询项目记录" : "将进入通用对话，不查项目记录。可补充项目、作业或工点名称。";
    },
  },
  async mounted() {
    this.refreshRadar();
    if (canJointReview()) this.patrolTimer = setInterval(() => {
      if (!document.hidden) this.refreshRadar();
    }, 60000);
    window.addEventListener("zb-command-done", this.refreshRadar);
    window.addEventListener("zb-recovery-change", this.refreshRadar);
    window.addEventListener("zb-review-removed", this.refreshRadar);
    window.addEventListener("focus", this.refreshRadar);
    try { const d = await GET("/api/agents"); this.pros = (d.agents || []).filter(a => a.askable); }
    catch (e) { toast(e.message, true); }
    try { const r = await GET("/api/my-agents"); this.mine = r.items; this.max = r.max; this.icons = r.icons; }
    catch (e) { toast("读取个人智能体失败，" + e.message, true); }
  },
  unmounted() {
    clearInterval(this.patrolTimer);
    this.radarSeq++;
    window.removeEventListener("zb-command-done", this.refreshRadar);
    window.removeEventListener("zb-recovery-change", this.refreshRadar);
    window.removeEventListener("zb-review-removed", this.refreshRadar);
    window.removeEventListener("focus", this.refreshRadar);
  },
  methods: {
    go,
    consult(item) { go("agents", { tab: "ask", q: "协同研判 " + item.ref + " 所在作业，拆解处置任务" }); },
    async rescan() {
      if (this.rescanning) return;
      this.rescanning = true;
      try {
        await POST("/api/agent-patrol/run", {});
        await this.refreshRadar();
      } catch (e) { toast(e.message, true); }
      finally { this.rescanning = false; }
    },
    async refreshRadar() {
      if (!canJointReview()) return;
      const seq = ++this.radarSeq;
      try { const data = await GET("/api/agent-reviews", { quiet: true }); if (seq === this.radarSeq) this.radar = data; }
      catch (_) { if (seq === this.radarSeq) this.radar = null; }
    },
    baseName(k) { const a = this.pros.find(x => x.key === k); return a ? "基于" + a.name : "按问题检索项目记录"; },
    open(c) { go("agents", { tab: "ask", custom: c.id, name: c.name, base: c.base }); },
    pickIntent(intent) {
      const q = this.q.trim(); this.intentOptions = [];
      if (intent === "ask") return go("agents", { tab: "ask", q });
      openAction(intent, q); this.q = "";
    },
    async ask() {
      const q = this.q.trim(); if (!q || this.routing) return;
      this.routing = true;
      try {
        if (AI_INPUT.commander() && looksLikeAction(q)) {
          const r = await POST("/api/ai/intent", { text: q });
          if (this.q.trim() !== q || !this.$el.isConnected) return;
          if (r.confident && r.intent !== "ask") { openAction(r.intent, q); this.q = ""; return; }
          if (!r.confident) { this.intentOptions = r.options || []; return; }
        }
        go("agents", { tab: "ask", q, ...(isProjectQuestion(q) ? {} : { chat: 1 }) });
      } catch (e) { toast(e.message, true); } finally { this.routing = false; }
    },
    edit(c) { this.saveError = ""; this.f = c ? { ...c } : { name: "", descr: "", base: "", instructions: "", icon: "sparkles" }; this.draftAgent=JSON.stringify(this.f); },
    async save() {
      if (this.busy || !this.f.name.trim()) return;
      this.busy = true; this.saveError = "";
      try {
        const { id, ...body } = this.f;
        const saved = id ? await PUT("/api/my-agents/" + id, body) : await POST("/api/my-agents", body);
        this.mine = id ? this.mine.map(c => c.id === id ? saved : c) : [...this.mine, saved];
        this.f = null; toast(saved.name + " 已保存");
      } catch (e) { this.saveError = e.message; } finally { this.busy = false; }
    },
    async del() {
      if (this.busy || !confirm("删除「" + this.f.name + "」？已固定的问题将停止更新。")) return;
      this.busy = true;
      try { await DEL("/api/my-agents/" + this.f.id + "?revision=" + encodeURIComponent(this.f.revision)); this.mine = this.mine.filter(c => c.id !== this.f.id); this.f = null; }
      catch (e) { this.saveError = e.message; } finally { this.busy = false; }
    },
  },
};

const AgentsHub = {
  components: { AgentLaunch, AgentSide, AgentsCenter, Ask, Metrics, AdoptionTable },
  template: `<div :class="'ra-hub ra-' + tab"><page-head :page="tab" :title="tab === 'ask' && agent ? agent.name : undefined">
      <template #meta>{{ meta }}<span class="chip" v-if="sim && tab !== 'ask'">仿真演示数据</span></template>
      <template #actions v-if="tab === 'ask' && agent && hasAgents"><button class="btn ghost sm" @click="go('agents')">换个智能体</button></template></page-head>
    <div class="al-wrap" v-if="tab === 'agents' || tab === 'ask'"><agent-side></agent-side>   <!-- RJ 10-11：左侧对话记录（仿 ChatGPT），右侧提问栏或对话 -->
      <agent-launch v-if="tab === 'agents'"></agent-launch>
      <div class="al-chat" v-else><ask :agent="agent" @active="agent = $event"></ask></div></div><div class="ra-metrics" v-else-if="tab === 'metrics'"><metrics><adoption-table></adoption-table></metrics></div>
    <ai-note :page="tab"></ai-note></div>`,
  data: () => ({ tab: "agents", agent: null }),
  computed: {
    hasAgents: () => !!store.me && navRolePages(store.me.user.role).some((x) => x.k === "agents"),
    sim: () => isSim(),
    // 页头一行：范围与来源；仿真项目另加标记（应用成效的数字不能读成成效或试点数据）
    meta() {
      if (this.tab === "ask") return this.agent && this.agent.chat ? "通用对话，未检索项目记录" : "回答依据项目记录，可点出处核对";
      if (this.tab === "metrics") return "分开查看现场实测与运营总量，按来源核对样本";
      return "点击专业智能体提问，或在输入框直接描述问题";
    },
  },
  methods: { go },
  created() {
    const p = store.route.params;
    this.tab = p.tab || "agents";
    if (this.tab === "metrics" && store.me && !navRolePages(store.me.user.role).some((x) => x.k === "metrics")) this.tab = "agents";
    if (p.chat) this.agent = { key: "chat", chat: true, name: "通用对话" };
    else if (p.custom) this.agent = { key: "custom-" + p.custom, custom: +p.custom, base: p.base || "", name: p.name || "自定义智能体" };
    else if (p.agent) this.agent = { key: p.agent, name: p.name || p.agent };
  },
};

// 报表模板编辑（设置页内）
const TemplateEditor = {
  template: `<section class="zb-card ra-sec"><div class="zb-ch"><ic n="file"></ic><h2>周报/月报模板</h2><span class="zb-n" v-if="t">{{ t.sections.length }} 栏</span><span class="grow"></span>
      <div class="seg"><button :disabled="busy" :class="{on:kind==='week'}" @click="switchTo('week')">周报</button>
      <button :disabled="busy" :class="{on:kind==='month'}" @click="switchTo('month')">月报</button></div></div>
    <div class="zb-body"><div class="tiny muted">报表按模板逐栏撰写；栏目标题、写作要求、字数上限在此定义。这里只改模板，不生成、不编辑、不发布报表。</div>
    <div v-if="t">
      <div class="tpl-bar"><button class="btn sm" :disabled="!modified || busy" @click="revert">还原修改</button>
        <button class="btn primary sm" :disabled="busy || !modified" @click="save">{{busy?'正在处理…':'保存模板'}}</button>
        <span role="alert" v-if="err">{{err}}</span></div>
      <div :inert="busy||null">
      <label class="field mt"><span class="f">报告标题（{project} 为项目名）</span><input class="in" v-model="t.title" maxlength="60"></label>
      <div class="ra-tpl" v-for="(s, i) in t.sections" :key="s.key"><div class="ra-tpl-h"><span class="ra-tpl-n">{{ i + 1 }}</span><input class="in" v-model="s.title" :aria-label="'第'+(i+1)+'栏标题'" maxlength="60">
        <span class="chip">{{ s.type === 'list' ? '列表' : '叙述' }}</span><span class="chip blue" v-if="s.table">附表：{{ tables[s.table] }}</span><span class="grow"></span>
        <label class="small nowrap" v-if="s.type === 'narrative'">字数≤ <input class="in ra-num" type="number" min="1" v-model.number="s.max_chars"></label>
        <div class="tpl-order">
          <button type="button" class="btn sm ghost" :disabled="!i" @click="move(i,-1)">上移</button>
          <button type="button" class="btn sm ghost" :disabled="i===t.sections.length-1" @click="move(i,1)">下移</button>
          <button type="button" class="btn sm ghost" :disabled="t.sections.length<2" @click="drop(i)">移除</button>
        </div></div>
        <textarea class="in" rows="2" v-model="s.instruction" :aria-label="s.title+'写作要求'" placeholder="写作要求" maxlength="300"></textarea></div>
      <div class="row wrap mt"><button class="btn ghost" @click="reset">恢复默认</button>
        <span class="grow"></span><button class="btn" @click="save" :disabled="busy || !modified">保存{{kind==='week'?'周报':'月报'}}模板</button></div></div></div>
    <load-state compact v-else :loading="!err" :error="err" @retry="load"></load-state></div></section>`,
  computed:{modified(){return !!this.t && JSON.stringify(this.t)!==this.original}},
  data: () => ({ kind:"week", t:null,original:"",busy:false,err:"",tables: { progress: "形象进度", milestones: "节点预测", output: "产值", safety: "安全隐患", issues: "问题清单", next: "下期计划" } }),
  mounted() { this.load(); },
  methods: {
    apply(t){this.t=t;this.original=JSON.stringify(t);this.err=""},
    async load(){
      this.err="";this.busy=true;this.t=null;
      try{this.apply(await GET("/api/reports/template/"+this.kind))}
      catch(e){this.err=e.message}
      finally{this.busy=false}
    },
    switchTo(k){
      if(k===this.kind||this.busy)return;
      if(this.modified && !confirm("将放弃本页未保存的模板修改，继续切换？"))return;
      this.kind=k;this.load();
    },
    revert(){this.apply(JSON.parse(this.original))},
    move(i,d){
      const rows=this.t.sections;
      if(i+d<0||i+d>=rows.length)return;
      rows.splice(i+d,0,rows.splice(i,1)[0]);this.err="";
      this.$nextTick(()=>this.$el.querySelectorAll(".ra-tpl")[i+d]?.scrollIntoView({block:"center"}));
    },
    drop(i){if(this.t.sections.length>1){this.t.sections.splice(i,1);this.err=""}},
    async save(){
      if(this.busy||!this.modified)return;
      this.err="";
      if(!this.t.title.trim()){this.err="请填写报告标题";return}
      for(const [i,row] of this.t.sections.entries()){
        if(!row.title.trim()||(row.type==="narrative"&&(!Number.isInteger(row.max_chars)||row.max_chars<=0))){
          this.err="第 "+(i+1)+" 栏"+(!row.title.trim()?"请填写标题":"字数上限应为正整数");
          const el=this.$el.querySelectorAll(".ra-tpl")[i];
          el.querySelector(row.title.trim()?".ra-num":"input")?.focus();el.scrollIntoView({block:"center"});return;
        }
      }
      this.busy=true;
      try{this.apply(await PUT("/api/reports/template/"+this.kind,this.t));toast("模板已保存")}
      catch(e){this.err=e.message}
      finally{this.busy=false}
    },
    async reset(){
      if(this.busy || !confirm("恢复默认模板将替换当前模板及未保存的修改，继续？"))return;
      this.busy=true;
      try{await DEL("/api/reports/template/"+this.kind);await this.load()}
      catch(e){this.err=e.message}
      finally{this.busy=false}
    },
  },
};
