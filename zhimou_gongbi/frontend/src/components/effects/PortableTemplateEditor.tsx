import React from 'react'
import { Box, Checkbox, FormControlLabel, MenuItem, Stack, Switch, TextField, Typography } from '@mui/material'
import {
  configurationStageCodes, configurationStageLabels, readPortableTemplate,
  type ConfigurationQualityCode, type ConfigurationUnit, type PortableConfiguration, type PortableTemplate,
} from '../../api/effectReuse'

export interface PortableTemplateEditorProps {
  value: PortableTemplate | null
  onChange: (value: PortableTemplate | null) => void
  disabled: boolean
}

/** 创建的是待实施的协议选项，不建立业务配置或人员绑定。 */
export const createDefaultPortableTemplate = (): PortableTemplate => ({
  schema_version: 1,
  time_basis: 'stopwatch',
  comparison_control: 'observational',
  quality_codes: ['target_scope', 'traceable_basis', 'step_requirements', 'unknown_preserved'],
  configuration: {
    dictionary: 'civil_basics', units: ['m', 'm2', 'm3', 't', 'pcs'], p6_source: 'unselected',
    roles: 'standard_project_roles', ai: 'disabled', report_template: 'unselected',
    backup: 'unselected', restore: 'unselected', trial: 'unselected',
  },
})

interface Choice<T extends string> { value: T; label: string }
type SingleConfigurationKey = Exclude<keyof PortableConfiguration, 'units'>
const configurationChoices = {
  dictionary: [{ value: 'civil_basics', label: '土建基础字典' }, { value: 'empty', label: '空字典，目标项目另行建立' }],
  p6_source: [{ value: 'unselected', label: '尚未选择' }, { value: 'xer', label: 'XER文件' }, { value: 'xml', label: 'XML文件' }, { value: 'xlsx', label: 'Excel文件' }],
  roles: [{ value: 'standard_project_roles', label: '标准项目岗位（人员另选）' }],
  ai: [{ value: 'disabled', label: '暂不启用AI' }, { value: 'single_image_review', label: '单图核查' }, { value: 'joint_image_review', label: '当日多图核查' }, { value: 'joint_image_p6_review', label: '多图、历史与P6对照' }],
  report_template: [{ value: 'unselected', label: '尚未选择' }, { value: 'daily', label: '日报' }, { value: 'weekly', label: '周报' }, { value: 'monthly', label: '月报' }],
  backup: [{ value: 'unselected', label: '尚未选择' }, { value: 'manual_private_backup', label: '私有人工备份' }],
  restore: [{ value: 'unselected', label: '尚未选择' }, { value: 'isolated_validation', label: '隔离环境验证' }],
  trial: [{ value: 'unselected', label: '尚未选择' }, { value: 'manual_walkthrough', label: '人工走查' }, { value: 'paired_observation', label: '配对观察记录' }],
} satisfies { [K in SingleConfigurationKey]: Choice<PortableConfiguration[K]>[] }
const units: Choice<ConfigurationUnit>[] = [
  { value: 'm', label: 'm' }, { value: 'm2', label: 'm²' }, { value: 'm3', label: 'm³' },
  { value: 'kg', label: 'kg' }, { value: 't', label: 't' }, { value: 'pcs', label: '个' },
  { value: 'h', label: '小时' }, { value: 'day', label: '天' }, { value: '%', label: '%' },
]
const qualityChoices: Choice<ConfigurationQualityCode>[] = [
  { value: 'target_scope', label: '目标项目范围正确' },
  { value: 'traceable_basis', label: '配置依据可追溯' },
  { value: 'step_requirements', label: '本步骤要求已核对' },
  { value: 'unknown_preserved', label: '未知项明确保留' },
]
const timeChoices: Choice<PortableTemplate['time_basis']>[] = [
  { value: 'stopwatch', label: '主动计时（可暂停）' },
  { value: 'activity_log', label: '操作记录核算' },
  { value: 'timesheet', label: '工时表核算' },
]
const comparisonChoices: Choice<PortableTemplate['comparison_control']>[] = [
  { value: 'observational', label: '观察记录' },
  { value: 'parallel_roles', label: '计划由不同岗位配对观察' },
]

