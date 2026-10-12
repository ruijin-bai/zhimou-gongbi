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
  template: `<div class="dv"><page-head title="项目资料" purpose="按项目全周期分好的文件夹：系统成果自动归档，也可以上传自己的文件">
      <template #meta><span class="dv-crumb"><a @click="open('')">项目资料</a><template v-if="fid"><ic n="chevron"></ic><a @click="open(fid)">{{ folderName }}</a></template>
        <template v-if="month"><ic n="chevron"></ic><span>{{ month }} 现场照片</span></template></span></template>
      <template #actions><input class="in dv-q" v-model="q" :placeholder="fid ? '在本文件夹里找' : '找文件夹'">
        <template v-if="fid && !month"><input type="file" multiple ref="file" class="dv-hide" @change="upload($event.target.files)">
          <button class="btn primary sm" :disabled="busy" @click="$refs.file.click()"><ic n="arrow-up"></ic>{{ busy ? '上传中' : '上传文件' }}</button></template></template></page-head>

    <div class="dv-grid zb-nofill" v-if="!fid && folders"><button type="button" class="dv-folder" v-for="f in shownFolders" :key="f.id" @click="open(f.id)">
        <span class="dv-fi"><ic n="folder"></ic><b>{{ f.id }}</b></span><span class="dv-ft"><b>{{ f.name }}</b><small>{{ f.desc }}</small></span>
        <span class="dv-fc"><span v-if="f.system">系统归档 {{ f.system }}</span><span v-if="f.uploads">上传 {{ f.uploads }}</span><span class="muted" v-if="!f.system && !f.uploads">空文件夹</span></span></button></div>

    <section :class="['zb-card', 'dv-box', {drag}]" v-else-if="fid && !month && d" @dragover.prevent="drag = true" @dragleave.self="drag = false" @drop.prevent="drop">
      <div class="dv-drop" v-if="drag"><ic n="arrow-up"></ic>松开即上传到「{{ folderName }}」</div>
      <table class="dv-t" v-if="items.length"><thead><tr><th>名称</th><th>类型</th><th>说明</th><th>上传 / 生成</th><th class="r">大小</th><th></th></tr></thead>
        <tbody><tr v-for="x in items" :key="x.key" @dblclick="act(x)">
          <td><span class="dv-n"><span :class="['dv-ic', x.folderish ? 'dir' : (DRIVE_EXT[x.ext] || 'other')]"><ic v-if="x.folderish" n="folder"></ic><template v-else>{{ DRIVE_TAG[DRIVE_EXT[x.ext]] || (x.ext || '·').toUpperCase().slice(0, 3) }}</template></span>
            <a @click="act(x)" :title="x.name">{{ x.name }}</a></span></td>
          <td><span :class="['chip', x.src === 'system' ? 'blue' : '']">{{ x.src === 'system' ? x.kind : '上传' }}</span></td>
          <td class="muted">{{ x.note || '' }}</td>
          <td class="muted">{{ x.by ? x.by + ' · ' : '' }}{{ (x.at || '').slice(0, 10) }}</td>
          <td class="r muted">{{ driveSize(x.size) }}</td>
          <td class="r dv-a"><a v-if="x.download" :href="x.download" :title="'下载 ' + x.name"><ic n="download"></ic></a>
            <a v-if="x.route" @click="act(x)" title="打开"><ic n="chevron"></ic></a>
            <a v-if="x.can_delete" class="del" @click="del(x)" :title="'删除 ' + x.name"><ic n="x"></ic></a></td></tr></tbody></table>
      <div class="dv-empty" v-else><ic n="folder"></ic><b>{{ q ? '没有找到匹配的文件' : '这个文件夹还是空的' }}</b><span v-if="!q">点右上角“上传文件”，或把文件直接拖到这里（单个不超过 {{ maxMb }} MB）</span></div></section>

    <section class="zb-card dv-box" v-else-if="month && photos"><div class="dv-ph"><button type="button" v-for="p in shownPhotos" :key="p.id" @click="store.viewer = p.url" :title="p.name">
        <img :src="p.thumb" alt="" loading="lazy"><span>{{ (p.at || '').slice(5, 16).replace('T', ' ') }}<template v-if="p.place"> · {{ p.place }}</template></span></button></div>
      <div class="dv-empty" v-if="!shownPhotos.length"><ic n="camera"></ic><b>这个月没有照片</b></div></section>
    <load-state v-else :loading="!err" :error="err" @retry="load"></load-state></div>`,
  data: () => ({ folders: null, d: null, photos: null, q: "", busy: false, drag: false, err: null, maxMb: 50, store, DRIVE_EXT, DRIVE_TAG }),
  computed: {
    fid() { return (store.route.params || {}).f || ""; },
    month() { return (store.route.params || {}).m || ""; },
    folderName() { const f = (this.folders || []).find((x) => x.id === this.fid) || this.d; return f ? `${f.id} ${f.name}` : this.fid; },
    shownFolders() { const q = this.q.trim(); return (this.folders || []).filter((f) => !q || (f.name + f.desc).includes(q)); },
    items() { const q = this.q.trim().toLowerCase(); return ((this.d && this.d.items) || []).filter((x) => !q || (x.name + (x.note || "") + (x.kind || "")).toLowerCase().includes(q)); },
    shownPhotos() { const q = this.q.trim(); return (this.photos || []).filter((p) => !q || (p.name + p.place).includes(q)); },
  },
  watch: { "store.route.params"() { this.q = ""; this.load(); } },
  mounted() { this.load(); },
  methods: {
    driveSize,
    open(f) { go("drive", f ? { f } : {}); },
    async load() {
      this.err = null;
      try {
        if (!this.folders) { const r = await GET("/api/drive/folders"); this.folders = r.folders; this.maxMb = r.max_mb; }
        if (this.month) this.photos = await GET(`/api/drive/photos/${encodeURIComponent(this.month)}`);
        else if (this.fid) this.d = await GET(`/api/drive/folders/${encodeURIComponent(this.fid)}`);
      } catch (e) { this.err = e; }
    },
    async refresh() { this.folders = null; await this.load(); },
    act(x) {
      if (x.photos) return go("drive", { f: this.fid, m: x.photos });
      if (x.route) return go(x.route.name, x.route.params || {});
      if (x.download) window.location.href = x.download + (/^(img|pdf)$/.test(DRIVE_EXT[x.ext] || "") ? "?inline=1" : "");
    },
    drop(e) { this.drag = false; if (e.dataTransfer && e.dataTransfer.files.length) this.upload(e.dataTransfer.files); },
    async upload(list) {
      const files = [...(list || [])];
      if (!files.length || this.busy) return;
      const big = files.find((f) => f.size > this.maxMb * 1048576);
      if (big) return toast(`「${big.name}」超过 ${this.maxMb} MB`, true);
      const fd = new FormData(); files.forEach((f) => fd.append("files", f));
      this.busy = true;
      try { const r = await POST(`/api/drive/folders/${this.fid}/files`, fd); toast(`已上传 ${r.saved.length} 个文件`); await this.refresh(); }
      catch (e) { toast(e.message, true); } finally { this.busy = false; if (this.$refs.file) this.$refs.file.value = ""; }
    },
    async del(x) {
      if (!confirm(`删除「${x.name}」？`)) return;
      try { await DEL(`/api/drive/files/${x.id}`); toast("已删除"); await this.refresh(); } catch (e) { toast(e.message, true); }
    },
  },
};
EXT.route("drive", DrivePage);
