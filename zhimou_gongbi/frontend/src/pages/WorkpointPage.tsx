/** WorkpointPage — 分项管理（左：分项树 / 右：节点详情；支持工程量清单 Excel 导入） */
import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import {
  Box, Paper, Stack, Button, CircularProgress, Typography, Dialog, DialogTitle, DialogContent, DialogActions, Alert,
  Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, MenuItem, Select, IconButton, Tooltip,
  Pagination,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import { useSearchParams } from 'react-router-dom'
import UploadFileIcon from '@mui/icons-material/UploadFile'
import DownloadIcon from '@mui/icons-material/Download'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import PreviewIcon from '@mui/icons-material/Preview'
import PageHeader from '../components/common/PageHeader'
import ConfirmDialog from '../components/common/ConfirmDialog'
import WorkpointTree from '../components/workpoint/WorkpointTree'
import WorkpointDetail from '../components/workpoint/WorkpointDetail'
import WorkpointFormDialog from '../components/workpoint/WorkpointFormDialog'
import { workpointsApi, type BoqItem } from '../api/workpoints'
import { useProject } from '../store/ProjectContext'
import { useAuth } from '../hooks/useAuth'
import { useToastError } from '../hooks/useToastError'
import { useUIContext } from '../store/UIContext'
import type { Workpoint, WorkpointNode } from '../types'

const BOQ_NODE_LABELS: Record<string, string> = {
  single_item: '单项工程',
  unit: '单位工程',
  division: '分部工程',
  subdivision: '分项工程',
  inspection_batch: '检验批',
}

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

const WorkpointPage: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const { currentProject, projectKey } = useProject()
  const { user } = useAuth()
  const canManage = ['project_manager', 'manager', 'admin'].includes(user?.role || '')
  const [tree, setTree] = useState<WorkpointNode[]>([])
  const [searchParams, setSearchParams] = useSearchParams()
  const [search, setSearch] = useState('')
  const [loadError, setLoadError] = useState('')
  const treeRequest = useRef(0)
  const activeProject = useRef('')
  activeProject.current = currentProject?.id || ''
  useEffect(() => () => { activeProject.current = '' }, [])
  const [loading, setLoading] = useState(false)
  const [selectedId, setSelectedId] = useState<string | null>(searchParams.get('node'))
  const [dialog, setDialog] = useState<{ open: boolean; node: Workpoint | null; defaultParentId: string | null }>({
    open: false,
    node: null,
    defaultParentId: null,
  })
  const [deleteTarget, setDeleteTarget] = useState<WorkpointNode | null>(null)
  const toastError = useToastError()
  const { showSnackbar, setUnsavedChanges, requestNavigation } = useUIContext()
  const [boqOpen, setBoqOpen] = useState(false)
  const [importing, setImporting] = useState(false)
  const [previewing, setPreviewing] = useState(false)
  const [boqFile, setBoqFile] = useState<File | null>(null)
  const [boqPhase, setBoqPhase] = useState<'pick' | 'preview'>('pick')
  const [previewItems, setPreviewItems] = useState<BoqItem[]>([])
  const [previewPage, setPreviewPage] = useState(1)
  const previewPageSize = 40

  const projectId = currentProject?.id

  const loadTree = useCallback(async () => {
    const token = ++treeRequest.current
    const scope = projectId || ''
    if (!projectId) { setTree([]); setLoading(false); setLoadError(''); return }
    setLoading(true); setLoadError('')
    try {
      const res = await workpointsApi.getTree(projectId)
      if (token === treeRequest.current && scope === activeProject.current) setTree(res.data || [])
    } catch { if (token === treeRequest.current && scope === activeProject.current) setLoadError('工程结构加载失败，请重试。') }
    finally { if (token === treeRequest.current && scope === activeProject.current) setLoading(false) }
  }, [projectId])
  useEffect(() => { setSelectedId(searchParams.get('node')); setSearch(''); loadTree() }, [loadTree, projectKey])
  useEffect(() => { setSelectedId(searchParams.get('node')) }, [searchParams])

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

  const openCreateRoot = () => { if (!canManage) return; setDialog({ open: true, node: null, defaultParentId: null }) }
  const openAddChild = (parent: WorkpointNode) => { if (!canManage) return;
    setDialog({ open: true, node: null, defaultParentId: parent.id }) }
  const openEdit = (node: WorkpointNode) => { if (!canManage) return;
    setDialog({ open: true, node, defaultParentId: null }) }

  const handleDelete = async (node: WorkpointNode) => {
    if (!canManage) return
    setDeleteTarget(node)
  }

  const confirmDelete = async () => {
    if (!deleteTarget || !canManage) return
    try {
      const res = await workpointsApi.delete(deleteTarget.id)
      if (selectedId === deleteTarget.id) setSelectedId(null)
      setDeleteTarget(null)
      await loadTree()
      showSnackbar(res.message || '分项已删除', 'success')
    } catch (e: any) {
      toastError(e, '删除失败')
      setDeleteTarget(null)
    }
  }

  const handleSubmit = async (id: string | null, data: Partial<Workpoint>) => {
    if (!canManage) return
    const scope = activeProject.current
    try {
      if (id) {
        const res = await workpointsApi.update(id, data)
        if (scope !== activeProject.current) return
        setTree((prev) => replaceNode(prev, res.data))
        setDialog((d) => ({ ...d, open: false }))
      } else {
        const res = await workpointsApi.create({ ...data, project_id: projectId || null })
        if (scope !== activeProject.current) return
        setSelectedId(res.data.id)
        setDialog((d) => ({ ...d, open: false }))
        await loadTree()
      }
    } catch (e: any) {
      toastError(e, '保存失败')
    }
  }

  const handleDeleteFromDialog = async (id: string) => {
    if (!canManage) return
    try {
      await workpointsApi.delete(id)
      if (selectedId === id) setSelectedId(null)
      setDialog((d) => ({ ...d, open: false }))
      await loadTree()
    } catch (e: any) {
      toastError(e, '删除失败')
    }
  }

  const handleNodeUpdated = (updated: Workpoint) => {
    setTree((prev) => replaceNode(prev, updated))
  }

  const handleDownloadTemplate = () => {
    workpointsApi.downloadBoqTemplate().then((res: any) => {
      const blob = res instanceof Blob ? res : (res?.data || res)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = 'boq-template.xlsx'
      a.click()
      URL.revokeObjectURL(url)
    }).catch(() => toastError(new Error('模板下载失败')))
  }

  const handlePreview = async () => {
    if (!boqFile || previewing) return
    const scope = activeProject.current
    setPreviewing(true)
    try {
      const res = await workpointsApi.previewBoq(boqFile)
      if (scope !== activeProject.current) return
      setPreviewItems(res.data?.items || [])
      setPreviewPage(1)
      setBoqPhase('preview')
      showSnackbar(`已识别 ${res.data?.items?.length || 0} 条清单项，请核对修正后导入`, 'info')
    } catch (e) {
      toastError(e, '清单识别失败')
    } finally {
      setPreviewing(false)
    }
  }

  const updatePreviewItem = (idx: number, patch: Partial<BoqItem>) => {
    setPreviewItems((prev) => prev.map((it, i) => (i === idx ? { ...it, ...patch } : it)))
  }

  const handleImportBoq = async () => {
    if (!currentProject || importing || !canManage) return
    const scope = activeProject.current
    setImporting(true)
    try {
      const res = await workpointsApi.importBoqItems(currentProject.id, previewItems)
      if (scope !== activeProject.current) return
      showSnackbar(res.message || '清单导入完成', 'success')
      setBoqOpen(false)
      setBoqPhase('pick')
      setBoqFile(null)
      setPreviewItems([])
      await loadTree()
    } catch (e) {
      toastError(e, '清单导入失败')
    } finally {
      setImporting(false)
    }
  }

  const pageItems = previewItems.slice((previewPage - 1) * previewPageSize, previewPage * previewPageSize)

  useEffect(() => {
    if (!boqOpen) return
    const busy = previewing || importing
    const dirty = !!boqFile
    setUnsavedChanges(dirty || busy, undefined, busy ? { message: '清单正在处理，请等待完成。', blocked: true } : { message: '清单尚未导入，离开会放弃已选择的文件和预览修改。' })
    const guard = (event: BeforeUnloadEvent) => { if (dirty || busy) { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', guard)
    return () => { setUnsavedChanges(false); window.removeEventListener('beforeunload', guard) }
  }, [boqOpen, boqFile, previewing, importing, setUnsavedChanges])
  const closeBoq = () => { if (!previewing && !importing) requestNavigation(() => { setBoqOpen(false); setBoqFile(null) }) }

  const filterTree = (nodes: WorkpointNode[]): WorkpointNode[] => nodes.flatMap(node => {
    const children = filterTree(node.children || [])
    const matches = [node.name, node.code].some(value => value?.toLowerCase().includes(search.trim().toLowerCase()))
    return matches || children.length ? [{ ...node, children: matches ? node.children : children }] : []
  })
  const shownTree = search.trim() ? filterTree(tree) : tree
  const selectNode = (node: WorkpointNode) => { setSelectedId(node.id); const params = new URLSearchParams(searchParams); params.set('node', node.id); setSearchParams(params, { replace: true }) }
  const openBoq = () => { setBoqPhase('pick'); setBoqFile(null); setPreviewItems([]); setBoqOpen(true) }
  return (
    <Box>
      {!embedded && <PageHeader title="工程结构与清单" subtitle="维护工程部位、清单量与单价，关联施工来源" />}
      {!projectId && <Alert severity="info" sx={{ mb: 2 }}>请先新建或选择项目，再配置工程结构与清单。</Alert>}
      <Paper variant="outlined" sx={{ p: 2, mb: 2 }}><Stack direction="row" gap={1.5} alignItems="center" flexWrap="wrap"><Box sx={{ flex: 1, minWidth: 180 }}><Typography fontWeight={700}>工程结构与清单</Typography><Typography variant="body2" color="text.secondary">共 {flat.length} 个节点 · 清单配置与日报实绩分开核对</Typography></Box>{canManage && <Button variant="outlined" startIcon={<UploadFileIcon />} disabled={!projectId} onClick={openBoq}>导入清单</Button>} {canManage && <Button variant="contained" startIcon={<AddIcon />} disabled={!projectId} onClick={openCreateRoot}>新建节点</Button>}</Stack></Paper>
      {loadError && <Alert severity="error" action={<Button onClick={loadTree}>重试</Button>} sx={{ mb: 2 }}>{loadError}</Alert>}
      {loading ? <Box sx={{ p: 5, textAlign: 'center' }}><CircularProgress size={26} /></Box> : <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0, 1fr)', lg: 'minmax(240px, 30%) minmax(0, 1fr)' }, gap: 2, alignItems: 'start' }}>
        <Paper variant="outlined" sx={{ overflow: 'hidden' }}><Box sx={{ p: 1.5, borderBottom: '1px solid', borderColor: 'divider' }}><TextField fullWidth size="small" label="查找工程部位" placeholder="名称或清单编码" value={search} onChange={e => setSearch(e.target.value)} /></Box><Box sx={{ maxHeight: { xs: 280, lg: 'calc(100vh - 290px)' }, overflowY: 'auto' }}>
          {tree.length === 0 ? <Box sx={{ p: 3 }}><Typography fontWeight={600}>尚未配置工程结构</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>新建节点或导入工程量清单，再关联施工记录。</Typography></Box> : shownTree.length === 0 ? <Typography variant="body2" color="text.secondary" sx={{ p: 3 }}>没有匹配的工程部位。</Typography> : <WorkpointTree canManage={canManage} nodes={shownTree} selectedId={selectedId} expandAll={!!search.trim()} onSelect={selectNode} onAddChild={openAddChild} onEdit={openEdit} onDelete={handleDelete} />}
        </Box></Paper>
        <WorkpointDetail node={selectedNode} projectName={currentProject?.name} onNodeUpdated={handleNodeUpdated} onEdit={canManage && selectedNode ? () => openEdit(selectedNode) : undefined} />
      </Box>}

      <WorkpointFormDialog
        open={dialog.open}
        node={dialog.node}
        parentOptions={buildParentOptions(dialog.node)}
        defaultParentId={dialog.defaultParentId}
        onSubmit={handleSubmit}
        onDelete={handleDeleteFromDialog}
        onClose={() => setDialog((d) => ({ ...d, open: false }))}
      />

      {/* 工程量清单导入（Excel → 自动识别 → 人工纠错 → 生成分项树） */}
      <Dialog open={boqOpen} onClose={closeBoq} maxWidth={boqPhase === 'preview' ? 'lg' : 'sm'} fullWidth>
        <DialogTitle sx={{ color: '#1F2933' }}>
          {boqPhase === 'pick' ? '导入工程量清单' : `清单识别与纠错（${previewItems.length} 条）`}
        </DialogTitle>
        <DialogContent>
          {boqPhase === 'pick' ? (
            <>
              <Alert severity="info" sx={{ mb: 2 }}>
                国标格式（含“原清单号”、LOT 分页）可直接快速导入；其他格式可进入分页预览逐条修正。
              </Alert>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, mb: 2 }}>
                <Button variant="outlined" size="small" startIcon={<DownloadIcon />} onClick={handleDownloadTemplate}>
                  下载参考模板
                </Button>
                <Typography variant="caption" sx={{ color: '#90A0B0' }}>模板含示例清单；实际也兼容其他常见清单格式</Typography>
              </Box>
              <Button
                variant="contained"
                component="label"
                startIcon={<UploadFileIcon />}
                sx={{ width: '100%', py: 1.5 }}
              >
                {boqFile ? `已选择：${boqFile.name}` : '选择清单 Excel 文件'}
                <input
                  type="file"
                  accept=".xlsx,.xls"
                  hidden
                  onChange={(e) => setBoqFile(e.target.files?.[0] || null)}
                />
              </Button>
              {boqFile && <Alert severity="success" sx={{ mt: 2 }}>已识别文件。国标清单建议直接快速导入，避免数百行预览占用浏览器。</Alert>}
            </>
          ) : (
            <>
              <Alert severity="warning" sx={{ mb: 2 }}>
                请核对自动识别结果：修正编码/名称/层级/单位/单价，删除多余行；层级可由编码推断，也可手动指定。
              </Alert>
              <TableContainer sx={{ maxHeight: 420, border: '1px solid #E2E8F0', borderRadius: 1 }}>
                <Table size="small" stickyHeader>
                  <TableHead>
                    <TableRow>
                      <TableCell>编码</TableCell>
                      <TableCell>名称</TableCell>
                      <TableCell>层级</TableCell>
                      <TableCell>单位</TableCell>
                      <TableCell>清单量</TableCell>
                      <TableCell>综合单价</TableCell>
                      <TableCell align="right">操作</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {pageItems.map((it, offset) => {
                      const idx = (previewPage - 1) * previewPageSize + offset
                      return <TableRow key={idx} hover>
                        <TableCell sx={{ p: 0.5, minWidth: 90 }}>
                          <TextField size="small" value={it.code} onChange={(e) => updatePreviewItem(idx, { code: e.target.value })} sx={{ '& .MuiInputBase-input': { py: 0.6 } }} />
                        </TableCell>
                        <TableCell sx={{ p: 0.5, minWidth: 180 }}>
                          <TextField size="small" value={it.name || ''} onChange={(e) => updatePreviewItem(idx, { name: e.target.value })} sx={{ '& .MuiInputBase-input': { py: 0.6 } }} />
                        </TableCell>
                        <TableCell sx={{ p: 0.5, minWidth: 90 }}>
                          <Select size="small" value={it.node_type || ''} onChange={(e) => updatePreviewItem(idx, { node_type: e.target.value })} sx={{ '& .MuiInputBase-input': { py: 0.6 } }}>
                            {Object.entries(BOQ_NODE_LABELS).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
                          </Select>
                        </TableCell>
                        <TableCell sx={{ p: 0.5, minWidth: 70 }}>
                          <TextField size="small" value={it.quantity_unit || ''} onChange={(e) => updatePreviewItem(idx, { quantity_unit: e.target.value })} sx={{ '& .MuiInputBase-input': { py: 0.6 } }} />
                        </TableCell>
                        <TableCell sx={{ p: 0.5, minWidth: 80 }}>
                          <TextField size="small" type="number" value={it.quantity_value ?? ''} onChange={(e) => updatePreviewItem(idx, { quantity_value: e.target.value === '' ? null : Number(e.target.value) })} sx={{ '& .MuiInputBase-input': { py: 0.6 } }} />
                        </TableCell>
                        <TableCell sx={{ p: 0.5, minWidth: 90 }}>
                          <TextField size="small" type="number" value={it.unit_price ?? ''} onChange={(e) => updatePreviewItem(idx, { unit_price: e.target.value === '' ? null : Number(e.target.value) })} sx={{ '& .MuiInputBase-input': { py: 0.6 } }} />
                        </TableCell>
                        <TableCell align="right" sx={{ p: 0.5 }}>
                          <Tooltip title="删除该行">
                            <IconButton size="small" color="error" onClick={() => setPreviewItems((prev) => prev.filter((_, i) => i !== idx))}>
                              <DeleteOutlineIcon fontSize="small" />
                            </IconButton>
                          </Tooltip>
                        </TableCell>
                      </TableRow>
                    })}
                  </TableBody>
                </Table>
              </TableContainer>
              {previewItems.length > previewPageSize && <Box sx={{ display: 'flex', justifyContent: 'center', mt: 2 }}><Pagination count={Math.ceil(previewItems.length / previewPageSize)} page={previewPage} onChange={(_, page) => setPreviewPage(page)} color="primary" /></Box>}
            </>
          )}
        </DialogContent>
        <DialogActions>
          {boqPhase === 'pick' ? (
            <>
              <Button disabled={previewing} onClick={closeBoq}>取消</Button>
              <Button variant="contained" startIcon={<PreviewIcon />} onClick={handlePreview} disabled={!boqFile || previewing}>
                {previewing ? '识别中...' : '识别并预览'}
              </Button>
            </>
          ) : (
            <>
              <Button disabled={importing} onClick={() => { setBoqPhase('pick'); setPreviewItems([]) }}>重新选择</Button>
              <Button variant="contained" onClick={handleImportBoq} disabled={importing || !previewItems.length}>
                {importing ? '导入中...' : '确认导入'}
              </Button>
            </>
          )}
        </DialogActions>
      </Dialog>

      {/* 删除确认（替换原生 confirm） */}
      <ConfirmDialog
        open={!!deleteTarget}
        title="删除分项"
        content={`确定删除「${deleteTarget?.name}」及其下所有子节点吗？此操作不可恢复。`}
        confirmText="删除"
        cancelText="取消"
        confirmColor="error"
        onConfirm={confirmDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </Box>
  )
}

export default WorkpointPage