const PortableTemplateEditor: React.FC<PortableTemplateEditorProps> = ({ value, onChange, disabled }) => {
  // 旧空对象即使被上游强制转换类型，也不能在编辑器里自动成为有效模板。
  const template = value?.schema_version === 1 ? readPortableTemplate(value) : null
  const selectConfiguration = (key: SingleConfigurationKey, rawValue: string) => {
    if (disabled || !template) return
    const selected = configurationChoices[key].find(option => option.value === rawValue)
    if (selected) onChange({ ...template, configuration: { ...template.configuration, [key]: selected.value } })
  }
  const selectUnits = (rawValue: unknown) => {
    if (disabled || !template) return
    const selected = Array.isArray(rawValue) ? rawValue : typeof rawValue === 'string' ? rawValue.split(',') : []
    const next = units.filter(option => selected.includes(option.value)).map(option => option.value)
    if (next.length > 0 && next.length === selected.length) {
      onChange({ ...template, configuration: { ...template.configuration, units: next } })
    }
  }
  const toggleQuality = (code: ConfigurationQualityCode, checked: boolean) => {
    if (disabled || !template) return
    const next = qualityChoices.filter(option => option.value === code ? checked : template.quality_codes.includes(option.value)).map(option => option.value)
    if (next.length > 0) onChange({ ...template, quality_codes: next })
  }

  return <Stack spacing={1.5} sx={{ border: 1, borderColor: 'divider', borderRadius: 1, p: 1.5 }}>
    <Box>
      <Typography component="h3" variant="subtitle2">可复用配置模板</Typography>
      <Typography variant="body2" color="text.secondary">这里只保存实施计划。复制后须在目标项目重新选人、确认资料并逐项登记实际工作；不会自动应用配置。</Typography>
    </Box>
    <FormControlLabel
      sx={{ m: 0 }}
      control={<Switch id="portable-enabled" size="small" checked={!!template} disabled={disabled}
        inputProps={{ 'aria-label': '建立可复用配置模板' }}
        onChange={(_, checked) => { if (!disabled) onChange(checked ? createDefaultPortableTemplate() : null) }} />}
      label="为本协议保存受控复用模板"
    />
    {!template ? <Typography variant="body2" color="text.secondary">未建立模板。本协议暂不能作为配置复用来源；开启后可选择以下计划选项。</Typography> : <>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 1.5 }}>
        {configurationStageCodes.map(code => code === 'units'
          ? <TextField key={code} id="portable-units" label={configurationStageLabels[code]} select size="small" fullWidth
            value={template.configuration.units} disabled={disabled}
            SelectProps={{ multiple: true, renderValue: selected => (selected as ConfigurationUnit[]).map(unit => units.find(option => option.value === unit)?.label || unit).join('、') }}
            onChange={e => selectUnits(e.target.value)} helperText="至少保留一个单位，目标项目仍须核对。">
            {units.map(option => <MenuItem key={option.value} value={option.value} disabled={template.configuration.units.length === 1 && template.configuration.units.includes(option.value)}>
              <Checkbox size="small" checked={template.configuration.units.includes(option.value)} />{option.label}
            </MenuItem>)}
          </TextField>
          : <TextField key={code} id={`portable-${code}`} label={configurationStageLabels[code]} select size="small" fullWidth
            value={template.configuration[code]} disabled={disabled} onChange={e => selectConfiguration(code, e.target.value)}
            helperText={code === 'roles' ? '仅复用岗位类别，不复制任何人员。' : undefined}>
            {configurationChoices[code].map(option => <MenuItem key={option.value} value={option.value}>{option.label}</MenuItem>)}
          </TextField>)}
        <TextField id="portable-time_basis" label="计划工时记录方式" select size="small" fullWidth value={template.time_basis} disabled={disabled}
          onChange={e => { const option = timeChoices.find(item => item.value === e.target.value); if (!disabled && option) onChange({ ...template, time_basis: option.value }) }}>
          {timeChoices.map(option => <MenuItem key={option.value} value={option.value}>{option.label}</MenuItem>)}
        </TextField>
        <TextField id="portable-comparison_control" label="计划观察方式" select size="small" fullWidth value={template.comparison_control} disabled={disabled}
          onChange={e => { const option = comparisonChoices.find(item => item.value === e.target.value); if (!disabled && option) onChange({ ...template, comparison_control: option.value }) }}
          helperText="实际操作人、顺序和独立复核须在目标项目另行确认。">
          {comparisonChoices.map(option => <MenuItem key={option.value} value={option.value}>{option.label}</MenuItem>)}
        </TextField>
      </Box>
      <Box>
        <Typography variant="body2">计划质量检查（至少一项）</Typography>
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
          {qualityChoices.map(option => <FormControlLabel key={option.value} sx={{ m: 0 }} label={option.label}
            control={<Checkbox id={`portable-quality-${option.value}`} size="small" checked={template.quality_codes.includes(option.value)}
              disabled={disabled || template.quality_codes.length === 1 && template.quality_codes.includes(option.value)}
              onChange={e => toggleQuality(option.value, e.target.checked)} />} />)}
        </Box>
      </Box>
    </>}
  </Stack>
}

export default PortableTemplateEditor
