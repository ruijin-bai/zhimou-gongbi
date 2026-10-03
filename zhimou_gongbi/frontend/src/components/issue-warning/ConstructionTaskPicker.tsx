import { Alert, Autocomplete, Box, Button, Stack, TextField, Typography } from '@mui/material'
import type { ConstructionTask } from '../../api/factLedger'
import { constructionTaskLabel, constructionTaskPlans, tasksAtWorkpoint } from '../../utils/constructionTaskChoices'

type TaskOption = { id: string; label: string; task?: ConstructionTask }
export default function ConstructionTaskPicker({ items, loading, error, retry, value, workpointId, workpointLabels = {}, onChange, disabled, readOnly, allowClear = true }: {
  items: ConstructionTask[]; loading: boolean; error: string; retry: () => void;
  value: string; workpointId: string; onChange: (task: ConstructionTask | null) => void;
  workpointLabels?: Record<string, string>;
  disabled?: boolean; readOnly?: boolean; allowClear?: boolean;
}) {
  const option = (task: ConstructionTask): TaskOption => ({ id: task.id, label: `${constructionTaskLabel(task)} · ${task.unit || '单位待核'}${task.status === 'closed' ? ' · 已关闭' : ''}`, task })
  const selected = items.find(task => task.id === value)
  const current = !value ? null : selected ? option(selected) : { id: value, label: `已记录任务 · ${value}（资料待核对）` }
  const options = tasksAtWorkpoint(items, workpointId).map(option)
  const mismatch = selected && workpointId && selected.workpoint_id !== workpointId
  return <Stack spacing={0.75} sx={{ minWidth: 0 }}>
    <Autocomplete<TaskOption, false, boolean, false> options={options} value={current} loading={loading}
      disabled={disabled || loading || !!error} readOnly={readOnly} disableClearable={!allowClear}
      getOptionLabel={item => item.label} isOptionEqualToValue={(a, b) => a.id === b.id}
      filterOptions={(choices, state) => choices.filter(item => `${item.label} ${item.task ? `${constructionTaskPlans(item.task)} ${workpointLabels[item.task.workpoint_id] || ''}` : ''}`.toLowerCase().includes(state.inputValue.trim().toLowerCase()))}
      onChange={(_, next) => { if (!readOnly && (!next || next.task)) onChange(next?.task || null) }}
      noOptionsText={workpointId ? '当前分项没有匹配任务' : '没有匹配任务，可暂不关联'}
      renderOption={(props, item) => <Box component="li" {...props} key={item.id} sx={{ display: 'block !important', overflowWrap: 'anywhere' }}><Typography variant="body2">{item.label}</Typography>{item.task && <Typography variant="caption" color="text.secondary" display="block">分项：{workpointLabels[item.task.workpoint_id] || '名称待核对'}</Typography>}{item.task && constructionTaskPlans(item.task) && <Typography variant="caption" color="text.secondary">P6：{constructionTaskPlans(item.task)}</Typography>}</Box>}
      renderInput={params => <TextField {...params} size="small" label="关联施工任务" placeholder="搜索任务编码、工序或P6作业" helperText={readOnly ? '原处置决定已固定任务；需调整时新增决定。' : value ? '按明确选择关联，不以分项推断；保存后才生效。' : '可暂不关联；同一分项多个任务需明确选择。'} />} />
    {error && <Alert severity="warning" action={<Button disabled={disabled} onClick={retry}>重读任务</Button>}>{error}。已记录关联保留，不自动改配。</Alert>}
    {mismatch && <Alert severity="warning">关联任务与当前分项不一致，请核对任务归属后明确选择。</Alert>}
  </Stack>
}
