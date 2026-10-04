/** DailyLogEditPage — 日报编辑器页面 */
import ReturnToContext from '../components/common/ReturnToContext'
import React, { useState, useEffect, useRef } from 'react'
import { Alert, Box, Button, CircularProgress } from '@mui/material'
import { useParams, useNavigate, useSearchParams } from 'react-router-dom'
import { useProject } from '../store/ProjectContext'
import DailyLogWorkbench from '../components/dailyLog/DailyLogWorkbench'
import { dailyLogsApi } from '../api/dailyLogs'
import type { DailyLogDetail } from '../types'

const DailyLogEditPage: React.FC = () => {
  const { id } = useParams<{ id: string }>()
  const { currentProject } = useProject()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const publishedRevision = params.get('source_revision') || ''
  const sourceEntry = params.get('source_entry_id') || ''
  const sourceLogVersion = params.get('source_log_version') || params.get('report_source_log_version') || ''
  const sourceVersionLabel = params.has('report_source_log_version') ? '报告' : '核查'
  const request = useRef(0)
  const [log, setLog] = useState<DailyLogDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadLog = async (refresh = false) => {
    if (!id) return
    const token = ++request.current
    if (!refresh) { setLog(null); setLoading(true) }
    setError('')
    try {
      const res = await dailyLogsApi.getDetail(id)
      if (token === request.current) setLog(res.data)
    } catch {
      if (token === request.current) setError(refresh ? '未能刷新最新日报，请重试。当前显示的是上次已加载的记录。' : '日报加载失败，记录可能不存在或当前账号无权查看。')
    } finally {
      if (token === request.current) setLoading(false)
    }
  }

  useEffect(() => { void loadLog(); return () => { request.current += 1 } }, [id, sourceLogVersion])

  if (loading) {
    return <Box sx={{ display: 'flex', justifyContent: 'center', py: 10 }}><CircularProgress /></Box>
  }

  if (!log) {
    return <Box><ReturnToContext /><Alert severity="error" action={<Button onClick={() => loadLog(!!log)}>重试</Button>}>{error || '日报不存在'}</Alert><Button sx={{ mt: 1 }} onClick={() => navigate('/daily-logs')}>返回施工日报</Button></Box>
  }

  if (log.project_id && log.project_id !== currentProject?.id) return <Alert severity="warning" action={<Button onClick={() => navigate('/daily-logs')}>返回本项目日报</Button>}>该记录属于其它项目，请切回对应项目查看。</Alert>

  return (
    <Box>
      <ReturnToContext />
      {sourceLogVersion && <Alert data-testid="evidence-source-version" severity={String(log.version) === sourceLogVersion ? 'info' : 'warning'} sx={{ mb: 2 }}>正在回查{sourceVersionLabel === '报告' ? '报告' : '证据核查'}引用的日报。{sourceVersionLabel}时保存版本 {sourceLogVersion}；当前保存版本 {log.version ?? '未记录'}。{String(log.version) === sourceLogVersion ? `请返回${sourceVersionLabel}记录核对固定引用值；当前正文不替代${sourceVersionLabel}时保存的来源快照。` : `版本不同，当前正文与绑定影像不能当作${sourceVersionLabel}时的原记录。`}</Alert>}
      {sourceEntry && <Alert severity={publishedRevision && String(log.revision_number) !== publishedRevision ? 'warning' : 'info'} sx={{ mb: 2 }}>正在回查发布账本的来源日报。发布修订 {publishedRevision || '未记录'}；当前修订 {log.revision_number ?? '未记录'}。{publishedRevision && String(log.revision_number) !== publishedRevision ? '修订不同，当前正文与绑定影像不能当作发布时的原件。' : '请与来源账本的冻结影像引用核对；当前记录不替代历史发布快照。'}</Alert>}
      {error && <Alert severity="warning" action={<Button onClick={() => loadLog(true)}>重试刷新</Button>} sx={{ mb: 2 }}>{error}</Alert>}
      <DailyLogWorkbench log={log} onSaved={() => loadLog(true)} onStatusChange={async updated => {
        // 状态受理回执先锁定只读；详情刷新失败不能重新显示为可编辑草稿。
        if (updated && updated.id === id && updated.project_id === currentProject?.id && updated.status === 'pending_review') {
          setLog(current => current?.id === updated.id ? { ...current, status: updated.status } : current)
        }
        await loadLog(true)
      }} />
    </Box>
  )
}

export default DailyLogEditPage
