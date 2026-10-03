import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip,
  CircularProgress, Divider, List, ListItemButton, ListItemText, MenuItem,
  Paper, Stack, TextField, Typography,
} from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import SearchIcon from '@mui/icons-material/Search'
import PageHeader from '../components/common/PageHeader'
import RouteScene, { type RouteSceneData } from '../components/route/RouteScene'
import RouteTaskPanel from '../components/route/RouteTaskPanel'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import { spatialApi, type RouteCatalog, type RouteTaskOverview } from '../api/spatial'
import { hasRegisteredRoute } from '../utils/projectRoutes'
import { routeCatalogReady, routeMarkerStates, routeOverviewMatches } from '../utils/routeTaskPins'

type Marker = RouteSceneData['markers'][number]
const finitePoint = (point: unknown): point is [number, number] => Array.isArray(point) && point.length === 2 && point.every(value => typeof value === 'number' && Number.isFinite(value))
function isRouteData(value: unknown): value is RouteSceneData {
  if (!value || typeof value !== 'object') return false
  const data = value as RouteSceneData
  return data.schema_version === 1 && typeof data.title === 'string' &&
    typeof data.source?.file_name === 'string' && typeof data.source.sha256 === 'string' && typeof data.source.basis === 'string' &&
    Number.isFinite(data.origin?.longitude) && Number.isFinite(data.origin?.latitude) &&
    Array.isArray(data.bounds) && data.bounds.length === 4 && data.bounds.every(Number.isFinite) &&
    data.bounds[0] <= data.bounds[2] && data.bounds[1] <= data.bounds[3] &&
    Array.isArray(data.paths) && data.paths.every(path => path && typeof path.id === 'string' && typeof path.name === 'string' && Array.isArray(path.points) && path.points.every(finitePoint)) &&
    Array.isArray(data.markers) && data.markers.every(marker => marker && typeof marker.id === 'string' && typeof marker.name === 'string' && finitePoint(marker.point) &&
      (marker.chainage_m === null || Number.isFinite(marker.chainage_m)) && ['chainage', 'structure'].includes(marker.kind)) &&
    Array.isArray(data.limits) && data.limits.every(limit => typeof limit === 'string')
}
const metres = (value: number) => value.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
function chainage(marker: Marker): string {
  if (marker.chainage_m === null) return '桩号未标注'
  const distance = marker.chainage_m
  if (distance < 0) return `源标注 ${metres(distance)} m`
  return `K${Math.floor(distance / 1000)}+${(distance % 1000).toLocaleString('en-US', { minimumIntegerDigits: 3, maximumFractionDigits: 3, useGrouping: false })}`
}

