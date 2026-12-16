/* 班组、工程主管与报告使用同一条业务记录。读取依据不替审核人选择结论。 */
const FieldEvidence = {
  props: { id:[Number,String], version:Number, code:String, compact:Boolean, photoId:[Number,String] },
  data:() => ({ d:null, missing:false, error:"", seq:0, photo:0 }),
  template:`<section class="field-proof" aria-live="polite">
    <div v-if="error" role="alert">{{ error }} <button type="button" class="zb-link" @click="load">重新读取</button></div>
    <div v-else-if="!d" class="tiny muted">正在读取现场依据…</div>
    <div v-else-if="version != null && version !== d.version" class="banner warn">原记录已更新。此处保留生成报表时的数字，不用新记录替代原依据。</div>
    <template v-else>
      <div class="field-image" v-if="d.photos.length">
        <button type="button" class="field-photo-open" @click="store.viewer=frame.url" title="查看带水印原图">
          <img :src="frame.thumb" :key="frame.id" alt="施工日志附图" @error="missing=true" v-if="!missing"><span v-else>缩略图缺失，查看原图</span>
          <span class="field-photo-num"><ic n="camera"></ic>{{ photo+1 }} / {{ d.photos.length }}</span>
        </button>
        <div class="field-slide" v-if="d.photos.length>1">
          <button type="button" v-for="(p,i) in d.photos" :key="p.id" :aria-pressed="photo===i" @click="photo=i;missing=false">{{ i+1 }}</button>
        </div>
      </div>
      <div class="field-copy">
        <header><b>{{ d.author.name }}</b><span>{{ d.log_date }} · L{{ d.id }}</span>
          <a v-if="!compact" class="zb-link" :href="'#/log?id='+d.id" target="_blank" rel="noopener" title="在新窗口查看，不丢失当前复核结果">查看日报<ic n="chevron"></ic></a>
        </header>
        <p v-if="d.voice_text" class="field-original">{{ recordText(d.voice_text) }}</p>
        <p v-else-if="d.imported && imported.length" class="field-original"><b>Excel 日报 · 施工内容</b><br>{{imported.join('；')}}</p>
        <p v-else-if="d.imported">来自 Excel 日报，以下为日志已采用的数据。</p>
        <p v-else>{{ recordText(d.content?.summary) || (d.photos.length ? '本日仅附现场影像' : '没有可展示的原始文字') }}</p>
        <div v-for="n in recordings" :key="n.id" class="field-recording">
          <small>{{n.time}} · 原声及转写</small>
          <p v-if="!d.voice_text?.includes(n.text)">{{recordText(n.text)}}</p>
          <audio v-for="a in n.audio" :key="a" controls preload="none" :aria-label="n.time+' 原声'" :src="'/api/quick/voice/'+a+'/audio'"></audio>
        </div>
        <p v-for="line in excel" :key="line" class="field-original">{{line}}</p>
        <div class="field-marks">
          <span v-for="(r,i) in rows" :key="i">{{ r.activity_short || r.activity_code || '未挂接作业' }} <b>{{ value(r) }}</b></span>
          <span v-for="(r,i) in d.content?.labor || []" :key="'l'+i">{{ r.trade }} <b>{{r.count ?? '—'}} 人</b></span>
          <span v-for="(r,i) in d.content?.machinery || []" :key="'m'+i">{{ r.name }} <b>{{r.count ?? '—'}} 台</b></span>
        </div>
        <small v-if="d.photos.length && code">本日日志附图，需核实与作业的对应关系</small>
      </div>
    </template>
  </section>`,
  computed:{
    store:()=>store, frame(){return this.d.photos[this.photo];},
    recordings(){return (this.d.notes||[]).filter(n=>n.audio?.length);},
    excel(){return Object.entries(this.d.excel_rows||{}).filter(([key])=>!this.code||key===this.code||key==="未计量"&&!this.compact)
      .flatMap(([key,lines])=>lines.map(line=>key+' · '+line));},
    imported(){return [...new Set((this.d.content?.works||[]).filter(w=>w.sources?.includes("X") && (!this.code || this.code===w.activity_code)).map(w=>w.desc||w.process).filter(Boolean))];},
    rows(){return (this.d.content?.progress||[]).filter(p=>!this.code || p.activity_code===this.code);}
  },
  watch:{id:{immediate:true,handler(){this.load();}}},
  methods:{
    go, value(r){return [r.qty == null ? "" : r.qty+" "+(r.unit||""),r.pct == null ? "" : "累计 "+r.pct+"%"].filter(Boolean).join(" · ")||"数量待核";},
    async load(){
      const seq=++this.seq; this.d=null; this.error=""; this.photo=0; this.missing=false;
      try { const d=await GET("/api/logs/"+this.id,{quiet:true}); if(seq===this.seq){
        this.photo=this.photoId==null?0:Math.max(0,(d.photos||[]).findIndex(x=>String(x.id)===String(this.photoId)));
        this.d=d;
      } }
      catch(e){ if(seq===this.seq)this.error=e.message||"现场记录未能读取"; }
    }
  }
};

