import { test } from 'node:test'
import assert from 'node:assert/strict'
import { compareMeasures } from '../src/utils/measuresComparison.ts'
import { explainMeasureTradeoffs, previewMeasureCost, tradeoffCost, tradeoffDays, type TradeoffOption } from '../src/utils/measureTradeoffs.ts'
const option = (id: string, days: number | null, cost: string | number | null, currency = 'NGN', valid = true): TradeoffOption => ({ id, name: id, days, cost, currency, valid })

test('shared assumptions explain preparation-inclusive time/cost tradeoff without changing source results', () => {
  const results = compareMeasures({remainingQuantity:40,unit:'m³',availableShifts:5,currency:'NGN',measures:[
    {id:'base',name:'当前组织',productivity:10,preparationShifts:1,mobilizationCost:0,incrementalCostPerShift:5,basis:'合成班组假设'},
    {id:'more',name:'资源增配',productivity:20,preparationShifts:1,mobilizationCost:100,incrementalCostPerShift:10,basis:'合成班组假设'},
    {id:'face',name:'作业面调整',productivity:8,preparationShifts:0,mobilizationCost:50,incrementalCostPerShift:3,basis:'合成班组假设'},
  ]})
  const original = structuredClone(results)
  const rows = results.map(r=>option(r.assumption.id,r.totalShifts,r.incrementalCost))
  const summary=explainMeasureTradeoffs(rows,'base')
  assert.deepEqual(summary.differences.find(o=>o.id==='more'),{id:'more',days:-2,cost:'100',currency:'NGN'})
  assert.deepEqual(summary.differences.find(o=>o.id==='face'),{id:'face',days:0,cost:'45',currency:'NGN'})
  assert.deepEqual(summary.fastestIds,['more']);assert.deepEqual(summary.cheapestIds,['base']);assert.deepEqual(results,original)
})
test('zero and ties remain known; unknown money cannot become a cheapest option',()=>{
  const rows=[option('zero',0,'0'),option('tie',0,'0.00'),option('unknown',1,null)]
  const s=explainMeasureTradeoffs(rows,'zero')
  assert.deepEqual(s.fastestIds,['zero','tie']);assert.deepEqual(s.cheapestIds,['zero','tie']);assert.equal(s.unknownCostCount,1)
  assert.equal(s.differences[1].cost,'0');assert.equal(s.differences[2].cost,null)
  assert.equal(tradeoffCost('0','NGN'),'增量费用相同');assert.equal(tradeoffDays(0),'总作业日相同')
  assert.deepEqual(explainMeasureTradeoffs([option('only',1,10),option('missing',2,null)],'only').cheapestIds,[])
})
test('changing baseline reverses differences and does not change source order or selection',()=>{
  const rows=[option('base',5,'20'),option('more',3,'120')],before=structuredClone(rows)
  const s=explainMeasureTradeoffs(rows,'more')
  assert.equal(s.differences[0].days,2);assert.equal(s.differences[0].cost,'-100');assert.deepEqual(rows,before)
})
test('exact frozen decimal strings and scientific notation never lose cents or tiny differences',()=>{
  const s=explainMeasureTradeoffs([option('base',5,'10000000000000001.20'),option('more',3,'10000000000000001.21')],'base')
  assert.equal(s.differences[1].cost,'0.01');assert.deepEqual(s.cheapestIds,['base'])
  assert.equal(explainMeasureTradeoffs([option('a',5,'1e-8'),option('b',3,'2e-8')],'a').differences[1].cost,'0.00000001')
  assert.equal(tradeoffCost('12345.123456','NGN'),'多 12,345.123456 NGN')
})
test('mixed currencies keep time comparable but block money difference and pooled cheapest',()=>{
  const s=explainMeasureTradeoffs([option('base',5,'10'),option('other',3,'1','USD')],'base')
  assert.equal(s.differences[1].days,-2);assert.equal(s.differences[1].cost,null);assert.deepEqual(s.cheapestIds,[]);assert.equal(s.mixedCurrencies,true)
})
test('invalid baseline, duplicate identifiers and unsafe displayed numbers stay unverified',()=>{
  for(const rows of [[option('base',null,'20', 'NGN',false),option('more',3,'120')],[option('base',5,'20'),option('base',3,'120')]]){
    const s=explainMeasureTradeoffs(rows,'base');assert.equal(s.baselineValid,false);assert.ok(s.differences.every(d=>d.days===null&&d.cost===null))
  }
  assert.equal(explainMeasureTradeoffs([option('base',5,'1'),option('large',3,10000000000000001)],'base').differences[1].cost,null)
  assert.equal(explainMeasureTradeoffs([option('base',5,'1'),option('bad',3,'1e999')],'base').differences[1].cost,null)
  assert.equal(explainMeasureTradeoffs([option('base',5,'1')],'absent').baselineValid,false)
})
test('preview fees use raw decimals so binary multiplication cannot create a false cheapest option',()=>{
  assert.equal(previewMeasureCost('0','.1',3),'0.3')
  assert.equal(previewMeasureCost('1.','2.00',4),'9')
  assert.equal(previewMeasureCost('1e-8','1e-8',2),'0.00000003')
  assert.equal(previewMeasureCost('','0',3),null)
  assert.equal(previewMeasureCost('0','1',null),null)
  const s=explainMeasureTradeoffs([option('base',3,previewMeasureCost('0','.1',3)),option('other',3,'0.30')],'base')
  assert.equal(s.differences[1].cost,'0');assert.deepEqual(s.cheapestIds,['base','other'])
})
