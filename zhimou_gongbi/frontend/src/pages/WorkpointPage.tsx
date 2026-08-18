/** WorkpointPage — 分部分项管理（左：分部分项树 / 右：节点详情；支持工程量清单 Excel 导入） */
import React, { useState, useEffect, useCallback, useMemo } from 'react'
import {
  Box, Grid, Button, CircularProgress, Typography, Dialog, DialogTitle, DialogContent, DialogActions, Alert,
  Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, MenuItem, Select, IconButton, Tooltip,
  Pagination,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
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
  const [tree, setTree] = useState<WorkpointNode[]>([])
  const [loading, setLoading] = useState(false)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [dialog, setDialog] = useState<{ open: boolean; node: Workpoint | null; defaultParentId: string | null }>({
    open: false,
    node: null,
    defaultParentId: null,
  })
  const [deleteTarget, setDeleteTarget] = useState<WorkpointNode | null>(null)
  const toastError = useToastError()
  const { showSnackbar } = useUIContext()
  const [boqOpen, setBoqOpen] = useState(false)
  const [importing, setImporting] = useState(false)
  const [previewing, setPreviewing] = useState(false)
  const [boqFile, setBoqFile] = useState<File | null>(null)
  const [boqPhase, setBoqPhase] = useState<'pick' | 'preview'>('pick')
  const [previewItems, setPreviewItems] = useState<BoqItem[]>([])
  const [previewPage, setPreviewPage] = useState(1)
  const [quickImporting, setQuickImporting] = useState(false)
  const previewPageSize = 40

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
    setDeleteTarget(node)
  }

  const confirmDelete = async () => {
    if (!deleteTarget) return
    try {
      const res = await workpointsApi.delete(deleteTarget.id)
      if (selectedId === deleteTarget.id) setSelectedId(null)
      setDeleteTarget(null)
      await loadTree()
      showSnackbar(res.message || '分部分项已删除', 'success')
    } catch (e: any) {
      toastError(e, '删除失败')
      setDeleteTarget(null)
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
      toastError(e, '保存失败')
    }
  }

  const handleDeleteFromDialog = async (id: string) => {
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
    if (!boqFile) return
    setPreviewing(true)
    try {
      const res = await workpointsApi.previewBoq(boqFile)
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
    if (!currentProject) return
    setImporting(true)
    try {
      const res = await workpointsApi.importBoqItems(currentProject.id, previewItems)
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

  const handleQuickImport = async () => {
    if (!currentProject || !boqFile) return
    setQuickImporting(true)
    try {
      const res = await workpointsApi.importBoq(currentProject.id, boqFile)
      showSnackbar(res.message || '国标清单已快速导入', 'success')
      setBoqOpen(false)
      setBoqFile(null)
      await loadTree()
    } catch (e) { toastError(e, '快速导入失败') } finally { setQuickImporting(false) }
  }

  const pageItems = previewItems.slice((previewPage - 1) * previewPageSize, previewPage * previewPageSize)

  return (
    <Box>
      {!embedded && <PageHeader
        title="分部分项管理"
        subtitle={currentProject ? `${currentProject.name} — 单项/单位/分部/分项/检验批（GB 国标划分，产值按工程量清单计量）` : '单项/单位/分部/分项/检验批（GB 国标划分）'}
        action={
          <Box sx={{ display: 'flex', gap: 1 }}>
            <Button variant="outlined" startIcon={<UploadFileIcon />} onClick={() => setBoqOpen(true)}>
              导入清单
            </Button>
            <Button variant="contained" startIcon={<AddIcon />} onClick={openCreateRoot}>
              新建节点
            </Button>
          </Box>
        }
      />}
      {embedded && <Box sx={{ display: 'flex', justifyContent: 'flex-end', gap: 1, mb: 2 }}>
        <Button variant="outlined" startIcon={<UploadFileIcon />} onClick={() => setBoqOpen(true)}>导入清单</Button>
        <Button variant="contained" startIcon={<AddIcon />} onClick={openCreateRoot}>新建节点</Button>
      </Box>}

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
                  <Typography sx={{ color: '#90A0B0', mb: 1 }}>暂无分部分项</Typography>
                  <Button variant="outlined" startIcon={<AddIcon />} onClick={openCreateRoot}>
                    新建分部分项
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

      {/* 工程量清单导入（Excel → 自动识别 → 人工纠错 → 生成分部分项树） */}
      <Dialog open={boqOpen} onClose={() => setBoqOpen(false)} maxWidth={boqPhase === 'preview' ? 'lg' : 'sm'} fullWidth>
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
              <Button onClick={() => { setBoqOpen(false); setBoqFile(null) }}>取消</Button>
              <Button variant="contained" startIcon={<PreviewIcon />} onClick={handlePreview} disabled={!boqFile || previewing}>
                {previewing ? '识别中...' : '识别并预览'}
              </Button>
              <Button variant="contained" color="success" onClick={handleQuickImport} disabled={!boqFile || quickImporting}>
                {quickImporting ? '快速导入中...' : '国标清单快速导入'}
              </Button>
            </>
          ) : (
            <>
              <Button onClick={() => { setBoqPhase('pick'); setPreviewItems([]) }}>重新选择</Button>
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
        title="删除分部分项"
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
