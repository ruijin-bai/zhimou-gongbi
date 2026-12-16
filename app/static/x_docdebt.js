/* x_docdebt：部位档案页的“资料欠账”（2026-10-08 增补能力 8，只给工程主管）。
   完工作业（P6 实际完成或周确认累计 100%）缺隐蔽验收记录、相关材料批次未复试的，按作业列出；全部确定性规则。
   统一进入函件原稿核对，按作业和负责单位分别跟踪。 */
const DocDebtCard = {
  template: `<section class="card mt dd-card" v-if="d && d.items.length"><div class="row between"><h2><ic n="folder"></ic> 资料欠账</h2>
      <span class="tiny muted">完工作业 {{ d.summary.acts }} 项 · 缺验收 {{ d.summary.conceal }} · 复试待核 {{ d.summary.material }}</span></div>
    <div class="tiny muted">{{ d.note }}</div>
    <div class="pc-row" v-for="r in d.items" :key="r.code">
      <div class="pc-h"><b><act-name :c="r.code" :n="r.name" :s="r.short_name"></act-name></b><span class="chip">{{ r.part }}</span><span class="tiny muted grow">{{ r.basis }}</span></div>
      <ul class="dd-list"><li v-for="(x, i) in r.debts" :key="i" class="small"><span :class="['chip', x.type === 'conceal' ? 'orange' : 'red']">{{ x.type === 'conceal' ? '验收' : '复试' }}</span> {{ x.text }}</li></ul>
      <div class="pc-a">
        <template v-for="u in r.units" :key="u">
          <button class="btn sm" v-if="r.notices[u]?.letter_id" @click="go('letters',{id:r.notices[u].letter_id})">{{ u }} · {{ r.notices[u].letter_status }} ›</button>
          <button v-else class="btn sm" :disabled="busy" @click="make(r,u)">{{ r.notices[u] ? '继续核对' : '起草补齐通知' }} · {{ u }}</button>
        </template>
        <span class="tiny muted" v-if="!r.units.length">请核对分包技术员的作业范围及批次归属</span>
      </div></div></section>`,
  data: () => ({ d: null, busy: false }),
  mounted() { if (store.me && store.me.user.role === "eng_sup") this.load(); },
  methods: {
    async load() { try { this.d = await GET("/api/doc-debt", { quiet: true }); } catch (_) { this.d = null; } },
    go,
    async make(r, u) {
      this.busy=true;
      try { const d=await POST("/api/gongbi/docs",{kind:"docdebt_notice",ref:r.code+"|"+u});go("reports",{kind:d.kind,doc:d.id}); }
      catch(e){ toast(e.message,true); } finally {this.busy=false;}
    }
  }
};
EXT.slot("bottom:sites", DocDebtCard, { id: "docdebt" });
