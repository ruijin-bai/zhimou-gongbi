/* 需要人作决定时，保留正在处理的对象。只在用户提交后把值交回原业务。 */
function decideAt(options) {
  if (store.decision) return Promise.resolve(null);
  return new Promise(resolve => { store.decision = { ...options, resolve }; });
}
const WorkDecision = {
  props:['task'],
  data(){return {value:String(this.task.value ?? ''), query:'',note:'',err:'',discard:false,saving:false,conflict:false};},
  computed:{
    allowed(){ return this.task.choices?.filter(c=>c.label.toLowerCase().includes(this.query.trim().toLowerCase())) || []; },
    valid(){ return !this.conflict && !this.saving && (!this.task.required || !!String(this.value).trim()) && (!this.task.choices || this.allowed.some(c=>String(c.id)===this.value)); }
  },
  template: `<teleport to="body">
    <dialog class="work-dialog" aria-labelledby="work-title" ref="dialog" @cancel.prevent="cancel">
      <form @submit.prevent="send">
        <header><h2 id="work-title">{{conflict?'请核对新整改':task.title}}</h2><button class="btn ghost" type="button" aria-label="取消操作" :disabled="saving" @click="cancel"><ic n="x"></ic></button></header>
        <div v-if="conflict" class="work-contents work-conflict">
          <strong>{{task.subject}}</strong>
          <p role="alert">整改依据已变化，旧决定未提交。请对照新照片和退回意见，再重新办理。</p>
          <details v-if="value.trim()"><summary>旧意见草稿 · 不会自动提交</summary><p>{{value}}</p></details>
          <p v-if="err" role="alert">{{err}}</p>
        </div>
        <div v-else class="work-contents" :inert="saving||discard||null">
          <strong v-if="task.subject">{{task.subject}}</strong>
          <p v-if="task.help">{{task.help}}</p>
          <template v-if="task.choices">
            <label>{{task.label}}<input class="in" v-model="query" type="search" placeholder="搜索部位、编号或名称" autofocus></label>
            <label v-for="c in allowed" :key="c.id" class="work-choice"><input name="choice" type="radio" v-model="value" :value="String(c.id)">{{c.label}}</label>
            <p v-if="!allowed.length">没有匹配项，请换个关键词。</p>
          </template>
          <label v-else-if="!task.confirmOnly">{{task.label}}<small v-if="!task.required">（选填）</small>
            <input v-if="task.type" class="in" :type="task.type" :min="task.min" :step="task.step" :required="task.required" v-model="value" autofocus>
            <template v-else><textarea class="in" v-model="value" rows="4" autofocus :required="task.required" :maxlength="task.max||500" :placeholder="task.placeholder" @keydown.ctrl.enter.prevent="send"></textarea><small class="work-count">{{value.length}} / {{task.max||500}}</small></template>
          </label>
          <label v-if="task.noteLabel">{{task.noteLabel}}<small>（选填）</small>
            <textarea class="in" rows="3" v-model.trim="note" maxlength="300"></textarea>
          </label>
          <p v-if="err" role="alert">{{err}}</p>
        </div>
        <footer v-if="conflict" class="work-recover">
          <button type="button" class="btn" :disabled="saving" @click="cancel">稍后核对</button>
          <button type="button" class="btn primary" ref="recover" :disabled="saving" @click="recover">{{saving?'刷新中…':'刷新并对照新整改'}}</button>
        </footer>
        <footer v-else-if="discard" class="edit-discard">
          <b>有未提交的内容</b><button type="button" class="btn" @click="end(null)">放弃修改</button>
          <button type="button" class="btn primary" ref="remain" @click="stay">继续填写</button>
        </footer>
        <footer v-else><button class="btn" type="button" :disabled="saving" @click="cancel">取消</button><button class="btn primary" :disabled="!valid">{{saving?'提交中…':task.ok||task.title}}</button></footer>
      </form>
    </dialog></teleport>`,
  mounted(){this.$refs.dialog.showModal();this.leave=()=>this.end(null,true);window.addEventListener("hashchange",this.leave);},
  unmounted(){window.removeEventListener("hashchange",this.leave);},
  methods:{
    stay(){this.discard=false;this.$nextTick(()=>this.$refs.dialog?.querySelector('textarea,input')?.focus());},
    cancel(){
      if(this.saving)return;
      if(this.conflict){this.end(null);return}
      if(this.discard){this.stay();return}
      if(String(this.value)!==String(this.task.value??"")||this.note){
        this.discard=true;this.$nextTick(()=>this.$refs.remain?.focus());return;
      }
      this.end(null);
    },
    end(value,force=false){if((this.saving&&!force)||this.task!==store.decision)return;this.$refs.dialog.close();store.decision=null;this.task.resolve(value);},
    async recover(){
      if(!this.conflict || this.saving || this.task!==store.decision)return;
      this.saving=true; this.err="";
      try { await this.task.recover(); this.end(null,true); }
      catch(e){
        this.err=e.message||"刷新未完成，请重新尝试";
        this.$nextTick(()=>{this.$refs.recover?.focus();this.$refs.dialog?.querySelector('[role=alert]:last-child')?.scrollIntoView({block:'nearest'});});
      }finally{this.saving=false;}
    },
    async send(){
      if(this.discard||!this.valid)return;
      const value=String(this.value).trim(); this.saving=true;this.err="";
      try{if(this.task.save)await this.task.save(value,this.note);this.end(value,true);}
      catch(e){
        if(this.task===store.decision && this.task.recover && this.task.onConflict?.(e,value)){
          this.conflict=true;this.$nextTick(()=>this.$refs.recover?.focus());return;
        }
        this.err=e.message||"未能提交，请核实后重试";
        this.$nextTick(()=>{
          if(this.task.onConflict)this.$refs.dialog?.querySelector('textarea,input')?.focus({preventScroll:true});
          this.$refs.dialog?.querySelector('[role=alert]')?.scrollIntoView({block:'nearest'});
        });
      }finally{this.saving=false;}
    }
  }
};

