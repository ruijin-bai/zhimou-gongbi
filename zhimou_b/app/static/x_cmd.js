/* x_cmd：指挥Agent。askbar 旁的“🎯 指令”（一句话派单/催办动作卡、纪要模式）+ 例会行动项页（meetings）。
   动作卡：Agent 解析 → 带依据的卡片就地展示 → 人改字段/点选候选 → 点“确认执行”才真正落库。 */
(function () {
  const COMMANDERS = ["manager", "eng_sup", "safety_sup"];
  const isCommander = () => !!store.me && COMMANDERS.includes(roleOf()) && can("dispatch");
  const bus = reactive({ tick: 0 });          // 行动项变化时通知“例会行动项”页刷新
  let assigneeCache = null;
  async function loadAssignees() { if (!assigneeCache) assigneeCache = await GET("/api/assignees"); return assigneeCache; }
  const personLabel = (a) => `${a.name} · ${a.company}${a.role_name ? " · " + a.role_name : ""}`;

  // ---------------------------------------------------------------------- 一句话指令的动作卡
  const CmdCard = {
    props: ["card", "source"],
    emits: ["done", "cancel"],
    template: `<div class="cmd-card">
      <div class="row between wrap"><b><ic n="target"></ic>{{ card.title }}</b><span :class="['chip', res ? 'green' : 'blue']">{{ res ? '已执行' : '动作卡 · 待确认' }}</span></div>
      <ul class="cmd-evid"><li v-for="(e, i) in card.evidence" :key="i">{{ e }}</li></ul>
      <div v-if="card.type === 'unsupported'" class="banner info">{{ card.deny_reason }}</div>
      <template v-else>
        <div class="cmd-f"><label>对象</label><div class="grow">
          <div v-if="sel" class="cmd-pick on"><span class="chip">#{{ sel.id }}</span><span class="grow">{{ sel.title }}</span>
            <span class="tiny muted">{{ sel.status_name }} · 责任人 {{ sel.assignee || '未派' }} · 期限 {{ sel.due_date || '未设' }}</span>
            <a v-if="!res" class="small" @click="sel = null">换一个</a></div>
          <template v-else>
            <div class="cmd-pick" v-for="c in card.finding_candidates.concat(found)" :key="c.id" @click="sel = c">
              <span class="chip">#{{ c.id }}</span><span class="grow">{{ c.title }}</span>
              <span class="tiny muted">{{ c.status_name }} · {{ c.assignee || '未派' }} · 期限 {{ c.due_date || '未设' }}</span></div>
            <div class="row mt"><input class="in" v-model.trim="q" placeholder="搜索事项：关键词或编号" @keyup.enter="search"><button class="btn sm" @click="search">搜索</button></div>
          </template></div></div>
        <div class="cmd-f" v-if="card.type === 'assign'"><label>责任人</label><div class="grow">
          <div class="row wrap" v-if="card.assignee_candidates.length && !res"><button v-for="p in card.assignee_candidates" :key="p.id" :class="['btn', 'sm', assigneeId === p.id ? 'primary' : '']" @click="assigneeId = p.id">{{ p.name }} · {{ p.company }}</button></div>
          <select class="in" :class="{mt: card.assignee_candidates.length}" v-model="assigneeId" :disabled="!!res"><option :value="null">请选择责任人</option>
            <option v-for="p in people" :key="p.id" :value="p.id">{{ personLabel(p) }}</option></select></div></div>
        <div class="cmd-f" v-if="card.type === 'assign'"><label>期限</label><div class="grow"><input class="in" type="date" v-model="due" :min="today" :disabled="!!res" style="max-width:180px"><span class="tiny muted"> 留空则沿用原期限</span></div></div>
        <div class="cmd-f" v-else><label>催办语</label><div class="grow"><input class="in" v-model="note" maxlength="200" placeholder="请尽快处理" :disabled="!!res"></div></div>
        <div class="cmd-q" v-if="!res && hints.length"><div v-for="(h, i) in hints" :key="i"><ic n="help"></ic>{{ h }}</div></div>
        <div class="banner warn" v-if="!res && block">{{ block }}</div>
        <div class="banner info" v-if="res"><ic n="check-circle"></ic>{{ res.message }}</div>
        <div class="row mt" v-if="!res"><button class="btn primary" :disabled="!ready || busy" @click="run">{{ busy ? '执行中' : '确认执行' }}</button>
          <button class="btn" @click="$emit('cancel')">取消</button><span class="tiny muted">确认后派单或催办，并通知责任人；记录留存于审计</span></div>
        <div class="row mt" v-else><button class="btn" @click="$emit('done')">继续下指令</button></div>
      </template>
      <div class="row mt" v-if="card.type === 'unsupported'"><button class="btn" @click="$emit('cancel')">关闭</button></div>
    </div>`,
    data() {
      const c = this.card;
      return { sel: c.finding, found: [], q: "", assigneeId: c.assignee_id, due: c.due_date || "", note: c.note || "", people: [], busy: false, res: null, today: today() };
    },
    computed: {
      block() {
        if (!this.card.allowed) return this.card.deny_reason;
        if (this.card.type === "nudge" && this.sel && !this.sel.assignee_id) return "该事项尚无责任人，请先派单";
        if (this.due && this.due < this.today) return "期限早于今日，请修改";
        return "";
      },
      hints() {
        const h = [];
        if (!this.sel) h.push(this.card.finding_candidates.length ? "存在多个候选对象，请选择" : "未找到对象，请搜索选择");
        if (this.card.type === "assign" && !this.assigneeId) h.push("请确认责任人");
        return h;
      },
      ready() { return !!(this.card.allowed && this.sel && !this.block && (this.card.type === "nudge" || this.assigneeId)); },
    },
    async mounted() { try { this.people = await loadAssignees(); } catch (_) { this.people = []; } },
    methods: {
      personLabel,
      async search() {
        if (!this.q) return;
        try { this.found = (await GET("/api/cmd/findings?q=" + encodeURIComponent(this.q))).filter((c) => !this.card.finding_candidates.some((x) => x.id === c.id)); if (!this.found.length) toast("暂无匹配的进行中事项"); }
        catch (e) { toast(e.message, true); }
      },
      async run() {
        this.busy = true;
        try {
          this.res = await POST("/api/cmd/execute", { type: this.card.type, finding_id: this.sel.id, assignee_id: this.card.type === "assign" ? this.assigneeId : null,
            due_date: this.card.type === "assign" ? (this.due || null) : null, note: this.card.type === "nudge" ? this.note : "", source: this.source || "" });
          if (this.res.finding && this.sel) this.sel = { ...this.sel, assignee: this.res.finding.assignee, due_date: this.res.finding.due_date };
          toast(this.res.message); bus.tick++;
        } catch (e) { toast(e.message, true); } finally { this.busy = false; }
      },
    },
  };

  // ---------------------------------------------------------------------- 行动项动作卡
  const CmdItem = {
    props: ["card", "mid"],
    emits: ["confirmed"],
    template: `<div class="cmd-card cmd-item">
      <div class="row between wrap"><span class="chip">行动项 {{ card.idx + 1 }}</span><span :class="['chip', saved ? 'green' : 'blue']">{{ saved ? '已记入' : '待确认' }}</span></div>
      <textarea class="in mt" rows="2" v-model="text" :disabled="!!saved"></textarea>
      <ul class="cmd-evid"><li v-for="(e, i) in card.evidence" :key="i">{{ e }}</li></ul>
      <div class="cmd-f"><label>责任人</label><div class="grow">
        <div class="row wrap" v-if="card.owner_candidates.length && !saved"><button v-for="p in card.owner_candidates" :key="p.id" :class="['btn', 'sm', ownerId === p.id ? 'primary' : '']" @click="ownerId = p.id">{{ p.name }} · {{ p.company }}</button></div>
        <select class="in" v-model="ownerId" :disabled="!!saved"><option :value="null">（不指定系统内人员）</option><option v-for="p in people" :key="p.id" :value="p.id">{{ personLabel(p) }}</option></select>
        <input class="in mt" v-if="!ownerId && !saved" v-model.trim="ownerName" maxlength="60" placeholder="外部责任人，如“业主代表”"></div></div>
      <div class="cmd-f"><label>期限</label><div class="grow"><input class="in" type="date" v-model="due" :disabled="!!saved" style="max-width:180px"></div></div>
      <div class="cmd-f" v-if="card.finding_candidates.length"><label>关联整改单</label><div class="grow">
        <select class="in" v-model="findingId" :disabled="!!saved"><option :value="null">不关联</option>
          <option v-for="c in card.finding_candidates" :key="c.id" :value="c.id">#{{ c.id }} {{ c.title.slice(0, 36) }}（{{ c.status_name }}）</option></select></div></div>
      <div class="cmd-q" v-if="!saved && card.questions.length"><div v-for="(h, i) in card.questions" :key="i"><ic n="help"></ic>{{ h }}</div></div>
      <div class="row mt" v-if="!saved"><button class="btn primary sm" :disabled="busy || !text.trim()" @click="confirm">{{ busy ? '记录中' : '确认记入' }}</button>
        <span class="tiny muted">确认后通知责任人；关联整改单不改变其状态</span></div>
      <div class="banner info mt" v-else><ic n="check-circle"></ic>已记入行动项<span v-if="saved.owner_id">，已通知 {{ saved.owner }}</span></div>
    </div>`,
    data() {
      const c = this.card;
      return { text: c.text, ownerId: c.owner_id, ownerName: c.owner_name || "", due: c.due_date || "", findingId: c.finding_id, people: [], busy: false, saved: null };
    },
    async mounted() { try { this.people = await loadAssignees(); } catch (_) { this.people = []; } },
    methods: {
      personLabel,
      async confirm() {
        this.busy = true;
        try {
          this.saved = await POST(`/api/meetings/${this.mid}/items`, { idx: this.card.idx, text: this.text, owner_id: this.ownerId, owner_name: this.ownerId ? "" : this.ownerName,
            due_date: this.due || null, finding_id: this.findingId });
          bus.tick++; this.$emit("confirmed", this.saved);
        } catch (e) { toast(e.message, true); } finally { this.busy = false; }
      },
    },
  };

  // ---------------------------------------------------------------------- 纪要整理（指令条的纪要模式、例会页共用）
  const CmdMinutes = {
    components: { CmdItem, VoiceButton },
    emits: ["changed"],
    template: `<div class="cmd-min">
      <div v-if="!out">
        <div class="row wrap"><input class="in" style="max-width:260px" v-model.trim="title" maxlength="60" placeholder="会议名称（选填）">
          <input class="in" type="date" v-model="date" style="max-width:170px"><div class="grow"></div><voice-button @text="onVoice"></voice-button></div>
        <textarea class="in mt" rows="7" v-model="text" placeholder="粘贴或口述例会内容，可用“议题”“结论”“行动项”标注"></textarea>
        <div class="row mt"><button class="btn primary" :disabled="busy || text.trim().length < 6" @click="parse">{{ busy ? '整理中' : '整理纪要' }}</button>
          <span class="tiny muted">仅整理，行动项须逐条确认后记入</span></div>
      </div>
      <div v-else>
        <div class="row between wrap"><b><ic n="edit"></ic>{{ out.meeting.title }}</b><span class="tiny muted">{{ out.meeting.date }} · 行动项 {{ out.cards.length }} 条，已确认 {{ n }} 条</span></div>
        <div class="cmd-topics mt" v-if="out.meeting.topics.length"><div v-for="(t, i) in out.meeting.topics" :key="i" class="cmd-topic">
          <b>{{ i + 1 }}. {{ t.topic }}</b><div class="small" v-if="t.conclusion">结论：{{ t.conclusion }}</div><div class="small muted" v-else>未提结论</div></div></div>
        <div class="empty" v-if="!out.cards.length">暂无行动项，可直接保存纪要</div>
        <cmd-item v-for="c in out.cards" :key="c.idx" :card="c" :mid="out.meeting.id" @confirmed="n++"></cmd-item>
        <div class="row mt"><button class="btn primary" :disabled="busy" @click="finish">{{ n || saved ? '完成' : '只保存纪要' }}</button>
          <button class="btn" @click="reset" v-if="!n">重新整理</button></div>
      </div>
    </div>`,
    data: () => ({ text: "", title: "", date: today(), out: null, busy: false, n: 0, saved: false }),
    methods: {
      onVoice(t) { this.text = (this.text ? this.text + "\n" : "") + t; },
      async parse() {
        this.busy = true;
        try { this.out = await POST("/api/cmd/minutes", { text: this.text, title: this.title, date: this.date }); this.n = 0; this.saved = false; }
        catch (e) { toast(e.message, true); } finally { this.busy = false; }
      },
      async finish() {
        try { await POST(`/api/meetings/${this.out.meeting.id}/save`); this.saved = true; bus.tick++; toast("纪要已保存"); this.reset(true); this.$emit("changed"); }
        catch (e) { toast(e.message, true); }
      },
      reset(clear) { this.out = null; this.n = 0; if (clear === true) { this.text = ""; this.title = ""; } },
    },
  };

  // ---------------------------------------------------------------------- askbar 旁的指令入口
  const CmdBar = {
    components: { CmdCard, CmdMinutes, VoiceButton },
    template: `<div class="cmd" v-if="ok">
      <div class="askbar cmdbar"><span class="ai-mark"><ic n="target"></ic></span>
        <input class="in grow" v-model="text" :disabled="mode === 'minutes'" maxlength="300" @keyup.enter="parse"
          :placeholder="mode === 'minutes' ? '纪要模式：在下方录入例会内容' : '指令：3#墩钢筋整改派给乙分包李工，明日下班前'">
        <voice-button v-if="mode === 'cmd'" @text="onVoice"></voice-button>
        <button class="btn primary sm" v-if="mode === 'cmd'" :disabled="busy || !text.trim()" @click="parse">{{ busy ? '解析中' : '下指令' }}</button>
        <button :class="['btn', 'sm', mode === 'minutes' ? 'primary' : '']" @click="toggle"><ic n="edit"></ic>纪要</button></div>
      <div class="cmd-panel" v-if="card || mode === 'minutes'">
        <div class="row between"><span class="tiny muted">{{ mode === 'minutes' ? '纪要转行动项' : '指令 · 动作卡' }}</span><a class="small" @click="close">收起</a></div>
        <cmd-minutes v-if="mode === 'minutes'" @changed="close"></cmd-minutes>
        <cmd-card v-else-if="card" :key="key" :card="card" :source="source" @done="close" @cancel="close"></cmd-card>
      </div></div>`,
    data: () => ({ text: "", mode: "cmd", busy: false, card: null, source: "", key: 0 }),
    computed: { ok() { return isCommander(); } },
    methods: {
      onVoice(t) { this.text = t; this.parse(); },
      toggle() { this.mode = this.mode === "cmd" ? "minutes" : "cmd"; this.card = null; },
      close() { this.card = null; this.text = ""; this.mode = "cmd"; },
      async parse() {
        const t = this.text.trim(); if (!t || this.busy) return;
        this.busy = true;
        try { const r = await POST("/api/cmd/parse", { text: t }); this.card = r.card; this.source = r.text; this.key++; }
        catch (e) { toast(e.message, true); } finally { this.busy = false; }
      },
    },
  };

  // ---------------------------------------------------------------------- 例会行动项页（上次例会闭环核对 + 记录本次例会）
  const MeetingsPage = {
    components: { CmdMinutes },
    template: `<div>
      <div class="row between mb"><h1>例会行动项</h1><span class="tiny muted">行动项逐条确认后记入，数字取自行动项记录</span></div>
      <div class="card">
        <div class="row between wrap"><h2>上次例会闭环核对</h2>
          <select class="in" style="max-width:300px" v-if="rv && rv.meetings.length > 1" :value="rv.meeting.id" @change="load($event.target.value)">
            <option v-for="m in rv.meetings" :key="m.id" :value="m.id">{{ m.date }} {{ m.title }}（{{ m.items }}项）</option></select></div>
        <div class="empty" v-if="rv && !rv.meeting">暂无上次例会</div>
        <template v-else-if="rv">
          <div class="small muted mt">{{ rv.is_last ? '上次例会' : '历史例会' }}：{{ rv.meeting.title }} · {{ rv.meeting.date }}</div>
          <div class="cmd-kpis mt">
            <div class="cmd-kpi"><b>{{ rv.stats.total }}</b><span>行动项</span></div>
            <div class="cmd-kpi ok"><b>{{ rv.stats.done }}</b><span>已闭环</span></div>
            <div :class="['cmd-kpi', rv.stats.overdue ? 'bad' : '']"><b>{{ rv.stats.overdue }}</b><span>超期</span></div>
            <div class="cmd-kpi"><b>{{ rv.stats.total - rv.stats.done }}</b><span>未完成</span></div></div>
          <div class="muted small mt" v-if="rv.message">{{ rv.message }}</div>
          <template v-if="rv.open_items.length"><h3 class="mt">未完成清单</h3>
            <div class="cmd-rows"><div class="cmd-row" v-for="i in rv.open_items" :key="i.id">
              <div class="grow"><div>{{ i.text }}</div>
                <div class="tiny muted">责任人 {{ i.owner || '未指定' }}<span v-if="i.owner_company"> · {{ i.owner_company }}</span> · 期限 {{ i.due_date || '未设' }}
                  <a v-if="i.finding" @click="go('finding', {id: i.finding.id})"> · 整改单#{{ i.finding.id }}（{{ i.finding.status_name }}）</a></div></div>
              <span class="chip red" v-if="i.status === 'overdue'">超期 {{ i.days_over }} 天</span><span class="chip" v-else>进行中</span>
              <button class="btn sm" @click="done(i, true)">标记完成</button></div></div></template>
          <details class="mt" v-if="rv.done_items.length"><summary class="small">已闭环 {{ rv.done_items.length }} 项</summary>
            <div class="cmd-rows"><div class="cmd-row" v-for="i in rv.done_items" :key="i.id"><div class="grow"><div>{{ i.text }}</div>
              <div class="tiny muted">责任人 {{ i.owner || '未指定' }} · 完成于 {{ fmtDT(i.done_at) }}</div></div>
              <span class="chip green">已完成</span><button class="btn ghost sm" @click="done(i, false)">撤销</button></div></div></details>
        </template>
        <div class="empty" v-else>加载中</div>
      </div>
      <div class="card mt"><h2>记录本次例会</h2><div class="small muted mb">整理为纪要与行动项，逐条确认后记入。</div>
        <cmd-minutes></cmd-minutes></div>
    </div>`,
    data: () => ({ rv: null }),
    watch: { "bus.tick"() { this.load(this.rv && this.rv.meeting ? this.rv.meeting.id : undefined); } },
    computed: { bus: () => bus },
    mounted() { this.load(); },
    methods: {
      go, fmtDT,
      async load(id) {
        try { this.rv = await GET("/api/meetings/review" + (id ? "?meeting_id=" + id : "")); }
        catch (e) { toast(e.message, true); }
      },
      async done(i, v) {
        try { await POST(`/api/meetings/items/${i.id}/done`, { done: v }); toast(v ? "已标记完成" : "已撤销完成"); await this.load(this.rv.meeting.id); }
        catch (e) { toast(e.message, true); }
      },
    },
  };

  EXT.route("meetings", MeetingsPage);
  EXT.slot("askbar", CmdBar);
})();
