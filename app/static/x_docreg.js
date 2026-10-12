/* x_docreg：收发文登记（RJ 10-11）。项目总经理部收发文清单导入后，在“函件”分区第一个页签展示；分包岗位在“总经部来文”页上方看到与本单位有关的。
   样式沿用预测页“里程碑节点偏差情况”：按月份分组、可收起，每行一份文件，“详情”在抽屉里看完整登记信息。只登记元数据，不含正文。 */
const DR_ACT = { "需办理": "red", "需审核": "orange", "需配合": "blue", "阅知": "", "已发出": "green" };
const DocRegister = {
  props: { embed: Boolean },
  template: `<section class="zb-card fc-wbs-l dr" v-if="d && (d.items.length || d.can_import)">
    <div class="zb-ch"><ic n="file"></ic><h2>收发文登记</h2><span class="zb-n">{{ d.items.length }}</span><help-tip :text="d.note"></help-tip><span class="grow"></span>
      <div class="seg dr-seg"><button v-for="s in DIRS" :key="s[0]" :class="{on: dir === s[0]}" @click="dir = s[0]">{{ s[1] }}<em>{{ dirN(s[0]) }}</em></button></div>
      <template v-if="d.can_import"><input type="file" ref="f" accept=".csv,.xls,.txt" hidden @change="upload"><button class="btn sm" :disabled="busy" @click="$refs.f.click()"><ic n="arrow-up"></ic>{{ busy ? '导入中' : '导入清单' }}</button></template></div>
    <div class="dr-chips" v-if="d.items.length"><button type="button" :class="['dr-chip', 'todo', {on: onlyTodo}]" @click="onlyTodo = !onlyTodo">待办理 <b>{{ todoN }}</b></button>
      <button type="button" v-for="c in cats" :key="c.name" :class="['dr-chip', {on: cat === c.name}]" @click="cat = cat === c.name ? '' : c.name">{{ c.name }} <b>{{ c.n }}</b></button></div>
    <div class="fc-wbs-b" v-if="groups.length"><template v-for="g in groups" :key="g.m">
      <div class="fc-wr g zb-fold" @click="fold = { ...fold, [g.m]: !fold[g.m] }"><span class="fc-wn"><ic n="chevron" :class="['zb-car', {rot: !fold[g.m]}]"></ic><ic n="calendar"></ic><b>{{ g.m.replace('-', ' 年 ') }} 月</b><small>收文 {{ g.inN }} · 发文 {{ g.outN }}</small></span><span></span><span></span><span class="fc-wd"></span></div>
      <div class="fc-wr dr-r" v-for="x in (fold[g.m] ? [] : g.items)" :key="x.id"><span class="fc-wn"><span :class="['chip', 'dr-dir', x.direction]">{{ x.direction === 'out' ? '发' : '收' }}</span>
          <span class="dr-t" :title="x.title">{{ x.title }}</span><small class="dr-u" :title="x.from_name + ' → ' + x.to_name">{{ x.from_unit }} → {{ x.to_unit }}</small></span>
        <span class="dr-tags"><span class="chip dr-cat">{{ x.category }}</span><span :class="['chip', DR_ACT[x.action] || '']">{{ x.action }}</span></span>
        <span class="fc-wp dr-d">{{ (x.doc_date || '').slice(5) }}</span>
        <span class="fc-wd"><button type="button" class="zb-link" @click="cur = x">详情<ic n="chevron"></ic></button></span></div></template></div>
    <div class="zb-empty" v-else>{{ d.items.length ? '没有符合筛选的文件。' : '还没有收发文登记。点右上角“导入清单”，选 OA 导出的收发文清单（CSV）。' }}</div>
    <zb-drawer v-if="cur" :title="cur.title" @close="cur = null"><div class="dr-kv">
      <div><small>收发</small><b>{{ cur.direction === 'out' ? '发文' : '收文' }} · {{ cur.doc_type || '—' }}</b></div>
      <div><small>文档编码</small><b>{{ cur.code }}</b></div><div v-if="cur.sender_ref"><small>发信方编号</small><b>{{ cur.sender_ref }}</b></div>
      <div><small>发文单位</small><b>{{ cur.from_name }}</b></div><div><small>收文单位</small><b>{{ cur.to_name }}</b></div>
      <div v-if="cur.dept || cur.author"><small>发文部门 / 发文人</small><b>{{ [cur.dept, cur.author].filter(Boolean).join(' · ') }}</b></div>
      <div><small>{{ cur.direction === 'out' ? '发文日期' : '收文日期' }}</small><b>{{ cur.doc_date || '—' }}</b></div>
      <div><small>发送方式</small><b>{{ cur.channel || '—' }}</b></div><div v-if="cur.registrar"><small>登记人</small><b>{{ cur.registrar }}</b></div>
      <div><small>归类 / 办理提示</small><b>{{ cur.category }} · {{ cur.action }}</b></div></div>
      <p class="tiny muted mt">{{ d.note }}</p></zb-drawer></section>`,
  data: () => ({ d: null, dir: "", cat: "", onlyTodo: false, fold: {}, cur: null, busy: false, DR_ACT, DIRS: [["", "全部"], ["in", "收文"], ["out", "发文"]] }),
  computed: {
    base() { return (this.d ? this.d.items : []).filter((x) => !this.dir || x.direction === this.dir); },
    cats() { const m = new Map(); for (const x of this.base) m.set(x.category, (m.get(x.category) || 0) + 1); return [...m].map(([name, n]) => ({ name, n })).sort((a, b) => b.n - a.n); },
    todoN() { return this.base.filter((x) => ["需办理", "需审核", "需配合"].includes(x.action)).length; },
    shown() { return this.base.filter((x) => (!this.cat || x.category === this.cat) && (!this.onlyTodo || ["需办理", "需审核", "需配合"].includes(x.action))); },
    groups() {
      const m = new Map();
      for (const x of this.shown) { const k = (x.doc_date || "未注明").slice(0, 7); if (!m.has(k)) m.set(k, { m: k, items: [], inN: 0, outN: 0 }); const g = m.get(k); g.items.push(x); g[x.direction === "out" ? "outN" : "inN"]++; }
      return [...m.values()];
    },
  },
  mounted() { this.load(); },
  methods: {
    dirN(k) { return (this.d ? this.d.items : []).filter((x) => !k || x.direction === k).length; },
    async load() { try { this.d = await GET("/api/doc-register"); } catch (_) { this.d = null; } },
    async upload(e) {
      const f = e.target.files && e.target.files[0]; if (!f) return;
      const fd = new FormData(); fd.append("file", f); this.busy = true;
      try { const r = await POST("/api/doc-register/import", fd); toast(`已录入 ${r.kept} 份` + (r.skipped.length ? `，${r.skipped.length} 份行政类或重复文件未录入` : "")); await this.load(); }
      catch (err) { toast(err.message, true); } finally { this.busy = false; e.target.value = ""; }
    },
  },
};
window.DocRegister = DocRegister;
