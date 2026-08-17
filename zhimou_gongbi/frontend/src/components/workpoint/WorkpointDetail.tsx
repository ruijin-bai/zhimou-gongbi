/** WorkpointDetail — 右侧节点详情四分区（基本信息 / 进度产值 / 下挂日报 / 下挂影像） */
import React, { useState, useEffect } from 'react'
import {
  Box, Card, CardContent, Typography, Chip, LinearProgress, Grid, List, ListItemButton, ListItemText,
  ListItemIcon, IconButton, Button, Select, MenuItem, FormControl, InputLabel, Collapse, Divider, CircularProgress,
} from '@mui/material'
import DescriptionIcon from '@mui/icons-material/Description'
import AssessmentIcon from '@mui/icons-material/Assessment'
import TimelineIcon from '@mui/icons-material/Timeline'
import ImageIcon from '@mui/icons-material/Image'
import OpenInNewIcon from '@mui/icons-material/OpenInNew'
import AutoFixHighIcon from '@mui/icons-material/AutoFixHigh'
import type { Workpoint, WorkpointStatus, DailyLog, SiteImage } from '../../types'
import { NODE_TYPE_LABELS, STATUS_LABELS } from '../../types'
import { workpointsApi } from '../../api/workpoints'
import { dailyLogsApi } from '../../api/dailyLogs'
import { imagesApi } from '../../api/images'
import AuthImage from '../image/AuthImage'

interface Props {
  node: Workpoint | null
  projectName?: string
  /** 节点被本组件更新后回调（用于同步左侧树） */
  onNodeUpdated?: (updated: Workpoint) => void
}

const fmtMoney = (v: number | null) =>
  v == null ? '—' : `¥ ${new Intl.NumberFormat('zh-CN').format(v)}`
const fmtNum = (v: number | null, u?: string | null) =>
  v == null ? '—' : `${new Intl.NumberFormat('zh-CN').format(v)}${u ? ` ${u}` : ''}`
const STATUS_COLOR: Record<WorkpointStatus, string> = {
  active: '#2E7D5B',
  completed: '#5A6675',
  suspended: '#E0A100',
}

const SectionCard: React.FC<{ title: string; icon: React.ReactNode; action?: React.ReactNode; children: React.ReactNode }> = ({
  title, icon, action, children,
}) => (
  <Card sx={{ mb: 2, boxShadow: '0 1px 3px rgba(31,41,51,0.08)' }}>
    <CardContent>
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1.5 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, color: '#1F2933' }}>
          <Box sx={{ color: '#1565A0', display: 'flex' }}>{icon}</Box>
          <Typography variant="subtitle1" sx={{ fontWeight: 600, color: '#1F2933' }}>{title}</Typography>
        </Box>
        {action}
      </Box>
      {children}
    </CardContent>
  </Card>
)

