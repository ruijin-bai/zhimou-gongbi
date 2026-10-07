export interface UserBrief {
  id: string
  username: string
  full_name: string
  role: string
}

export interface Project {
  id: string
  name: string
  code: string
  location?: string | null
  status: string
  is_active: boolean
}

export type NodeType = 'single_item' | 'unit' | 'division' | 'subdivision' | 'inspection_batch'

export interface WorkpointNode {
  id: string
  name: string
  code?: string | null
  node_type: NodeType
  status: string
  children: WorkpointNode[]
}

export interface WorkpointLeaf {
  id: string
  name: string
  code?: string | null
  path: string
}

export interface LocationData {
  latitude: number
  longitude: number
  accuracy: number | null
}

export interface SiteImage {
  uploader_name?: string | null
  file_type?: string | null
  id: string
  project_id: string
  workpoint_id: string
  original_filename?: string | null
  file_size?: string | null
  capture_time?: string | null
  recognition_status: string
  remark?: string | null
  created_at: string
  uploaded_by?: string
}

export interface MobileWorkTask {
  id: string
  project_id: string
  workpoint_id: string
  process_code: string
  process_name: string | null
  unit: string | null
  target_quantity: number | null
  status: string
  plans: { mapping_id: string; task_code: string; task_name: string; allocation_ratio: number }[]
}

export interface MobileDailyLogRecord {
  id: string
  project_id: string
  workpoint_id: string
  work_task_id: string | null
  date: string
  created_by: string
  status: string
  updated_at: string
  version: number
  process: string | null
  completion: string | null
  issues: string | null
  quantity_done: number | null
  quantity_unit: string | null
  personnel_count: number | null
  machinery_count: number | null
  image_count: number
  images?: { id: string }[]
  last_return?: { reason: string; returned_at?: string; operator_name?: string } | null
}

export interface QueuedFile {
  blob: Blob
  name: string
  type: string
  size: number
  lastModified: number
}

export interface QueuedUpload {
  confirmedFiles?: {index:number;image:SiteImage}[]
  id: string
  createdAt: string
  /** 采集账号：续传时必须与当前登录账号一致，否则不允许用当前身份上传 */
  ownerId: string
  ownerName: string
  projectId: string
  projectName: string
  workpointId: string
  workpointPath: string
  /** 业务侧稳定幂等键根：一次采集任务一个，重试不变 */
  clientRecordId: string
  reportDate?: string
  captureTime: string
  remark: string
  location: LocationData | null
  files: QueuedFile[]
  status: 'pending' | 'failed'
  error?: string
}