/* 单张与整改前后使用相同的原图查看器。缩放保持相对位置，两张原片各自完整显示。 */
const EvidenceViewer = {
  props:["source"],
  data:()=>({z:1,x:0,y:0,failed:{},dragging:false, wipe:false, split:50}),
  computed:{
    pair(){return typeof this.source!=="string" && !!this.source.after;},
    frames(){return this.pair ? [["整改前",this.source.before,this.source.beforeTime],["整改后",this.source.after,this.source.afterTime]] : [["",this.source]];},
    pos(){return {transform:`translate(${this.x*100}%,${this.y*100}%) scale(${this.z})`};}
  },
  template:`<teleport to="body"><dialog class="ev-desk" ref="dialog" :aria-label="pair?'整改前后对照':'查看原图'" @cancel.prevent="close" @keydown.stop="key">
    <header><b>{{pair?'整改前后对照':'查看原图'}}</b><span v-if="pair">{{source.title}}</span>
      <button type="button" @click="close" aria-label="关闭原图"><ic n="x"></ic></button></header>
    <div class="ev-frames" :class="{paired:pair,wipe}" :style="{'--cut':split+'%'}">
      <div class="ev-frame" v-for="row in frames" :key="row[0]+row[1]" :class="{zoomed:z>1,dragging}"
        @pointerdown="start" @pointerup="end" @pointercancel="end" @lostpointercapture="end"
        @pointermove="move" @wheel.prevent="wheel" @dblclick="toggle" >
        <span v-if="row[0]">{{row[0]}}<small v-if="row[2]">{{row[2]}}</small></span>
        <img v-if="!failed[row[1]]" :src="row[1]" :style="pos" draggable="false" :alt="row[0]||'原图'" @error="failed[row[1]]=true;wipe=false">
        <div v-else role="alert">图片无法读取 <button type="button" @click="failed[row[1]]=false">重试</button></div>
      </div>
      <div v-if="wipe" role="slider" class="ev-cut" tabindex="0" aria-label="左侧整改前照片占比"
           :aria-valuenow="split" aria-valuemin="0" aria-valuemax="100" :aria-valuetext="'整改前 '+split+'%，整改后 '+(100-split)+'%'"
           @keydown="adjust" @pointerdown="cut" @pointermove="cut" @dblclick="split=50">
        <span aria-hidden="true">‹　›</span>
      </div>
    </div>
    <footer>
      <div v-if="pair" class="ev-mode" role="group" aria-label="对照方式">
        <button type="button" :aria-pressed="!wipe" @click="wipe=false">并排</button>
        <button type="button" :aria-pressed="wipe" :disabled="Object.values(failed).some(Boolean)" @click="wipe=true;split=50">滑动对照</button>
      </div>
      <small v-if="pair">{{wipe?'拖动中间分界线，照片未自动对齐':'两图同步缩放，拍摄角度可能不同'}}</small><small v-else>双击放大，拖动查看细节</small>
      <div><button type="button" aria-label="缩小" :disabled="z<=1" @click="zoom(z/1.5)">−</button>
      <button type="button" aria-label="重置缩放" title="复位（0）" @click="zoom(1);split=50">{{Math.round(z*100)}}%</button>
      <button type="button" aria-label="放大" :disabled="z>=6" @click="zoom(z*1.5)">＋</button></div>
    </footer>
  </dialog></teleport>`,
  mounted(){ this.points=new Map(); this.$refs.dialog.showModal();window.addEventListener("hashchange",this.close); },
  unmounted(){window.removeEventListener("hashchange",this.close);},
  methods:{
    close(){this.$refs.dialog?.close();store.viewer=null;},
    cut(e){
      const target=e.currentTarget;
      if(e.type==="pointerdown" && e.button===0)target.setPointerCapture(e.pointerId);
      if(!target.hasPointerCapture(e.pointerId))return;
      const box=target.parentElement.getBoundingClientRect();
      this.split=Math.max(0,Math.min(100,Math.round((e.clientX-box.left)*100/box.width)));
    },
    adjust(e){
      const step={ArrowRight:1,ArrowUp:1,ArrowLeft:-1,ArrowDown:-1,PageUp:10,PageDown:-10,Home:-100,End:100}[e.key];
      if(!step)return;
      e.preventDefault();e.stopPropagation();this.split=Math.max(0,Math.min(100,this.split+step));
    },
    bound(x,y){const v=(this.z-1)/2;this.x=Math.max(-v,Math.min(v,x));this.y=Math.max(-v,Math.min(v,y));},
    zoom(next,px=0,py=0){
      const prev=this.z;this.z=Math.max(1,Math.min(6,next));
      this.bound(px-(px-this.x)*this.z/prev,py-(py-this.y)*this.z/prev);
    },
    key(e){
      if(e.key==="+"||e.key==="=")this.zoom(this.z*1.5);
      if(e.key==="-")this.zoom(this.z/1.5);
      if(e.key==="0"){this.zoom(1);this.split=50;}
      if(e.key.startsWith("Arrow")){
        e.preventDefault();
        this.bound(this.x+(e.key==="ArrowLeft" ? .09:e.key==="ArrowRight"?-.09:0),this.y+(e.key==="ArrowUp" ? .09:e.key==="ArrowDown"?-.09:0));
      }
    },
    offset(e){const a=e.currentTarget.getBoundingClientRect();return [(e.clientX-a.x)/a.width-.5,(e.clientY-a.y)/a.height-.5];},
    wheel(e){this.zoom(this.z*(e.deltaY>0 ? .88:1.14),...this.offset(e));},
    toggle(e){this.zoom(this.z>1?1:2.5,...this.offset(e));},
    start(e){
      if(e.button!==0||e.target.closest('button'))return;
      this.moved=false;this.dragging=true;this.points.set(e.pointerId,[e.clientX,e.clientY]);
      e.currentTarget.setPointerCapture(e.pointerId);
    },
    move(e){
      const was=this.points.get(e.pointerId);if(!was)return;
      const other=[...this.points].find(([id])=>id!==e.pointerId)?.[1];
      const dx=e.clientX-was[0],dy=e.clientY-was[1];
      if(other){
        const dist=Math.hypot(other[0]-was[0],other[1]-was[1]);
        if(dist>1)this.zoom(this.z*Math.hypot(other[0]-e.clientX,other[1]-e.clientY)/dist,...this.offset(e));
      }else this.bound(this.x+dx/e.currentTarget.clientWidth,this.y+dy/e.currentTarget.clientHeight);
      if(other||Math.abs(dx)+Math.abs(dy)>2)this.moved=true;
      this.points.set(e.pointerId,[e.clientX,e.clientY]);
    },
    end(e){this.points.delete(e.pointerId);this.dragging=this.points.size>0;}
  }
};

