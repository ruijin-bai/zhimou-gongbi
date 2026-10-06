import test from 'node:test'
import assert from 'node:assert/strict'
import { divisions, weightedProgress } from '../src/components/progress/progressDemo.ts'
import { validateProgressDiagnosis } from '../src/api/progressDiagnosis.ts'
const request={projectId:'p',baselineId:'b',cutoff:'2026-10-06',taskId:'t',mode:'demo' as const,unit:'m³',plannedQuantity:700,approvedQuantity:500,sourceIds:['s1']}
const result={projectId:'p',baselineId:'b',cutoff:'2026-10-06',taskId:'t',facts:[{text:'量有依据',sourceIds:['s1']}],hypotheses:['待核查原因'],actions:['核查依据']}
test('overall uses confirmed full weights; partial or invalid coverage cannot be renormalized',()=>{
 const total=weightedProgress(divisions)!
 assert.ok(Math.abs(total.planned-.6)<1e-9);assert.ok(Math.abs(total.actual-.45)<1e-9)
 assert.equal(weightedProgress(divisions.slice(0,2)),null)
 assert.equal(weightedProgress([...divisions.slice(0,2),{...divisions[2],actual:NaN}]),null)
})
test('diagnosis rejects foreign context and unsupported facts',()=>{
 assert.equal(validateProgressDiagnosis(result,request),result)
 for(const key of ['projectId','baselineId','cutoff','taskId'])assert.throws(()=>validateProgressDiagnosis({...result,[key]:'foreign'},request))
 assert.throws(()=>validateProgressDiagnosis({...result,facts:[{text:'未知来源',sourceIds:['foreign']}]},request))
 assert.throws(()=>validateProgressDiagnosis({...result,facts:[{text:'无来源',sourceIds:[]}]},request))
})
