/** Each management workspace has one purpose; legacy URLs remain supported. */
import React from 'react'
import { Box, Tab, Tabs } from '@mui/material'
import { useSearchParams } from 'react-router-dom'
import PageHeader from '../../components/common/PageHeader'
import DataAssetsPage from '../DataAssetsPage'
import OutputValuePage from '../OutputValuePage'
import ProductionCockpitPage from '../ProductionCockpitPage'
import P6AlignmentPage from '../P6AlignmentPage'
import ReportPage from '../ReportPage'
import WarningDeskPage from '../WarningDeskPage'
import TaskCenterPanel from '../../components/ledger/TaskCenterPanel'
import EffectStudiesPanel from '../../components/effects/EffectStudiesPanel'
import MethodComparisonPanel from '../../components/effects/MethodComparisonPanel'
import ReturnToContext from '../../components/common/ReturnToContext'
import { useAuth } from '../../hooks/useAuth'
import PhysicalProgressPanel from '../../components/ledger/PhysicalProgressPanel'
import { useUIContext } from '../../store/UIContext'

const HEADERS: Record<string, [string, string]> = {
  '/project-control/progress-value': ['产值对账', '金额对账与已批准记录；产值占比不代表实体工程进度'],
  '/project-control/ledger': ['施工台账', '按分项查询施工记录，回查日报与现场证据'],
  '/project-control/reports': ['报告交付', '选定周期与范围，核对正文、版本和来源后下载交付'],
}
export const ProjectControlShell: React.FC<{ active: string; children: React.ReactNode; headerOverride?: [string, string] }> = ({ active, children, headerOverride }) => {
  const header = headerOverride || HEADERS[active]
  return <Box>{header && <PageHeader title={header[0]} subtitle={header[1]} />}{children}</Box>
}
export const ProjectControlProgressValue: React.FC = () => <OutputValuePage />
export const ProjectControlPlan: React.FC = () => {
  const [params, setParams] = useSearchParams(); const { requestNavigation } = useUIContext()
  const { user } = useAuth()
  const view = params.get('view') === 'physical' ? 'physical' : 'weekly'
  if (['viewer', 'technician', 'documenter'].includes(user?.role || '')) return <Box><ReturnToContext /><PhysicalProgressPanel /></Box>
  return <Box><Tabs value={view} onChange={(_, next) => requestNavigation(() => { const value = new URLSearchParams(params); value.set('view', next); setParams(value) })} sx={{ mb: 2 }}>
    <Tab value="weekly" label="周计划兑现" /><Tab value="physical" label="物理进度" /></Tabs>
    {view === 'physical' ? <PhysicalProgressPanel /> : <ProductionCockpitPage />}</Box>
}
export const ProjectControlPlanP6: React.FC = () => <P6AlignmentPage />
export const ProjectControlLedger: React.FC = () => {
  const [params, setParams] = useSearchParams()
  const { user } = useAuth()
  const requested = ['tasks', 'effects', 'methods'].includes(params.get('view') || '') ? params.get('view')! : 'records'
  const viewer = user?.role === 'viewer'
  const view = viewer || user?.role === 'technician' && requested === 'records' ? 'tasks' : requested
  const effectsOnly = user?.role === 'technician' && view !== 'tasks'
  return <ProjectControlShell active="/project-control/ledger" headerOverride={view === 'effects' ? ['使用效果与复用', '记录实际使用与配置实施，独立核对完整队列；复制模板后需在目标项目重新落实'] : view === 'methods' ? ['方法对照', '用同一冻结样本核对三方法结果，逐条查看差异、失败与精确引用'] : undefined}>
    <ReturnToContext />
    <Tabs value={view} variant="scrollable" scrollButtons="auto" allowScrollButtonsMobile onChange={(_, value) => { const next = new URLSearchParams(params); next.set('view', value); setParams(next) }} sx={{ mb: 2, borderBottom: '1px solid #E2E8F0', '& .MuiTab-root': { minWidth: { xs: 0, sm: 90 }, px: { xs: .75, sm: 2 }, fontSize: { xs: 12, sm: 14 } } }}>
      {!effectsOnly && !viewer && <Tab value="records" label="已审核施工记录" />}{!effectsOnly && <Tab value="tasks" label="施工任务核对" />}
      {!viewer && <Tab value="effects" label="使用效果与复用" />}
      {!viewer && <Tab value="methods" label="方法对照" />}
    </Tabs>
    {view === 'methods' ? <MethodComparisonPanel /> : view === 'effects' ? <EffectStudiesPanel /> : view === 'tasks' ? <TaskCenterPanel /> : <DataAssetsPage embedded />}
  </ProjectControlShell>
}
export const ProjectControlWarnings: React.FC = () => <WarningDeskPage />
export const ProjectControlReports: React.FC = () => <ProjectControlShell active="/project-control/reports"><ReturnToContext /><ReportPage embedded /></ProjectControlShell>
