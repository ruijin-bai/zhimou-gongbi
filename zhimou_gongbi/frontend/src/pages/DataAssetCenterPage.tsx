/** DataAssetCenterPage — 已审核信息资产的台账、进度与产值分析入口。 */
import React from 'react'
import { Box, Tab, Tabs } from '@mui/material'
import { useSearchParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import { useProject } from '../store/ProjectContext'
import DataAssetsPage from './DataAssetsPage'
import OutputValuePage from './OutputValuePage'

const DataAssetCenterPage: React.FC = () => {
  const { currentProject } = useProject()
  const [searchParams, setSearchParams] = useSearchParams()
  const tab = searchParams.get('tab') === 'progress-value' ? 'progress-value' : 'ledger'
  const setTab = (_: React.SyntheticEvent, next: string) => setSearchParams(next === 'ledger' ? {} : { tab: next })

  return <Box>
    <PageHeader
      title="数据资产"
      subtitle={currentProject ? `${currentProject.name} — 已审核现场信息的可追溯台账、进度与产值分析` : '已审核现场信息的可追溯台账、进度与产值分析'}
    />
    <Tabs value={tab} onChange={setTab} sx={{ mb: 2, borderBottom: '1px solid #E2E8F0' }}>
      <Tab value="ledger" label="数据总览与台账" />
      <Tab value="progress-value" label="进度与产值" />
    </Tabs>
    {tab === 'ledger' ? <DataAssetsPage embedded /> : <OutputValuePage embedded />}
  </Box>
}

export default DataAssetCenterPage
