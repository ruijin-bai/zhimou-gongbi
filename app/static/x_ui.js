/* x_ui.js：通用“AI 建议｜依据｜人工决定”核对表 ReviewTable，周进度确认、日志预审、材料小票识别三处共用。
   - 输入 rows：[{key, label, sub?, ai_text, ai_raw, evidence:[{type, ref, text, url?, thumb?, log_id?, route?}], flag?, note?,
                  numeric?, input?, placeholder?, unit?, pre?, opts?, optional?}]
     ai_text 是给人看的 AI 整理结果（空 = “AI 未给出”）；ai_raw 是 AI 原值（决定“确认”时采用它）；
     evidence 可点开：照片（放大）、日志（跳到该日志）、P6 作业/其他（文字）；flag 是需要人注意的提示（如与每日合计不一致）；
     opts 可限定该行可选的决定；optional=true 的行不计入“必须决定”（如 AI 没识别出的选填项）。
   - v-model 是 {key: {decision, final, reason}}：adopt 模式的决定为 确认 / 修改 / 不采纳 / 无法判断；
     verify 模式（日志预审）为 属实 / 误报（误报必填原因）。未决定的行显示“候选·待确认”，顶部显示“已决定 x/N 项”。
   - 辅助：reviewStatus() 统计已决定/剩余/问题；reviewPayload() 生成提交给后端的决定列表。
   - 窄屏（≤720px）每行折成一张卡片，不出现横向滚动。 */

const RT_SETS = {
  adopt: [["confirm", "确认"], ["modify", "修改"], ["reject", "不采纳"], ["unknown", "无法判断"]],
  verify: [["true", "属实"], ["false", "误报"]],
};
const RT_NAME = { confirm: "确认", modify: "修改", reject: "不采纳", unknown: "无法判断", true: "属实", false: "误报" };
const RT_CHIP = { confirm: "green", modify: "blue", reject: "", unknown: "orange", true: "orange", false: "" };
const RT_COLS = { item: "核对项", ai: "AI 整理", ev: "依据", dec: "人工决定" };

// 一行的问题（空字符串 = 没问题）：修改必须有值（数字行须为不小于 0 的数）；误报必须写原因
function reviewProblem(row, d) {
  if (!d || !d.decision) return "";
  if (d.decision === "modify") {
    const v = d.final;
    if (v === undefined || v === null || String(v).trim() === "") return "请填写修改后的值";
    if (row.numeric && (!Number.isFinite(+v) || +v < 0)) return "请填写不小于 0 的数字";
  }
  if (d.decision === "false" && !String(d.reason || "").trim()) return "误报需填写原因";
  return "";
}
// 统计：total=必须决定的行数（optional 行不计）；done=已决定且无问题；remaining=还差几项（含有问题的）
function reviewStatus(rows, dec, mode) {
  const set = RT_SETS[mode || "adopt"].map((x) => x[0]);
  let total = 0, done = 0, problems = 0;
  for (const r of rows) {
    const d = (dec || {})[r.key], ok = !!(d && set.includes(d.decision)) && !reviewProblem(r, d);
    if (!r.optional) total++;
    if (ok && !r.optional) done++;
    if (d && d.decision && reviewProblem(r, d)) problems++;
  }
  return { total, done, remaining: total - done, problems, complete: total === done && problems === 0 };
}
// 提交给后端的决定：[{key, decision, final?, reason?}]；数字行的最终值转成数字
function reviewPayload(rows, dec) {
  const out = [];
  for (const r of rows) {
    const d = (dec || {})[r.key];
    if (!d || !d.decision) continue;
    const o = { key: r.key, decision: d.decision };
    if (d.decision === "modify") o.final = r.numeric ? +d.final : String(d.final).trim();
    if (d.decision === "false") o.reason = String(d.reason || "").trim();
    out.push(o);
  }
  return out;
}
// 从后端已保存的决定（rows[].saved）还原本地决定表
function reviewFromSaved(rows) {
  const m = {};
  for (const r of rows) if (r.saved) m[r.key] = { decision: r.saved.decision, final: r.saved.final === null || r.saved.final === undefined ? "" : r.saved.final, reason: r.saved.reason || "" };
  return m;
}

