/* x_contract：合同 / 规范条款库（2026-10-08 增补能力 10）。“资料台账”线的一个页签。
   - 项目经理在本页导入合同条件、特殊条款、技术规范（粘贴或上传 .txt/.docx），按条款号自动切分；原文只存本机业务库，导入前请确认保密要求；
   - 这里只做导入和按条款号/关键词查原文；提问仍走顶部统一输入框：问到合同、条款、规范时自动检索条款库，回答标 [C编号]，点开回到这里看原文。 */
const ContractPage = {
  // 页面顺序：查条款 → 已导入文件 → 导入。按接口返回的 can_import 控制写入口
  template: `<div class="ra ct"><page-head title="合同条款库" purpose="合同条件、特殊条款、技术规范的原文；提问时自动引用，回答标出条款出处">
      <template #meta>按条款号查原文，问答引用按 C 编号回查。使用 AI 前请核对资料保密要求。<template v-if="d && !d.can_import"> · 本岗只读</template></template></page-head>
    <section class="zb-card mb" v-if="d && d.docs.length"><div class="zb-ch"><ic n="search"></ic><h2>查条款</h2><span class="zb-n" v-if="searched">{{ hits.length }}</span><span class="grow"></span><span class="zb-src">查阅原文，不调用模型</span></div>
      <div class="ct-q"><input type="search" aria-label="查找合同条款" class="in grow" v-model="q" @input="resetHits" placeholder="条款号、关键词或引用编号，如 20.2、C12" @keyup.enter="search"><button class="btn primary" :disabled="!q.trim() || searching" @click="search"><ic n="search"></ic>查找</button></div>
      <div class="small" role="status" v-if="searching">正在查找条款…</div>
      <div class="ct-hit" v-for="h in hits" :key="h.id" :id="'c' + h.id" :class="{on: String(h.id) === String(focus)}">
        <div class="row wrap" style="gap:6px"><span class="chip blue">C{{ h.id }}</span><b>{{ h.clause_no || '条款' }} {{ h.title!==h.text?h.title:'' }}</b><span class="tiny muted grow">《{{ h.doc_title }}》</span></div>
        <div class="small ct-text">{{ h.text }}</div></div>
      <div class="zb-empty" v-if="searched && !hits.length">没有找到匹配的条款</div></section>
    <section class="zb-card mb" v-if="d"><div class="zb-ch"><ic n="book"></ic><h2>已导入文件</h2><span class="zb-n">{{ d.docs.length }}</span></div>
      <div class="readrow row ct-doc" :id="'contract-doc-' + x.id" v-for="x in d.docs" :key="x.id"><span class="chip">{{ d.kinds[x.kind] || '其他' }}</span><button type="button" class="ct-doc-open grow" :aria-label="'查阅'+x.title" @click="browse(x)"><b>{{x.title}}</b><span>查阅原文<ic n="chevron"></ic></span></button>
        <span class="tiny muted">{{ x.clauses }} 条 · {{ x.created_at.slice(0, 10) }}</span><button class="btn ghost sm" v-if="d.can_import" :title="'删除《' + x.title + '》'" @click="del(x)"><ic n="x"></ic></button></div>
      <empty-state compact v-if="!d.docs.length" :reason="d.can_import ? '还没有导入合同或规范。导入后，提问时会自动引用条款原文。' : '还没有导入合同或规范，请联系项目经理导入。'"></empty-state></section>
    <zb-drawer v-if="book" :wide="true" :title="book.title" @close="book=null">
      <div class="ct-book" v-if="book.rows" :key="book.offset">
        <article v-for="x in book.rows" :key="x.id">
          <header><span class="chip blue">C{{x.id}}</span><b>{{x.clause_no || '条款'}} {{x.title!==x.text?x.title:''}}</b>
            <button type="button" class="zb-link" @click="locate(x)">定位到条款库</button></header>
          <p>{{x.text}}</p>
        </article>
      </div>
      <div v-if="book.error" class="banner warn">{{book.error}} <button class="zb-link" @click="browse(book,book.offset)">重试</button></div>
      <div v-if="book.loading" role="status">读取原文中…</div>
      <template #foot v-if="book.rows">
        <button type="button" class="btn" :disabled="book.offset===0" @click="browse(book,book.offset-12)">上一页</button>
        <span>第 {{book.offset+1}}–{{book.offset+book.rows.length}} 条，共 {{book.clauses}} 条</span>
        <button type="button" class="btn" :disabled="book.offset+book.rows.length>=book.clauses" @click="browse(book,book.offset+12)">下一页</button>
      </template>
    </zb-drawer>
    <section class="zb-card" v-if="d && d.can_import"><div class="zb-ch"><ic n="arrow-up"></ic><h2>导入文件</h2><span class="grow"></span><span class="zb-src">导入前请确认合同文件的保密要求</span></div>
      <div class="ct-imp"><input class="in" aria-label="文件名称" maxlength="80" v-model="f.title" :disabled="busy" :placeholder="file ? '未填写时沿用文件名' : '文件名称，如 合同通用条件'">
        <select class="in" aria-label="文件类别" :disabled="busy" v-model="f.kind"><option v-for="(v, k) in d.kinds" :key="k" :value="k">{{ v }}</option></select>
        <input type="file" aria-label="选择合同文件" ref="uploadInput" :disabled="busy || !!f.text.trim()" accept=".txt,.docx" @change="chooseFile"></div>
      <div class="small mt" role="status" v-if="file">将按所选文件导入 <button class="zb-link" :disabled="busy" @click="clearFile">移除文件</button></div>
      <div class="small mt muted" v-else>{{ f.text.trim() ? '粘贴文字时须填写文件名称。清空文字后可以改用文件。' : '选择一个 TXT 或 DOCX 文件（不超过 8 MB），也可以填写名称后粘贴文字。' }}</div>
      <textarea v-if="!file" aria-label="条款原文" :disabled="busy" class="in mt" rows="4" v-model="f.text" placeholder="或粘贴条款文字；行首写条款号（Sub-Clause 20.2 / 20.2.1 / 第 12 条）的会按条款切分"></textarea>
      <div class="row mt"><button class="btn primary" :disabled="busy || !(file || (f.title.trim() && f.text.trim()))" @click="upload">{{ busy ? '导入中' : '导入' }}</button></div></section>
    <load-state v-if="!d || err" :loading="!d && !err" :error="err" @retry="load"></load-state></div>`,
  data: () => ({ book:null, d: null, err: null, f: { title: "", kind: "contract", text: "" }, file: null, busy: false, q: "", hits: [], searched: false, searching: false, seq: 0, focus: "" }),
  async mounted() {
    await this.load();
    const doc = Number(store.route.params?.doc);
    if (doc) this.$nextTick(() => {
      const row = document.getElementById("contract-doc-" + doc);
      if (!row) return toast("该合同已移除或无权查阅", true);
      row.classList.add("ct-current"); row.scrollIntoView({block:"center"});
    });
    const id = store.route && store.route.params && store.route.params.id;
    if (id) {
      const seq = ++this.seq; this.focus = id;
      try {
        const r = await GET("/api/contract/clause/" + encodeURIComponent(id));
        if (seq === this.seq) { this.hits = [r]; this.searched = true; }
      } catch (e) { if (seq === this.seq) toast("无法查看引用条款，请核对原文或权限", true); }
    }
  },
  methods: {
    async load() { this.err = null; try { this.d = await GET("/api/contract/docs"); } catch (e) { this.err = e; } },
    async browse(doc,offset=0){
      this.book={id:doc.id,title:doc.title,offset,loading:true};
      const view=this.book;
      try {
        const data=await GET("/api/contract/docs/"+doc.id+"/clauses?offset="+offset,{quiet:true});
        if(this.book!==view)return;
        view.clauses=data.clauses;view.rows=data.items;
        this.$nextTick(()=>document.querySelector(".ct-book")?.scrollIntoView({block:"start"}));
      }catch(e){ view.error=e.message || "原文未能读取"; }
      finally{view.loading=false;}
    },
    locate(x) {
      this.resetHits();
      this.q="C"+x.id;this.focus=String(x.id);
      this.hits=[{...x,doc_id:this.book.id,doc_title:this.book.title}];
      this.searched=true;this.book=null;
      this.$nextTick(()=>document.getElementById("c"+x.id)?.scrollIntoView({block:"center"}));
    },
    resetHits() { this.seq++; this.searching = this.searched = false; this.hits = []; this.focus = ""; },
    clearFile() { this.file = null; if (this.$refs.uploadInput) this.$refs.uploadInput.value = ""; },
    chooseFile(e) {
      const file = e.target.files[0];
      if (file && (!/\.(txt|docx)$/i.test(file.name) || !file.size || file.size > 8 * 1024 * 1024)) {
        this.clearFile(); toast("请选择非空、8 MB 以内的 TXT 或 DOCX 文件", true); return;
      }
      this.file = file || null;
    },
    async upload() {
      if (this.busy || !(this.file || (this.f.title.trim() && this.f.text.trim()))) return;
      const fd = new FormData(); fd.append("title", this.f.title.trim()); fd.append("kind", this.f.kind); fd.append("text", this.f.text);
      if (this.file) fd.append("file", this.file);
      this.busy = true;
      try { const r = await POST("/api/contract/docs", fd); toast(`已导入 ${r.clauses} 条`); this.f = { title: "", kind: "contract", text: "" }; this.clearFile(); this.resetHits(); await this.load(); if(!this.err)this.browse(r); }
      catch (e) { toast(e.message, true); } finally { this.busy = false; }
    },
    async del(x) { if (!confirm(`删除《${x.title}》？已引用它的回答里的 C 编号将打不开。`)) return; try { await DEL("/api/contract/docs/" + x.id); this.resetHits(); await this.load(); } catch (e) { toast(e.message, true); } },
    async search() {
      if (!this.q.trim() || this.searching) return;
      this.resetHits(); this.searching = true;
      const seq = this.seq;
      try {
        const citation=this.q.trim().match(/^(?:C(\d+)|\[C(\d+)\])$/i);
        if(citation) {
          const id=citation[1]||citation[2];
          const c=await GET("/api/contract/clause/"+id,{quiet:true});
          if(seq===this.seq){this.hits=[c];this.searched=true;this.focus=String(c.id);}
          return;
        }
        const data = await GET("/api/contract/search?q=" + encodeURIComponent(this.q.trim()));
        if (seq === this.seq) { this.hits = data.items; this.searched = true; }
      } catch (e) { if (seq === this.seq) toast(e.message, true); }
      finally { if (seq === this.seq) this.searching = false; }
    },
  },
};
EXT.route("contract", ContractPage);
EXT.nav(["manager"], { k: "contract", route: "contract", label: "合同条款", short: "条款", icon: "book", line: "arch" });
