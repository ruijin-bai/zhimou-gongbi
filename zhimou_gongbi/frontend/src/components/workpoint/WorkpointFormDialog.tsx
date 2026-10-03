/** WorkpointFormDialog — 新建/编辑分项弹窗（字段对齐 P0-05） */
import React, { useState, useEffect, useRef } from 'react'
import {
  Dialog, DialogTitle, DialogContent, DialogActions, TextField, FormControl, InputLabel,
  Select, MenuItem, Grid, Button, Typography, Box, Stack,
} from '@mui/material'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutline'
import { useUIContext } from '../../store/UIContext'
import type { Workpoint, NodeType, WorkpointStatus } from '../../types'
import { NODE_TYPE_LABELS, QUANTITY_UNITS } from '../../types'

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
  const { setUnsavedChanges, requestNavigation } = useUIContext()
  const baseline = useRef('')
  const isEdit = !!node
  const [name, setName] = useState('')
  const [code, setCode] = useState('')
  const [unitPrice, setUnitPrice] = useState('')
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
      setCode(node.code || '')
      setUnitPrice(node.unit_price == null ? '' : String(node.unit_price))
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
        setQuantityUnit('')
        setQuantityUnitCustom('')
      }
    } else {
      setName('')
      setCode('')
      setUnitPrice('')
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
    const asText = (value: number | null | undefined) => value == null ? '' : String(value)
    const knownUnit = node?.quantity_unit || ''
    baseline.current = JSON.stringify(node ? [node.name || '', node.code || '', node.node_type, node.parent_id || '', node.status, node.start_date || '', node.planned_end_date || '', asText(node.progress_percent), asText(node.quantity_value), knownUnit && !QUANTITY_UNITS.includes(knownUnit) ? CUSTOM : knownUnit, knownUnit && !QUANTITY_UNITS.includes(knownUnit) ? knownUnit : '', asText(node.output_value), node.description || '', asText(node.unit_price)] : ['', '', defaultParentId ? 'division' : 'unit', defaultParentId || '', 'active', '', '', '', '', 'm³', '', '', '', ''])
    setConfirmDelete(false)
  }, [open, node, defaultParentId])

  const handleSubmit = async () => {
    if (!name.trim() || submitting) return
    const finalUnit = quantityUnit === CUSTOM ? (quantityUnitCustom.trim() || null) : (quantityUnit || null)
    const data: Partial<Workpoint> = {
      name: name.trim(),
      code: code.trim() || null,
      unit_price: unitPrice === '' ? null : Number(unitPrice),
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

  const formState = JSON.stringify([name, code, nodeType, parentId, status, startDate, plannedEndDate, progress, quantityValue, quantityUnit, quantityUnitCustom, outputValue, description, unitPrice])
  useEffect(() => {
    if (!open) return
    const dirty = formState !== baseline.current
    setUnsavedChanges(dirty || submitting, undefined, submitting ? { message: '工程节点正在保存，请等待完成。', blocked: true } : undefined)
    const guard = (event: BeforeUnloadEvent) => { if (dirty || submitting) { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', guard)
    return () => { setUnsavedChanges(false); window.removeEventListener('beforeunload', guard) }
  }, [open, formState, submitting, setUnsavedChanges])
  const closeEditor = () => { if (!submitting) requestNavigation(onClose) }

  return (
    <Dialog open={open} onClose={closeEditor} maxWidth="md" fullWidth>
      <DialogTitle>{isEdit ? `编辑清单配置 · ${node?.name}` : '新建工程节点'}</DialogTitle>
      <DialogContent dividers>
        <Stack spacing={3}>
          <Box><Typography fontWeight={700} sx={{ mb: 1.5 }}>工程部位</Typography><Grid container spacing={2}>
            <Grid item xs={12} sm={8}><TextField label="节点名称" required fullWidth value={name} disabled={submitting} onChange={e => setName(e.target.value)} /></Grid>
            <Grid item xs={12} sm={4}><TextField label="清单编码" fullWidth value={code} disabled={submitting} onChange={e => setCode(e.target.value)} /></Grid>
            <Grid item xs={12} sm={6}><FormControl fullWidth disabled={submitting}><InputLabel>工程层级</InputLabel><Select label="工程层级" value={nodeType} onChange={e => setNodeType(e.target.value as NodeType)}>{Object.entries(NODE_TYPE_LABELS).map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}</Select></FormControl></Grid>
            <Grid item xs={12} sm={6}><FormControl fullWidth disabled={submitting}><InputLabel>所属上级</InputLabel><Select label="所属上级" value={parentId} onChange={e => setParentId(e.target.value)}><MenuItem value="">无上级（根节点）</MenuItem>{parentOptions.map(option => <MenuItem key={option.id} value={option.id}>{NODE_TYPE_LABELS[option.node_type]} · {option.name}</MenuItem>)}</Select></FormControl></Grid>
            <Grid item xs={12}><TextField label="部位与工作内容说明" fullWidth multiline minRows={2} disabled={submitting} value={description} onChange={e => setDescription(e.target.value)} /></Grid>
          </Grid></Box>
          <Box sx={{ pt: 2.5, borderTop: '1px solid', borderColor: 'divider' }}><Typography fontWeight={700}>工程量清单</Typography><Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, mb: 2 }}>以下为清单配置，不直接修改日报实绩或计量认证数量。</Typography><Grid container spacing={2}>
            <Grid item xs={12} sm={6}><TextField label="清单工程量" type="number" fullWidth disabled={submitting} value={quantityValue} onChange={e => setQuantityValue(e.target.value)} inputProps={{ min: 0, step: 'any' }} /></Grid>
            <Grid item xs={12} sm={6}><FormControl fullWidth disabled={submitting}><InputLabel>清单单位</InputLabel><Select label="清单单位" value={quantityUnit} onChange={e => setQuantityUnit(e.target.value)}><MenuItem value="">未提供</MenuItem>{QUANTITY_UNITS.map(unit => <MenuItem key={unit} value={unit}>{unit}</MenuItem>)}<MenuItem value={CUSTOM}>自定义单位</MenuItem></Select></FormControl></Grid>
            {quantityUnit === CUSTOM && <Grid item xs={12}><TextField label="自定义单位" fullWidth disabled={submitting} value={quantityUnitCustom} onChange={e => setQuantityUnitCustom(e.target.value)} /></Grid>}
            <Grid item xs={12} sm={6}><TextField label="合同单价（元 / 清单单位）" type="number" fullWidth disabled={submitting} value={unitPrice} onChange={e => setUnitPrice(e.target.value)} inputProps={{ min: 0, step: 'any' }} /></Grid>
            <Grid item xs={12} sm={6}><TextField label="清单金额（元）" type="number" fullWidth disabled={submitting} value={outputValue} onChange={e => setOutputValue(e.target.value)} inputProps={{ min: 0, step: 'any' }} helperText="按已确定清单金额填写，未提供时保留空值。" /></Grid>
          </Grid></Box>
          <Box component="details" sx={{ pt: 2.5, borderTop: '1px solid', borderColor: 'divider' }}><Typography component="summary" fontWeight={700} variant="body2" sx={{ cursor: 'pointer' }}>工期、施工状态与登记进度</Typography><Grid container spacing={2} sx={{ mt: 0.5 }}>
            <Grid item xs={12} sm={6}><FormControl fullWidth disabled={submitting}><InputLabel>施工状态</InputLabel><Select label="施工状态" value={status} onChange={e => setStatus(e.target.value as WorkpointStatus)}><MenuItem value="active">在建</MenuItem><MenuItem value="completed">完工</MenuItem><MenuItem value="suspended">暂停</MenuItem></Select></FormControl></Grid>
            <Grid item xs={12} sm={6}><TextField label="登记形象进度（%）" type="number" fullWidth disabled={submitting} value={progress} onChange={e => setProgress(e.target.value)} inputProps={{ min: 0, max: 100 }} helperText="登记指标与日报实际数量分别维护。" /></Grid>
            <Grid item xs={12} sm={6}><TextField label="开工日期" type="date" fullWidth disabled={submitting} value={startDate} onChange={e => setStartDate(e.target.value)} InputLabelProps={{ shrink: true }} /></Grid>
            <Grid item xs={12} sm={6}><TextField label="计划完工日期" type="date" fullWidth disabled={submitting} value={plannedEndDate} onChange={e => setPlannedEndDate(e.target.value)} InputLabelProps={{ shrink: true }} /></Grid>
          </Grid></Box>
        </Stack>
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
          <Button onClick={closeEditor} disabled={submitting}>取消</Button>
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
