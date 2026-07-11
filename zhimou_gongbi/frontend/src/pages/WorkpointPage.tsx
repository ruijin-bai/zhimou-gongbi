/** WorkpointPage — 工点管理 */
import React, { useState, useEffect, useCallback } from 'react'
import { Box, Grid, Button } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import PageHeader from '../components/common/PageHeader'
import WorkpointCard from '../components/workpoint/WorkpointCard'
import PartTree from '../components/workpoint/PartTree'
import { workpointsApi } from '../api/workpoints'
import { useProject } from '../store/ProjectContext'
import type { Workpoint, ConstructionPart } from '../types'

const WorkpointPage: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const [workpoints, setWorkpoints] = useState<Workpoint[]>([])
  const [selectedWp, setSelectedWp] = useState<Workpoint | null>(null)
  const [parts, setParts] = useState<ConstructionPart[]>([])

  const loadWorkpoints = useCallback(async () => {
    const res = await workpointsApi.list(undefined, currentProject?.id)
    const wps = res.data || []
    setWorkpoints(wps)
    if (wps.length > 0 && !selectedWp) setSelectedWp(wps[0])
  }, [currentProject?.id])

  const loadParts = useCallback(async () => {
    if (!selectedWp) return
    const res = await workpointsApi.getParts(selectedWp.id)
    setParts(res.data || [])
  }, [selectedWp])

  useEffect(() => { loadWorkpoints() }, [loadWorkpoints, projectKey])
  useEffect(() => { loadParts() }, [loadParts])

  return (
    <Box>
      <PageHeader title="工点管理" subtitle={currentProject ? `${currentProject.name} — 维护工点信息与施工部位结构` : '维护工点信息与施工部位结构'}
        action={<Button variant="contained" startIcon={<AddIcon />}>新建工点</Button>}
      />
      <Grid container spacing={2}>
        <Grid item xs={12} md={8}>
          <Grid container spacing={2}>
            {workpoints.map((wp) => (
              <Grid item xs={12} sm={6} key={wp.id}>
                <WorkpointCard workpoint={wp} onManage={(w) => setSelectedWp(w)} />
              </Grid>
            ))}
          </Grid>
        </Grid>
        <Grid item xs={12} md={4}>
          {selectedWp && (
            <Box sx={{ bgcolor: '#FFFFFF', p: 2, borderRadius: 1 }}>
              <PartTree parts={parts} onAddPart={() => {}} onSelectPart={() => {}} />
            </Box>
          )}
        </Grid>
      </Grid>
    </Box>
  )
}

export default WorkpointPage
