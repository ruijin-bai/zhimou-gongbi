import test from 'node:test'
import assert from 'node:assert/strict'
import { p6Triage } from '../src/utils/p6Triage.ts'
const scope={projectId:'A',importId:'I',asOf:'2026-10-01',factCutoff:'2026-10-01T12:00:00.123456Z'}
const task=(id:string,extra={})=>({id,task_code:id,task_name:id,planned_end:'2026-09-28',excluded:false,source_status:'captured',...extra}) as any
const item=(id:string,extra={})=>({p6_task_id:id,import_id:'I',status:'lagging',critical_basis:'p6_export',is_critical:null,total_float_hours:null,...extra}) as any
const variance=(items:any[],extra={})=>({project_id:'A',as_of:scope.asOf,fact_cutoff:scope.factCutoff,import:{id:'I',imported_at:'2026-09-20T08:00:00Z'},items,...extra}) as any
test('triage prioritizes known overdue critical and zero float without calling float a critical path',()=>{
 const tasks=['ordinary','zero','critical','missing'].map(id=>task(id));const v=variance([item('ordinary'),item('zero',{total_float_hours:'0'}),item('critical',{is_critical:true}),item('missing',{status:'no_data',is_critical:true})])
 const before=JSON.stringify({tasks,v});const r=p6Triage(tasks,v,scope)
 assert.deepEqual(r.rows.map(i=>i.task.id),['critical','zero','ordinary','missing']);assert.equal(r.rows[1].label,'逾期＋浮时用尽');assert.equal(r.warning,'');assert.equal(JSON.stringify({tasks,v}),before)
})
test('null empty and boolean float are unknown; false critical is not a missing value or critical flag',()=>{
 for(const value of [null,'',false,true,NaN,'not-a-number']){const r=p6Triage([task('x')],variance([item('x',{is_critical:false,total_float_hours:value})]),scope);assert.equal(r.rows[0].rank,2);assert.equal(r.rows[0].marker,'P6未标为关键')}
 assert.equal(p6Triage([task('x')],variance([item('x',{is_critical:false,total_float_hours:-1})]),scope).rows[0].rank,1)
})
test('unknown provenance does not promote a raw critical marker',()=>{
 const r=p6Triage([task('x',{source_status:'legacy_unknown'})],variance([item('x',{is_critical:true,total_float_hours:0})]),scope)
 assert.equal(r.rows[0].rank,2);assert.equal(r.rows[0].marker,'关键性出处待核')
})
test('foreign batch duplicate and unmatched rows invalidate the whole classification',()=>{
 for(const v of [variance([item('x')],{project_id:'B'}),variance([item('x')],{import:{id:'J',imported_at:'2026-09-20T08:00:00Z'}}),variance([item('x'),item('x')]),variance([item('other')]),variance([item('x')],{fact_cutoff:'2026-10-01T12:00:00.123457Z'})]){const r=p6Triage([task('x')],v,scope);assert.ok(r.warning);assert.equal(r.rows[0].label,'核对结果待取得')}
})
test('import one microsecond after knowledge cutoff never supplies historical risk priority',()=>{
 const r=p6Triage([task('x')],variance([item('x',{is_critical:true})],{import:{id:'I',imported_at:'2026-10-01T12:00:00.123457Z'}}),scope)
 assert.match(r.warning,/尚不可知/);assert.equal(r.rows[0].rank,4)
 const equal=p6Triage([task('x')],variance([item('x',{is_critical:true})],{import:{id:'I',imported_at:scope.factCutoff}}),scope);assert.equal(equal.rows[0].rank,0)
})
test('closed target quantity and missing evidence remain distinct; excluded is never the default',()=>{
 const rows=[task('normal'),task('watch'),task('missing'),task('excluded',{excluded:true})];const r=p6Triage(rows,variance([item('normal',{status:'on_track'}),item('watch',{status:'on_track',is_critical:true}),item('missing',{status:'no_data'}),item('excluded',{is_critical:true})]),scope)
 assert.deepEqual(r.rows.map(i=>i.category),['missing','watch','normal','excluded']);assert.equal(r.preferredTaskId,'missing')
 assert.equal(p6Triage([task('x',{excluded:true})],variance([item('x')]),scope).preferredTaskId,undefined)
})
test('missing response keeps unknown rows and matches day cutoffs only at the exact end of day',()=>{
 assert.equal(p6Triage([task('x')],null,scope).rows[0].category,'missing')
 const day={...scope,factCutoff:'2026-10-01'}
 assert.equal(p6Triage([task('x')],variance([item('x')],{fact_cutoff:'2026-10-01T23:59:59.999999Z'}),day).warning,'')
 assert.ok(p6Triage([task('x')],variance([item('x')],{fact_cutoff:'2026-10-01T23:59:59.999998Z'}),day).warning)
})
