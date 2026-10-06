import test from 'node:test'
import assert from 'node:assert/strict'
import { reviewConditions } from '../src/components/safety/reviewDemo.ts'
const valid={pending:true,current:true,owner:'责任人',reviewer:'复查人',submittedEvidence:1,opinion:'通过' as const,basis:'现场检查及证据依据',reviewEvidence:1}
test('demo closure requires an independent reviewer, evidence, basis and current pending context',()=>{assert.equal(reviewConditions(valid).canClose,true);for(const patch of [{reviewer:'责任人'},{owner:''},{submittedEvidence:0},{basis:' '},{reviewEvidence:0},{current:false},{pending:false}])assert.equal(reviewConditions({...valid,...patch}).canSubmit,false)})
test('negative and insufficient review may return for rectification, but never close',()=>{for(const opinion of ['不通过','证据不足'] as const){const result=reviewConditions({...valid,opinion,reviewEvidence:0});assert.equal(result.canSubmit,true);assert.equal(result.canClose,false)}assert.equal(reviewConditions({...valid,opinion:'未选择'}).canSubmit,false)})