// 只引用逐项决定原值，不拿某一天的数量反推 AI 建议。
const FieldDecision = {
  props:{choice:Object, qty:Number, unit:String},
  computed:{
    difference(){
      const a=this.choice?.ai, b=this.qty;
      if(this.choice?.decision!=="modify" || !Number.isFinite(a) || !Number.isFinite(b) || a===b)return "";
      const v=Number(Math.abs(b-a).toFixed(6));
      return v ? (b<a?"调减 ":"调增 ")+v+" "+(this.unit||"") : "";
    }
  },
  template:`<div class="field-decision" v-if="choice && choice.final===qty && qty!=null && ['confirm','modify'].includes(choice.decision)">
    <span>周汇总建议 <b>{{ choice.ai==null ? '未提取' : choice.ai+' '+(unit||'') }}</b></span>
    <ic n="chevron"></ic><span>{{choice.decision==='modify'?'技术员改为':'技术员确认'}} <b>{{qty}} {{unit}}</b></span>
    <span class="field-change" v-if="difference">{{ difference }}</span>
    <span class="field-why" v-if="choice.correction_reason">改量依据　{{choice.correction_reason}}</span>
  </div>`
};

const FieldReview = {
  components:{FieldEvidence,FieldDecision},
  props:{log:Object, left:Number},
  data:()=>({selected:0,target:null,busy:false,err:"",request:0}),
  template:`<section class="field-review">
    <div class="field-band">
      <div class="field-band-text"><h2>{{ log.period==='week' ? '周进度复核' : '施工日志复核' }} <span>{{ STATUS[log.status] }}</span></h2>
        <div>{{ log.author.name }}　{{ log.log_date }}{{ log.period_end && log.period_end!==log.log_date ? ' 至 '+log.period_end : '' }}</div>
      </div>
      <div v-if="log.status==='approved'" class="field-handoff">
        <div v-if="err" role="alert">{{err}} <button class="field-next" type="button" @click="check">重试</button></div>
        <template v-else-if="target">
          <div><b>{{target.start.slice(5)}} 至 {{target.end.slice(5)}} · 项目周报</b>
            <small v-if="!target.count">没有可用日报，请先核对本期记录</small>
            <small v-else>{{target.count}} 份日报{{target.pending?'，其中 '+target.pending+' 份待审':'' }}{{last && !last.current?' · 已有版本需重新核对':''}}</small>
          </div>
          <button v-if="last && !last.current" type="button" class="field-older" @click="open(last.id)">查看原稿</button>
          <button v-if="target.count" type="button" class="field-next" :disabled="busy" @click="draft"><ic :n="last?.current ? 'file' : 'sparkles'"></ic>
            {{ busy ? '正在起草…' : last?.current ? (last.status==='published' ? '查看已发布周报' : '继续编辑周报') : last ? '另起新版周报' : '起草项目周报' }}</button>
        </template>
        <span v-else>正在核对同周期周报…</span>
      </div>
      <div v-else-if="left" class="field-status"><b>待决定 {{ left }} 项</b><button class="field-next" type="button" @click="$emit('locate')">核对预审意见<ic n="chevron"></ic></button></div>
      <b v-else-if="!log.dq">暂无预审结论，请人工核对</b>
      <b v-else>请依据现场记录作出决定</b>
    </div>
    <div class="field-sides" v-if="log.period==='week'">
      <div class="field-origin">
        <header class="field-unit"><h3>现场依据</h3>
          <div class="field-days" v-if="days.length"><button type="button" v-for="(day,i) in days" :key="day.log_id" :aria-pressed="current?.log_id===day.log_id" @click="selected=day.log_id">{{'D'+(i+1)}}　{{day.date.slice(5)}}</button></div>
        </header>
        <field-evidence v-if="current" :id="current.log_id"></field-evidence>
        <div v-else class="zb-empty">没有关联日报，请按周确认中的补充记录核实。</div>
      </div>
      <div class="field-final">
        <header class="field-unit"><h3>{{log.status==='approved'?'核定工程量':'本周自报工程量'}}</h3><span>按作业计入进度</span></header>
        <div class="field-qtylist">
          <div v-for="(r,i) in active" :key="i" class="field-qty">
            <div>{{ r.activity_short || r.activity_code }}<small>{{r.activity_code}}</small>
              <field-decision :choice="log.week_choices?.[r.activity_code]" :qty="r.qty" :unit="r.unit"></field-decision>
            </div>
            <strong v-if="r.qty != null">{{r.qty}} <small>{{r.unit}}</small></strong>
            <strong v-else-if="r.pct != null"><small>累计</small> {{r.pct}}%</strong>
            <span v-else>未填数量</span>
          </div>
          <div class="zb-empty" v-if="!active.length">本次没有计入进度的工程量。</div>
        </div>
        <div class="field-warning" v-if="log.dq">
          <b>预审意见<span v-if="log.dq.score != null"> · {{log.dq.score}} 分</span></b>
          <span v-if="log.dq.risk" :class="['chip', {low:'green',medium:'orange',high:'red'}[log.dq.risk]]">{{ {low:'低风险，仍需核实',medium:'有待核实项',high:'高风险'}[log.dq.risk] }}</span>
          <p>{{log.dq.summary || '请核实下方检查项'}}</p>
          <p v-for="(t,i) in log.dq.focus" :key="i">{{t}}</p>
          <template v-if="!log.dq_review?.rows?.length"><p v-for="(item,i) in log.dq.checks" :key="'rule'+i">{{item.message}}</p></template>
        </div>
        <small>当日记录用于对照，人工更正、跨日汇总以周确认单为准。</small>
      </div>
    </div>
    <div class="field-origin" v-else-if="log.imported">
      <header class="field-unit"><h3>Excel 原表核对</h3><span>日报 L{{log.id}} · v{{log.version}}</span></header>
      <div class="field-copy" v-for="(lines,code) in log.excel_rows" :key="code">
        <b>{{code}}</b><p class="field-original" v-for="line in lines" :key="line">{{line}}</p>
      </div>
    </div>
  </section>`,
  computed:{
    STATUS:()=>STATUS, last(){return this.target?.latest;},
    days(){return (this.log.days||[]).filter(d=>d.log_id);},
    current(){return this.days.find(d=>d.log_id===this.selected)||this.days.find(d=>d.photos)||this.days.find(d=>d.summary)||this.days[0];},
    active(){return this.log.progress_rows?.active||[];}
  },
  watch:{log:{immediate:true,handler(){this.check();}}},
  methods:{
    async check(){
      const n=++this.request;this.target=null;this.err="";
      if(this.log.status!=="approved")return;
      try {const t=await GET("/api/logs/"+this.log.id+"/weekly-report",{quiet:true});if(n===this.request)this.target=t;}
      catch(e){if(n===this.request)this.err=e.message;}
    },
    open(id){go("report",{id});},
    async draft(){
      if(this.last?.current)return this.open(this.last.id);
      if(this.busy)return;
      this.busy=true;
      try{
        const d=await POST("/api/reports",{kind:"week",from_log:this.log.id,previous_id:this.last?.id||null});
        if(String(store.route.params?.id)===String(this.log.id) && store.route.name==="log")this.open(d.id);
      } catch(e){toast(e.message,true);await this.check();}
      finally{this.busy=false;}
    }
  }
};

