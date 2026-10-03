/** WorkpointDetail — 清单配置、已发布日报产值与来源分开核对。 */
import React, { useEffect, useState } from 'react'
import { Alert, Box, Button, Chip, CircularProgress, Grid, Paper, Stack, Tab, Tabs, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material'
import { useNavigate } from 'react-router-dom'
import type { Workpoint, DailyLog, SiteImage, OutputValueItem } from '../../types'
import { NODE_TYPE_LABELS, STATUS_LABELS } from '../../types'
import { DAILY_LOG_STATUS_LABELS } from '../../utils/constants'
import { workpointsApi } from '../../api/workpoints'
import { dailyLogsApi } from '../../api/dailyLogs'
import { imagesApi } from '../../api/images'
import { useUIContext } from '../../store/UIContext'
import { useAuth } from '../../hooks/useAuth'
import AuthImage from '../image/AuthImage'

interface Props { node: Workpoint | null; projectName?: string; onNodeUpdated?: (updated: Workpoint) => void; onEdit?: () => void }
const num = (value: number | null | undefined, unit?: string | null) => value == null ? '未提供' : `${new Intl.NumberFormat('zh-CN').format(value)}${unit ? ` ${unit}` : ''}`
const Field: React.FC<{ label: string; value: React.ReactNode }> = ({ label, value }) => <Box><Typography variant="caption" color="text.secondary">{label}</Typography><Typography component="div" variant="body2" sx={{ mt: 0.5, overflowWrap: 'anywhere' }}>{value}</Typography></Box>
const WorkpointDetail: React.FC<Props> = ({ node, projectName, onNodeUpdated, onEdit }) => {
  const navigate = useNavigate()
  const { user } = useAuth()
  const canManage = ['project_manager', 'manager', 'admin'].includes(user?.role || '')
  const { requestNavigation } = useUIContext()
  const [tab, setTab] = useState('record')
  const [logs, setLogs] = useState<DailyLog[]>([])
  const [logTotal, setLogTotal] = useState(0)
  const [images, setImages] = useState<SiteImage[]>([])
  const [imageTotal, setImageTotal] = useState(0)
  const [summary, setSummary] = useState<OutputValueItem | null>(null)
  const [loading, setLoading] = useState(false)
  const [errors, setErrors] = useState<string[]>([])
  const [rolling, setRolling] = useState(false)
  const [reload, setReload] = useState(0)
  const currentScope = React.useRef('')
  currentScope.current = node ? `${node.project_id}:${node.id}` : ''
  useEffect(() => {
    setTab('record'); setLogs([]); setImages([]); setSummary(null); setErrors([]); setLogTotal(0); setImageTotal(0)
    if (!node) return
    let alive = true
    const scope = `${node.project_id}:${node.id}`
    setLoading(true)
    Promise.allSettled([
      dailyLogsApi.list({ workpoint_id: node.id, project_id: node.project_id || undefined, page_size: 50 }),
      imagesApi.list({ workpoint_id: node.id, project_id: node.project_id || undefined, page_size: 50 }),
      workpointsApi.getOutputValueSummary(node.project_id || undefined, true),
    ]).then(([l, i, s]) => {
      if (!alive || scope !== currentScope.current) return
      const failures: string[] = []
      if (l.status === 'fulfilled') { setLogs(l.value.data?.items || []); setLogTotal(l.value.data?.total || 0) } else failures.push('来源日报加载失败')
      if (i.status === 'fulfilled') { setImages(i.value.data?.items || []); setImageTotal(i.value.data?.total || 0) } else failures.push('关联影像加载失败')
      if (s.status === 'fulfilled') setSummary(s.value.data?.items.find(item => item.id === node.id) || null)
      else failures.push('产值汇总加载失败')
      setErrors(failures); setLoading(false)
    })
    return () => { alive = false }
  }, [node?.id, node?.project_id, reload])
  const rollup = async () => {
    if (!node || rolling || !canManage) return
    const scope = currentScope.current
    setRolling(true)
    try { const result = await workpointsApi.rollupProgress(node.id); if (scope === currentScope.current) onNodeUpdated?.(result.data) }
    catch { if (scope === currentScope.current) setErrors(previous => [...previous, '登记进度折算失败，请重试']) }
    finally { if (scope === currentScope.current) setRolling(false) }
  }
  useEffect(() => { setRolling(false) }, [node?.id, node?.project_id])
  if (!node) return <Paper variant="outlined" sx={{ p: 4 }}><Typography fontWeight={700}>选择工程部位</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>从工程结构中选择节点，核对清单配置、已发布日报产值与来源资料。</Typography></Paper>
  const returnTo = `/settings/project?tab=workpoints&node=${node.id}`
  const go = (path: string) => requestNavigation(() => navigate(`${path}${path.includes('?') ? '&' : '?'}from=${encodeURIComponent(returnTo)}`))
  return <Paper variant="outlined" sx={{ overflow: 'hidden' }}>
    <Box sx={{ p: 2.5, borderBottom: '1px solid', borderColor: 'divider' }}><Stack direction="row" gap={1.5} alignItems="flex-start"><Box sx={{ flex: 1, minWidth: 0 }}><Stack direction="row" gap={0.75} alignItems="center" flexWrap="wrap"><Typography variant="h4" fontWeight={700}>{node.name}</Typography><Chip size="small" variant="outlined" label={NODE_TYPE_LABELS[node.node_type]} /><Chip size="small" variant="outlined" label={STATUS_LABELS[node.status]} /></Stack><Typography variant="body2" color="text.secondary" sx={{ mt: 0.75 }}>{projectName || '当前项目'} · 清单编码 {node.code || '未填写'}</Typography></Box>{canManage && onEdit && <Button variant="outlined" onClick={onEdit}>编辑清单配置</Button>}</Stack></Box>
    <Tabs value={tab} onChange={(_, next) => setTab(next)} variant="scrollable" scrollButtons="auto" aria-label="工程部位详情" sx={{ borderBottom: '1px solid', borderColor: 'divider' }}><Tab value="record" label="清单与实绩口径" /><Tab value="history" label={`来源日报${logTotal ? ` (${logTotal})` : ''}`} /><Tab value="images" label={`关联影像${imageTotal ? ` (${imageTotal})` : ''}`} /></Tabs>
    <Box sx={{ p: 2.5 }}>
      {errors.length > 0 && <Alert severity="warning" action={<Button onClick={() => setReload(v => v + 1)}>重试</Button>} sx={{ mb: 2 }}>{errors.join('；')}。加载失败不代表没有数据。</Alert>}
      {tab === 'record' && <Stack spacing={2.5}>
        <Box><Typography fontWeight={700} sx={{ mb: 2 }}>清单配置</Typography><Grid container spacing={2}><Grid item xs={6} md={4}><Field label="清单工程量" value={num(node.quantity_value, node.quantity_unit)} /></Grid><Grid item xs={6} md={4}><Field label="合同单价" value={num(node.unit_price, node.quantity_unit ? `元 / ${node.quantity_unit}` : '元')} /></Grid><Grid item xs={12} md={4}><Field label="清单金额（配置值）" value={num(node.output_value, '元')} /></Grid><Grid item xs={12}><Field label="部位与工作内容说明" value={node.description || node.location || '未填写'} /></Grid></Grid></Box>
        <Box sx={{ pt: 2.5, borderTop: '1px solid', borderColor: 'divider' }}><Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 2 }}><Typography fontWeight={700}>日报汇总实绩</Typography><Button size="small" onClick={() => setTab('history')}>核对来源日报</Button></Stack>{loading ? <CircularProgress size={20} /> : <Field label="已发布日报产值" value={num(summary?.completed_value, '元')} />}<Typography variant="body2" color="text.secondary" sx={{ mt: 1.5 }}>产值按服务端已发布日报口径汇总。不同单位与阶段的数量在来源日报中逐项核对；此处不作累计数量或差量判断，也不代表计量认证。</Typography></Box>
        <Box component="details" sx={{ pt: 2, borderTop: '1px solid', borderColor: 'divider' }}><Typography component="summary" variant="body2" fontWeight={600} sx={{ cursor: 'pointer' }}>工期与登记形象进度</Typography><Grid container spacing={2} sx={{ mt: 0.5 }}><Grid item xs={6}><Field label="开工日期" value={node.start_date || '未填写'} /></Grid><Grid item xs={6}><Field label="计划完工日期" value={node.planned_end_date || '未填写'} /></Grid><Grid item xs={6}><Field label="登记形象进度" value={num(node.progress_percent, '%')} /></Grid><Grid item xs={6}>{canManage && <Button size="small" variant="outlined" disabled={rolling} onClick={rollup}>{rolling ? '折算中…' : '按下级节点折算'}</Button>}</Grid></Grid><Typography variant="caption" color="text.secondary" sx={{ mt: 1.5, display: 'block' }}>登记形象进度是配置指标，与日报数量实绩、合同计量分开查看。</Typography></Box>
      </Stack>}
      {tab === 'history' && <Box>{loading ? <CircularProgress size={20} /> : !logs.length ? <Typography variant="body2" color="text.secondary">暂无关联日报。</Typography> : <Box sx={{ overflowX: 'auto' }}><Table size="small"><TableHead><TableRow><TableCell>日期与施工内容</TableCell><TableCell>状态</TableCell><TableCell>当日数量</TableCell><TableCell>当日产值</TableCell><TableCell align="right">来源</TableCell></TableRow></TableHead><TableBody>{logs.map(log => <TableRow key={log.id} hover><TableCell><Typography variant="body2" fontWeight={600}>{log.date}</Typography><Typography variant="caption" color="text.secondary">{log.construction_part || log.process || '未填写施工内容'}</Typography></TableCell><TableCell><Chip size="small" variant="outlined" label={DAILY_LOG_STATUS_LABELS[log.status] || log.status} /></TableCell><TableCell>{num(log.quantity_done, log.quantity_unit)}</TableCell><TableCell>{num(log.daily_output_value, '元')}</TableCell><TableCell align="right"><Button size="small" onClick={() => go(`/daily-logs/${log.id}`)}>打开日报</Button></TableCell></TableRow>)}</TableBody></Table><Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1.5 }}>显示最近 {logs.length} 条，共 {logTotal} 条；各条日报保持原状态和数量单位。</Typography></Box>}</Box>}
      {tab === 'images' && <Box>{loading ? <CircularProgress size={20} /> : !images.length ? <Typography variant="body2" color="text.secondary">暂无关联影像。</Typography> : <><Grid container spacing={1.5}>{images.map(image => <Grid item xs={6} sm={4} key={image.id}><Button fullWidth onClick={() => go(`/images?focus=${image.id}`)} sx={{ display: 'block', textAlign: 'left', p: 0.5 }}><AuthImage imageId={image.id} kind="thumbnail" alt={image.original_filename || '现场影像'} style={{ width: '100%', aspectRatio: '4 / 3', objectFit: 'cover', borderRadius: 4 }} /><Typography variant="caption" noWrap component="div" color="text.primary">{image.original_filename || '现场影像'}</Typography></Button></Grid>)}</Grid><Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1.5 }}>显示最近 {images.length} 张，共 {imageTotal} 张。点击影像核对原图与识别结果。</Typography></>}</Box>}
    </Box>
  </Paper>
}
export default WorkpointDetail
