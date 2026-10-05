import {useEffect, useRef, useState} from 'react'
import {Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, MenuItem, Paper, Stack, TextField, Typography} from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import {useNavigate} from 'react-router-dom'
import {useProject} from '../../store/ProjectContext'
import {useAuth} from '../../hooks/useAuth'
import {useUIContext} from '../../store/UIContext'
import {scansApi, type ScanPolicy, type ScanRun} from '../../api/scans'
import {p6Api, type P6ImportItem} from '../../api/p6'
import {formatDateTime} from '../../utils/dateUtils'

const labels = {queued: '等待扫描', running: '正在扫描', succeeded: '扫描完成', failed: '三次失败，待管理员重排', cancelled: '项目扫描已关闭'}
const message = (e: unknown) => e instanceof Error ? e.message : '扫描读取失败，请重试'
const utcStamp = (value: string) => value.replace('T', ' ').slice(0, 19) + ' UTC'
const failure = (code: string | null) => code ? ({rule_version_unavailable:'原规则版本暂不可执行', as_of_unknown_project_timezone:'发生日未知，须核对项目时区', selected_plan_missing:'原P6版本缺失', project_schedule_disabled:'项目扫描关闭', interrupted:'执行中断，等待恢复'} as Record<string,string>)[code] || '扫描执行失败，保留原运行供管理员核对' : ''
export default function ScanPolicyPanel() {
  const {currentProject} = useProject(), {user, token, isAdmin} = useAuth(), {setUnsavedChanges, requestNavigation} = useUIContext(), navigate = useNavigate()
  const allowed = ['admin', 'manager', 'project_manager'].includes(user?.role || '')
  const [policy, setPolicy] = useState<ScanPolicy | null>(null), [imports, setImports] = useState<P6ImportItem[]>([]), [runs, setRuns] = useState<ScanRun[]>([])
  const [page, setPage] = useState(1), [total, setTotal] = useState(0), [detail, setDetail] = useState<ScanRun | null>(null)
  const [error, setError] = useState(''), [notice, setNotice] = useState(''), [busy, setBusy] = useState(false), [dirty, setDirty] = useState(false)
  const serial = useRef(0)
  const load = async (reset = false) => {
    if (!currentProject || !allowed) return
    const request = ++serial.current; setError(''); setBusy(true)
    try {
      const values = await Promise.all([scansApi.policy(currentProject.id), p6Api.listImports(currentProject.id), scansApi.list(currentProject.id, reset ? 1 : page)])
      if (request !== serial.current) return
      if (values[2].data.items.some(row => row.project_id !== currentProject.id)) throw new Error('扫描回包不属于当前项目')
      setPolicy(values[0].data); setImports(values[1].data); setRuns(values[2].data.items); setTotal(values[2].data.total); setDirty(false)
    } catch(e) { if(request === serial.current) setError(message(e)) }
    finally { if(request === serial.current) setBusy(false) }
  }
  useEffect(() => {setPolicy(null); setRuns([]); setImports([]); setDetail(null); setDirty(false); setBusy(false); setNotice(''); setPage(1); void load(true); return () => {serial.current++}}, [currentProject?.id, token, allowed])
  useEffect(() => {setUnsavedChanges(dirty); return () => setUnsavedChanges(false)}, [dirty, setUnsavedChanges])
  const save = async () => {
    if (!policy || !currentProject || busy) return
    const request = serial.current; setBusy(true); setError('')
    try {
      await scansApi.update(currentProject.id, {expected_version: policy.version, enabled: policy.enabled, import_id: policy.import_id,
        plan_valid_until: policy.plan_valid_until, owner_id: policy.owner_id})
      if(request !== serial.current) return
      setDirty(false); setNotice('扫描配置已保存'); await load()
    } catch(e) { if(request === serial.current) setError(message(e)) }
    finally { if(request === serial.current) setBusy(false) }
  }
  const reconcile = async () => {
    if(!policy || !currentProject || busy) return
    const request = serial.current; setBusy(true); setError('')
    try {
      const result = (await scansApi.policy(currentProject.id)).data
      if(request !== serial.current) return
      if(result.enabled !== policy.enabled || result.import_id !== policy.import_id || result.plan_valid_until !== policy.plan_valid_until || result.owner_id !== policy.owner_id)
        throw new Error('服务器配置与当前输入不同，输入已保留；可保存或明确放弃后重新读取')
      setPolicy(result); setDirty(false); setNotice('已核对服务器保存结果')
    } catch(e) {if(request === serial.current) setError(message(e))}
    finally {if(request === serial.current) setBusy(false)}
  }
  const action = async (kind: 'detail' | 'retry' | 'dispatch', row?: ScanRun) => {
    if (busy || dirty) return
    const request = serial.current; setBusy(true); setError('')
    try {
      if (kind === 'detail' && row) {
        const result = (await scansApi.get(row.id)).data
        if(request !== serial.current) return
        if(result.id !== row.id || result.project_id !== currentProject?.id) throw new Error('扫描出处与原运行不一致')
        setDetail(result)
      } else {
        if(kind === 'retry' && row) await scansApi.retry(row.id)
        else await scansApi.dispatch()
        if(request !== serial.current) return
        setNotice(kind === 'retry' ? '原扫描已重排，冻结依据保留' : '已处理到期扫描；通知投递单独监测'); await load()
      }
    } catch(e) { if(request === serial.current) setError(message(e)) }
    finally { if(request === serial.current) setBusy(false) }
  }
  const turnPage = async (next: number) => {
    if(!currentProject || busy || dirty) return
    const request = serial.current; setBusy(true); setError('')
    try { const result = (await scansApi.list(currentProject.id, next)).data
      if(request !== serial.current) return
      if(result.page !== next || result.items.some(row => row.project_id !== currentProject.id)) throw new Error('分页回包范围不一致')
      setPage(next); setRuns(result.items); setTotal(result.total)
    } catch(e) {if(request === serial.current) setError(message(e))}
    finally {if(request === serial.current) setBusy(false)}
  }
  if(!allowed) return <Alert severity="info">当前岗位没有扫描配置权限</Alert>
  if(!currentProject) return <Alert severity="info">请先选择项目</Alert>
  return <Paper variant="outlined" sx={{p:2, minWidth:0}} data-testid="scan-policy-panel">
    <Typography variant="h6">异常扫描与通知</Typography>
    <Typography variant="body2" color="text.secondary">依据已确认计划和批准事实检查；照片可选，人工填报与现有办理照常可用。</Typography>
    {error && <Alert severity="warning" sx={{my:1}}>{error}</Alert>}{notice && <Alert severity="info" sx={{my:1}}>{notice}</Alert>}
    {policy && <Stack spacing={2} sx={{mt:2}}>
      <Typography variant="body2">项目时区 {policy.timezone || '待配置'} · 自动调度 {policy.scheduler_enabled ? policy.running ? '运行中' : '未运行' : '未启用'} · 通知投递 {policy.outbox_dispatch_enabled ? '已启用' : '未启用'} · 外部通知 {policy.external_webhook_enabled ? '已启用' : '关闭'}</Typography>
      <FormControlLabel label="允许本项目自动扫描" control={<Checkbox disabled={busy} checked={policy.enabled} onChange={(_, enabled) => {setPolicy({...policy, enabled}); setDirty(true)}} />} />
      <Stack direction={{xs:'column', md:'row'}} gap={2}>
        <TextField select label="扫描依据的P6版本" value={policy.import_id || ''} disabled={busy} sx={{flex:1, minWidth:0}} onChange={e => {setPolicy({...policy, import_id:e.target.value || null}); setDirty(true)}}>
          <MenuItem value="">尚未选定</MenuItem>{imports.map(v => <MenuItem value={v.id} key={v.id}>{v.file_name} · {formatDateTime(v.imported_at)}</MenuItem>)}
        </TextField>
        <TextField label="该计划适用截止日" type="date" InputLabelProps={{shrink:true}} value={policy.plan_valid_until || ''} disabled={busy} onChange={e => {setPolicy({...policy, plan_valid_until:e.target.value || null}); setDirty(true)}} />
        <TextField select label="明确负责扫描结果的岗位人员" value={policy.owner_id || ''} disabled={busy} sx={{flex:1, minWidth:0}} onChange={e => {setPolicy({...policy, owner_id:e.target.value || null}); setDirty(true)}}>
          <MenuItem value="">尚未指定，进入配置队列</MenuItem>{policy.owner_candidates?.map(v => <MenuItem value={v.id} key={v.id}>{v.name}</MenuItem>)}
          {policy.owner_id && !policy.owner_candidates?.some(v => v.id === policy.owner_id) && <MenuItem value={policy.owner_id}>原指定人员（须核对项目权限）</MenuItem>}
        </TextField>
      </Stack>
      <Typography variant="body2">次日00:05检查前一发生日；批准发布及计划确认在60秒内合并。持续命中只追加记录，首条通知一次；未知和计划过期不会自动认定恢复。</Typography>
      <Stack direction="row" gap={1} flexWrap="wrap"><Button variant="contained" disabled={busy || !dirty} onClick={save}>保存扫描配置</Button><Button disabled={busy || dirty} onClick={() => void load()}>刷新扫描与通知状态</Button>{dirty && <><Button disabled={busy} onClick={reconcile}>核对保存结果</Button><Button disabled={busy} onClick={() => requestNavigation(() => void load())}>放弃编辑并重新读取</Button></>}{isAdmin && <Button disabled={busy || dirty} onClick={() => action('dispatch')}>执行到期扫描</Button>}</Stack>
      {!!policy.owner_configuration_queue?.length && <Alert severity="info">{policy.owner_configuration_queue.length} 条扫描预警尚无责任人。<Button size="small" onClick={() => requestNavigation(() => navigate('/warnings'))}>去预警台账办理</Button></Alert>}
      <Accordion disableGutters elevation={0}><AccordionSummary expandIcon={<ExpandMoreIcon/>}>查看判定规则</AccordionSummary><AccordionDetails><Stack gap={1}>{policy.rules.map(rule => <Box key={rule.code}><Typography variant="body2">{rule.title} · {rule.version}</Typography><Typography variant="caption">{rule.description}</Typography></Box>)}</Stack></AccordionDetails></Accordion>
      <Typography variant="subtitle1">扫描运行记录</Typography>
      {runs.map(row => <Box key={row.id} sx={{p:1.25, border:'1px solid #E2E8F0', overflowWrap:'anywhere'}} data-testid="scan-run-row" data-scan-id={row.id}>
        <Typography variant="body2" fontWeight={600}>{row.as_of || '发生日未知'} · {labels[row.state]}</Typography><Typography variant="caption" component="div">事实截点 {row.fact_cutoff ? utcStamp(row.fact_cutoff) : '尚未开始'} · 尝试 {row.attempts}/3 · {failure(row.error_code)}</Typography>
        {row.result && <Typography variant="body2">新预警 {row.result.created} · 持续命中 {row.result.continued} · 未知条件 {row.result.unknown_conditions}{row.result.data_gaps.includes('plan_source_expired') ? ' · 计划适用期已过，需核对依据' : ''}</Typography>}
        <Button size="small" disabled={busy || dirty} onClick={() => action('detail', row)}>查看本次冻结出处</Button>{row.state === 'failed' && isAdmin && <Button size="small" disabled={busy || dirty} onClick={() => action('retry', row)}>重排原扫描</Button>}
      </Box>)}
      {!runs.length && <Typography variant="body2">尚无扫描记录</Typography>}
      <Stack direction="row" gap={1}><Button disabled={busy || dirty || page===1} onClick={() => turnPage(page-1)}>上一页</Button><Typography sx={{alignSelf:'center'}}>{page} · 共{total}项</Typography><Button disabled={busy || dirty || page*20>=total} onClick={() => turnPage(page+1)}>下一页</Button></Stack>
    </Stack>}
    {!policy && <Button disabled={busy} onClick={() => void load()}>重新读取扫描配置</Button>}
    <Dialog open={!!detail} onClose={() => setDetail(null)} maxWidth="md" fullWidth><DialogTitle>本次冻结扫描出处</DialogTitle><DialogContent><Stack gap={1} sx={{overflowWrap:'anywhere'}}>
      <Typography variant="body2">运行 {detail?.id}<br/>发生日 {detail?.as_of || '未知'}<br/>事实截点 {detail?.fact_cutoff || '尚未冻结'}<br/>原P6版本 {detail?.input_snapshot?.selected_import_id || '尚未冻结'}<br/>计划口径版本 {detail?.plan_version || '尚未冻结'}<br/>规则版本 {detail?.rule_version}<br/>模式 {detail?.input_snapshot?.cutoff_mode || '尚未冻结'}</Typography>
      <Typography variant="body2">保留的原事件：{detail?.input_snapshot?.trigger_ids.join('、') || detail?.trigger_event_id}</Typography>
      <Typography variant="body2">原依据不会被后续扫描覆盖；未知不表示正常。{detail?.retry_audit.length ? `已由管理员重排${detail.retry_audit.length}次，原失败尝试留底。` : ''}</Typography>
    </Stack></DialogContent><DialogActions><Button onClick={() => setDetail(null)}>返回扫描记录</Button></DialogActions></Dialog>
  </Paper>
}
