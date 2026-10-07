/** Each management workspace has one purpose; legacy URLs remain supported. */
import React from 'react'
import { Alert, Box, Tab, Tabs } from '@mui/material'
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
import ProgressInsight from '../../components/progress/ProgressInsight'
import EvidenceLibrary from '../../components/evidence/EvidenceLibrary'
import { useProject } from '../../store/ProjectContext'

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
  const [params, setParams] = useSearchParams()
  if (params.get('mode') === 'real' || ['from','task_id','import_id'].some(key => params.has(key))) return <><Box sx={{mb:1}}><button onClick={() => setParams({mode:'demo'})}>返回模拟进度洞察</button></Box><ProductionCockpitPage /></>
  return <ProgressInsight onReal={() => setParams({mode:'real'})}/>
}
export const ProjectControlPlanP6: React.FC = () => {
  const [params] = useSearchParams()
  const { currentProject, projectKey } = useProject()
  const requestedProject = params.get('project_id')
  if (requestedProject && requestedProject !== currentProject?.id) return <Box><ReturnToContext/><Alert severity="warning">来源计划属于另一项目，请先切回对应项目；未读取当前项目的替代计划。</Alert></Box>
  return <P6AlignmentPage key={projectKey}/>
}
export const ProjectControlLedger: React.FC = () => {
  const [params, setParams] = useSearchParams()
  const { user } = useAuth()
  const view = ['tasks', 'effects', 'methods'].includes(params.get('view') || '') ? params.get('view')! : 'records'
  const effectsOnly = user?.role === 'technician'
  if (params.get('mode') !== 'real' && !['view','from','task_id','workpoint_id'].some(key => params.has(key))) return <EvidenceLibrary onReal={() => setParams({mode:'real'})}/>
  return <ProjectControlShell active="/project-control/ledger" headerOverride={view === 'effects' ? ['使用效果与复用', '记录实际使用与配置实施，独立核对完整队列；复制模板后需在目标项目重新落实'] : view === 'methods' ? ['方法对照', '用同一冻结样本核对三方法结果，逐条查看差异、失败与精确引用'] : undefined}>
    <ReturnToContext />
    <Tabs value={view} variant="scrollable" scrollButtons="auto" allowScrollButtonsMobile onChange={(_, value) => { const next = new URLSearchParams(params); next.set('view', value); setParams(next) }} sx={{ mb: 2, borderBottom: '1px solid #E2E8F0', '& .MuiTab-root': { minWidth: { xs: 0, sm: 90 }, px: { xs: .75, sm: 2 }, fontSize: { xs: 12, sm: 14 } } }}>
      {!effectsOnly && <Tab value="records" label="已审核施工记录" />}{!effectsOnly && <Tab value="tasks" label="施工任务核对" />}
      <Tab value="effects" label="使用效果与复用" />
      <Tab value="methods" label="方法对照" />
    </Tabs>
    {view === 'methods' ? <MethodComparisonPanel /> : view === 'effects' ? <EffectStudiesPanel /> : view === 'tasks' ? <TaskCenterPanel /> : <DataAssetsPage embedded />}
  </ProjectControlShell>
}
export const ProjectControlWarnings: React.FC = () => <WarningDeskPage />
export const ProjectControlReports: React.FC = () => <ProjectControlShell active="/project-control/reports"><ReportPage embedded /></ProjectControlShell>
