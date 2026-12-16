/* x_aimgr：系统管理员的“模型与额度”——Key 池、分线路模型、额度与用量。
   路由 aimgr（AI 治理 → 模型与额度）。密钥只能新增/删除/测试，页面永不显示完整 Key。 */

const AIM_STATE = { unknown: ["", "待验证"], ok: ["green", "可用"], off: ["", "已停用"], bad: ["red", "失效"], spent: ["orange", "额度用尽"], cool: ["orange", "限流中"] };
const aimNum = (n) => (n >= 10000 ? (n / 10000).toFixed(1).replace(/\.0$/, "") + "万" : String(n || 0));   // 数量单位统一用“万”，不混用 k
const aimPct = (used, cap) => (cap ? Math.min(100, Math.round((used / cap) * 100)) : 0);

const AiMgrPage = {
  template: `<div v-if="o" class="ra-aim"><page-head page="aimgr"><template #meta>当前使用 {{ providerName(o.provider) }}<help-tip>这里只管模型与额度，不涉及业务处理；额度按本系统记账的 token 控制，不等同平台侧余额。</help-tip></template><template #actions><button class="btn" @click="rebalance">推荐分配</button><button class="btn primary" @click="openAdd">添加 Key</button></template></page-head>
    <div class="ra-sim aim-warn" v-if="o.provider === 'mock'"><ic n="info"></ic>离线模拟模式，真实模型仅在正式环境调用。</div>
    <div class="ra-sim aim-warn" v-else-if="o.provider === 'disabled'">演示环境已关闭外部 AI 调用。</div>
    <div class="ra-sim aim-warn" v-else-if="cfg.paused"><ic n="pause"></ic>已暂停全部 AI 调用。<button type="button" class="zb-link" :disabled="savingConfig" @click="togglePause">恢复</button></div>
    <div class="zb-kpis n4">
      <div :class="['zb-kpi', 'ld-static', o.totals.today.fails ? 'orange' : '']"><span class="zb-kpi-ic"><ic n="chart"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">今日 Key 请求</span><b class="zb-kpi-v">{{ o.totals.today.calls }}</b><span class="zb-kpi-s">{{ o.totals.today.fails ? '其中失败 ' + o.totals.today.fails : '无失败' }}</span></span></div>
      <div class="zb-kpi ld-static"><span class="zb-kpi-ic"><ic n="sparkles"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">今日 token</span><b class="zb-kpi-v">{{ num(o.totals.today.tokens) }}</b><span class="zb-kpi-s">本系统记账</span></span></div>
      <div class="zb-kpi ld-static"><span class="zb-kpi-ic"><ic n="database"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">累计 token</span><b class="zb-kpi-v">{{ num(o.totals.total.tokens) }}</b><span class="zb-kpi-s">不等同平台侧余额</span></span></div>
      <div :class="['zb-kpi', 'ld-static', o.keys.length ? (usable ? 'green' : 'red') : '']"><span class="zb-kpi-ic"><ic n="link"></ic></span><span class="zb-kpi-b"><span class="zb-kpi-l">测试通过且可用</span><b class="zb-kpi-v">{{ usable }}<small> / {{ activeKeys.length }}</small></b><span class="zb-kpi-s">{{ activeKeys.length ? '同一供应商内自动切换' : '当前供应商未登记 Key' }}</span></span></div></div>
    <div class="seg ra-aim-seg"><button v-for="t in SECS" :key="t[0]" :class="{on: sec === t[0]}" @click="sec = t[0]">{{ t[1] }}</button></div>

    <section class="zb-card" v-if="sec === 'keys'"><div class="zb-ch"><ic n="link"></ic><h2>Key 池与额度</h2><span class="zb-n">{{ o.keys.length }}</span><span class="grow"></span><span class="zb-src">含测试、目录及重试 · 额度 0 为不限</span></div>
      <div class="zb-body"><zb-paged :items="o.keys" :size="10" :m-size="4" :fit="160" tag="table" cls="t ra-rt" unit="把"><template #head><thead><tr><th>Key</th><th>状态</th><th>主责线路</th><th style="min-width:170px">今日 token</th><th class="right">今日调用</th><th class="right">累计 token</th><th></th></tr></thead></template>
        <template #default="{ item: k }"><tr :style="{opacity: k.enabled ? 1 : .55}">
          <td class="ra-rt-h"><b>{{ k.label }}</b><div class="tiny muted">{{ providerName(k.provider) }} · {{ k.mask }}<span v-if="k.note"> · {{ k.note }}</span></div></td>
          <td data-l="状态"><span :class="['chip', STATE[k.state][0]]">{{ STATE[k.state][1] }}</span><div class="tiny muted">{{ k.state === 'ok' ? '' : k.state_note }}<template v-if="k.state === 'ok' && k.checked_at">{{ k.state_note }}</template></div></td>
          <td data-l="主责线路"><span class="chip blue" v-for="l in k.lanes" :key="l" style="margin:1px">{{ laneName(l) }}</span><span class="tiny muted" v-if="!k.lanes.length">仅作备用</span></td>
          <td data-l="今日 token"><div class="aim-bar" :title="k.usage.today.tokens + ' tokens'"><i :class="{hot: pct(k.usage.today.tokens, k.daily_tokens) >= 85}" :style="{width: (k.daily_tokens ? pct(k.usage.today.tokens, k.daily_tokens) : Math.min(100, k.usage.today.tokens / 2000)) + '%'}"></i></div>
            <div class="tiny muted">{{ num(k.usage.today.tokens) }} / {{ k.daily_tokens ? num(k.daily_tokens) : '不限' }}</div></td>
          <td class="right" data-l="今日调用">{{ k.usage.today.calls }}<span class="tiny muted" v-if="k.daily_calls"> / {{ k.daily_calls }}</span><span class="tiny" style="color:var(--red)" v-if="k.usage.today.fails"> · 失败{{ k.usage.today.fails }}</span></td>
          <td class="right" data-l="累计 token">{{ num(k.usage.total.tokens) }}<span class="tiny muted" v-if="k.total_tokens"> / {{ num(k.total_tokens) }}</span></td>
          <td class="nowrap ra-rt-a"><button v-if="online && k.provider !== o.provider && k.enabled && !['bad','cool','spent'].includes(k.state) && k.has_secret" class="btn sm" :disabled="!!busy" @click="switchTo(k.provider)">切换到{{ providerName(k.provider) }}</button>
            <button class="btn sm" :disabled="!!busy || !online || cfg.paused || !k.enabled || !k.has_secret || ['spent','cool'].includes(k.state)" @click="test(k)">{{ busy === 't' + k.id ? '测试中' : '测试' }}</button>
            <button class="btn sm" @click="openEdit(k)">编辑</button></td></tr></template>
          <template #empty><div class="zb-empty">暂无 Key。点页头“添加 Key”登记后，按主责线路分担调用。</div></template></zb-paged></div></section>

    <div v-if="configError && !invalidLimit" role="alert" class="ra-sim aim-warn">{{ configError }}</div>
    <section class="zb-card" v-if="sec === 'lanes'"><div class="zb-ch"><ic n="sliders"></ic><h2>线路与模型</h2><span class="zb-n">{{ o.lanes.length }}</span><span class="grow"></span><span class="zb-src">各线路可单独指定模型，由主责 Key 优先承担</span></div>
      <div class="zb-body"><div class="ra-tw" v-fit="160"><table class="t ra-rt"><thead><tr><th>线路</th><th style="min-width:250px">模型</th><th>主责 Key</th><th></th></tr></thead>
        <tbody><tr v-for="l in o.lanes" :key="l.key"><td class="ra-rt-h"><b>{{ l.name }}</b><div class="tiny muted">{{ l.desc }}</div></td>
          <td data-l="模型"><select v-if="o.provider === 'deepseek'" class="in" :disabled="savingConfig" :aria-label="l.name" v-model="cfg['model_' + l.key]">
              <option v-if="l.key === 'asr'" value="">关闭语音转写</option>
              <option v-for="m in modelsFor(l.key)" :key="m.id" :value="m.id">{{ m.id === 'deepseek-asr' ? 'DeepSeek 语音识别' : m.id }}</option>
            </select><input v-else class="in" :aria-label="l.name" :disabled="savingConfig" :list="'aim-' + l.key" v-model.trim="cfg['model_' + l.key]" :placeholder="l.key === 'asr' ? '留空则不启用语音转写' : '模型名'"><datalist :id="'aim-' + l.key"><option v-for="m in modelsFor(l.key)" :key="m.id" :value="m.id"></option></datalist></td>
          <td class="small" data-l="主责 Key"><span v-if="l.keys.length">{{ l.keys.join('、') }}</span><span class="muted" v-else>无，由备用 Key 承担</span></td>
          <td class="nowrap ra-rt-a"><button class="btn sm" v-if="l.key !== 'asr'" :disabled="!online || !!busy || cfg.paused || cfg['model_' + l.key] !== l.model" @click="laneTest(l)">{{ busy === 'l' + l.key ? '测试中' : '测试' }}</button>
            <div class="tiny" :style="{color: laneRes[l.key] && laneRes[l.key].ok ? 'var(--green)' : 'var(--red)'}" v-if="laneRes[l.key]"><ic :n="laneRes[l.key].ok ? 'check' : 'x'"></ic>{{ laneRes[l.key].ok ? laneRes[l.key].key + ' ' + laneRes[l.key].latency_ms + 'ms' : laneRes[l.key].error }}</div></td></tr></tbody></table></div>
      <div class="row mt ra-aim-f">
        <button class="btn sm" v-if="o.provider === 'jiaorong'" :disabled="!modelsDone || savingConfig || !!busy || cfg.paused" @click="refreshModels">读取清单（占 1 次请求）</button>
        <div class="tiny muted" v-if="modelErr">{{ modelErr }}</div>
      <div class="tiny muted" v-else-if="!modelsDone">加载模型清单中</div>
      <div class="tiny muted" v-else-if="!models.length">可手动输入模型名。</div>
      <div class="tiny muted" v-else>当前使用 {{ providerName(o.provider) }}，照片识别须选支持图片的模型。</div><div class="grow"></div>
      <button class="btn primary" :disabled="savingConfig || !!busy" @click="saveCfg()">{{ savingConfig ? '保存中…' : '保存模型与限额' }}</button></div></div></section>

    <section class="zb-card" v-if="sec === 'limit'"><div class="zb-ch"><ic n="shield"></ic><h2>全局限额</h2><span class="grow"></span><span class="zb-src">{{ o.host_ok ? '境内白名单内' : '不在境内白名单' }}</span></div>
      <div class="zb-body"><div class="ra-fg"><div class="field"><label class="f" for="ai-user_daily_calls">每人每日任务上限（0 为不限）</label>
          <input class="in" type="number" id="ai-user_daily_calls" min="0" max="100000" step="1" :disabled="savingConfig" v-model.number="cfg.user_daily_calls"
            :aria-invalid="invalidLimit === 'user_daily_calls'" :aria-describedby="invalidLimit === 'user_daily_calls' ? 'ai-problem' : null" @input="clearLimitError('user_daily_calls')">
          <span v-if="invalidLimit === 'user_daily_calls'" id="ai-problem" class="small" style="color:var(--red)" role="alert">{{ configError }}</span></div>
        <div class="field"><label class="f" for="ai-max_images">单次照片数上限</label>
          <input class="in" type="number" id="ai-max_images" min="1" max="20" step="1" :disabled="savingConfig" v-model.number="cfg.max_images"
            :aria-invalid="invalidLimit === 'max_images'" :aria-describedby="invalidLimit === 'max_images' ? 'ai-problem' : null" @input="clearLimitError('max_images')">
          <span v-if="invalidLimit === 'max_images'" id="ai-problem" class="small" style="color:var(--red)" role="alert">{{ configError }}</span></div>
        <div class="field"><label class="f" for="ai-timeout">调用超时（秒）</label>
          <input class="in" type="number" id="ai-timeout" min="20" max="600" step="any" :disabled="savingConfig" v-model.number="cfg.timeout"
            :aria-invalid="invalidLimit === 'timeout'" :aria-describedby="invalidLimit === 'timeout' ? 'ai-problem' : null" @input="clearLimitError('timeout')">
          <span v-if="invalidLimit === 'timeout'" id="ai-problem" class="small" style="color:var(--red)" role="alert">{{ configError }}</span></div></div>
      <div class="tiny muted">接口地址 {{ o.base_url }}（{{ o.host_ok ? '境内白名单内' : '不在境内白名单，已拒绝调用' }}）；地址与白名单不可在页面修改。今日 {{ o.user_calls_today }} 位用户发起模型任务。管理员不受个人限额约束。语音分段、重试和修复共用同一任务，每次请求另计入 Key 和项目额度。token 按已返回用量记账，未返回用量及在途请求无法预扣。</div>
      <div class="row mt2"><button class="btn" :class="{danger: !cfg.paused}" :disabled="savingConfig || !!busy" @click="togglePause">{{ cfg.paused ? '恢复 AI 调用' : '暂停全部 AI' }}</button><div class="grow"></div>
        <button class="btn primary" :disabled="savingConfig || !!busy" @click="saveCfg()">{{ savingConfig ? '保存中…' : '保存模型与限额' }}</button></div></div></section>

    <div class="zb-row ra-aim-r" v-if="sec === 'use'">
      <section class="zb-card"><div class="zb-ch"><ic n="chart"></ic><h2>近 14 天 token</h2><span class="grow"></span><span class="zb-src">本系统记账</span></div><div class="zb-empty" v-if="!o.by_day.some((d) => d.tokens || d.calls)">近 14 天没有按日记账的调用。</div><div class="bars aim-days" v-else><div v-for="d in o.by_day" :key="d.day" :title="d.day + '：' + d.tokens + ' tokens / ' + d.calls + ' 次'"><i :style="{height: dayPct(d) + '%'}"></i></div></div>
        <div class="row between tiny muted mt"><span>{{ o.by_day[0].day.slice(5) }}</span><span>{{ o.by_day[o.by_day.length - 1].day.slice(5) }}</span></div></section>
      <section class="zb-card"><div class="zb-ch"><ic n="layers"></ic><h2>近 7 天模型任务</h2><span class="zb-n">{{ o.by_kind.length }}</span></div><zb-paged :items="o.by_kind" :size="10" :m-size="5" :fit="160" tag="table" cls="t ra-rt" unit="类"><template #head><thead><tr><th>用途</th><th>线路</th><th class="right">任务数</th><th class="right">token</th></tr></thead></template>
        <template #default="{ item: k }"><tr><td class="small ra-rt-h">{{ k.kind }}</td><td class="small muted" data-l="线路">{{ laneName(k.lane) }}</td><td class="right" data-l="任务数">{{ k.calls }}<span class="tiny" style="color:var(--red)" v-if="k.fails"> · 失败 {{ k.fails }}</span></td><td class="right" data-l="token">{{ num(k.tokens) }}</td></tr></template>
          <template #empty><div class="zb-empty">近 7 天没有调用。</div></template></zb-paged></section></div>

    <work-edit v-if="form" :title="form.id?'编辑 Key':'添加 Key'" subtitle="按供应商配置，保存后请先验证线路" :ready="!!(form.id||form.key)" :busy="keyBusy" :error="keyError" @changed="keyError=''" @save="save" @close="form=null">
      <div class="field mt" v-if="!form.id"><label class="f" for="ai-provider">供应商</label>
        <select class="in" id="ai-provider" v-model="form.provider"><option v-for="(name, id) in o.providers" :key="id" :value="id">{{ name }}</option></select>
        <div v-if="form.provider !== o.provider && online" class="tiny muted">保存后可先测试，再在 Key 列表切换供应商。</div>
      </div>
      <div class="field mt" v-if="!form.id"><label class="f">API Key（保存后不再显示）</label><input class="in" type="password" autocomplete="off" required v-model.trim="form.key" placeholder="sk-…"></div>
      <div class="tiny muted" v-else>{{ form.mask }}</div>
      <div class="field"><label class="f">名称</label><input class="in" v-model.trim="form.label" placeholder="如：照片识别"></div>
      <div class="field"><label class="f">主责线路（多选；不选则仅作备用）</label>
        <label class="small aim-ck" v-for="l in o.lanes" :key="l.key"><input type="checkbox" :value="l.key" v-model="form.lanes"> {{ l.name }}</label></div>
      <div class="grid g3"><div class="field"><label class="f">每日 token</label><input class="in" type="number" min="0" step="1" required v-model.number="form.daily_tokens"></div>
        <div class="field"><label class="f">累计 token</label><input class="in" type="number" min="0" step="1" required v-model.number="form.total_tokens"></div>
        <div class="field"><label class="f">每日调用次数</label><input class="in" type="number" min="0" step="1" required v-model.number="form.daily_calls"></div></div>
      <div class="tiny muted">额度 0 为不限；额度按本系统记账的 token 控制，不等同平台侧余额。</div>
      <div class="field mt"><label class="f">备注</label><input class="in" v-model.trim="form.note" maxlength="100"></div>
      <label class="edit-row" v-if="form.id"><input type="checkbox" v-model="form.enabled"> 启用</label>
      <template #actions><button type="button" class="btn danger" v-if="form.id" :disabled="keyBusy" @click="remove">删除</button></template>
    </work-edit></div><load-state v-else loading :error="err" @retry="load"></load-state>`,
  data: () => ({ o: null, err: null, cfg: {}, savingConfig: false, configError: "", invalidLimit: "", models: [], modelsDone: false, modelErr: "", form: null, keyBusy:false, keyError:"", busy: "", laneRes: {}, STATE: AIM_STATE,
    // 10-10 一屏化：四个分区用页签切换，每次只显示一块，长表在面板内滚动
    sec: "keys", SECS: [["keys", "Key 池与额度"], ["lanes", "线路与模型"], ["limit", "全局限额"], ["use", "用量"]] }),
  computed: {
    online() { return !!this.o.providers[this.o.provider]; },
    activeKeys() { return this.o.keys.filter((k) => k.provider === this.o.provider); },
    usable() { return this.activeKeys.filter((k) => k.state === "ok" && k.has_secret).length; },
  },
  mounted() { this.load(); },
  methods: {
    num: aimNum, pct: aimPct,
    providerName(id) { return this.o.providers[id] || (id === "mock" ? "离线模拟" : "已关闭"); },
    async switchTo(provider) {
      const name = this.providerName(provider);
      if (!confirm("将本系统所有项目的文本、照片和语音请求切换到" + name + "，确认切换？")) return;
      this.busy = "switch";
      try {
        await PUT("/api/admin/ai/provider", { provider });
        this.laneRes = {};
        await this.load();
        await loadMe();
        toast("已切换到" + name);
      } catch (e) { toast(e.message, true); }
      finally { this.busy = ""; }
    },
    laneName(k) { const l = this.o.lanes.find((x) => x.key === k); return l ? l.name : k; },
    dayPct(d) { const max = Math.max(1, ...this.o.by_day.map((x) => x.tokens)); return d.tokens ? Math.max(4, Math.round((d.tokens / max) * 100)) : 0; },
    modelsFor(lane) {
      const tag = (m) => m.tag;
      if (lane === "vision") return this.models.filter((m) => tag(m) === "vision");
      if (lane === "asr") return this.models.filter((m) => tag(m) === "asr");
      return this.models.filter((m) => tag(m) === "text" || tag(m) === "vision");
    },
    async load() {
      this.err = null;
      try {
        const oldProvider = this.o?.provider;
        this.o = await GET("/api/admin/ai");
        this.cfg = { ...this.o.config, provider: this.o.provider, paused: !!this.o.config.paused };
        if (oldProvider !== this.o.provider) {
          this.models = []; this.modelsDone = true; this.modelErr = "";
          if (this.o.provider === "deepseek") await this.loadModels(); // 只读本机内置选项
        }
      } catch (e) { this.err = e; }
    },
    async refreshModels() {
      if (this.busy || this.savingConfig || !this.modelsDone || this.cfg.paused) return;
      this.busy = "catalogue";
      try {
        await this.loadModels();
        // 只刷新记账结果，保留正在编辑的线路与限额。
        const info = await GET("/api/admin/ai");
        if (this.o.provider === info.provider) this.o = info;
      } catch (e) { this.modelErr = e.message; }
      finally { this.busy = ""; }
    },
    async loadModels() {
      this.models = []; this.modelsDone = false; this.modelErr = "";
      const provider = this.o.provider;
      try {
        const r = await GET("/api/admin/ai/models");
        if (this.o.provider !== provider) return;
        this.models = r.models || []; this.modelErr = r.error || "";
      } catch (e) {
        if (this.o.provider === provider) this.modelErr = "模型清单加载失败，请刷新后重试";
      } finally { if (this.o.provider === provider) this.modelsDone = true; }
    },
    clearLimitError(key) {
      if (this.invalidLimit === key) { this.configError = ""; this.invalidLimit = ""; }
    },
    async saveCfg(toggle = false) {
      if (this.savingConfig || this.busy) return;
      this.invalidLimit = this.configError = "";
      // 启停只提交已生效配置，不夹带尚未保存的线路或额度。
      const next = toggle
        ? { ...this.o.config, provider: this.o.provider, paused: !this.cfg.paused }
        : { ...this.cfg };
      if (!toggle) {
        const limits = [
          ["user_daily_calls", 0, 100000, "每日调用次数须为 0 到 100000 的整数，0 表示不限"],
          ["max_images", 1, 20, "单次照片数须为 1 到 20 的整数"],
          ["timeout", 20, 600, "调用超时须为 20 到 600 秒"],
        ];
        for (const [k, min, max, label] of limits) {
          const n = next[k];
          if (Number.isFinite(n) && n >= min && n <= max && (k === "timeout" || Number.isInteger(n))) continue;
          this.invalidLimit = k; this.configError = label; this.sec = "limit";
          this.$nextTick(() => this.$el.querySelector("#ai-" + k)?.focus());
          return;
        }
      }
      this.savingConfig = true;
      try {
        await PUT("/api/admin/ai/config", next);
        if (toggle) {
          this.o.config.paused = this.cfg.paused = next.paused;
          toast(next.paused ? "已暂停全部 AI 调用" : "已恢复 AI 调用");
        } else {
          this.o.config = { ...next };
          toast("已保存，即时生效");
          await this.load();
        }
      } catch (e) {
        this.configError = (toggle ? "启停未确认。" : "设置保存失败。") + e.message;
        toast(this.configError, true);
      } finally { this.savingConfig = false; }
    },
    async togglePause() {
      if (this.savingConfig || this.busy) return;
      if (!this.cfg.paused && !confirm("暂停后所有用户的 AI 功能不可用，确认暂停？")) return;
      await this.saveCfg(true);
    },
    openAdd() { this.keyError="";this.form = { provider: this.online ? this.o.provider : "jiaorong", key: "", label: "", lanes: [], daily_tokens: 0, total_tokens: 0, daily_calls: 0, note: "" }; },
    openEdit(k) { this.keyError="";this.form = { id: k.id, mask: k.mask, label: k.label, lanes: [...k.lanes], enabled: k.enabled, daily_tokens: k.daily_tokens, total_tokens: k.total_tokens, daily_calls: k.daily_calls, note: k.note }; },
    async save() {
      if(this.keyBusy)return; this.keyBusy=true; this.keyError="";
      const f = this.form, body = { label: f.label, lanes: f.lanes, daily_tokens: f.daily_tokens || 0, total_tokens: f.total_tokens || 0, daily_calls: f.daily_calls || 0, note: f.note };
      try {
        if (f.id) await PUT("/api/admin/ai/keys/" + f.id, { ...body, enabled: f.enabled });
        else { if (!f.key) return toast("请填写 Key", true); await POST("/api/admin/ai/keys", { ...body, provider: f.provider, key: f.key }); }
        this.form = null; toast("已保存"); await this.load();
      } catch (e) { this.keyError=e.message; } finally { this.keyBusy=false; }
    },
    async remove() {
      if (!confirm("删除后将清除该 Key 的密钥与用量记录，确认删除？")) return;
      if(this.keyBusy)return; this.keyBusy=true;
      try { await DEL("/api/admin/ai/keys/" + this.form.id); this.form = null; toast("已删除"); await this.load(); } catch (e) { this.keyError=e.message; } finally { this.keyBusy=false; }
    },
    async test(k) {
      if (this.busy || !k.enabled || !k.has_secret || ["spent","cool"].includes(k.state)) return;
      this.busy = "t" + k.id;
      try { const r = await POST(`/api/admin/ai/keys/${k.id}/test`); toast(r.ok ? `${k.label} 可用（${r.latency_ms}ms）` : `${k.label}：${r.error}`, !r.ok); await this.load(); }
      catch (e) { toast(e.message, true); } finally { this.busy = ""; }
    },
    async laneTest(l) {
      if (this.busy || this.savingConfig || this.cfg.paused) return;
      this.busy = "l" + l.key;
      try { this.laneRes = { ...this.laneRes, [l.key]: await POST("/api/admin/ai/lane-test", { lane: l.key }) }; await this.load(); }
      catch (e) { this.laneRes = { ...this.laneRes, [l.key]: { ok: false, error: e.message } }; } finally { this.busy = ""; }
    },
    async rebalance() {
      if (!confirm("为当前供应商启用的 Key 重新分配主责线路，额度设置不变，确认执行？")) return;
      try { await POST("/api/admin/ai/rebalance"); toast("已重新分配"); await this.load(); } catch (e) { toast(e.message, true); }
    },
  },
};

EXT.route("aimgr", AiMgrPage);
