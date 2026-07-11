/** RecognitionPage — 影像识别工作台 */
import React, { useState, useEffect } from 'react'
import { Box } from '@mui/material'
import PageHeader from '../components/common/PageHeader'
import RecognitionWorkbench from '../components/recognition/RecognitionWorkbench'
import { workpointsApi } from '../api/workpoints'
import { useProject } from '../store/ProjectContext'
import type { Workpoint } from '../types'
import { FormControl, InputLabel, Select, MenuItem } from '@mui/material'

const RecognitionPage: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [workpointId, setWorkpointId] = useState<string>('')

  useEffect(() => {
    workpointsApi.list(undefined, currentProject?.id).then((res) => {
      const wps = res.data || []
      setWorkpoints(wps)
      if (wps.length > 0) setWorkpointId(wps[0].id)
      else setWorkpointId('')
    })
  }, [currentProject?.id, projectKey])

  return (
    <Box>
      <PageHeader
        title="影像识别工作台"
        subtitle={currentProject ? `${currentProject.name} — 多模态大模型识别6类施工要素` : '多模态大模型识别6类施工要素'}
        action={
          <FormControl size="small" sx={{ minWidth: 200 }}>
            <InputLabel>选择工点</InputLabel>
            <Select value={workpointId} onChange={(e) => setWorkpointId(e.target.value)} label="选择工点">
              {workpoints.map((wp) => <MenuItem key={wp.id} value={wp.id}>{wp.name}</MenuItem>)}
            </Select>
          </FormControl>
        }
      />
      <RecognitionWorkbench workpointId={workpointId} />
    </Box>
  )
}

export default RecognitionPage
