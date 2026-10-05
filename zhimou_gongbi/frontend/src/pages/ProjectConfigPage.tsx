/** ProjectConfigPage — 将项目配置按实际办理任务组织。 */
import React from 'react'
import { Box, Button, Paper, Typography } from '@mui/material'
import { useSearchParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import { useUIContext } from '../store/UIContext'
import WorkpointPage from './WorkpointPage'
import ProjectManagePage from './ProjectManagePage'
import TemplateManagePage from './TemplateManagePage'
import DictionaryPanel from '../components/project/DictionaryPanel'
import SourceMappingsPanel from '../components/project/SourceMappingsPanel'
import HistoricalImportPanel from '../components/project/HistoricalImportPanel'
import AIBudgetPanel from '../components/project/AIBudgetPanel'
import ScanPolicyPanel from '../components/project/ScanPolicyPanel'

const TASKS = [
  { value: 'workpoints', title: '工程结构与清单', hint: '定义部位、清单量与单价' },
  { value: 'projects', title: '项目信息与成员', hint: '维护项目与人员归属' },
  { value: 'templates', title: '日报字段模板', hint: '定义填报字段与汇总口径' },
  { value: 'dictionaries', title: '数据字典', hint: '维护项目分类词表' },
  { value: 'sources', title: '来源关联', hint: '核对外部编号与修订历史' },
  { value: 'history', title: '历史产值与期初', hint: '原表预览、映射与对账' },
  { value: 'ai-budget', title: 'AI日额度', hint: '按项目控制调用与预留' },
  { value: 'scans', title: '异常扫描与通知', hint: '维护计划依据与扫描运行' },
]
const ProjectConfigPage: React.FC = () => {
  const { currentProject } = useProject()
  const { isAdmin, user } = useAuth()
  const { requestNavigation } = useUIContext()
  const [searchParams, setSearchParams] = useSearchParams()
  const requested = searchParams.get('tab') || 'workpoints'
  const tasks = TASKS.filter(task => isAdmin || ['workpoints', 'sources'].includes(task.value) || task.value === 'history' && user?.role === 'manager'
    || ['ai-budget', 'scans'].includes(task.value) && ['manager','project_manager'].includes(user?.role||''))
  const tab = tasks.some(task => task.value === requested) ? requested : 'workpoints'
  const changeTask = (next: string) => requestNavigation(() => { const params = new URLSearchParams(searchParams); params.set('tab', next); setSearchParams(params) })
  return <Box>
    <PageHeader title="项目配置" subtitle={currentProject ? `${currentProject.name} · 维护工程结构、填报口径与来源身份` : '维护工程结构、填报口径与来源身份'} />
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: '208px minmax(0, 1fr)' }, gap: 2, alignItems: 'start' }}>
      <Paper variant="outlined" component="nav" aria-label="项目配置任务" sx={{ p: 1, display: 'flex', flexDirection: { xs: 'row', md: 'column' }, overflowX: 'auto', gap: 0.5 }}>
        {tasks.map(task => <Button key={task.value} onClick={() => changeTask(task.value)} variant={tab === task.value ? 'contained' : 'text'} aria-current={tab === task.value ? 'page' : undefined} sx={{ justifyContent: 'flex-start', textAlign: 'left', flexShrink: 0, py: 1.25, px: 1.5 }}><Box component="span"><Typography component="span" variant="body2" fontWeight={700} sx={{ display: 'block' }}>{task.title}</Typography><Typography component="span" variant="caption" sx={{ display: { xs: 'none', md: 'block' }, mt: 0.25, opacity: 0.8 }}>{task.hint}</Typography></Box></Button>)}
      </Paper>
      <Box sx={{ minWidth: 0 }}>
        {tab === 'workpoints' && <WorkpointPage embedded />}
        {tab === 'projects' && isAdmin && <ProjectManagePage embedded />}
        {tab === 'templates' && isAdmin && <TemplateManagePage embedded />}
        {tab === 'dictionaries' && isAdmin && <DictionaryPanel />}
        {tab === 'sources' && <SourceMappingsPanel />}
        {tab === 'history' && <HistoricalImportPanel />}
        {tab === 'ai-budget' && <AIBudgetPanel />}
        {tab === 'scans' && <ScanPolicyPanel />}
      </Box>
    </Box>
  </Box>
}
export default ProjectConfigPage
