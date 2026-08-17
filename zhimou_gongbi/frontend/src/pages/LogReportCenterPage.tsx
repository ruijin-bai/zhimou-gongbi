/** LogReportCenterPage — 施工记录从日报审核到周期报表的一站式入口。 */
import React from 'react'
import { Box, Tab, Tabs } from '@mui/material'
import { useSearchParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import { useProject } from '../store/ProjectContext'
import DailyLogListPage from './DailyLogListPage'
import ReportPage from './ReportPage'

const LogReportCenterPage: React.FC = () => {
  const { currentProject } = useProject()
  const [searchParams, setSearchParams] = useSearchParams()
  const tab = searchParams.get('tab') === 'reports' ? 'reports' : 'daily'
  const setTab = (_: React.SyntheticEvent, next: string) => setSearchParams(next === 'daily' ? {} : { tab: next })

  return <Box>
    <PageHeader
      title="日志与报表"
      subtitle={currentProject ? `${currentProject.name} — 现场日报经审核沉淀后自动汇总为周报、月报` : '施工日报、审核与周月报集中管理'}
    />
    <Tabs value={tab} onChange={setTab} sx={{ mb: 2, borderBottom: '1px solid #E2E8F0' }}>
      <Tab value="daily" label="施工日报" />
      <Tab value="reports" label="周报与月报" />
    </Tabs>
    {tab === 'daily' ? <DailyLogListPage embedded /> : <ReportPage embedded />}
  </Box>
}

export default LogReportCenterPage