const ReviewTable = {
  props: {
    title: String, rows: { type: Array, required: true }, modelValue: { type: Object, default: () => ({}) },
    mode: { type: String, default: "adopt" }, readonly: Boolean, bulk: Boolean, cols: { type: Object, default: () => RT_COLS }, hint: String,
  },
  emits: ["update:modelValue"],
  template: `<div :class="['rt', {ro: readonly}]">
    <div class="rt-head"><b v-if="title">{{ title }}</b>
      <span :class="['rt-count', {ok: st.complete}]">已决定 {{ st.done }}/{{ st.total }} 项</span>
      <span class="rt-bar" aria-hidden="true"><i :style="{width: pctDone + '%'}"></i></span><div class="grow"></div>
      <button class="btn ghost sm" v-if="bulk && !readonly && bulkable.length" @click="bulkConfirm">无存疑项一键确认（{{ bulkable.length }}）</button></div>
    <div class="tiny muted rt-hint" v-if="hint">{{ hint }}</div>
    <div class="rt-grid" role="table">
      <div class="rt-tr rt-th" role="row"><div role="columnheader">{{ cols.item }}</div><div role="columnheader">{{ cols.ai }}</div><div role="columnheader">{{ cols.ev }}</div><div role="columnheader">{{ cols.dec }}</div></div>
      <div v-for="r in rows" :key="r.key" :class="['rt-tr', rowCls(r)]" role="row">
        <div class="rt-c rt-item" role="cell"><b>{{ r.label }}</b><div class="tiny muted" v-if="r.sub">{{ r.sub }}</div>
          <span class="chip orange" v-if="!decided(r) && !r.optional && !readonly">候选·待确认</span>
          <span :class="['chip', RT_CHIP[cur(r).decision]]" v-else-if="cur(r).decision">{{ RT_NAME[cur(r).decision] }}</span></div>
        <div class="rt-c rt-ai" :data-l="cols.ai" role="cell">
          <div class="rt-aiv" v-if="r.ai_text !== null && r.ai_text !== undefined && r.ai_text !== ''">{{ r.ai_text }}</div><div class="rt-aiv muted" v-else>AI 未给出</div>
          <div class="rt-flag" v-if="r.flag"><ic n="alert"></ic>{{ r.flag }}</div><div class="tiny muted" v-if="r.note">{{ r.note }}</div></div>
        <div class="rt-c rt-ev" :data-l="cols.ev" role="cell">
          <button type="button" class="rt-evb" :aria-expanded="!!opened[r.key]" @click="opened[r.key] = !opened[r.key]">依据 {{ evs(r).length }} 条 {{ opened[r.key] ? '▴' : '▾' }}</button>
          <ul class="rt-evl" v-if="opened[r.key]"><li v-for="(e, i) in evs(r)" :key="i">
            <img v-if="e.thumb || e.url" class="rt-evimg" :src="e.thumb || e.url" alt="" @click="openEv(e)">
            <a v-if="clickable(e)" @click="openEv(e)">{{ e.text }}</a><span v-else>{{ e.text }}</span></li></ul></div>
        <div class="rt-c rt-dec" :data-l="cols.dec" role="cell">
          <template v-if="readonly"><span class="small">{{ decText(r) }}</span></template>
          <template v-else>
            <div class="rt-seg" role="group" :aria-label="r.label + ' 的人工决定'"><button type="button" v-for="o in optsOf(r)" :key="o[0]" :class="{on: cur(r).decision === o[0]}" @click="pick(r, o[0])">{{ o[1] }}</button></div>
            <input v-if="cur(r).decision === 'modify'" class="in rt-in" :type="r.input || (r.numeric ? 'number' : 'text')" :step="r.numeric ? 'any' : null" :min="r.numeric ? 0 : null" inputmode="decimal"
              :placeholder="r.placeholder || '修改后的值'" :value="cur(r).final" @input="setField(r, 'final', $event.target.value)" :aria-label="r.label + ' 修改后的值'">
            <input v-if="cur(r).decision === 'false'" class="in rt-in" type="text" maxlength="200" placeholder="误报原因（必填）" :value="cur(r).reason" @input="setField(r, 'reason', $event.target.value)" :aria-label="r.label + ' 误报原因'">
            <div class="tiny rt-warn" v-if="problemOf(r)">{{ problemOf(r) }}</div></template></div>
      </div></div>
    <div class="empty small" v-if="!rows.length">没有需要核对的项</div></div>`,
  data() { return { opened: {}, local: { ...(this.modelValue || {}) }, RT_NAME, RT_CHIP }; },
  watch: { modelValue(v) { this.local = { ...(v || {}) }; } },
  computed: {
    st() { return reviewStatus(this.rows, this.local, this.mode); },
    pctDone() { return this.st.total ? Math.round((this.st.done / this.st.total) * 100) : 100; },
    // 一键确认只作用于“AI 有值、无存疑提示、还没决定”的行；有提示的行必须人逐行看
    bulkable() { return this.rows.filter((r) => !r.optional && !this.decided(r) && !r.flag && r.ai_raw !== null && r.ai_raw !== undefined && (this.mode === "adopt")); },
  },
  methods: {
    evs(r) { return r.evidence || []; },
    cur(r) { return this.local[r.key] || {}; },
    decided(r) { const d = this.cur(r); return !!d.decision && !reviewProblem(r, d); },
    problemOf(r) { return reviewProblem(r, this.cur(r)); },
    // r.opts 可限定该行可选的决定；r.modifyLabel 可把“修改”改叫“填写”（AI 没识别出值时）
    optsOf(r) { const all = RT_SETS[this.mode].map((o) => (o[0] === "modify" && r.modifyLabel ? ["modify", r.modifyLabel] : o)); return r.opts ? all.filter((o) => r.opts.includes(o[0])) : all; },
    rowCls(r) { return { flag: !!r.flag, undecided: !this.decided(r) && !r.optional && !this.readonly, bad: !!this.problemOf(r) }; },
    emit(key, v) { this.local = { ...this.local, [key]: v }; this.$emit("update:modelValue", this.local); },  // 先改本地副本再通知父级：连续点击不会互相覆盖
    pick(r, k) {
      const c = this.cur(r);
      if (c.decision === k) return;
      this.emit(r.key, { decision: k, final: k === "modify" ? (c.final !== undefined && c.final !== "" ? c.final : (r.pre !== undefined ? r.pre : (r.ai_raw === null || r.ai_raw === undefined ? "" : r.ai_raw))) : "",
        reason: k === "false" ? (c.reason || "") : "" });
    },
    setField(r, f, v) { this.emit(r.key, { ...this.cur(r), [f]: v }); },
    bulkConfirm() { const m = { ...this.local }; for (const r of this.bulkable) m[r.key] = { decision: "confirm", final: "", reason: "" }; this.local = m; this.$emit("update:modelValue", m); },
    clickable(e) { return !!(e.log_id || e.route || e.url); },
    openEv(e) {
      if (e.log_id) go("log", { id: e.log_id });
      else if (e.route) go(e.route.name, e.route.params || {});
      else if (e.url) store.viewer = e.url;
    },
    decText(r) {
      const d = this.cur(r);
      if (!d.decision) return "未逐条核对";
      if (d.decision === "modify") return `${r.modifyLabel || "修改为"} ${d.final}${r.unit ? " " + r.unit : ""}`;
      if (d.decision === "false") return `误报：${d.reason || ""}`;
      return RT_NAME[d.decision];
    },
  },
};
