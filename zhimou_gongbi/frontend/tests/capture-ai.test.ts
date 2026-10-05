import test from 'node:test'
import assert from 'node:assert/strict'
import { aiFingerprint, canApplyAIRun, applyAIRun, aiFailureMessage } from '../src/mobile/captureAIFlow.ts'
import type { LocalCaptureDraft } from '../src/types/capture'
import type { AIRun } from '../src/api/aiRuns'
const draft: LocalCaptureDraft = { id:'local',schema:1,ownerId:'author',projectId:'project',clientRecordId:'client',
  date:'2026-10-01',rawText:'original',items:[{kind:'activity_note',description:'original'}],imageIds:[],savedAt:'now',status:'local_draft',
  aiAttempt:{body:{project_id:'project',request_id:'request',raw_text:'original',occurrence_date:'2026-10-01'},fingerprint:'',runId:'run'} }
const run: AIRun = { id:'run',project_id:'project',actor_id:'author',request_id:'request',state:'succeeded',attempts:1,
  output:{occurrence_date:'2026-09-30',date_ambiguous:false,empty_message:null,
    items:[{kind:'quantity_report',description:'original zero',quantity:'0',unit:'m³',task_candidates:[],clarifications:[],reliability:'needs_review'}]} }
test('AI adoption preserves known zero, original text and run reference; field-only body carries no model authority',()=>{
  const edited={...draft,rawText:'unsaved edit'}
  assert.notEqual(aiFingerprint(draft),aiFingerprint(edited))
  const accepted=applyAIRun(edited,run)
  assert.equal(accepted.items[0].quantity,'0');assert.equal(accepted.rawText,'original')
  assert.equal(accepted.parseRunId,'run');assert.equal(accepted.date,'2026-09-30')
  assert.equal('reliability' in accepted.items[0],false)
  assert.equal(edited.rawText,'unsaved edit')
})
test('foreign, stale request, server accepted, ambiguous dates and empty results never overwrite draft',()=>{
  for (const invalid of [{...run,actor_id:'other'}, {...run,project_id:'other'}, {...run,request_id:'old'},
    {...run,id:'old'}, {...run,state:'failed'}, {...run,output:{...run.output!,date_ambiguous:true}},
    {...run,output:{...run.output!,items:[]}}]) {
    assert.equal(canApplyAIRun(draft,invalid as AIRun),false)
  }
  assert.equal(canApplyAIRun({...draft,status:'accepted'},run),false)
  assert.equal(canApplyAIRun({...draft,aiAttempt:undefined},run),false)
  assert.throws(()=>applyAIRun({...draft,status:'accepted'},run))
  assert.match(aiFailureMessage('provider_unavailable'),/人工填写和提交/)
})
