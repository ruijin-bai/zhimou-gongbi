/** 受控配置模板复用；两个项目均显式鉴权，不应用任何配置。 */
import client from './client'
import type { EffectStudy } from './effects'
import type { ApiResponse, SourceKind } from '../types'

export const configurationStageCodes = ['dictionary', 'units', 'p6_source', 'roles', 'ai', 'report_template', 'backup', 'restore', 'trial'] as const
export type ConfigurationStageCode = typeof configurationStageCodes[number]
export type ConfigurationQualityCode = 'target_scope' | 'traceable_basis' | 'step_requirements' | 'unknown_preserved'
export type ConfigurationUnit = 'm' | 'm2' | 'm3' | 'kg' | 't' | 'pcs' | 'h' | 'day' | '%'
export interface PortableConfiguration {
  dictionary: 'civil_basics' | 'empty'
  units: ConfigurationUnit[]
  p6_source: 'unselected' | 'xer' | 'xml' | 'xlsx'
  roles: 'standard_project_roles'
  ai: 'disabled' | 'single_image_review' | 'joint_image_review' | 'joint_image_p6_review'
  report_template: 'unselected' | 'daily' | 'weekly' | 'monthly'
  backup: 'unselected' | 'manual_private_backup'
  restore: 'unselected' | 'isolated_validation'
  trial: 'unselected' | 'manual_walkthrough' | 'paired_observation'
}
export interface PortableTemplate {
  schema_version: 1
  time_basis: 'stopwatch' | 'activity_log' | 'timesheet'
  comparison_control: 'observational' | 'parallel_roles'
  quality_codes: ConfigurationQualityCode[]
  configuration: PortableConfiguration
}
export interface ConfigurationImplementationStep {
  step_code: ConfigurationStageCode; label: string; pair_id: string
  planned_option: string | string[]; quality_codes: ConfigurationQualityCode[]; initial_state: 'unrecorded'
}
export interface EffectReusePreview {
  available: boolean; source_version: number; source_protocol_sha256: string; template_sha256: string | null
  portable_template: PortableTemplate | null; quality_criteria: string[]
  implementation_steps: ConfigurationImplementationStep[]; target_requirements: string[]
  message: string; configuration_applied: false; records_copied: false
}
export interface ReuseStudyInput {
  expected_source_version: number; expected_source_protocol_sha256: string; expected_template_sha256: string
  title: string; source_kind: SourceKind
}
export interface ReusedEffectStudy extends EffectStudy {
  reuse_status: 'draft_requires_target_selection'; configuration_applied: false
  measurements_copied: 0; reviews_copied: 0; attachments_copied: 0
}
export const configurationStageLabels: Record<ConfigurationStageCode, string> = {
  dictionary: '字典配置', units: '单位核对', p6_source: 'P6来源绑定', roles: '岗位核对', ai: 'AI使用配置',
  report_template: '报告模板', backup: '备份记录', restore: '恢复验证', trial: '试运行',
}
const optionLabels: Record<string, string> = {
  civil_basics: '土建基础字典', empty: '空字典，目标项目另行建立', unselected: '尚未选择',
  xer: 'XER文件', xml: 'XML文件', xlsx: 'Excel文件', standard_project_roles: '标准项目岗位（人员另选）',
  disabled: '暂不启用AI', single_image_review: '单图核查', joint_image_review: '当日多图核查', joint_image_p6_review: '多图、历史与P6对照',
  daily: '日报', weekly: '周报', monthly: '月报', manual_private_backup: '私有人工备份',
  isolated_validation: '隔离环境验证', manual_walkthrough: '人工走查', paired_observation: '配对观察记录',
  m: 'm', m2: 'm²', m3: 'm³', kg: 'kg', t: 't', pcs: '个', h: '小时', day: '天', '%': '%',
}
export const configurationOptionText = (value: string | string[]) => Array.isArray(value)
  ? value.map(item => optionLabels[item] || '未识别选项').join('、') : optionLabels[value] || '未识别选项'
