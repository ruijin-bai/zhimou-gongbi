/* AI 产出流：各岗位首页顶部——AI 今天替你做了什么 + 要你确认或拍板的事（每条带依据与确认/驳回）。 */

const AiFeed = {
  template: `<div v-if="d" class="ai-feed mb">
  <div class="ai-box">
    <div class="row between wrap"><span class="hd">🤖 AI 今天替你做了什么</span><a class="small" @click="go('agents')">9 个智能体与成效 →</a></div>
    <div class="row wrap mt" v-if="d.did.length"><span class="chip blue did" v-for="a in d.did" :key="a.key" :title="a.did">{{ a.icon }} {{ a.name.replace('Agent', '') }} · {{ a.did }} {{ a.ok }} 次<template v-if="a.runs > a.ok"> <span class="muted">（失败 {{ a.runs - a.ok }}）</span></template></span></div>
    <div class="small muted mt" v-else>今天 AI 还没有新的产出。</div></div>

  <div class="card mt"><div class="row between"><h2>要你确认或拍板的事 <span class="muted small">{{ d.todo.length }}</span></h2><span class="tiny muted">AI 起草并给出依据，最终由你决定；驳回须写原因，用来改进 AI</span></div>
    <div class="queue-item feed-item" v-for="i in d.todo" :key="i.type + i.id">
      <span :class="['lv-dot', i.level]"></span>
      <div class="grow"><div class="small"><span class="chip">{{ i.agent }}</span> <b>{{ i.title }}</b></div>
        <div class="tiny muted" v-if="i.detail">依据：{{ i.detail }}</div>
        <div class="tiny" v-if="i.suggest">AI 建议：{{ i.suggest }}</div>
        <div class="row wrap mt">
          <template v-if="i.type === 'alert' && can('progress_ops')"><button class="btn primary sm" :disabled="busy" @click="alertDo(i, 'confirmed')">采纳预警</button><button class="btn sm" :disabled="busy" @click="alertDo(i, 'false_alarm')">误报</button></template>
          <template v-else-if="i.type === 'finding' && i.status === 'rectifying' && canFinding(i)"><button class="btn primary sm" :disabled="busy" @click="findDo(i, 'resolved')">确认闭环</button><button class="btn sm" :disabled="busy" @click="findDo(i, 'open')">退回重改</button></template>
          <template v-else-if="i.type === 'finding' && canFinding(i)"><button class="btn sm" :disabled="busy" @click="findDo(i, 'dismissed')">AI 判断不对</button></template>
          <button class="btn sm" @click="open(i.link)">看依据 / 去处置</button></div></div></div>
    <div class="empty small" v-if="!d.todo.length">AI 暂时没有需要你拍板的事项 ✓</div></div></div>`,
  data: () => ({ d: null, busy: false }),
  mounted() { this.load(); },
  methods: {
    go, can,
    async load() { this.d = await GET("/api/ai/feed"); },
    open(link) { const [n, qs] = link.split("?"); const [, id] = (qs || "").split("="); go(n, id ? { id } : {}); },
    canFinding(i) { return can(i.agent_key === "safety" ? "site_safety" : "site_quality"); },
    async run(fn, msg) {
      this.busy = true;
      try { await fn(); toast(msg); await this.load(); } catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
    async alertDo(i, status) {
      let note = "";
      if (status === "false_alarm") { note = prompt("误报原因（用于优化阈值）：") || ""; if (!note.trim()) return; }
      await this.run(() => POST(`/api/alerts/${i.id}/feedback`, { status, note }), status === "confirmed" ? "已采纳" : "已标记误报");
    },
    async findDo(i, status) {
      let note = "";
      if (status === "dismissed") { note = prompt("AI 判断不对的原因（用于改进 Agent）：") || ""; if (!note.trim()) return; }
      await this.run(() => POST(`/api/findings/${i.id}/status`, { status, note }), status === "resolved" ? "已闭环" : status === "open" ? "已退回" : "已驳回");
    },
  },
};

// 全站常驻“问工笔”：港湾侧岗位在任何页面顶部都能直接提问，进入问数页自动发送
const AskBar = {
  template: `<div class="askbar"><span class="ai-mark">💬</span>
    <input class="in grow" v-model="q" @keyup.enter="send" placeholder="问工笔：例如“上周关键作业为什么滞后？”">
    <button class="btn primary sm" :disabled="!q.trim()" @click="send">问</button></div>`,
  data: () => ({ q: "" }),
  methods: { send() { const q = this.q.trim(); if (!q) return; this.q = ""; go("agents", { tab: "ask", q }); } },
};
