/* x_safewatch：安全主管首页 · 安全态势三窗（RJ 10-11）—— 安全无事故天数 | 尼日利亚公共安全风险地图 | 国内外重大风险警示。
   数据由人维护（routers/safewatch.py）：地图初值写明来源与“需核对”；无事故天数没录事故日期就显示未设置；警示逐条添加、可删。
   安全主管、项目经理可编辑，其他港湾岗位只读。 */
const SW_LV_CLS = { 1: "l1", 2: "l2", 3: "l3" };
// 小州标签挪一点，避免压在边界上（地图坐标单位）
const SW_OFF = { FCT: [0, 4], Lagos: [-6, 6], Anambra: [-4, 0], Imo: [-2, 2], Abia: [4, 0], Ebonyi: [4, -2], Bayelsa: [0, 6], Ekiti: [0, 0], Osun: [-2, 0] };
let SW_GEO = null;
const SafetyWatch = {
  template: `<details class="sw-extra" v-if="d" :open="!!d.alerts.length">
    <summary>安全统计与公共安全风险<span v-if="d.alerts.length" class="chip red">重大风险警示 {{ d.alerts.length }}</span><small v-else>事故记录 · 风险地图 · 发布警示</small></summary>
    <div class="zb-row sw-row">
    <div class="sw-col">    <section class="zb-card sw-days"><div class="zb-ch"><ic n="shield"></ic><h2>安全无事故</h2><span class="grow"></span>
        <button class="zb-link" v-if="d.can_edit" @click="acc = { last: d.no_accident.last || '', note: d.no_accident.note }"><ic n="edit"></ic>设置</button></div>
      <div class="sw-days-b" v-if="d.no_accident.days !== null"><b>{{ d.no_accident.days }}</b><span>天</span></div>
      <div class="sw-days-b none" v-else><span>未设置最近一次事故日期</span></div>
      <div class="sw-days-f">{{ d.no_accident.last ? '自 ' + d.no_accident.last + ' 起连续安全生产' : (d.can_edit ? '点右上角“设置”录入最近一次事故日期' : '由安全主管录入') }}
        <template v-if="d.no_accident.note"> · {{ d.no_accident.note }}</template></div></section><slot name="under-days"></slot></div>

    <section class="zb-card sw-map"><div class="zb-ch"><ic n="map-pin"></ic><h2>尼日利亚公共安全风险地图</h2><span class="grow"></span>
        <button class="zb-link" v-if="d.can_edit" @click="mapEdit = !mapEdit">{{ mapEdit ? '完成' : '调整等级' }}</button></div>
      <div class="sw-map-b sw-geo"><svg v-if="geo" :viewBox="'-12 -12 ' + (geo.w + 24) + ' ' + (geo.h + 24)" class="sw-svg" role="img" aria-label="尼日利亚各州风险等级地图">
          <g v-for="s in d.risk_map.states" :key="s.key" :class="['sw-g', lv(s.level), {pj: s.project, ed: mapEdit, hv: hv === s.key}]" @mouseenter="hv = s.key" @mouseleave="hv = ''" @click="mapEdit && bump(s)">
            <path v-if="geo.states[s.key]" :d="geo.states[s.key].d"><title>{{ s.name }}（{{ s.key }}）：{{ d.levels[s.level] }}</title></path></g>
          <g class="sw-lbl" pointer-events="none"><template v-for="s in d.risk_map.states" :key="'t' + s.key"><template v-if="geo.states[s.key]">
            <text :x="geo.states[s.key].cx + (OFF[s.key] || [0, 0])[0]" :y="geo.states[s.key].cy + (OFF[s.key] || [0, 0])[1] - 4" class="zh">{{ s.name }}</text>
            <text :x="geo.states[s.key].cx + (OFF[s.key] || [0, 0])[0]" :y="geo.states[s.key].cy + (OFF[s.key] || [0, 0])[1] + 13" class="en">{{ s.key }}</text></template></template>
            <g v-if="pj && geo.states[pj.key]" class="sw-pin" :transform="'translate(' + geo.states[pj.key].cx + ',' + (geo.states[pj.key].cy - 34) + ')'"><path d="M0 0c-7 0-12 5-12 11 0 8 12 19 12 19s12-11 12-19c0-6-5-11-12-11z"></path><circle cx="0" cy="11" r="4.5"></circle><text x="16" y="10">项目</text></g></g></svg>
        <div class="sw-lg"><span v-for="(t, k) in d.levels" :key="k"><i :class="lv(+k)"></i>{{ t }}</span>
          <small class="muted" v-if="mapEdit">点任一州切换等级</small></div></div>
      <div class="tiny muted sw-src" :title="d.risk_map.source">等级：{{ d.risk_map.source }}<template v-if="d.risk_map.as_of"> · {{ d.risk_map.as_of }}</template> · 边界：{{ geo ? geo.source : 'geoBoundaries' }}</div></section>

    <section class="zb-card sw-alerts"><div class="zb-ch"><ic n="alert"></ic><h2>重大风险警示</h2><span class="zb-n" v-if="d.alerts.length">{{ d.alerts.length }}</span><span class="grow"></span>
        <button class="zb-link" v-if="d.can_edit" @click="al = { scope: '国外', level: '红', title: '', detail: '', source: '', date: today() }"><ic n="plus"></ic>添加</button></div>
      <div class="sw-al-l sw-al-c" v-if="d.alerts.length"><div :class="['sw-al2', 'lv-' + a.level]" v-for="a in d.alerts" :key="a.id">
          <i class="sw-dot"></i><span class="sw-al-tag">{{ a.scope }}</span><span class="sw-al2-t" :title="a.title">{{ a.title }}</span><small class="sw-al2-d">{{ (a.date || '').slice(5) }}</small>
          <button type="button" class="zb-link sw-al2-go" @click="cur = a">详情<ic n="chevron"></ic></button></div></div>
      <zb-drawer v-if="cur" :title="cur.title" @close="cur = null"><div class="sw-al-dw">
        <div class="row wrap"><span :class="['chip', cur.level === '红' ? 'red' : cur.level === '橙' ? 'orange' : 'yellow']">{{ cur.level }}色警示</span><span class="chip">{{ cur.scope }}</span><span class="tiny muted">{{ cur.date }}<template v-if="cur.source"> · 来源：{{ cur.source }}</template></span></div>
        <p class="mt">{{ cur.detail || '—' }}</p></div>
        <template #foot v-if="d.can_edit"><span class="grow"></span><button class="btn ghost" @click="delAlert(cur); cur = null"><ic n="x"></ic>删除这条警示</button></template></zb-drawer>
      <div class="zb-empty" v-if="!d.alerts.length">{{ d.can_edit ? '暂无警示' : '暂无重大风险警示' }}</div></section>

    <zb-drawer v-if="acc" title="最近一次事故" @close="acc = null"><div class="sw-f">
      <label>事故日期<input class="in" type="date" v-model="acc.last" :max="today()"></label>
      <label>说明（可选）<input class="in" v-model="acc.note" maxlength="120" placeholder="如：按公司安全生产统计口径"></label>
      <small class="muted">无事故天数从这一天算到今天；清空日期则不显示天数。</small></div>
      <template #foot><button class="btn primary" @click="saveAcc">保存</button><button class="btn" @click="acc = null">取消</button></template></zb-drawer>
    <zb-drawer v-if="al" title="添加重大风险警示" @close="al = null"><div class="sw-f">
      <div class="seg"><button v-for="x in ['国外', '国内']" :key="x" :class="{on: al.scope === x}" @click="al.scope = x">{{ x }}</button></div>
      <div class="seg"><button v-for="x in ['红', '橙', '黄']" :key="x" :class="{on: al.level === x}" @click="al.level = x">{{ x }}色</button></div>
      <label>标题<input class="in" v-model="al.title" maxlength="80" placeholder="如：拉各斯部分路段示威，注意绕行"></label>
      <label>说明（可选）<textarea class="in" rows="3" v-model="al.detail" maxlength="300"></textarea></label>
      <label>来源（可选）<input class="in" v-model="al.source" maxlength="80" placeholder="如：使馆通知、公司安保部"></label>
      <label>日期<input class="in" type="date" v-model="al.date"></label></div>
      <template #foot><button class="btn primary" :disabled="al.title.trim().length < 2" @click="addAlert">发出警示</button><button class="btn" @click="al = null">取消</button></template></zb-drawer>
  </div></details><div v-else-if="err" class="banner warn" role="alert">未能读取公共安全风险和警示。<button class="zb-link" @click="load">重试</button></div>`,
  data: () => ({ d: null, err: false, acc: null, al: null, mapEdit: false, cur: null, geo: SW_GEO, hv: "", OFF: SW_OFF }),
  computed: { pj() { return this.d ? this.d.risk_map.states.find((s) => s.project) : null; } },
  mounted() { this.load(); if (!this.geo) fetch("/static/brand/ng_states.json?v=1").then((r) => r.json()).then((g) => { SW_GEO = g; this.geo = g; }).catch(() => {}); },
  methods: {
    today,
    lv(n) { return SW_LV_CLS[n] || "l2"; },
    async load() { this.err = false; try { this.d = await GET("/api/safety/watch", { quiet: true }); } catch (_) { this.d = null; this.err = true; } },
    async put(url, body) { try { this.d = await PUT(url, body); return true; } catch (e) { toast(e.message, true); return false; } },
    async saveAcc() { if (await this.put("/api/safety/watch/accident", { last: this.acc.last || null, note: this.acc.note || "" })) this.acc = null; },
    async bump(s) { const n = s.level >= 3 ? 1 : s.level + 1; await this.put("/api/safety/watch/map", { states: { [s.key]: n }, source: "安全主管维护", as_of: today() }); },
    async addAlert() { try { this.d = await POST("/api/safety/watch/alerts", this.al); this.al = null; } catch (e) { toast(e.message, true); } },
    async delAlert(a) { if (!confirm(`删除警示「${a.title}」？`)) return; try { this.d = await DEL(`/api/safety/watch/alerts/${a.id}`); } catch (e) { toast(e.message, true); } },
  },
};