// 业务编辑弹窗只在明确保存后交给原页面写入。撤销留在本次会话，不缓存字段值。
const WorkEdit = {
  props:{title:String, subtitle:String, ok:{type:String,default:"保存"}, busy:Boolean, error:String, ready:{type:Boolean,default:true}, dirtyState:{type:Boolean,default:null}, wide:Boolean},
  emits:["close","save","changed"],
  data:()=>({dirty:false, ask:false, problem:"", focusBefore:null}),
  template:`<teleport to="body">
    <dialog ref="box" :class="['work-edit',{'work-edit-wide':wide}]" :aria-label="title" @cancel.prevent="leave">
      <form novalidate @submit.prevent="commit" @input="changed" @change="changed">
        <header><div><h2>{{title}}</h2><p v-if="subtitle">{{subtitle}}</p></div>
          <button type="button" class="btn ghost" aria-label="关闭" :disabled="busy" @click="leave"><ic n="x"></ic></button>
        </header>
        <div class="work-inner" ref="body" :inert="busy||ask||null" @focusout="checkField"><slot></slot></div>
        <div class="edit-fail" v-if="!ask && (problem||error)" role="alert">{{problem||error}}</div>
        <footer v-if="ask" class="edit-discard"><b role="status">有未保存的修改</b>
          <button type="button" class="btn" @click="$emit('close')">放弃修改</button>
          <button type="button" ref="stay" class="btn primary" @click="resume">继续填写</button></footer>
        <footer v-else>
          <slot name="actions"></slot><span class="grow"></span>
          <button type="button" class="btn" @click="leave" :disabled="busy">取消</button>
          <button type="submit" class="btn primary" :disabled="busy||!ready" :aria-busy="busy">{{busy?'保存中…':ok}}</button>
        </footer>
      </form>
    </dialog>
  </teleport>`,
  mounted(){
    this.last=document.activeElement;
    this.connect();
    this.$refs.box.showModal();
    this.exit=e=>{if((this.dirtyState??this.dirty)&&!this.busy){e.preventDefault();e.returnValue="";}};
    window.addEventListener("beforeunload",this.exit);
  },
  updated(){this.connect();},
  beforeUnmount(){window.removeEventListener("beforeunload",this.exit);this.$refs.box?.close();},
  unmounted(){if(this.last?.isConnected)this.last.focus({preventScroll:true});},
  methods:{
    connect(){
      this.$refs.body?.querySelectorAll('.field').forEach((row,i)=>{
        const label=row.querySelector(':scope>label.f'), c=row.querySelector(':scope>input,:scope>select,:scope>textarea');
        if(!label||!c)return;
        if(!c.id)c.id="work-input-"+this.$.uid+"-"+i;
        label.htmlFor=c.id;
      });
    },
    changed(e){
      this.dirty=true;this.problem="";this.$emit("changed");
      if(e.target.getAttribute("aria-invalid")==="true")this.checkField(e);
    },
    checkField(e){
      const el=e.target;if(!el.willValidate||!this.$refs.body?.contains(el))return;
      const v=el.validity;
      const missing=el.required && !el.value.trim();
      const issue=missing?"请填写此项":v.typeMismatch&&el.type==="email"?"请检查邮箱格式":v.rangeUnderflow?(el.type==="date"?"不能早于 "+el.min:"不能小于 "+el.min):
        v.rangeOverflow?(el.type==="date"?"不能晚于 "+el.max:"不能超过 "+el.max):v.stepMismatch?"请输入符合步长的数值":v.tooShort?"至少填写 "+el.minLength+" 位":!v.valid?"请检查输入内容":"";
      if(!issue){el.removeAttribute("aria-invalid");el.removeAttribute("data-issue");return true}
      el.setAttribute("aria-invalid","true");el.dataset.issue=issue;return false;
    },
    commit(){
      if(this.ask||this.busy||!this.ready)return;
      const fields=this.$refs.body.querySelectorAll("input,select,textarea");
      const first=Array.from(fields).find(el=>this.checkField({target:el})===false);
      if(first){const lab=first.labels?.[0]?.innerText?.split("\n")[0]||first.placeholder||"输入内容";
        this.problem=lab+" · "+first.dataset.issue;first.focus();first.scrollIntoView({block:"center"});return;}
      this.problem="";this.$emit("save");
    },
    leave(){
      if(this.busy)return;
      if(this.ask){this.resume();return}
      if(!(this.dirtyState??this.dirty)){this.$emit("close");return}
      this.focusBefore=this.$refs.body.contains(document.activeElement)?document.activeElement:null;
      this.ask=true;this.$nextTick(()=>this.$refs.stay?.focus());
    },
    resume(){this.ask=false;this.$nextTick(()=>{const el=this.focusBefore?.isConnected?this.focusBefore:this.$refs.body?.querySelector('input:not(:disabled),textarea,select');el?.focus({preventScroll:true});});}
  }
};

// 读取任务时按钮暂时禁用，将焦点留在面板，避免 Esc 和 Tab 落到背后的对话。
function focusPanel(panel){
  const prev=document.activeElement;
  const key=e=>{
    if(!panel.isConnected || document.querySelector("dialog[open]"))return;
    if([...document.querySelectorAll(".work-panel")].at(-1)!==panel)return;
    if(e.key==="Escape" && e.target===document.body){
      e.preventDefault();panel.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape",bubbles:true}));return;
    }
    if(e.key!=="Tab")return;
    const nodes=[...panel.querySelectorAll('button,input,select,textarea,a[href],summary,[tabindex]')].filter(n=>n.tabIndex>=0 && !n.matches(":disabled") && n.offsetHeight);
    if(!nodes.length){e.preventDefault();panel.focus();return}
    const last=nodes[nodes.length-1];
    if(!nodes.includes(e.target) || e.target===(e.shiftKey?nodes[0]:last)){
      e.preventDefault();(e.shiftKey?last:nodes[0]).focus();
    }
  };
  panel.focus();document.addEventListener("keydown",key);
  return ()=>{document.removeEventListener("keydown",key);if(prev?.isConnected)prev.focus({preventScroll:true})};
}
