/** ProjectConfigPage — 项目主数据配置：工程结构定义在这里，数据资产只读取和分析。 */
import React from 'react'
import { Box, Tab, Tabs } from '@mui/material'
import { useSearchParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import WorkpointPage from './WorkpointPage'
import ProjectManagePage from './ProjectManagePage'
import TemplateManagePage from './TemplateManagePage'

const ProjectConfigPage: React.FC = () => {
  const { currentProject } = useProject()
  const { isAdmin } = useAuth()
  const [searchParams, setSearchParams] = useSearchParams()
  const requested = searchParams.get('tab') || 'workpoints'
  const tab = isAdmin && ['projects', 'templates'].includes(requested) ? requested : 'workpoints'
  const setTab = (_: React.SyntheticEvent, next: string) => setSearchParams(next === 'workpoints' ? {} : { tab: next })

  return <Box>
    <PageHeader
      title="项目配置"
      subtitle={currentProject ? `${currentProject.name} — 定义工程结构、工程量清单与日报字段口径` : '定义工程结构、工程量清单与日报字段口径'}
    />
    <Tabs value={tab} onChange={setTab} sx={{ mb: 2, borderBottom: '1px solid #E2E8F0' }}>
      <Tab value="workpoints" label="分部分项与工程量" />
      {isAdmin && <Tab value="projects" label="项目信息与成员" />}
      {isAdmin && <Tab value="templates" label="日报字段模板" />}
    </Tabs>
    {tab === 'workpoints' && <WorkpointPage embedded />}
    {tab === 'projects' && isAdmin && <ProjectManagePage embedded />}
    {tab === 'templates' && isAdmin && <TemplateManagePage embedded />}
  </Box>
}

export default ProjectConfigPage