export const configurationPairId = (code: ConfigurationStageCode) => `configuration:${code}`
export const matchesConfigurationStep = (pairId: string, code: ConfigurationStageCode) => {
  const base = configurationPairId(code)
  return pairId === base || pairId.startsWith(`${base}:`) && pairId.length > base.length + 1
}

const object = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value)
const choice = (value: unknown, choices: readonly string[]) => typeof value === 'string' && choices.includes(value)
const distinctChoices = (value: unknown, choices: readonly string[]) => Array.isArray(value) && value.length > 0
  && value.length <= choices.length && new Set(value).size === value.length && value.every(item => choice(item, choices))
/** 仅接受便携协议的已知字段；不读取任意历史 protocol 作为可复制配置。 */
export function readPortableTemplate(value: unknown): PortableTemplate | null {
  if (!object(value) || value.schema_version !== 1 || Object.keys(value).some(key => !['schema_version', 'time_basis', 'comparison_control', 'quality_codes', 'configuration'].includes(key))
    || 'configuration' in value && !object(value.configuration)) return null
  // 与PortableTemplate的缺省计划一致；这些选项不表示目标配置已实施。
  const template = {
    schema_version: 1, time_basis: 'stopwatch', comparison_control: 'observational',
    quality_codes: ['target_scope', 'traceable_basis', 'step_requirements', 'unknown_preserved'],
    ...value,
    configuration: {
      dictionary: 'civil_basics', units: ['m', 'm2', 'm3', 't', 'pcs'], p6_source: 'unselected',
      roles: 'standard_project_roles', ai: 'disabled', report_template: 'unselected',
      backup: 'unselected', restore: 'unselected', trial: 'unselected',
      ...(object(value.configuration) ? value.configuration : {}),
    },
  }
  if (template.schema_version !== 1 || !choice(template.time_basis, ['stopwatch', 'activity_log', 'timesheet'])
    || !choice(template.comparison_control, ['observational', 'parallel_roles'])
    || !distinctChoices(template.quality_codes, ['target_scope', 'traceable_basis', 'step_requirements', 'unknown_preserved'])) return null
  const options = template.configuration
  if (Object.keys(options).length !== configurationStageCodes.length || Object.keys(options).some(key => !configurationStageCodes.includes(key as ConfigurationStageCode))
    || !choice(options.dictionary, ['civil_basics', 'empty']) || !distinctChoices(options.units, ['m', 'm2', 'm3', 'kg', 't', 'pcs', 'h', 'day', '%'])
    || !choice(options.p6_source, ['unselected', 'xer', 'xml', 'xlsx']) || options.roles !== 'standard_project_roles'
    || !choice(options.ai, ['disabled', 'single_image_review', 'joint_image_review', 'joint_image_p6_review'])
    || !choice(options.report_template, ['unselected', 'daily', 'weekly', 'monthly'])
    || !choice(options.backup, ['unselected', 'manual_private_backup']) || !choice(options.restore, ['unselected', 'isolated_validation'])
    || !choice(options.trial, ['unselected', 'manual_walkthrough', 'paired_observation'])) return null
  return template as unknown as PortableTemplate
}
const path = (sourceStudyId: string) => `/effects/studies/${encodeURIComponent(sourceStudyId)}`
const projectParams = (projectId: string, sourceProjectId: string) => ({ project_id: projectId, source_project_id: sourceProjectId })
export const effectReuseApi = {
  preview: (projectId: string, sourceProjectId: string, sourceStudyId: string, signal?: AbortSignal) =>
    client.get(`${path(sourceStudyId)}/reuse-preview`, { params: projectParams(projectId, sourceProjectId), signal }) as Promise<ApiResponse<EffectReusePreview>>,
  createCopy: (projectId: string, sourceProjectId: string, sourceStudyId: string, input: ReuseStudyInput, signal?: AbortSignal) =>
    client.post(`${path(sourceStudyId)}/reuse`, input, { params: projectParams(projectId, sourceProjectId), signal }) as Promise<ApiResponse<ReusedEffectStudy>>,
}
