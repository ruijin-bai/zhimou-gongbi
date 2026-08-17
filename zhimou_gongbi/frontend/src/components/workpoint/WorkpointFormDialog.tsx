/** WorkpointFormDialog — 新建/编辑分部分项弹窗（字段对齐 P0-05） */
import React, { useState, useEffect } from 'react'
import {
  Dialog, DialogTitle, DialogContent, DialogActions, TextField, FormControl, InputLabel,
  Select, MenuItem, Grid, Button, Typography, Box, Divider,
} from '@mui/material'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import type { Workpoint, NodeType, WorkpointStatus } from '../../types'
import { NODE_TYPE_LABELS, STATUS_LABELS, QUANTITY_UNITS } from '../../types'

interface Props {
  open: boolean
  /** 编辑时为节点对象；新建时为 null */
  node: Workpoint | null
  /** 父节点下拉候选（已剔除非法项：编辑时排除自身及后代） */
  parentOptions: Workpoint[]
  /** 新建时默认父节点（加子节点场景） */
  defaultParentId?: string | null
  onSubmit: (id: string | null, data: Partial<Workpoint>) => Promise<void>
  onDelete?: (id: string) => Promise<void>
  onClose: () => void
}

const CUSTOM = '__custom__'

const WorkpointFormDialog: React.FC<Props> = ({
  open, node, parentOptions, defaultParentId, onSubmit, onDelete, onClose,
}) => {
  const isEdit = !!node
  const [name, setName] = useState('')
  const [nodeType, setNodeType] = useState<NodeType>('unit')
  const [parentId, setParentId] = useState<string>('')
  const [status, setStatus] = useState<WorkpointStatus>('active')
  const [startDate, setStartDate] = useState('')
  const [plannedEndDate, setPlannedEndDate] = useState('')
  const [progress, setProgress] = useState<string>('')
  const [quantityValue, setQuantityValue] = useState<string>('')
  const [quantityUnit, setQuantityUnit] = useState<string>('m³')
  const [quantityUnitCustom, setQuantityUnitCustom] = useState<string>('')
  const [outputValue, setOutputValue] = useState<string>('')
  const [description, setDescription] = useState('')

  const [submitting, setSubmitting] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)

  useEffect(() => {
    if (!open) return
    if (node) {
      setName(node.name || '')
      setNodeType(node.node_type)
      setParentId(node.parent_id || '')
      setStatus(node.status)
      setStartDate(node.start_date || '')
      setPlannedEndDate(node.planned_end_date || '')
      setProgress(node.progress_percent != null ? String(node.progress_percent) : '')
      setQuantityValue(node.quantity_value != null ? String(node.quantity_value) : '')
      setOutputValue(node.output_value != null ? String(node.output_value) : '')
      setDescription(node.description || '')
      if (node.quantity_unit && QUANTITY_UNITS.includes(node.quantity_unit)) {
        setQuantityUnit(node.quantity_unit)
        setQuantityUnitCustom('')
      } else if (node.quantity_unit) {
        setQuantityUnit(CUSTOM)
        setQuantityUnitCustom(node.quantity_unit)
      } else {
        setQuantityUnit('m³')
        setQuantityUnitCustom('')
      }
    } else {
      setName('')
      setNodeType(defaultParentId ? 'division' : 'unit')
      setParentId(defaultParentId || '')
      setStatus('active')
      setStartDate('')
      setPlannedEndDate('')
      setProgress('')
      setQuantityValue('')
      setQuantityUnit('m³')
      setQuantityUnitCustom('')
      setOutputValue('')
      setDescription('')
    }
    setConfirmDelete(false)
  }, [open, node, defaultParentId])

  const handleSubmit = async () => {
    if (!name.trim()) return
    const finalUnit = quantityUnit === CUSTOM ? (quantityUnitCustom.trim() || null) : (quantityUnit || null)
    const data: Partial<Workpoint> = {
      name: name.trim(),
      node_type: nodeType,
      parent_id: parentId || null,
      status,
      start_date: startDate || null,
      planned_end_date: plannedEndDate || null,
      progress_percent: progress === '' ? null : Number(progress),
      quantity_value: quantityValue === '' ? null : Number(quantityValue),
      quantity_unit: finalUnit,
      output_value: outputValue === '' ? null : Number(outputValue),
      description: description || null,
    }
    setSubmitting(true)
    try {
      await onSubmit(isEdit ? node!.id : null, data)
    } finally {
      setSubmitting(false)
    }
  }

  const handleDelete = async () => {
    if (!node || !onDelete) return
    setSubmitting(true)
    try {
      await onDelete(node.id)
      setConfirmDelete(false)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ color: '#1F2933', fontWeight: 700 }}>
        {isEdit ? '编辑分部分项' : '新建分部分项'}
      </DialogTitle>
      <DialogContent dividers>
        <Grid container spacing={2} sx={{ mt: 0 }}>
          <Grid item xs={12}>
            <TextField
              label="名称" required fullWidth size="small"
              value={name}
              onChange={(e) => setName(e.target.value)}
              error={!name.trim()}
              helperText={!name.trim() ? '请输入分部分项名称' : ' '}
            />
          </Grid>
          <Grid item xs={6}>
            <FormControl fullWidth size="small">
              <InputLabel>层级（节点类型）</InputLabel>
              <Select
                label="层级（节点类型）"
                value={nodeType}
                onChange={(e) => setNodeType(e.target.value as NodeType)}
              >
                <MenuItem value="unit">单位工程</MenuItem>
                <MenuItem value="division">分部工程</MenuItem>
                <MenuItem value="subdivision">分项工程</MenuItem>
                <MenuItem value="inspection_batch">检验批</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid item xs={6}>
            <FormControl fullWidth size="small">
              <InputLabel>父节点</InputLabel>
              <Select label="父节点" value={parentId} onChange={(e) => setParentId(e.target.value)}>
                <MenuItem value="">（根）单位工程</MenuItem>
                {parentOptions.map((opt) => (
                  <MenuItem key={opt.id} value={opt.id}>
                    {NODE_TYPE_LABELS[opt.node_type]}：{opt.name}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>
          <Grid item xs={6}>
            <FormControl fullWidth size="small">
              <InputLabel>状态</InputLabel>
              <Select label="状态" value={status} onChange={(e) => setStatus(e.target.value as WorkpointStatus)}>
                <MenuItem value="active">在建</MenuItem>
                <MenuItem value="completed">完工</MenuItem>
                <MenuItem value="suspended">暂停</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid item xs={6}>
            <TextField
              label="形象进度（%）" type="number" fullWidth size="small"
              value={progress}
              onChange={(e) => setProgress(e.target.value)}
              InputProps={{ inputProps: { min: 0, max: 100 } }}
            />
          </Grid>
          <Grid item xs={6}>
            <TextField label="开工日期" type="date" fullWidth size="small"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              InputLabelProps={{ shrink: true }}
            />
          </Grid>
          <Grid item xs={6}>
            <TextField label="计划完工日期" type="date" fullWidth size="small"
              value={plannedEndDate}
              onChange={(e) => setPlannedEndDate(e.target.value)}
              InputLabelProps={{ shrink: true }}
            />
          </Grid>
          <Grid item xs={6}>
            <TextField label="工程量（数值）" type="number" fullWidth size="small"
              value={quantityValue}
              onChange={(e) => setQuantityValue(e.target.value)}
              InputProps={{ inputProps: { min: 0, step: 'any' } }}
            />
          </Grid>
          <Grid item xs={3}>
            <FormControl fullWidth size="small">
              <InputLabel>单位</InputLabel>
              <Select label="单位" value={quantityUnit} onChange={(e) => setQuantityUnit(e.target.value)}>
                {QUANTITY_UNITS.map((u) => (
                  <MenuItem key={u} value={u}>{u}</MenuItem>
                ))}
                <MenuItem value={CUSTOM}>自定义</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid item xs={3}>
            {quantityUnit === CUSTOM ? (
              <TextField label="自定义单位" fullWidth size="small"
                value={quantityUnitCustom}
                onChange={(e) => setQuantityUnitCustom(e.target.value)}
              />
            ) : (
              <Box sx={{ height: '100%', display: 'flex', alignItems: 'center' }}>
                <Typography variant="body2" sx={{ color: '#90A0B0' }}>单位由上方选择</Typography>
              </Box>
            )}
          </Grid>
          <Grid item xs={6}>
            <TextField label="产值（元）" type="number" fullWidth size="small"
              value={outputValue}
              onChange={(e) => setOutputValue(e.target.value)}
              InputProps={{ inputProps: { min: 0, step: 'any' } }}
            />
          </Grid>
          <Grid item xs={12}>
            <TextField label="描述" fullWidth size="small" multiline minRows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </Grid>
        </Grid>
      </DialogContent>
      <DialogActions sx={{ justifyContent: isEdit && onDelete ? 'space-between' : 'flex-end' }}>
        {isEdit && onDelete ? (
          <Button
            color="error"
            startIcon={<DeleteOutlineIcon />}
            disabled={submitting}
            onClick={() => setConfirmDelete(true)}
          >
            删除
          </Button>
        ) : (
          <Box />
        )}
        <Box>
          <Button onClick={onClose} disabled={submitting}>取消</Button>
          <Button variant="contained" onClick={handleSubmit} disabled={submitting || !name.trim()}>
            {submitting ? '保存中…' : '保存'}
          </Button>
        </Box>
      </DialogActions>

      {/* 删除二次确认 */}
      <Dialog open={confirmDelete} onClose={() => setConfirmDelete(false)} maxWidth="xs">
        <DialogTitle sx={{ color: '#C0392B', fontSize: 18 }}>确认删除</DialogTitle>
        <DialogContent>
          <Typography variant="body2" sx={{ color: '#5A6675' }}>
            确定要删除「{node?.name}」吗？其下所有子节点将一并删除（级联），该操作不可恢复。
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmDelete(false)} disabled={submitting}>取消</Button>
          <Button color="error" variant="contained" onClick={handleDelete} disabled={submitting}>
            {submitting ? '删除中…' : '确认删除'}
          </Button>
        </DialogActions>
      </Dialog>
    </Dialog>
  )
}

export default WorkpointFormDialog