// 工程量表的单行来源。按入账行逐项展示，周量绝不分摊成日报量。
const FieldDossier = {
  components:{FieldEvidence,FieldDecision},
  props:{facts:Object, code:String, projecting:Boolean, source:Object},
  emits:["close"],
  template:`<zb-drawer :wide="true" title="工程量依据" @close="$emit('close')">
    <div :class="['field-dossier',{'stage-proof':projecting}]" v-if="item">
      <header class="field-band"><div class="field-band-text">
        <h2>{{ item.name }}</h2><div>{{code}}　{{facts.period_start}} 至 {{facts.period_end}}</div>
      </div><div class="field-sum"><b v-for="(q,i) in item.qty" :key="i">{{q.qty}} {{q.unit}}</b>
        <span v-if="item.end_pct != null">期末累计 {{item.end_pct}}%</span></div></header>
      <div class="field-audit-head"><b>成稿依据</b>
        <span>{{entries.length}} 条入账记录</span>
        <span v-if="entries.some(e=>e.origin==='self')">含未核定自报量</span>
      </div>
      <div class="field-sources">
        <button type="button" v-for="(e,i) in entries" :key="i" :aria-pressed="i===selected" @click="select(i)">
          <span><b>{{ e.period==='week'?'周确认':'日报' }} L{{e.log_id}} · v{{e.version}}</b><template v-if="e.origin"> · {{ e.origin==='approved'?'核定':'自报' }}</template><small>入账日 {{e.date}} · {{e.company || "归属待核"}}{{ e.unit_source ? " · "+e.unit_source : "" }}</small></span>
          <strong>{{ e.qty==null ? '' : e.qty+' '+(e.unit||'') }}<small v-if="e.pct!=null">累计 {{e.pct}}%</small></strong>
        </button>
      </div>
      <template v-if="entry">
        <field-decision :choice="entry.choice && {...entry.choice, correction_reason:entry.correction_reason}" :qty="entry.qty" :unit="entry.unit"></field-decision>
        <p v-if="entry.confirmed_by" class="field-sign">确认人　{{entry.confirmed_by}}　{{entry.confirmed_at?.slice(0,16).replace('T',' ')}}</p>
        <details v-if="entry.excel_rows?.length" class="field-excel">
          <summary>成稿时的 Excel 依据 · {{entry.excel_rows.length}} 条</summary>
          <p class="field-original" v-for="line in entry.excel_rows" :key="line">{{line}}</p>
        </details>
        <div class="field-unit"><h3>对照现场日报</h3><small class="muted" v-if="entry.period==='week'">仅作核对，不重复计入</small><div class="field-days">
          <button v-for="d in days" :key="d.id" type="button" :aria-pressed="active?.id===d.id" @click="day=d.id">{{ d.date.slice(5) }} · L{{ d.id }}</button>
        </div></div>
        <field-evidence v-if="active" :id="active.id" :version="active.version" :photo-id="active.id===source?.day?.id?source.photoId:null" :code="code" compact></field-evidence>
        <div class="zb-empty" v-else>没有同一填报人、同周期、同作业编码的日报工程量。请核对计入记录中的补充或更正。</div>
        <a class="zb-link field-new" :href="'#/log?id='+entry.log_id" target="_blank" rel="noopener">新窗口核对计入记录 L{{ entry.log_id }}（当前版本）<ic n="chevron"></ic></a>
      </template>
      <div v-else class="zb-empty">本版未保存对应的入账行。</div>
    </div>
  </zb-drawer>`,
  data:()=>({selected:0,day:null}),
  computed:{
    item(){return this.facts.progress.find(x=>x.code===this.code);},
    index(){return this.facts.field_index || this.facts.quantity_sources || {entries:[],days:[]};},
    entries(){return this.index.entries.filter(e=>e.code===this.code);},
    entry(){return this.entries[this.selected];},
    days(){const ids=new Set(this.entry?.days||[]);return this.index.days.filter(d=>ids.has(d.id));},
    active(){return this.days.find(d=>d.id===this.day)||this.days[0];}
  },
  created(){
    if(!this.source)return;
    const i=this.entries.indexOf(this.source.entry);
    if(i>=0){this.selected=i;this.day=this.source.day.id;}
  },
  methods:{select(i){this.selected=i;this.day=null;}}
};

