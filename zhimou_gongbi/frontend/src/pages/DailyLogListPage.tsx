/** DailyLogListPage — 日报列表/复核 */
import React, { useState, useEffect, useCallback } from 'react'
import { Box, Button } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import { useSearchParams, useNavigate } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import DailyLogTable from '../components/dailyLog/DailyLogTable'
import { dailyLogsApi } from '../api/dailyLogs'
import { useProject } from '../store/ProjectContext'
import type { DailyLog } from '../types'

const DailyLogListPage: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const { currentProject, projectKey } = useProject()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [logs, setLogs] = useState<DailyLog[]>([])
  const [statusFilter, setStatusFilter] = useState(searchParams.get('status') || '')

  const loadLogs = useCallback(async () => {
    const res = await dailyLogsApi.list({ status: statusFilter || undefined, project_id: currentProject?.id, page_size: 50 })
    setLogs(res.data?.items || [])
  }, [statusFilter, currentProject?.id])

  useEffect(() => { loadLogs() }, [loadLogs, projectKey])

  return (
    <Box>
      {!embedded && <PageHeader
        title="日报管理"
        subtitle={currentProject ? `${currentProject.name} — 施工日报列表与复核` : '施工日报列表与复核'}
        action={<Button variant="contained" startIcon={<AddIcon />} onClick={() => navigate('/daily-logs/new')}>新建日报</Button>}
      />}
      {embedded && <Box sx={{ display: 'flex', justifyContent: 'flex-end', mb: 2 }}>
        <Button variant="contained" startIcon={<AddIcon />} onClick={() => navigate('/daily-logs/new')}>新建日报</Button>
      </Box>}
      <DailyLogTable logs={logs} statusFilter={statusFilter} onStatusChange={setStatusFilter} />
    </Box>
  )
}

export default DailyLogListPage
