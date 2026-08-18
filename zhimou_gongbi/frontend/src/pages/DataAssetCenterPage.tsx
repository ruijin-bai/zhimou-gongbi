/** DataAssetCenterPage — 已审核信息资产的台账、进度与产值分析入口。 */
import React from 'react'
import { Box, Tab, Tabs } from '@mui/material'
import { useSearchParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import { useProject } from '../store/ProjectContext'
import DataAssetsPage from './DataAssetsPage'
import OutputValuePage from './OutputValuePage'
import ProductionCockpitPage from './ProductionCockpitPage'
import ExceptionBoardPage from './ExceptionBoardPage'

const DataAssetCenterPage: React.FC = () => {
  const { currentProject } = useProject()
  const [searchParams, setSearchParams] = useSearchParams()
  const requestedTab = searchParams.get('tab')
  const tab = requestedTab === 'progress-value' || requestedTab === 'plan-fulfillment' || requestedTab === 'exceptions' ? requestedTab : 'ledger'
  const setTab = (_: React.SyntheticEvent, next: string) => {
    const params = new URLSearchParams(searchParams)
    if (next === 'ledger') params.delete('tab')
    else params.set('tab', next)
    setSearchParams(params)
  }

  return <Box>
    <PageHeader
      title="数据资产"
      subtitle={currentProject ? `${currentProject.name} — 现场信息台账、工程量产值与计划兑现` : '现场信息台账、工程量产值与计划兑现'}
    />
    <Tabs value={tab} onChange={setTab} sx={{ mb: 2, borderBottom: '1px solid #E2E8F0' }}>
      <Tab value="ledger" label="数据总览与台账" />
      <Tab value="progress-value" label="进度与产值" />
      <Tab value="plan-fulfillment" label="计划兑现" />
      <Tab value="exceptions" label="异常处置" />
    </Tabs>
    {tab === 'ledger' ? <DataAssetsPage embedded /> : tab === 'progress-value' ? <OutputValuePage embedded /> : tab === 'plan-fulfillment' ? <ProductionCockpitPage /> : <ExceptionBoardPage />}
  </Box>
}

export default DataAssetCenterPage