const WorkpointDetail: React.FC<Props> = ({ node, projectName, onNodeUpdated }) => {
  const [status, setStatus] = useState<WorkpointStatus>('active')
  const [logs, setLogs] = useState<DailyLog[]>([])
  const [images, setImages] = useState<SiteImage[]>([])
  const [loading, setLoading] = useState(false)
  const [expandedLog, setExpandedLog] = useState<string | null>(null)
  const [rolling, setRolling] = useState(false)

  useEffect(() => {
    if (node) setStatus(node.status)
  }, [node])

  useEffect(() => {
    if (!node) {
      setLogs([])
      setImages([])
      return
    }
    setLoading(true)
    setExpandedLog(null)
    dailyLogsApi
      .list({ workpoint_id: node.id, page_size: 50 })
      .then((r) => setLogs(r.data?.items || []))
      .catch(() => setLogs([]))
    imagesApi
      .list({ workpoint_id: node.id, page_size: 50 })
      .then((r) => setImages(r.data?.items || []))
      .catch(() => setImages([]))
      .finally(() => setLoading(false))
  }, [node?.id])

  if (!node) {
    return (
      <Card sx={{ height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <CardContent>
          <Typography sx={{ color: '#90A0B0' }}>从左侧树选择一个分部分项查看详情</Typography>
        </CardContent>
      </Card>
    )
  }

  const handleStatusChange = async (e: { target: { value: unknown } }) => {
    const v = e.target.value as WorkpointStatus
    setStatus(v)
    try {
      const res = await workpointsApi.update(node.id, { status: v })
      onNodeUpdated?.(res.data)
    } catch {
      /* 失败时保留本地选择，下次选中节点会重置 */
    }
  }

  const handleRollup = async () => {
    setRolling(true)
    try {
      const res = await workpointsApi.rollupProgress(node.id)
      onNodeUpdated?.(res.data)
    } catch {
      /* 非阻断 */
    } finally {
      setRolling(false)
    }
  }

  const progress = node.progress_percent ?? 0

  return (
    <Box>
      {/* 基本信息 */}
      <SectionCard
        title="基本信息"
        icon={<DescriptionIcon />}
        action={
          <FormControl size="small" sx={{ minWidth: 110 }}>
            <InputLabel>状态</InputLabel>
            <Select value={status} label="状态" onChange={handleStatusChange as any}>
              <MenuItem value="active">在建</MenuItem>
              <MenuItem value="completed">完工</MenuItem>
              <MenuItem value="suspended">暂停</MenuItem>
            </Select>
          </FormControl>
        }
      >
        <Grid container spacing={1.5}>
          <Grid item xs={12} sm={6}>
            <Field label="名称" value={node.name} />
          </Grid>
          <Grid item xs={12} sm={6}>
            <Field
              label="层级"
              value={`${NODE_TYPE_LABELS[node.node_type]}（第 ${node.hierarchy_level} 级）`}
            />
          </Grid>
          <Grid item xs={12} sm={6}>
            <Field
              label="状态"
              value={<Chip label={STATUS_LABELS[status]} size="small" sx={{ bgcolor: `${STATUS_COLOR[status]}20`, color: STATUS_COLOR[status] }} />}
            />
          </Grid>
          <Grid item xs={12} sm={6}>
            <Field label="归属项目" value={projectName || (node.project_id ? node.project_id.slice(0, 8) : '—')} />
          </Grid>
          <Grid item xs={12} sm={6}>
            <Field label="开工日期" value={node.start_date || '—'} />
          </Grid>
          <Grid item xs={12} sm={6}>
            <Field label="计划完工" value={node.planned_end_date || '—'} />
          </Grid>
          <Grid item xs={12}>
            <Field label="描述" value={node.description || '—'} />
          </Grid>
        </Grid>
      </SectionCard>

      {/* 进度产值 */}
      <SectionCard
        title="进度产值"
        icon={<TimelineIcon />}
        action={
          <Button size="small" variant="outlined" startIcon={<AutoFixHighIcon />} disabled={rolling} onClick={handleRollup}>
            {rolling ? '折算中…' : '自动折算'}
          </Button>
        }
      >
        <Box sx={{ mb: 1 }}>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.5 }}>
            <Typography variant="body2" sx={{ color: '#5A6675' }}>形象进度</Typography>
            <Typography variant="body2" sx={{ color: '#1F2933', fontWeight: 600 }}>{progress}%</Typography>
          </Box>
          <LinearProgress variant="determinate" value={progress} sx={{ height: 8, borderRadius: 4, '& .MuiLinearProgress-bar': { bgcolor: '#2E7D5B' }, bgcolor: '#E2E8F0' }} />
        </Box>
        <Grid container spacing={1.5}>
          <Grid item xs={6} sm={4}>
            <Field label="工程量" value={fmtNum(node.quantity_value, node.quantity_unit)} />
          </Grid>
          <Grid item xs={6} sm={4}>
            <Field label="产值" value={fmtMoney(node.output_value)} />
          </Grid>
          <Grid item xs={12} sm={4}>
            <Field label="分部分项编码" value={node.code || '—'} />
          </Grid>
        </Grid>
      </SectionCard>

      {/* 下挂日报 */}
      <SectionCard title="下挂日报" icon={<AssessmentIcon />}>
        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', py: 2 }}><CircularProgress size={22} /></Box>
        ) : logs.length === 0 ? (
          <Typography variant="body2" sx={{ color: '#90A0B0' }}>该节点暂无下挂日报</Typography>
        ) : (
          <List dense disablePadding>
            {logs.map((log) => (
              <React.Fragment key={log.id}>
                <ListItemButton onClick={() => setExpandedLog(expandedLog === log.id ? null : log.id)}>
                  <ListItemText
                    primary={`${log.date}　${log.construction_part || '（未填部位）'}`}
                    secondary={log.completion || log.process || ''}
                    primaryTypographyProps={{ fontSize: 13, color: '#1F2933' }}
                    secondaryTypographyProps={{ fontSize: 12, color: '#5A6675', noWrap: true }}
                  />
                  <IconButton size="small" sx={{ color: '#1565A0' }} title="打开">
                    <OpenInNewIcon fontSize="small" />
                  </IconButton>
                </ListItemButton>
                <Collapse in={expandedLog === log.id} timeout="auto" unmountOnExit>
                  <Box sx={{ px: 2, pb: 2, pt: 0.5, bgcolor: '#F5F7FA', borderRadius: 1, fontSize: 13, color: '#5A6675', lineHeight: 1.8 }}>
                    <div><b>工序：</b>{log.process || '—'}</div>
                    <div><b>人员：</b>{log.personnel || '—'}</div>
                    <div><b>机械：</b>{log.machinery || '—'}</div>
                    <div><b>材料：</b>{log.materials || '—'}</div>
                    <div><b>完成情况：</b>{log.completion || '—'}</div>
                    {log.issues && <div><b>问题：</b>{log.issues}</div>}
                  </Box>
                </Collapse>
              </React.Fragment>
            ))}
          </List>
        )}
      </SectionCard>

      {/* 下挂影像 */}
      <SectionCard title="下挂影像" icon={<ImageIcon />}>
        {loading ? (
          <Box sx={{ display: 'flex', justifyContent: 'center', py: 2 }}><CircularProgress size={22} /></Box>
        ) : images.length === 0 ? (
          <Typography variant="body2" sx={{ color: '#90A0B0' }}>该节点暂无下挂影像</Typography>
        ) : (
          <Grid container spacing={1}>
            {images.map((img) => (
              <Grid item xs={4} sm={3} md={2} key={img.id}>
                <AuthImage
                  imageId={img.id}
                  kind="thumbnail"
                  alt={img.original_filename || '影像'}
                  style={{
                    width: '100%', aspectRatio: '1 / 1', objectFit: 'cover',
                    borderRadius: 4, border: '1px solid #E2E8F0', background: '#F5F7FA',
                  }}
                />
              </Grid>
            ))}
          </Grid>
        )}
      </SectionCard>
    </Box>
  )
}

const Field: React.FC<{ label: string; value: React.ReactNode }> = ({ label, value }) => (
  <Box>
    <Typography variant="caption" sx={{ color: '#90A0B0' }}>{label}</Typography>
    <Box sx={{ color: '#1F2933', fontSize: 14, mt: 0.25 }}>
      {typeof value === 'string' ? <span>{value}</span> : value}
    </Box>
  </Box>
)

export default WorkpointDetail
