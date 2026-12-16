/* x_docreg：收发文登记（RJ 10-11）。项目总经理部收发文清单导入后，在“函件”分区第一个页签展示；分包岗位在“总经部来文”页上方看到与本单位有关的。
   样式沿用预测页“里程碑节点偏差情况”：按月份分组、可收起，每行一份文件，“详情”在抽屉里看完整登记信息。只登记元数据，不含正文。 */
const DocRegister = {
  props: { embed: Boolean },
  template: `<load-state compact v-if="err || !d" :error="err" :loading="!d" @retry="load"></load-state>
  <section class="zb-card fc-wbs-l dr zb-nofill" v-else-if="embed || d.items.length || d.can_import">
    <div class="zb-ch"><ic n="file"></ic><h2>收发文登记</h2><span class="zb-n">{{ d.items.length }}</span><help-tip :text="d.note"></help-tip><span class="grow"></span>
      <div class="seg dr-seg"><button v-for="s in DIRS" :key="s[0]" :class="{on: dir === s[0]}" @click="dir = s[0]; cat = ''; stage = ''">{{ s[1] }}<em>{{ dirN(s[0]) }}</em></button></div>
      <template v-if="d.can_import"><input type="file" ref="f" accept=".csv,.xls,.txt" hidden @change="upload"><button class="btn sm" :disabled="busy" @click="$refs.f.click()"><ic n="arrow-up"></ic>{{ busy ? '导入中' : '导入清单' }}</button></template></div>
    <div v-if="d.can_import && (receipt || importError)" class="dr-receipt" :class="{bad:importError}" :role="importError?'alert':'status'">
      <button class="btn sm ghost" @click="receipt=null;importError=''" aria-label="关闭导入结果"><ic n="x"></ic></button>
      <template v-if="importError"><b>导入未完成</b><p>{{importError}}</p>
        <button class="btn sm" :disabled="busy" @click="$refs.f.click()">重新选文件</button></template>
      <template v-else><b>{{receipt.name}}</b><p>录入或更新 {{receipt.kept}} 份 · 跳过 {{receipt.skipped.length}} 份</p>
        <details v-if="receipt.skipped.length"><summary>查看跳过原因</summary>
          <ul><li v-for="(row,i) in receipt.skipped" :key="i">{{row.code}} · {{row.title}}<small>{{row.why}}</small></li></ul>
        </details>
      </template>
    </div>
    <div class="dr-chips" v-if="d.items.length">
      <input type="search" class="in dr-search" aria-label="搜索收发文" placeholder="标题、文号或单位" v-model.trim="q"><button v-for="k in stages" type="button" :class="['dr-chip',{on:stage===k}]" @click="stage=stage===k?'':k">{{ labels[k] }} <b>{{ base.filter(x=>step(x)===k).length }}</b></button>
      <button type="button" v-for="c in cats" :key="c.name" :class="['dr-chip', {on: cat === c.name}]" @click="cat = cat === c.name ? '' : c.name">{{ c.name }} <b>{{ c.n }}</b></button></div>
    <div class="fc-wbs-b" v-if="groups.length"><template v-for="g in groups" :key="g.m">
      <div class="fc-wr g zb-fold" @click="fold = { ...fold, [g.m]: !fold[g.m] }"><span class="fc-wn"><ic n="chevron" :class="['zb-car', {rot: !fold[g.m]}]"></ic><ic n="calendar"></ic><b>{{ g.m.replace('-', ' 年 ') }} 月</b><small>收文 {{ g.inN }} · 发文 {{ g.outN }}</small></span><span></span><span></span><span class="fc-wd"></span></div>
      <div class="fc-wr dr-r" v-for="x in (fold[g.m] ? [] : g.items)" :key="x.id"><span class="fc-wn"><span :class="['chip', 'dr-dir', x.direction]">{{ x.direction === 'out' ? '发' : '收' }}</span>
          <span class="dr-t" :title="x.title">{{ x.title }}</span><small class="dr-u" :title="x.from_name + ' → ' + x.to_name">{{ x.from_unit }} → {{ x.to_unit }}</small></span>
        <span class="dr-tags"><span class="chip dr-cat">{{ x.category }}</span><span :class="['chip', x.follow ? (x.follow.state==='assigned'?'orange':'green') : '']">{{ x.follow ? labels[x.follow.state] : (step(x)==='hint'?'建议核阅':x.action) }}</span></span>
        <span class="fc-wp dr-d">{{ (x.doc_date || '').slice(5) }}</span>
        <span class="fc-wd"><button type="button" class="zb-link" @click="open(x)">详情<ic n="chevron"></ic></button></span></div></template></div>
    <div class="zb-empty" v-else>{{ d.items.length ? '没有符合筛选的文件。' : '还没有收发文登记。' }}<template v-if="!d.items.length">{{ d.can_import ? '请选择 OA 导出的 CSV 清单，需含标题、文档编码和收发文方向，最大 5 MB。' : '项目部导入清单后可在此查阅。已确认的函件请按上方文种查看。' }}</template>
      <button type="button" v-else class="zb-link" @click="dir = cat = q = ''; stage = ''">清除筛选</button></div>
    <zb-drawer v-if="cur" :title="cur.title" @close="close"><div class="dr-kv">
      <div><small>收发</small><b>{{ cur.direction === 'out' ? '发文' : '收文' }} · {{ cur.doc_type || '—' }}</b></div>
      <div><small>文档编码</small><b>{{ cur.code }}</b></div><div v-if="cur.sender_ref"><small>发信方编号</small><b>{{ cur.sender_ref }}</b></div>
      <div><small>发文单位</small><b>{{ cur.from_name }}</b></div><div><small>收文单位</small><b>{{ cur.to_name }}</b></div>
      <div v-if="cur.dept || cur.author"><small>发文部门 / 发文人</small><b>{{ [cur.dept, cur.author].filter(Boolean).join(' · ') }}</b></div>
      <div><small>{{ cur.direction === 'out' ? '发文日期' : '收文日期' }}</small><b>{{ cur.doc_date || '—' }}</b></div>
      <div><small>发送方式</small><b>{{ cur.channel || '—' }}</b></div><div v-if="cur.registrar"><small>登记人</small><b>{{ cur.registrar }}</b></div>
      <div><small>归类 / 标题提示</small><b>{{ cur.category }} · {{ cur.action }}</b></div></div>
      <section v-if="d.internal && cur.direction==='in'" class="dr-work">
        <h3>内部办理 · {{ cur.follow ? labels[cur.follow.state] : '未交办' }}</h3>
        <p class="tiny muted">仅记录项目部办理情况。正式回复请在 OA 发文，反馈时可填写文号。</p>
        <div v-for="(f,i) in cur.history" :key="f.version" class="dr-entry">
          <b>{{ f.actor }} · {{ labels[f.state] }}</b><span v-if="f.owner && f.state==='assigned'"> → {{ f.owner }} · 限 {{ f.due_date }}</span>
          <p>{{ f.result || f.task }}</p><small>{{ fmtDT(f.created_at) }}</small>
        </div>
        <div v-if="!mode" class="row wrap">
          <button v-if="cur.can_report" class="btn primary sm" @click="change('reported')">反馈办理结果</button>
          <template v-if="d.can_import">
            <button v-if="cur.follow?.state==='assigned' && !cur.can_report" :disabled="busy" class="btn sm" @click="remind">催办</button>
            <button class="btn sm" @click="change('assigned')">{{ !cur.follow ? '交办' : cur.follow.state==='assigned' ? '改派或调整' : '补充交办' }}</button>
            <button v-if="!cur.follow || cur.follow.state==='assigned'" class="btn sm" @click="change('filed')">{{ cur.follow?'撤回并归档':'阅知归档' }}</button>
          </template>
        </div>
        <work-edit v-else :title="mode==='assigned'?'交办收文':mode==='filed'?'归档收文':'反馈办理结果'" :subtitle="cur.code+' · '+cur.title"
          :busy="busy" :error="formError" :ok="buttons[mode]" @changed="formError=''" @close="mode=''" @save="send">
          <div class="dr-assignment" v-if="mode==='assigned'">
            <div class="field"><label class="f">承办人</label><select class="in" required v-model="owner"><option disabled value="">请选择本项目主管</option>
              <option v-for="o in d.handlers" :value="o.id">{{o.name}} · {{o.role==='eng_sup'?'工程主管':'安全主管'}}</option></select></div>
            <div class="field"><label class="f">办理期限</label><input class="in" required type="date" :min="today()" v-model="due"></div>
          </div>
          <p v-else-if="cur.follow?.task" class="dr-task">{{cur.follow.owner}} · {{cur.follow.task}} · 限 {{cur.follow.due_date}}</p>
          <div class="field"><label class="f">{{ prompts[mode] }}</label><textarea class="in" rows="4" required maxlength="500" v-model.trim="note"></textarea></div>
          <div class="small muted" v-if="mode==='filed' && cur.follow?.state==='assigned'">归档将撤回当前交办，承办人会收到通知。</div>
          <div class="small muted" v-else>{{mode==='assigned'?'保存后进入承办人待办。':'反馈将回到交办人。正式回复仍需在 OA 发文。'}}</div>
        </work-edit>
      </section>
      <p class="tiny muted mt">{{ d.note }}</p></zb-drawer></section>`,
  data: () => ({ d: null, err: null, q: "", dir: "", cat: "", stage: "", mode:"", owner:"", due:"", note:"",
    receipt:null,importError:"",formError:"",labels: { hint:"建议核阅", assigned:"办理中", reported:"已反馈", filed:"已归档" },
    prompts: {assigned:"办理要求",reported:"处理结果及依据",filed:"无需继续办理的原因"},
    buttons: {assigned:"确认交办",reported:"提交反馈",filed:"确认归档"}, fold: {}, cur: null, busy: false, DIRS: [["", "全部"], ["in", "收文"], ["out", "发文"]] }),
  computed: {
    base() { return (this.d ? this.d.items : []).filter((x) => !this.dir || x.direction === this.dir); },
    cats() { const m = new Map(); for (const x of this.base) m.set(x.category, (m.get(x.category) || 0) + 1); return [...m].map(([name, n]) => ({ name, n })).sort((a, b) => b.n - a.n); },
    stages() { return this.dir==="out" ? [] : this.d.internal ? ["assigned","reported","hint","filed"] : ["hint"]; },
    shown() { return this.base.filter((x) => (!this.q || [x.title,x.code,x.sender_ref,x.from_name,x.to_name,x.from_unit,x.to_unit,x.follow?.owner,x.follow?.task,x.follow?.result].join(" ").toLowerCase().includes(this.q.toLowerCase())) && (!this.cat || x.category === this.cat) && (!this.stage || this.step(x)===this.stage)); },
    groups() {
      const m = new Map();
      for (const x of this.shown) { const k = (x.doc_date || "未注明").slice(0, 7); if (!m.has(k)) m.set(k, { m: k, items: [], inN: 0, outN: 0 }); const g = m.get(k); g.items.push(x); g[x.direction === "out" ? "outN" : "inN"]++; }
      return [...m.values()];
    },
  },
  async mounted() {
    await this.load();
    const p = store.route.params || {};
    if(p.assigned) this.stage="assigned";
    if(p.reg && this.d) { const row=this.d.items.find(x=>x.id===Number(p.reg)); if(row) this.open(row); else toast("未找到该收文，请核对当前项目",true); }
  },
  methods: {
    fmtDT,today,
    step(x){ return x.follow?.state || (["需办理","需审核","需配合"].includes(x.action)?"hint":""); },
    open(x){ this.cur=x; this.mode=""; },
    close(){
      if (this.busy || (this.mode && this.note && !window.confirm("尚有未提交的办理内容，确认放弃？"))) return;
      this.open(null);
    },
    change(mode){
      const f=this.cur.follow;
      this.formError="";this.mode=mode; this.owner=f?.owner_id||""; this.due=f?.due_date||"";
      this.note=mode==="assigned" && f?.state==="assigned" ? f.task : "";
    },
    async remind(){
      if(this.busy)return;
      const {id,code,follow}=this.cur;
      const ok=await decideAt({title:"提醒承办人",subject:code+" · "+follow.owner+" · 限 "+follow.due_date,
        help:"仅发站内消息。同一版交办当天只提醒一次，不改变原期限和责任人。",ok:"确认催办",confirmOnly:true});
      if(ok===null)return;
      this.busy=true;
      try{
        const r=await POST("/api/doc-register/"+id+"/followup",{state:"remind",version:follow.version});
        toast(r.repeated?"本次交办今天已提醒":"已提醒承办人");
      }catch(e){toast(e.message,true)}finally{this.busy=false}
    },
    async send(){
      if(this.busy || !this.note) return;
      this.busy=true;
      const id=this.cur.id;
      try {
        this.formError="";await POST("/api/doc-register/"+id+"/followup",{state:this.mode,owner_id:this.owner,due_date:this.due,note:this.note,version:this.cur.follow?.version||0});
        this.mode=""; toast("办理记录已保存");
        await this.load();
        if(this.cur?.id===id) this.open(this.err ? null : this.d.items.find(x=>x.id===id));
      } catch(e){ this.formError=e.message; } finally { this.busy=false; }
    },
    dirN(k) { return (this.d ? this.d.items : []).filter((x) => !k || x.direction === k).length; },
    async load() { this.err = null; try { this.d = await GET("/api/doc-register"); } catch (e) { this.err = e; } },
    async upload(e) {
      const f = e.target.files && e.target.files[0]; if (!f) return;
      e.target.value="";this.receipt=null;this.importError="";
      if(!f.size || f.size>5242880){this.importError="请选择有内容且不超过 5 MB 的 OA 清单";return}
      if(/\.xlsx$/i.test(f.name)){this.importError="请把电子表格另存为 CSV，再选择文件";return}
      const fd = new FormData(); fd.append("file", f); this.busy = true;
      try {
        const r=await POST("/api/doc-register/import",fd);
        this.receipt={name:f.name,kept:r.kept,skipped:r.skipped};
        this.q=this.stage=this.dir=this.cat="";this.fold={};
        await this.load();
      }catch(err){this.importError=err.message}finally{this.busy=false}
    },
  },
};
window.DocRegister = DocRegister;