export default function RouteOverviewPage() {
  const { currentProject, projectKey } = useProject()
  const { user, token } = useAuth()
  const scope = user && currentProject ? `${user.id}:${currentProject.id}:${token || ''}:${projectKey}` : ''
  const routeAvailable = hasRegisteredRoute(currentProject)
  const [attempt, setAttempt] = useState(0)
  const routeReadScope = `${scope}:${attempt}`
  const [result, setResult] = useState<{ scope: string; data: RouteCatalog | null; loading: boolean; error: string }>({ scope: '', data: null, loading: false, error: '' })
  // A changed account/project hides old geometry before its effect or request can run.
  const data = routeAvailable && result.scope === routeReadScope && scope ? result.data : null
  const loading = !!scope && routeAvailable && (result.scope !== routeReadScope || result.loading)
  const error = routeAvailable && result.scope === routeReadScope ? result.error : ''
  const [query, setQuery] = useState('')
  const [kind, setKind] = useState('all')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const request = useRef(0)
  const [asOf, setAsOf] = useState('')
  const [factCutoff, setFactCutoff] = useState('')
  const [overviewAttempt, setOverviewAttempt] = useState(0)
  const [overviewRead, setOverviewRead] = useState<{ scope: string; data?: RouteTaskOverview; error?: string } | null>(null)
  const catalogReady = routeCatalogReady(data)
  const overviewScope = `${scope}:${data?.catalog_id || ''}:${data?.asset_sha256 || ''}:${data?.source.sha256 || ''}:${asOf}:${factCutoff}:${overviewAttempt}`
  const currentOverviewScope = useRef(overviewScope); currentOverviewScope.current = overviewScope
  const validOverview = overviewRead?.scope === overviewScope && catalogReady ? overviewRead : null
  const overview = validOverview?.data || null
  const overviewLoading = catalogReady && !validOverview
  const markerStates = useMemo(() => data && catalogReady && overview && currentProject ? routeMarkerStates(data, overview.items, currentProject.id) : {}, [data, catalogReady, overview, currentProject?.id])

  useEffect(() => {
    const epoch = ++request.current
    const controller = new AbortController()
    setQuery(''); setKind('all'); setSelectedId(null); setAsOf(''); setFactCutoff('')
    setResult({ scope: routeReadScope, data: null, loading: !!scope && routeAvailable, error: '' })
    if (!scope || !currentProject || !routeAvailable) return () => { controller.abort(); request.current += 1 }
    spatialApi.getRoute(currentProject.id, controller.signal)
      .then(response => {
        const payload = response.data
        if (!payload || typeof payload.project_id !== 'string' || payload.project_id.replace(/-/g, '').toLowerCase() !== currentProject.id.replace(/-/g, '').toLowerCase()) throw new Error('线路资料与当前项目不一致，请重新加载。')
        if (payload.catalog !== null && !isRouteData(payload.catalog)) throw new Error('线路资料格式不完整，请核对来源文件。')
        if (epoch !== request.current || controller.signal.aborted) return
        setResult({ scope: routeReadScope, data: payload.catalog, loading: false, error: '' })
      })
      .catch(cause => {
        if (epoch === request.current && !controller.signal.aborted) {
          setResult({ scope: routeReadScope, data: null, loading: false, error: cause instanceof Error ? cause.message : '线路资料加载失败，请重试。' })
        }
      })
    return () => { controller.abort(); request.current += 1 }
  }, [routeReadScope, scope, routeAvailable, currentProject?.id])

  useEffect(() => {
    const controller = new AbortController()
    let active = true
    setOverviewRead(null)
    if (!scope || !currentProject || !data || !catalogReady) return () => controller.abort()
    const fresh = () => active && !controller.signal.aborted && currentOverviewScope.current === overviewScope && localStorage.getItem('token') === token
    const dates = { as_of: asOf || undefined, fact_cutoff: factCutoff || undefined }
    if ((asOf && !/^\d{4}-\d{2}-\d{2}$/.test(asOf)) || (factCutoff && (!/^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)?$/.test(factCutoff) || Number.isNaN(Date.parse(factCutoff))))) {
      setOverviewRead({ scope: overviewScope, error: '请填写有效的日期或 UTC 事实截点。' })
      return () => { active = false; controller.abort() }
    }
    spatialApi.getOverview(currentProject.id, data.catalog_id, dates, controller.signal).then(response => {
      if (!fresh()) return
      if (!routeOverviewMatches(response.data, currentProject.id, data, dates)) throw new Error('点位任务与当前项目、资料或事实截点不一致，请重新读取。')
      setOverviewRead({ scope: overviewScope, data: response.data })
    }).catch(cause => { if (fresh()) setOverviewRead({ scope: overviewScope, error: cause?.message || '点位任务读取失败' }) })
    return () => { active = false; controller.abort() }
  }, [overviewScope, scope, catalogReady, currentProject?.id, data, asOf, factCutoff, token])

  const markers = useMemo(() => {
    const keyword = query.trim().toLocaleLowerCase()
    return (data?.markers || []).filter(marker => (kind === 'all' || marker.kind === kind) &&
      (!keyword || `${marker.name} ${marker.id} ${chainage(marker)} ${marker.chainage_m ?? ''}`.toLocaleLowerCase().includes(keyword)))
  }, [data, kind, query])
  const selected = data?.markers.find(marker => marker.id === selectedId)

  return <Box sx={{ minWidth: 0 }}>
    <PageHeader title="线路空间总览" subtitle={currentProject ? `${currentProject.name} · 查看本项目的线路、桩号与结构物资料。` : '按项目查看线路、桩号与结构物资料。'} action={data ? <Chip size="small" label="资料线路" variant="outlined" /> : undefined} />
    {!scope && <Alert severity="info">请先选择项目，再查看线路空间。</Alert>}
    {loading && <Paper variant="outlined" sx={{ p: 5, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 1.5 }}><CircularProgress size={24} /><Typography>正在加载线路资料…</Typography></Paper>}
    {error && <Alert severity="warning" action={<Button color="inherit" size="small" onClick={() => setAttempt(value => value + 1)}>重新加载</Button>}>{error}</Alert>}
    {!!scope && !loading && !error && !data && <Paper variant="outlined" sx={{ p: 3 }}><Typography variant="subtitle2">当前项目尚未配置线路资料。</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>配置本项目的线路资料后，可查看路线、桩号和结构物位置。</Typography></Paper>}
    {!loading && data && <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0, 1fr)', lg: 'minmax(0, 1fr) 310px' }, gap: 2, alignItems: 'start' }}>
      <Box sx={{ minWidth: 0 }}>
        <Paper variant="outlined" sx={{ overflow: 'hidden' }}>
          <RouteScene key={`${scope}:${data.catalog_id || ''}:${data.asset_sha256 || data.source.sha256}`} data={data} selectedMarkerId={selectedId} onSelect={setSelectedId} markerStates={markerStates} />
        </Paper>
        <Accordion disableGutters elevation={0} sx={{ mt: 1.5, border: '1px solid #E2E8F0' }}>
          <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="body2">线路来源与示意边界</Typography></AccordionSummary>
          <AccordionDetails><Stack spacing={1} sx={{ overflowWrap: 'anywhere' }}>
            <Typography variant="body2">来源文件：{data.source.file_name}</Typography>
            <Typography variant="body2">定位依据：{data.source.basis}</Typography>
            <Typography variant="body2">资料参考点：经度 {data.origin.longitude.toFixed(7)}，纬度 {data.origin.latitude.toFixed(7)}。</Typography>
            <Typography variant="caption" color="text.secondary">文件 SHA-256：{data.source.sha256}</Typography>
            {catalogReady && <Typography variant="caption" color="text.secondary">资产 SHA-256：{data.asset_sha256}</Typography>}
            {data.limits.map((limit, index) => <Typography variant="body2" color="text.secondary" key={index}>{limit}</Typography>)}
            <Button size="small" sx={{ alignSelf: 'flex-start' }} onClick={() => setAttempt(value => value + 1)}>重新读取线路资料</Button>
          </Stack></AccordionDetails>
        </Accordion>
      </Box>
      <Stack spacing={1.5} sx={{ minWidth: 0 }}>
        <Accordion defaultExpanded disableGutters elevation={0} sx={{ border: '1px solid #E2E8F0', '&:before': { display: 'none' } }}>
          <AccordionSummary expandIcon={<ExpandMoreIcon />}><Typography variant="subtitle2">桩号与结构物</Typography></AccordionSummary>
          <AccordionDetails sx={{ px: 1.5, pt: 0 }}>
          <Stack spacing={1}>
            <TextField size="small" fullWidth label="查找桩号或点位" value={query} onChange={event => setQuery(event.target.value)} InputProps={{ endAdornment: <SearchIcon fontSize="small" color="action" /> }} />
            <TextField select size="small" fullWidth label="点位类型" value={kind} onChange={event => setKind(event.target.value)}>
              <MenuItem value="all">全部点位</MenuItem><MenuItem value="chainage">桩号点</MenuItem><MenuItem value="structure">结构物</MenuItem>
            </TextField>
          </Stack>
          <List dense aria-label="资料点位列表" sx={{ mt: 1, maxHeight: 180, overflowY: 'auto' }}>
            {markers.map(marker => <ListItemButton key={marker.id} selected={marker.id === selectedId} onClick={() => setSelectedId(marker.id)} sx={{ borderRadius: 1 }}>
              <ListItemText primary={marker.name} secondary={`${marker.kind === 'structure' ? '结构物' : '桩号点'} · ${chainage(marker)} · ${marker.id}`} primaryTypographyProps={{ sx: { overflowWrap: 'anywhere' } }} secondaryTypographyProps={{ sx: { overflowWrap: 'anywhere' } }} />
            </ListItemButton>)}
          </List>
          {!markers.length && <Typography variant="body2" color="text.secondary" sx={{ pt: 1 }}>没有符合条件的资料点位。</Typography>}
          <Divider sx={{ my: 1.25 }} />
          {selected ? <Stack spacing={.75} data-testid="route-marker-detail" sx={{ overflowWrap: 'anywhere' }}>
            <Typography variant="subtitle2">点位详情</Typography>
            <Typography variant="body2">来源原名：{selected.name}</Typography>
            <Typography variant="body2">桩号：{chainage(selected)}</Typography>
            <Typography variant="body2">相对资料参考点：东向 {metres(selected.point[0])} m，北向 {metres(selected.point[1])} m。</Typography>
          </Stack> : <Typography variant="body2" color="text.secondary">点击线路标记或列表点位，查看来源名称、桩号与定位。</Typography>}
          </AccordionDetails>
        </Accordion>
      </Stack>
      <Box sx={{ gridColumn: '1 / -1', minWidth: 0 }}>
        {catalogReady ? <RouteTaskPanel catalog={data} selectedMarkerId={selectedId} onSelect={setSelectedId} overview={overview} loading={overviewLoading} error={validOverview?.error || ''} onRefresh={() => setOverviewAttempt(value => value + 1)} asOf={asOf} factCutoff={factCutoff} onDatesChange={(field, value) => field === 'as_of' ? setAsOf(value) : setFactCutoff(value)} /> : <Alert severity="info">资料目录或资产摘要信息未取得，暂不能读取或登记任务定位；来源线路仍可查看。</Alert>}
      </Box>
    </Box>}
  </Box>
}
