/** DailyLogEditPage — 日报编辑器页面 */
import React, { useState, useEffect } from 'react'
import { Box, CircularProgress, Typography } from '@mui/material'
import { useParams, useNavigate } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import DailyLogEditor from '../components/dailyLog/DailyLogEditor'
import { dailyLogsApi } from '../api/dailyLogs'
import type { DailyLogDetail } from '../types'

const DailyLogEditPage: React.FC = () => {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const [log, setLog] = useState<DailyLogDetail | null>(null)
  const [loading, setLoading] = useState(true)

  const loadLog = async () => {
    if (!id) return
    setLoading(true)
    try {
      const res = await dailyLogsApi.getDetail(id)
      setLog(res.data)
    } catch (err: any) {
      console.error('加载日报失败:', err)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { loadLog() }, [id])

  if (loading) {
    return <Box sx={{ display: 'flex', justifyContent: 'center', py: 10 }}><CircularProgress /></Box>
  }

  if (!log) {
    return <Typography sx={{ color: '#5A6675' }}>日报不存在</Typography>
  }

  return (
    <Box>
      <PageHeader title="日报编辑" breadcrumbs={[{ label: '日报管理', href: '/daily-logs' }, { label: '编辑' }]} />
      <DailyLogEditor log={log} onSaved={loadLog} onStatusChange={loadLog} />
    </Box>
  )
}

export default DailyLogEditPage
