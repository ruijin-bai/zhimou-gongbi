/** 分项 API — 分项树 CRUD / tree */
import client from './client'
import type { Workpoint, WorkpointNode, OutputValueItem, OutputValueSummary } from '../types'

export interface LedgerAmountGroup {
  currency: string | null
  source_kind: string
  amount: number | string | null
}
export interface LedgerQuantityGroup {
  work_task_id: string
  metric_code: string
  unit: string | null
  source_kind: string
  net_quantity: number | string | null
  entry_count?: number
}
export interface LedgerOutputValueItem extends OutputValueItem {
  currency?: string | null
  amounts?: LedgerAmountGroup[]
  actuals?: LedgerQuantityGroup[]
  source_kinds?: string[]
  entries_without_price?: number
}
export interface LedgerOutputValueSummary extends Omit<OutputValueSummary, 'total_output_value' | 'total_completed_value' | 'items'> {
  total_output_value: number | null
  total_completed_value: number | null
  currency?: string | null
  amounts?: LedgerAmountGroup[]
  basis: string
  as_of?: string | null
  fact_cutoff?: string | null
  items: LedgerOutputValueItem[]
  approved_logs_without_ledger?: { id: string; source_kind: string; reason: string }[]
  notes?: string[]
}
export interface LedgerOutputValueScope { as_of?: string; fact_cutoff?: string }

export const workpointsApi = {
  /** 平列表（父节点下拉选择用） */
  list: (status?: string, projectId?: string) =>
    client.get('/workpoints', { params: { status, project_id: projectId } }) as Promise<{ code: number; data: Workpoint[] }>,

  /** 分项工程树（已组装 children[]） */
  getTree: (projectId?: string) =>
    client.get('/workpoints/tree', { params: { project_id: projectId } }) as Promise<{ code: number; data: WorkpointNode[] }>,

  /** 单个分项详情（日报编辑取 BOQ 单价/合同单位，用于产值自动计算与单位受控下拉） */
  getDetail: (id: string) =>
    client.get(`/workpoints/${id}`) as Promise<{ code: number; data: Workpoint }>,

  create: (data: Partial<Workpoint>) =>
    client.post('/workpoints', data) as Promise<{ code: number; data: Workpoint }>,

  update: (id: string, data: Partial<Workpoint>) =>
    client.patch(`/workpoints/${id}`, data) as Promise<{ code: number; data: Workpoint }>,

  delete: (id: string) =>
    client.delete(`/workpoints/${id}`) as Promise<{ code: number; message?: string; data?: { deleted: number } }>,

  /** 可选：按子节点工程量加权自动折算父节点形象进度% */
  rollupProgress: (id: string) =>
    client.post(`/workpoints/${id}/rollup-progress`) as Promise<{ code: number; data: Workpoint }>,

  /** 截点内任务实绩账本；金额按币种/来源分组，旧清单金额没有币种依据。 */
  getOutputValueSummary: (projectId?: string, includeEmpty = false, scope: LedgerOutputValueScope = {}) =>
    client.get('/workpoints/output-value-summary', { params: { project_id: projectId, include_empty: includeEmpty, ...scope } }) as Promise<{ code: number; data: LedgerOutputValueSummary }>,

  /** 下载工程量清单导入模板（国标编码：单项→单位→分部→分项→检验批） */
  downloadBoqTemplate: () =>
    client.get('/workpoints/boq-template', { responseType: 'blob' }),

  /** 上传工程量清单 Excel → 生成/更新分项树 */
  importBoq: (projectId: string, file: File) => {
    const fd = new FormData()
    fd.append('project_id', projectId)
    fd.append('file', file)
    return client.post('/workpoints/boq-import', fd, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }) as Promise<{ code: number; message: string; data: { created: number; updated: number } }>
  },

  /** 清单解析预览：自动识别列映射 + 解析结果（供编辑纠错） */
  previewBoq: (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return client.post('/workpoints/boq-preview', fd, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }) as Promise<{ code: number; message: string; data: { columns: Record<string, number>; items: BoqItem[] } }>
  },

  /** 按人工纠错后的清单项导入 */
  importBoqItems: (projectId: string, items: BoqItem[]) =>
    client.post('/workpoints/boq-import-items', { project_id: projectId, items }) as Promise<{ code: number; message: string; data: { created: number; updated: number } }>,
}

export interface BoqItem {
  code: string
  name: string
  description?: string | null
  quantity_unit?: string | null
  quantity_value?: number | null
  unit_price?: number | null
  node_type?: string
}
