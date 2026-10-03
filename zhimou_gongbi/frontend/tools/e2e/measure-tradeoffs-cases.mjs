import assert from 'node:assert/strict'
import { resolve } from 'node:path'
export async function runMeasureTradeoffCases({caseRun,open,ready,choose,output}) {
  const baseline=process.env.MEASURE_TRADEOFF_BASELINE==='true'
  const panel=s=>s.page.getByTestId('measure-tradeoff-summary').filter({hasText:'方案权衡 · 输入预览'})
  const row=(scope,name)=>scope.getByTestId('measure-tradeoff-row').filter({hasText:name})
  async function fill(s,unknown=false){
    await open(s);await ready(s);await s.page.getByRole('button',{name:'开始比较',exact:true}).click()
    await choose(s,'关联施工任务','施工-1 · 合成施工任务1 · m³')
    await s.page.getByLabel('可用作业日',{exact:true}).fill('5');await s.page.getByLabel('费用币种',{exact:true}).fill('NGN')
    for(const [name,productivity,preparation,mobilization,daily] of [['当前组织','10','1','0','5'],['资源增配','20','1','100','10'],['作业面调整','8','0','50','3']]){
      await s.page.getByRole('tab',{name,exact:true}).click()
      await s.page.getByLabel('有效生产率（m³/作业日）',{exact:true}).fill(productivity)
      await s.page.getByLabel('准备/调配作业日',{exact:true}).fill(preparation)
      await s.page.getByLabel('单次增量成本',{exact:true}).fill(unknown&&name==='资源增配'?'':mobilization)
      await s.page.getByLabel('每生产作业日增量成本',{exact:true}).fill(daily)
      await s.page.getByLabel('生产率、准备时间与资源可用性的依据',{exact:true}).fill(`合成输入假设：${name}`)
    }
    await panel(s).waitFor({timeout:baseline?2000:12000})
  }
  for(const mobile of [false,true])await caseRun(`R25 task tradeoffs show explicit baseline and conditional two-day/100NGN difference ${mobile?'390':'1440'}`,{mobile},async s=>{
    await fill(s);assert.match(await row(panel(s),'资源增配').innerText(),/少 2 作业日 · 多 100 NGN/)
    assert.match(await row(panel(s),'作业面调整').innerText(),/总作业日相同 · 多 45 NGN/)
    assert.match(await row(panel(s),'资源增配').innerText(),/输入条件下用时最短/)
    assert.match(await row(panel(s),'当前组织').innerText(),/已知同币种费用最低/);assert.equal(s.state.writes.length,0)
    if(mobile){assert.equal(await s.page.evaluate(()=>document.documentElement.scrollWidth<=390),true);assert.ok((await panel(s).boundingBox()).width<=390)}
    await panel(s).evaluate(element=>window.scrollTo({top:window.scrollY+element.getBoundingClientRect().top-120,behavior:'instant'}))
    await panel(s).screenshot({path:resolve(output,`r25-tradeoffs-${mobile?'390':'1440'}.png`)})
  })
  if(baseline)return
  await caseRun('R25 baseline switch reverses time and cost without modifying original assumptions',{},async s=>{
    await fill(s);await choose(s,'对照基准','资源增配')
    assert.match(await row(panel(s),'当前组织').innerText(),/多 2 作业日 · 少 100 NGN/)
    assert.match(await row(panel(s),'作业面调整').innerText(),/多 2 作业日 · 少 55 NGN/)
    assert.match(await s.page.getByRole('table',{name:'处置方案比较结果'}).getByRole('row').filter({hasText:'资源增配'}).innerText(),/120 NGN/);assert.equal(s.state.writes.length,0)
  })
  await caseRun('R25 unknown cost retains time advantage but no invented financial advantage',{},async s=>{
    await fill(s,true);assert.match(await row(panel(s),'资源增配').innerText(),/少 2 作业日 · 费用差未核定/)
    assert.doesNotMatch(await row(panel(s),'资源增配').innerText(),/已知同币种费用最低/)
    await panel(s).getByText(/1 个有效方案的费用无法比较/).waitFor();assert.equal(s.state.writes.length,0)
  })
  await caseRun('R25 missing baseline evidence never borrows another default comparison',{},async s=>{
    await fill(s);await s.page.getByRole('tab',{name:'当前组织',exact:true}).click();await s.page.getByLabel('生产率、准备时间与资源可用性的依据',{exact:true}).fill('')
    await panel(s).getByText(/基准方案缺少有效依据/).waitFor();assert.match(await row(panel(s),'资源增配').innerText(),/用时差未核定 · 费用差未核定/)
    await choose(s,'对照基准','资源增配');assert.match(await row(panel(s),'作业面调整').innerText(),/多 2 作业日 · 少 55 NGN/);assert.equal(s.state.writes.length,0)
  })
  await caseRun('R25 saved decision frozen tradeoff changes view only and retains original three-option payload',{},async s=>{
    await fill(s);await s.page.getByRole('table',{name:'处置方案比较结果'}).getByRole('row').filter({hasText:'资源增配'}).getByRole('button',{name:'采用为处置草案',exact:true}).click()
    await choose(s,'决定责任人','合成节点责任人');await s.page.getByLabel('责任单位',{exact:true}).fill('合成班组')
    await s.page.getByLabel('选择理由',{exact:true}).fill('人工选用增配，核对额外100NGN与输入工期差');await s.page.getByLabel('实施后复查目标',{exact:true}).fill('按同口径独立核对，不默认收益成立')
    await s.page.getByRole('button',{name:'确认保存决定',exact:true}).click();await s.page.getByRole('button',{name:'资源增配 · 2026-10-01 · 办理中',exact:true}).click()
    const payload=structuredClone(s.state.writes[0].payload);assert.equal(payload.comparison.measures.length,3);assert.equal(payload.selected_option_id,'1')
    assert.equal(payload.comparison.measures[1].mobilizationCost,'100');assert.equal(payload.comparison.measures[1].incrementalCostPerShift,'10')
    const frozen=s.page.getByTestId('measure-decision-detail').getByTestId('measure-tradeoff-summary')
    await frozen.getByText('方案权衡 · 已保存输入推演',{exact:true}).waitFor();assert.match(await row(frozen,'资源增配').innerText(),/少 2 作业日 · 多 100 NGN/)
    await frozen.getByRole('combobox',{name:'对照基准',exact:true}).click();await s.page.getByRole('option',{name:'资源增配',exact:true}).click()
    assert.match(await row(frozen,'当前组织').innerText(),/多 2 作业日 · 少 100 NGN/);assert.equal(s.state.writes.length,1);assert.deepEqual(s.state.writes[0].payload,payload)
    await frozen.evaluate(element=>window.scrollTo({top:window.scrollY+element.getBoundingClientRect().top-120,behavior:'instant'}))
    await frozen.screenshot({path:resolve(output,'r25-frozen-tradeoffs.png')})
  })
  await caseRun('R25 exact decimal preview ties cannot invent a cheaper fee from binary multiplication',{},async s=>{
    await fill(s)
    for(const [name,productionRate,cost,perDay] of [['当前组织','20','0.1','0.1'],['资源增配','14','0','.1']]){
      await s.page.getByRole('tab',{name,exact:true}).click();await s.page.getByLabel('有效生产率（m³/作业日）',{exact:true}).fill(productionRate)
      await s.page.getByLabel('单次增量成本',{exact:true}).fill(cost);await s.page.getByLabel('每生产作业日增量成本',{exact:true}).fill(perDay)
    }
    assert.match(await row(panel(s),'资源增配').innerText(),/多 1 作业日 · 增量费用相同/)
    assert.match(await row(panel(s),'当前组织').innerText(),/已知同币种费用最低/);assert.match(await row(panel(s),'资源增配').innerText(),/已知同币种费用最低/)
    assert.equal(s.state.writes.length,0)
  })
}
