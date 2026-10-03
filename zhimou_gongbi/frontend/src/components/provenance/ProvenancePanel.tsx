/**
 * 来源清册面板 —— 「这些数据里有多少是真的」
 *
 * 为什么要把这件事摆到界面上：材料里最容易被问倒的一句话就是"你这些数据有多少是真的"。
 * 此前系统里没有这个数字，而库里既混着演示数据、又混着来源未知的历史数据。
 * 更危险的是**"不在演示清单里"经常被当成"就是真实的"** —— 这两件事完全不同。
 *
 * 这个面板只做一件诚实的事：把按来源性质的分布摆出来，并明确标注哪些计入真实成效。
 * 它不推断、不补齐、也不把"未知"说成"真实"。
 */
import React, { useEffect, useState } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Paper, Stack, Tooltip, Typography,
} from '@mui/material'
import { provenanceApi, type ProvenanceSummary } from '../../api/provenance'
import { useProject } from '../../store/ProjectContext'
import { SOURCE_KIND_COLORS, SOURCE_KIND_LABELS, SOURCE_KIND_HINTS } from '../../utils/constants'
import type { SourceKind } from '../../types'

const ORDER: SourceKind[] = ['real_capture', 'demo', 'synthetic', 'legacy_unknown']

const ProvenancePanel: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const [data, setData] = useState<ProvenanceSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = () => {
    setLoading(true)
    setError('')
    provenanceApi.summary(currentProject?.id)
      .then((res) => setData(res.data))
      .catch((e: unknown) => {
        const err = e as { response?: { data?: { message?: string } }; message?: string }
        setError(err?.response?.data?.message || err?.message || '来源清册加载失败')
        setData(null)
      })
      .finally(() => setLoading(false))
  }

  useEffect(load, [projectKey, currentProject?.id])

  if (loading) {
    return (
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, p: 3, color: '#5A6675' }}>
        <CircularProgress size={18} /> 正在统计来源分布…
      </Box>
    )
  }

  if (error) {
    return (
      <Alert severity="error" action={<Button color="inherit" size="small" onClick={load}>重试</Button>}>
        {error}
      </Alert>
    )
  }

  if (!data) return null

  const renderRow = (title: string, counts: Record<SourceKind, number>, total: number, real: number) => (
    <Box>
      <Stack direction="row" alignItems="baseline" spacing={1} sx={{ mb: 1 }}>
        <Typography sx={{ fontSize: 13, fontWeight: 700, color: '#1F2933' }}>{title}</Typography>
        <Typography sx={{ fontSize: 12, color: '#5A6675' }}>
          共 {total} 条 · 计入真实成效 <b style={{ color: '#2E7D5B' }}>{real}</b> 条
        </Typography>
      </Stack>
      <Box sx={{
        display: 'grid', gap: 1,
        gridTemplateColumns: { xs: 'repeat(2, 1fr)', sm: 'repeat(4, 1fr)' },
      }}>
        {ORDER.map((kind) => {
          const count = counts[kind] ?? 0
          const pct = total > 0 ? Math.round((count / total) * 1000) / 10 : 0
          return (
            <Tooltip key={kind} title={SOURCE_KIND_HINTS[kind]} arrow>
              <Box sx={{
                p: 1.25, borderRadius: 1.5, border: '1px solid #EDF1F5', bgcolor: '#F8FAFC',
              }}>
                <Typography sx={{ fontSize: 11, color: '#7B8794' }}>
                  {SOURCE_KIND_LABELS[kind]}
                </Typography>
                <Typography sx={{
                  fontSize: 18, fontWeight: 700, color: SOURCE_KIND_COLORS[kind],
                  fontVariantNumeric: 'tabular-nums', mt: 0.25,
                }}>
                  {count}
                </Typography>
                <Typography sx={{ fontSize: 11, color: '#9AA5B1' }}>{pct}%</Typography>
              </Box>
            </Tooltip>
          )
        })}
      </Box>
    </Box>
  )

  return (
    <Paper sx={{ p: 2.5, borderRadius: 2, boxShadow: '0 1px 3px rgba(16,24,40,0.06)' }}>
      <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: 1.5, flexWrap: 'wrap', rowGap: 0.5 }}>
        <Typography sx={{ fontSize: 15, fontWeight: 700, color: '#1F2933' }}>数据来源清册</Typography>
        <Chip
          size="small"
          label={data.scope === 'current_project' ? '当前项目' : '全部授权项目'}
          sx={{ height: 21, fontSize: 11.5, bgcolor: '#EAF2F9', color: '#1565A0' }}
        />
      </Stack>

      <Stack spacing={2.5}>
        {renderRow('日报', data.daily_logs, data.total.daily_logs, data.real_totals.daily_logs)}
        {renderRow('现场影像', data.site_images, data.total.site_images, data.real_totals.site_images)}
      </Stack>

      <Alert severity="info" sx={{ mt: 2, py: 0.4, bgcolor: '#F2F7FC', color: '#0F5A99' }}>
        <Stack spacing={0.25}>
          {data.caveats.map((item) => (
            <Typography key={item} sx={{ fontSize: 12 }}>· {item}</Typography>
          ))}
        </Stack>
      </Alert>
    </Paper>
  )
}

export default ProvenancePanel