// 复核按原任务数据分发，不产生第二份待办。单份低风险日志仍可在原待办里一键通过。
const FieldQueue = {
  props:{items:Array,incoming:Number},
  template:`<div class="field-queue" v-if="jobs.length">
    <div><h2><span v-if="incoming && jobs.some(j=>j.id===incoming)" class="field-new-in" role="status">新提交</span>现场提交 · 待复核 {{jobs.length}} 份</h2>
      <button type="button" v-if="jobs.length===1" @click="open(jobs[0].id)">{{jobs[0].title}} <ic n="chevron"></ic></button>
      <select v-else v-model="chosen" aria-label="选择要复核的记录"><option v-for="j in jobs" :key="j.id" :value="j.id">{{j.title}}</option></select>
    </div>
    <button class="btn" type="button" @click="open(chosen || jobs[0].id)">对照现场复核<ic n="chevron"></ic></button>
  </div>`,
  data:()=>({chosen:0}),
  computed:{
    jobs(){return (this.items||[]).flatMap(a=>a.source==="log_low" ? (a.detail?.records||[]):
      a.source==="log_review" && /^log\?id=\d+$/.test(a.action_route) ? [{id:Number(a.action_route.split("=")[1]),title:a.title}] : []);}
  },
  watch:{
    incoming(id){if(id && this.jobs.some(j=>j.id===id))this.chosen=id;},
    jobs:{immediate:true,handler(v){if(!v.some(j=>j.id===this.chosen))this.chosen=v.find(j=>j.id===this.incoming)?.id||v[0]?.id||0;}}
  },
  methods:{open(id){go("log",{id});}}
};

// 仅在工程主管的管理台和日志列表处于前台时检查。无更新时不读取正文、照片和待办。
const FieldIncoming = {
  emits:["change"],
  data:()=>({offline:false}),
  template:`<div class="field-paused" role="status" v-if="offline">暂时收不到现场更新，保留当前内容。<button type="button" class="zb-link" @click="sync">重试</button></div>`,
  mounted(){
    this.live=true;
    this.sync();
    this.tick=setInterval(this.sync,5000);
    document.addEventListener("visibilitychange",this.sync);
  },
  unmounted(){this.live=false;clearInterval(this.tick);document.removeEventListener("visibilitychange",this.sync);},
  methods:{
    async sync(){
      if(!this.live||this.busy||document.hidden||roleOf()!=="eng_sup")return;
      this.busy=true;
      try{
        const msg=await GET("/api/field-handoff",{quiet:true});
        if(!this.live)return;
        this.offline=false;
        if(this.previous && this.previous.token!==msg.token) {
          this.$emit("change",msg.latest && this.previous.latest!==msg.latest ? msg.latest:null);
        }
        this.previous=msg;
      }catch(_){if(this.live)this.offline=true;}
      finally{this.busy=false;}
    }
  }
};
