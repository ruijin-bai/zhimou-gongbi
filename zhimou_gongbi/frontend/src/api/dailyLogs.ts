/** 日报 API — CRUD/submit/approve/return/bindImages */
import client from './client'
import type { DailyLog, DailyLogDetail, PaginatedResponse } from '../types'

export interface DailyLogListParams {
  page?: number
  page_size?: number
  project_id?: string
  workpoint_id?: string
  status?: string
  /** date=按日期倒序；attention=卡点优先（证据不全排前面） */
  sort?: 'date' | 'attention'
}

/** 今日待填分项候选（按施工连续性推导，供「确认式」填报） */
export interface ReportCandidate {
  workpoint_id: string
  name: string | null
  code: string | null
  /** 所属章节（父节点名，如 "BILL NO. 5 :PAVEMENT"） */
  chapter: string | null
  quantity_unit: string | null
  unit_price: number | null
  /** 来源：昨日填过 / 最近计划周涉及 / 本人近期高频 / 今日已填 */
  source: 'yesterday' | 'week_plan' | 'recent' | 'today'
  source_label: string
  reported_yesterday: boolean
  filled_today: boolean
  existing_log_id?: string | null
  log_status?: string | null
  last_report_date: string | null
  recent_report_count: number
  planned_quantity: number | null
  planned_output_value: number | null
  plan_owner: string | null
  week_done_quantity: number | null
  week_remaining_quantity?: number
  /** 计划剩余量 ÷ 剩余天数（单位一致时才给） */
  suggested_daily_quantity?: number
}

export interface ReportCandidates {
  target_date: string
  plan_week: string | null
  plan_week_note: string
  total: number
  filled_today: number
  candidates: ReportCandidate[]
}

export const dailyLogsApi = {
  list: (params: DailyLogListParams = {}) =>
    client.get('/daily-logs', { params }) as Promise<{ code: number; data: PaginatedResponse<DailyLog> }>,

  /** 今日待填分项候选 —— 让技术员「确认」而不是在几百项里「检索」 */
  reportCandidates: (params: { date?: string; project_id?: string; limit?: number } = {}) =>
    client.get('/daily-logs/report-candidates', { params }) as Promise<{ code: number; data: ReportCandidates }>,

  /** Tabs 计数：一次聚合（与列表同 project scope + 日期范围） */
  statusCounts: (params: { project_id?: string; start_date?: string; end_date?: string } = {}) =>
    client.get('/daily-logs/status-counts', { params }) as Promise<{
      code: number
      data: Record<string, number>
    }>,

  create: (data: any) =>
    client.post('/daily-logs', data) as Promise<{ code: number; data: DailyLog }>,

  createFromRecognition: (imageIds: string[], workpointId?: string, date?: string) =>
    client.post('/daily-logs/from-recognition', { image_ids: imageIds, workpoint_id: workpointId, date }) as Promise<{ code: number; data: DailyLog }>,

  fillFromRecognition: (id: string, expectedVersion: number) =>
    client.post(`/daily-logs/${id}/fill-from-recognition`, { expected_version: expectedVersion }) as Promise<{
      code: number; data: { filled_fields: string[]; version: number }
    }>,

  getDetail: (id: string) =>
    client.get(`/daily-logs/${id}`) as Promise<{ code: number; data: DailyLogDetail }>,

  getVersions: (id: string) =>
    client.get(`/daily-logs/${id}/versions`) as Promise<{ code: number; data: any[] }>,

  update: (id: string, data: any) =>
    client.patch(`/daily-logs/${id}`, data) as Promise<{ code: number; data: DailyLog }>,

  delete: (id: string) =>
    client.delete(`/daily-logs/${id}`) as Promise<{ code: number }>,

  submit: (id: string) =>
    client.post(`/daily-logs/${id}/submit`) as Promise<{ code: number; data: DailyLog }>,

  getReadiness: (id: string) =>
    client.get(`/daily-logs/${id}/readiness`) as Promise<{ code: number; data: { ready: boolean; missing: string[]; image_count: number; statistics_ready: boolean } }>,

  /** 内容留底校验：重算内容哈希与留底签名比对（intact / tampered / unsigned） */
  verify: (id: string) =>
    client.get(`/daily-logs/${id}/verification`) as Promise<{
      code: number
      data: {
        status: 'intact' | 'tampered' | 'unsigned'
        message: string
        revision?: number
        signed_at?: string | null
        signed_by?: string | null
        recorded_sha256?: string
        current_sha256?: string
        history: Array<{ revision: number; sha256: string; signed_at: string | null; signed_by: string | null }>
      }
    }>,

  /** 项目留底覆盖率：「数据有多少是可举证的」 */
  verificationSummary: (projectId?: string) =>
    client.get('/daily-logs/verification-summary', { params: { project_id: projectId } }) as Promise<{
      code: number
      data: {
        total: number; intact: number; tampered: number; unsigned: number
        coverage_percent: number; signature_revision_count: number; tampered_ids: string[]
      }
    }>,

  /** 批量复核：项目经理一次处理多篇日报（逐条独立，返回成功/失败明细） */
  batchReview: (ids: string[], action: 'approve' | 'return', reason?: string) =>
    client.post('/daily-logs/batch-review', { log_ids: ids, action, reason }) as Promise<{
      code: number; message: string; data: { succeeded: string[]; failed: { id: string; reason: string }[] }
    }>,

  /** 把日报「现场问题」登记为问题台账条目（打通发现→登记→整改→销项） */
  convertIssue: (id: string, data: { category?: string; risk_level?: string; responsibility?: string; deadline?: string } = {}) =>
    client.post(`/daily-logs/${id}/convert-issue`, data) as Promise<{
      code: number; message: string; data: { issue_id: string; created: boolean; title: string }
    }>,

  /** 复制同一分项上一条日报的常用字段（天气/部位/工序/班组/机械/次日计划） */
  copyFromPrevious: (id: string) =>
    client.post(`/daily-logs/${id}/copy-from-previous`) as Promise<{
      code: number; message: string
      data: { copied_fields: string[]; source_date: string | null; log: DailyLogDetail }
    }>,

  /** 审核通过。expectedVersion = 复核台展示时的版本，服务端据此拒绝"批旧内容" */
  approve: (id: string, expectedVersion?: number) =>
    client.post(`/daily-logs/${id}/approve`, {
      expected_version: expectedVersion ?? null,
    }) as Promise<{ code: number; data: DailyLog }>,

  return: (id: string, reason: string, expectedVersion?: number) =>
    client.post(`/daily-logs/${id}/return`, {
      reason, expected_version: expectedVersion ?? null,
    }) as Promise<{ code: number; data: DailyLog }>,

  bindImages: (id: string, imageIds: string[]) =>
    client.post(`/daily-logs/${id}/images`, { image_ids: imageIds }) as Promise<{ code: number }>,

  unbindImage: (id: string, imageId: string) =>
    client.delete(`/daily-logs/${id}/images/${imageId}`) as Promise<{ code: number }>,
}
