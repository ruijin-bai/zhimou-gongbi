/** DailyLogCreatePage — 先确定日期和分部分项，再进入对应模板的动态日报表单。 */
import React, { useEffect, useState } from 'react'
import { Autocomplete, Box, Button, Paper, TextField, Typography } from '@mui/material'
import SaveIcon from '@mui/icons-material/Save'
import { useNavigate } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import { useProject } from '../store/ProjectContext'
import { workpointsApi } from '../api/workpoints'
import { dailyLogsApi } from '../api/dailyLogs'
import type { Workpoint } from '../types'
import { useToastError } from '../hooks/useToastError'

const DailyLogCreatePage: React.FC = () => {
  const navigate = useNavigate()
  const { currentProject } = useProject()
  const toastError = useToastError()
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [workpointId, setWorkpointId] = useState('')
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10))
  const [saving, setSaving] = useState(false)
  const parentIds = new Set(workpoints.map((item) => item.parent_id).filter(Boolean))
  const reportableWorkpoints = workpoints.filter((item) => !parentIds.has(item.id))
  const selectedWorkpoint = reportableWorkpoints.find((item) => item.id === workpointId) || null

  useEffect(() => {
    if (!currentProject?.id) return
    workpointsApi.list(undefined, currentProject.id).then((res) => setWorkpoints(res.data || [])).catch(() => setWorkpoints([]))
  }, [currentProject?.id])

  const create = async () => {
    if (!workpointId) return
    setSaving(true)
    try {
      const res = await dailyLogsApi.create({ date, workpoint_id: workpointId })
      navigate(`/daily-logs/${res.data.id}`, { replace: true })
    } catch (err) {
      toastError(err, '创建日报失败')
    } finally {
      setSaving(false)
    }
  }

  return <Box>
    <PageHeader title="新建日报" breadcrumbs={[{ label: '日志与报表', href: '/records' }, { label: '新建' }]} />
    <Paper sx={{ maxWidth: 600, p: 3, bgcolor: '#FFFFFF' }}>
      <Typography variant="body2" sx={{ color: '#5A6675', mb: 2 }}>
        选择日期和分部分项后，系统会加载该项目当前生效的字段模板；后续模板调整不会影响本次日报。
      </Typography>
      <Autocomplete
        options={reportableWorkpoints}
        value={selectedWorkpoint}
        onChange={(_, value) => setWorkpointId(value?.id || '')}
        getOptionLabel={(wp) => `${wp.name}${wp.code ? `（${wp.code}）` : ''}`}
        isOptionEqualToValue={(option, value) => option.id === value.id}
        renderInput={(params) => <TextField {...params} label="填报分项" placeholder="输入名称或清单编码搜索" />}
        sx={{ mb: 2 }}
      />
      <Typography variant="caption" sx={{ color: '#5A6675', display: 'block', mt: -1, mb: 2 }}>
        仅显示可直接填报的末级节点，共 {reportableWorkpoints.length} 项；单位工程和分部工程用于汇总查看。
      </Typography>
      <TextField fullWidth label="日报日期" type="date" value={date} onChange={(e) => setDate(e.target.value)} InputLabelProps={{ shrink: true }} sx={{ mb: 3 }} />
      <Button variant="contained" startIcon={<SaveIcon />} disabled={!workpointId || saving} onClick={create}>
        {saving ? '创建中...' : '创建并填写'}
      </Button>
    </Paper>
  </Box>
}

export default DailyLogCreatePage
