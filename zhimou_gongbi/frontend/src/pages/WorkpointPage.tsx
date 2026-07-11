/** WorkpointPage — 工点管理（左：分部分项树 / 右：节点详情四分区） */
import React, { useState, useEffect, useCallback, useMemo } from 'react'
import { Box, Grid, Button, CircularProgress, Typography } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import PageHeader from '../components/common/PageHeader'
import WorkpointTree from '../components/workpoint/WorkpointTree'
import WorkpointDetail from '../components/workpoint/WorkpointDetail'
import WorkpointFormDialog from '../components/workpoint/WorkpointFormDialog'
import { workpointsApi } from '../api/workpoints'
import { useProject } from '../store/ProjectContext'
import type { Workpoint, WorkpointNode } from '../types'

/** 将嵌套树平铺为节点数组 */
const flatten = (nodes: WorkpointNode[], acc: WorkpointNode[] = []): WorkpointNode[] => {
  for (const n of nodes) {
    acc.push(n)
    if (n.children && n.children.length > 0) flatten(n.children, acc)
  }
  return acc
}

/** 收集某节点的所有后代 id（用于编辑时排除非法父节点） */
const collectDescendantIds = (nodes: WorkpointNode[], id: string): Set<string> => {
  const find = (list: WorkpointNode[]): WorkpointNode | null => {
    for (const n of list) {
      if (n.id === id) return n
      if (n.children) {
        const f = find(n.children)
        if (f) return f
      }
    }
    return null
  }
  const target = find(nodes)
  const ids = new Set<string>()
  const stack: WorkpointNode[] = target ? [...(target.children || [])] : []
  while (stack.length) {
    const n = stack.pop()!
    ids.add(n.id)
    if (n.children) stack.push(...n.children)
  }
  return ids
}

/** 不可变地替换树中某个节点（用于本地同步状态/进度变更） */
const replaceNode = (nodes: WorkpointNode[], updated: Workpoint): WorkpointNode[] =>
  nodes.map((n) => {
    if (n.id === updated.id) {
      return { ...n, ...updated, children: n.children }
    }
    return n.children && n.children.length
      ? { ...n, children: replaceNode(n.children, updated) }
      : n
  })

const WorkpointPage: React.FC = () => {
  const { currentProject, projectKey } = useProject()
  const [tree, setTree] = useState<WorkpointNode[]>([])
  const [loading, setLoading] = useState(false)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [dialog, setDialog] = useState<{ open: boolean; node: Workpoint | null; defaultParentId: string | null }>({
    open: false,
    node: null,
    defaultParentId: null,
  })

  const projectId = currentProject?.id

  const loadTree = useCallback(async () => {
    setLoading(true)
    try {
      const res = await workpointsApi.getTree(projectId)
      setTree(res.data || [])
    } catch {
      setTree([])
    } finally {
      setLoading(false)
    }
  }, [projectId])

  useEffect(() => {
    setSelectedId(null)
    loadTree()
  }, [loadTree, projectKey])

  const flat = useMemo(() => flatten(tree), [tree])
  const selectedNode = useMemo(
    () => flat.find((n) => n.id === selectedId) || null,
    [flat, selectedId],
  )

  /** 构建父节点下拉候选：编辑时排除自身及后代 */
  const buildParentOptions = useCallback(
    (editing: Workpoint | null): Workpoint[] => {
      if (!editing) return flat
      const banned = new Set<string>([editing.id, ...collectDescendantIds(tree, editing.id)])
      return flat.filter((n) => !banned.has(n.id))
    },
    [flat, tree],
  )

  const openCreateRoot = () => setDialog({ open: true, node: null, defaultParentId: null })
  const openAddChild = (parent: WorkpointNode) =>
    setDialog({ open: true, node: null, defaultParentId: parent.id })
  const openEdit = (node: WorkpointNode) =>
    setDialog({ open: true, node, defaultParentId: null })

  const handleDelete = async (node: WorkpointNode) => {
    if (!window.confirm(`确定删除「${node.name}」及其下所有子节点吗？此操作不可恢复。`)) return
    try {
      await workpointsApi.delete(node.id)
      if (selectedId === node.id) setSelectedId(null)
      await loadTree()
    } catch (e: any) {
      window.alert(e?.message || '删除失败')
    }
  }

  const handleSubmit = async (id: string | null, data: Partial<Workpoint>) => {
    try {
      if (id) {
        const res = await workpointsApi.update(id, data)
        setTree((prev) => replaceNode(prev, res.data))
        setDialog((d) => ({ ...d, open: false }))
      } else {
        const res = await workpointsApi.create(data)
        setSelectedId(res.data.id)
        setDialog((d) => ({ ...d, open: false }))
        await loadTree()
      }
    } catch (e: any) {
      window.alert(e?.message || '保存失败')
    }
  }

  const handleDeleteFromDialog = async (id: string) => {
    try {
      await workpointsApi.delete(id)
      if (selectedId === id) setSelectedId(null)
      setDialog((d) => ({ ...d, open: false }))
      await loadTree()
    } catch (e: any) {
      window.alert(e?.message || '删除失败')
    }
  }

  const handleNodeUpdated = (updated: Workpoint) => {
    setTree((prev) => replaceNode(prev, updated))
  }

  return (
    <Box>
      <PageHeader
        title="工点管理"
        subtitle={currentProject ? `${currentProject.name} — 分部分项工程树 / 进度产值 / 日报影像` : '分部分项工程树 / 进度产值 / 日报影像'}
        action={
          <Button variant="contained" startIcon={<AddIcon />} onClick={openCreateRoot}>
            新建工点
          </Button>
        }
      />

      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}>
          <CircularProgress />
        </Box>
      ) : (
        <Grid container spacing={2}>
          <Grid item xs={12} md={5} lg={4}>
            <Box sx={{ bgcolor: '#F5F7FA', p: 1, borderRadius: 1, maxHeight: 'calc(100vh - 180px)', overflow: 'auto' }}>
              {tree.length === 0 ? (
                <Box sx={{ p: 3, textAlign: 'center' }}>
                  <Typography sx={{ color: '#90A0B0', mb: 1 }}>暂无工点</Typography>
                  <Button variant="outlined" startIcon={<AddIcon />} onClick={openCreateRoot}>
                    新建工点
                  </Button>
                </Box>
              ) : (
                <WorkpointTree
                  nodes={tree}
                  selectedId={selectedId}
                  onSelect={(n) => setSelectedId(n.id)}
                  onAddChild={openAddChild}
                  onEdit={openEdit}
                  onDelete={handleDelete}
                />
              )}
            </Box>
          </Grid>
          <Grid item xs={12} md={7} lg={8}>
            <Box sx={{ maxHeight: 'calc(100vh - 180px)', overflow: 'auto', pr: 0.5 }}>
              <WorkpointDetail
                node={selectedNode}
                projectName={currentProject?.name}
                onNodeUpdated={handleNodeUpdated}
              />
            </Box>
          </Grid>
        </Grid>
      )}

      <WorkpointFormDialog
        open={dialog.open}
        node={dialog.node}
        parentOptions={buildParentOptions(dialog.node)}
        defaultParentId={dialog.defaultParentId}
        onSubmit={handleSubmit}
        onDelete={handleDeleteFromDialog}
        onClose={() => setDialog((d) => ({ ...d, open: false }))}
      />
    </Box>
  )
}

export default WorkpointPage
