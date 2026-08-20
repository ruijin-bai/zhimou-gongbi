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
  id: string
  project_id: string
  workpoint_id: string
  original_filename?: string | null
  file_size?: string | null
  capture_time?: string | null
  recognition_status: string
  remark?: string | null
  created_at: string
}

export interface QueuedFile {
  blob: Blob
  name: string
  type: string
  size: number
  lastModified: number
}

export interface QueuedUpload {
  id: string
  createdAt: string
  projectId: string
  projectName: string
  workpointId: string
  workpointPath: string
  captureTime: string
  remark: string
  location: LocationData | null
  files: QueuedFile[]
  status: 'pending' | 'failed'
  error?: string
}
