/* x_drive：项目资料（RJ 10-11）。像网盘一样按项目全周期文件夹浏览：
   - 首页是 10 个文件夹卡片（01 项目策划与前期 … 10 竣工与移交），标出系统归档与上传各几项；
   - 进文件夹：上传文件（按钮或把文件拖进来，单个 ≤ 50 MB）与系统归档（P6 批次、周报月报、例会、文书、合同条款、索赔包、日志与照片按月）合在一张表里，
     系统归档点开回原页面或下载原有的 Word 导出，不复制文件；照片按月点开是缩略图网格；
   - 删除只给上传人自己和项目经理（后端同样校验）。地址：#/drive、#/drive?f=04、#/drive?f=07&m=2026-10。 */
const DRIVE_EXT = { pdf: "pdf", doc: "doc", docx: "doc", xls: "xls", xlsx: "xls", csv: "xls", ppt: "ppt", pptx: "ppt", png: "img", jpg: "img", jpeg: "img", webp: "img", gif: "img",
  xer: "plan", mpp: "plan", zip: "zip", rar: "zip", "7z": "zip", dwg: "cad", dxf: "cad", txt: "txt", md: "txt" };
const DRIVE_TAG = { pdf: "PDF", doc: "W", xls: "X", ppt: "P", img: "图", plan: "P6", zip: "ZIP", cad: "CAD", txt: "TXT" };
function driveSize(n) { if (n == null) return ""; if (n < 1024) return n + " B"; if (n < 1048576) return (n / 1024).toFixed(0) + " KB"; return (n / 1048576).toFixed(1) + " MB"; }

const DrivePage = {
  props: { fixedFolder: String, pickReceipt: Boolean },
  emits: ["receipt"],
  template: `<div class="dv">
    <div v-if="fixedFolder" class="row wrap between mb">
      <b>{{ folderName }}</b>
      <input type="file" :multiple="!pickReceipt" ref="file" class="dv-hide" @change="upload($event.target.files)">
      <button type="button" class="btn primary sm" :disabled="busy" @click="$refs.file.click()"><ic n="arrow-up"></ic>{{busy?'上传中':'上传文件'}}</button>
      <p class="small muted">{{pickReceipt ? '上传后自动选为本轮凭证，返回来文核对后再提交。' : '此处仅供归档和查阅。请回到通知，在原验收单或材料批次补齐。'}}</p>
    </div>
    <page-head v-else title="项目资料"  :purpose="readonly ? '查阅系统归档与项目文件' : '系统成果自动归档，也可以上传自己的文件'">
      <template #meta><span class="dv-crumb" v-if="fid"><button class="zb-link" type="button" @click="open('')">项目资料</button><ic n="chevron"></ic><button class="zb-link" type="button" v-if="month" @click="open(fid)">{{ folderName }}</button><span v-else>{{ folderName }}</span>
        <template v-if="month"><ic n="chevron"></ic><span>{{ month }} 现场照片</span></template></span></template>
      <template #actions><input class="in dv-q" type="search" v-model="q" aria-label="搜索项目资料" :placeholder="fid ? '在本文件夹里找' : '搜索文件、归档或目录'">
        <template v-if="fid && !month && !readonly"><input type="file" multiple ref="file" class="dv-hide" @change="upload($event.target.files)">
          <button class="btn primary sm" :disabled="busy" @click="$refs.file.click()"><ic n="arrow-up"></ic>{{ busy ? '上传中' : '上传文件' }}</button></template></template></page-head>

    <div v-if="downloading" role="status" class="small mb">正在下载 {{downloading.name}}…</div>
    <div v-else-if="failure" role="alert" class="banner warn">
      {{failure.message}}
      <button v-if="failure.retry" type="button" class="btn sm" @click="download(failure.retry)">重试下载</button>
      <button v-else type="button" class="btn sm" @click="reloadFiles">更新清单</button>
    </div>
    <template v-if="!fid && folders">
      <div v-if="q.trim()" class="dv-results" aria-live="polite">
        <div v-if="waiting">正在查找…</div>
        <div v-else-if="searchError" role="alert">{{ searchError }} <button class="zb-link" @click="search">重试</button></div>
        <template v-else-if="hits.length">
          <h2>文件与归档 · {{ hits.length }}</h2>
          <div v-for="x in hits.slice(0,take)" :key="x.key" class="dv-hit zb-nofill">
            <div class="grow"><button type="button" v-if="x.route || x.download || x.photos" class="zb-link" @click="act(x)" :class="{'dv-report-title':period(x)}">{{ itemTitle(x) }}<small v-if="period(x)">{{period(x)}}</small></button><b v-else>{{ x.name }}</b>
              <div class="tiny muted">{{ [x.folder_name, x.by || x.kind, x.note, (x.at || '').slice(0,10)].filter(Boolean).join(' · ') }}</div></div>
            <a v-if="x.download" :href="x.download" :aria-label="'下载 ' + x.name" @click.prevent="download(x)">下载</a>
            <button v-if="x.route || x.photos" type="button" class="zb-link" @click="act(x)">打开</button>
            <span v-else-if="!x.download" class="tiny muted">仅登记</span>
          </div>
          <button class="zb-link" v-if="hits.length > take" @click="take += 25">显示更多</button>
        </template>
        <div v-else>没有找到匹配的文件或归档。<button class="zb-link" @click="q = ''">清除搜索</button></div>
        <h2 v-if="shownFolders.length">相关目录</h2>
      </div>
      <div class="field-folders" v-if="!q.trim()">
        <strong>项目归档 · {{ folders.length }} 类目录</strong>
        <button type="button" class="zb-link dv-more" v-if="hiddenCount" @click="showAll = !showAll" :aria-expanded="showAll">{{showAll?'只看已有资料':'展开其余 '+hiddenCount+' 个空目录'+(readonly?'':'，按分类上传')}}</button>
      </div>
      <div class="dv-grid zb-nofill" v-if="shownFolders.length"><button type="button" class="dv-folder" v-for="f in shownFolders" :key="f.id" @click="open(f.id)">
        <span class="dv-fi"><ic n="folder"></ic><b>{{ f.id }}</b></span><span class="dv-ft"><b>{{ f.name }}</b><small>{{ f.desc }}</small></span>
        <span class="dv-fc"><span v-if="f.system">系统归档 {{ f.system }}</span><span v-if="f.uploads">上传 {{ f.uploads }}</span><span class="muted" v-if="!f.system && !f.uploads">{{ readonly ? '暂无资料' : '可上传' }}</span></span></button></div>

    </template>

    <section :class="['zb-card', 'dv-box', {drag}]" v-else-if="fid && !month && d" @dragover.prevent="drag = !readonly" @dragleave.self="drag = false" @drop.prevent="drop">
      <div class="dv-drop" v-if="drag"><ic n="arrow-up"></ic>松开即上传到「{{ folderName }}」</div>
      <div v-if="uploadError" role="alert" class="banner warn">{{uploadError}}
        <button v-if="pending" type="button" class="btn sm" :disabled="busy" @click="retryUpload">重试上传</button>
        <button type="button" class="btn sm" :disabled="busy" @click="$refs.file?.click()">重新选文件</button></div>
      <table class="dv-t" v-if="items.length"><thead><tr><th>名称</th><th>类型</th><th>说明</th><th>上传 / 生成</th><th class="r">大小</th><th></th></tr></thead>
        <tbody><tr v-for="x in items" :key="x.key" @dblclick="act(x)">
          <td><span class="dv-n"><span :class="['dv-ic', x.folderish ? 'dir' : (DRIVE_EXT[x.ext] || 'other')]"><ic v-if="x.folderish" n="folder"></ic><template v-else>{{ DRIVE_TAG[DRIVE_EXT[x.ext]] || (x.ext || '·').toUpperCase().slice(0, 3) }}</template></span>
            <a v-if="x.download || x.route || x.photos" role="button" tabindex="0" @keydown.enter.prevent="act(x)" @keydown.space.prevent="act(x)" @click="act(x)" :class="{'dv-report-title':period(x)}" :title="x.name">{{ itemTitle(x) }}<small v-if="period(x)">{{period(x)}}</small></a>
            <span v-else :title="x.name">{{ x.name }} <small class="muted">仅登记</small></span></span></td>
          <td><span :class="['chip', x.src === 'system' ? 'blue' : '']">{{ x.src === 'system' ? x.kind : '上传' }}</span></td>
          <td class="muted" :class="{'dv-note':x.note}">{{ x.note || '' }}</td>
          <td class="muted">{{ x.by ? x.by + ' · ' : '' }}{{ (x.at || '').slice(0, 10) }}</td>
          <td class="r muted">{{ driveSize(x.size) }}</td>
          <td class="r dv-a"><a v-if="x.download" :href="x.download" :title="'下载 ' + x.name" :aria-label="'下载 '+x.name" @click.prevent.stop="download(x)" @dblclick.stop><ic n="download"></ic></a>
            <button v-if="x.route" type="button" @click="act(x)" :aria-label="'打开 '+x.name" title="打开"><ic n="chevron"></ic></button>
            <button v-if="pickReceipt" type="button" :disabled="busy" @click="$emit('receipt',x.id)" :aria-label="'选用凭证 #'+x.id">选用</button>
            <button v-else-if="!fixedFolder && x.can_delete" type="button" class="del" @click="del(x)" :aria-label="'删除 '+x.name" :title="'删除 ' + x.name"><ic n="x"></ic></button></td></tr></tbody></table>
      <div class="dv-empty" v-else><ic n="folder"></ic><b>{{ q ? '没有找到匹配的文件' : '这个文件夹还是空的' }}</b><button type="button" v-if="q" class="zb-link" @click="q = ''">清除筛选</button><span v-else-if="!readonly">点右上角“上传文件”，或把文件直接拖到这里（单个不超过 {{ maxMb }} MB）</span></div></section>

    <section class="zb-card dv-box" v-else-if="month && photos"><div class="dv-ph"><button type="button" v-for="p in shownPhotos" :key="p.id" @click="store.viewer = p.url" :title="p.name">
        <img :src="p.thumb" alt="" loading="lazy"><span>{{ (p.at || '').slice(5, 16).replace('T', ' ') }}<template v-if="p.place"> · {{ p.place }}</template></span></button></div>
      <div class="dv-empty" v-if="!shownPhotos.length"><ic n="camera"></ic><b>{{ q ? '没有找到匹配的照片' : '这个月没有照片' }}</b><button type="button" v-if="q" class="zb-link" @click="q = ''">清除筛选</button></div></section>
    <load-state v-else :loading="!err" :error="err" @retry="load"></load-state></div>`,
  data: () => ({ folders: null, showAll: false, hits: [], waiting: false, searchError: "",uploadError:"",pending:null,downloading:null,failure:null, take: 25, d: null, photos: null, q: "", busy: false, drag: false, err: null, maxMb: 50, store, DRIVE_EXT, DRIVE_TAG }),
  computed: {
    readonly() { return roleOf() === "leader"; },
    fid() { return this.fixedFolder || (store.route.params || {}).f || ""; },
    month() { return this.fixedFolder ? "" : (store.route.params || {}).m || ""; },
    folderName() { const f = (this.folders || []).find((x) => x.id === this.fid) || this.d; return f ? `${f.id} ${f.name}` : this.fid; },
    hiddenCount() { const fs = this.folders || []; return fs.some(f => f.system || f.uploads) ? fs.filter(f => !f.system && !f.uploads).length : 0; },
    shownFolders() { const q = this.q.trim().toLowerCase(); return (this.folders || []).filter((f) => q ? (f.id + f.name + f.desc).toLowerCase().includes(q) : this.showAll || !this.hiddenCount || f.system || f.uploads); },
    items() {
      const words=this.q.toLowerCase().trim().split(/\s+/);
      return (this.d?.items||[]).filter(x=>{
        if (x.route?.name==="report" && words.some(w=>/^r\d+$/.test(w) && w!=="r"+x.route.params.id)) return false;
        const text=[this.d.name,x.name,x.kind,x.note,x.by,x.at,x.ext].join(" ").toLowerCase();
        return words.every(w=>text.includes(w));
      });
    },
    shownPhotos() { const q = this.q.trim(); return (this.photos || []).filter((p) => !q || (p.name + p.place).includes(q)); },
  },
  watch: { q() { this.search(); } },
  beforeUnmount() { clearTimeout(this.findTimer); this.ticket = null; },
  mounted() { this.load(); },
  methods: {
    driveSize,
    period(x){return x.route?.name==="report" && x.name.includes(" · ")?x.name.split(" · ").pop():"";},
    itemTitle(x){return this.period(x)?x.name.split(" · ").slice(0,-1).join(" · "):x.name;},
    search() {
      this.failure = null;
      clearTimeout(this.findTimer);
      const query = this.q.trim(), ticket = this.ticket = Symbol();
      this.hits = []; this.take = 25; this.searchError = "";
      this.waiting = !!query && !this.fid;
      if (!this.waiting) return;
      this.findTimer = setTimeout(async () => {
        try { const r = await GET("/api/drive/search?q=" + encodeURIComponent(query));
          if (ticket === this.ticket) this.hits = r.items;
        } catch (e) { if (ticket === this.ticket) this.searchError = e.message; }
        finally { if (ticket === this.ticket) this.waiting = false; }
      }, 220);
    },
    open(f) { go("drive", f ? { f } : {}); },
    async load() {
      this.err = null;
      try {
        if (!this.folders) { const r = await GET("/api/drive/folders"); this.folders = r.folders; this.maxMb = r.max_mb; }
        if (this.month) this.photos = await GET(`/api/drive/photos/${encodeURIComponent(this.month)}`);
        else if (this.fid) this.d = await GET(`/api/drive/folders/${encodeURIComponent(this.fid)}`);
      } catch (e) { this.err = e; }
    },
    async refresh() { this.folders = this.d = null; await this.load(); },
    async reloadFiles() {
      this.failure = null;
      await this.refresh();
      this.search();
    },
    async download(x) {
      if (this.downloading) return;
      this.downloading = x;
      this.failure = null;
      try {
        const response = await GET(x.download, { raw:true, noQueue:true });
        if ([403,404].includes(response.status)) {
          this.failure = { message:"文件已移除或当前岗位无权下载，请更新清单。" };
          return;
        }
        if (!response.ok) throw new Error();
        const file = await response.blob();
        if (!file.size || !this.$el?.isConnected) throw new Error();
        const disposition = response.headers.get("content-disposition") || "";
        const encoded = disposition.match(/filename\*=utf-8''([^;]+)/i);
        const original = encoded ? decodeURIComponent(encoded[1]) : disposition.match(/filename="([^"]+)"/i)?.[1];
        const link = document.createElement("a");
        link.download = original || (x.src === "upload" ? x.name : x.name + "." + x.ext);
        link.href = URL.createObjectURL(file);
        document.body.appendChild(link); link.click(); link.remove();
        setTimeout(()=>URL.revokeObjectURL(link.href),60000);
      } catch (_) {
        this.failure = {message:"未能下载「"+x.name+"」，请稍后重试。",retry:x};
      } finally { this.downloading = null; }
    },
    act(x) {
      if (x.photos) return go("drive", { f: x.folder || this.fid, m: x.photos });
      if (x.route) return go(x.route.name, x.route.params || {});
      if (x.download && /^(img|pdf)$/.test(DRIVE_EXT[x.ext] || "")) window.location.href = x.download + "?inline=1";
      else if (x.download) this.download(x);
    },
    drop(e) { this.drag = false; if (e.dataTransfer && e.dataTransfer.files.length) this.upload(e.dataTransfer.files); },
    async upload(list) {
      const files = [...(list || [])];
      if (!files.length || this.busy) return;
      if(this.$refs.file)this.$refs.file.value="";
      this.uploadError="";
      this.pending=null;
      if (this.readonly) return toast("公司领导只读，不能上传项目资料", true);
      if (this.pickReceipt && files.length !== 1) {this.uploadError="本轮请选择一份凭证";return;}
      if (files.length > 20) {this.uploadError="每次最多选择 20 个文件，请分批上传";return;}
      const empty = files.find(f => !f.size);
      if (empty) {this.uploadError=`「${empty.name}」是空文件，请重新选择`;return;}
      const big = files.find((f) => f.size > this.maxMb * 1048576);
      if (big) {this.uploadError=`「${big.name}」超过 ${this.maxMb} MB`;return;}
      const fd = new FormData(); files.forEach((f) => fd.append("files", f));
      const user = store.me.user;
      fd.append("client_id", newCid("drive"));
      fd.append("expected_user", user.id);
      fd.append("expected_project", user.project_id);
      fd.append("expected_team", user.company || "");
      this.pending = { body: fd, folder: this.fid, count: files.length };
      return this.retryUpload();
    },
    async retryUpload() {
      if (!this.pending || this.busy || this.pending.folder !== this.fid) return;
      this.uploadError = "";
      this.busy = true;
      try {
        const r = await POST(`/api/drive/folders/${this.fid}/files`, this.pending.body, { timeout: apiTimeout(this.pending.body) });
        if (r?.saved?.length !== this.pending.count) throw new Error("未收到完整回执");
        this.pending = null;
        this.q = "";
        toast(`已上传 ${r.saved.length} 个文件`);
        if (this.pickReceipt) this.$emit("receipt", r.saved[0].id);
        else await this.refresh();
      } catch (e) {
        if (e.status >= 400 && e.status < 500) this.pending = null;
        this.uploadError = this.pending ? "上传结果未确认，已保留本批文件。请在本页重试，避免重复上传。" : e.message;
      } finally { this.busy = false; }
    },
    async del(x) {
      await decideAt({title:"删除这个文件？",subject:x.name,help:"删除后，其他岗位将无法再从项目资料查阅此文件。",
        confirmOnly:true,ok:"确认删除",save:async()=>{
          await DEL(`/api/drive/files/${x.id}`);toast("已删除");await this.refresh();
        }});
    },
  },
};
EXT.route("drive", DrivePage);
