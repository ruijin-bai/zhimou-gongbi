import client from './client'
export type ImageCheck = 'edge_protection' | 'excavation' | 'access' | 'material_surface' | 'visible_crack' | 'work_area'
export interface ImageClueRequest { project_id: string; image_id: string; request_id: string; checks: ImageCheck[] }
export interface ImageClueCandidate { category: 'safety' | 'quality'; check: ImageCheck; description: string; image_id: string; region?: { x: number; y: number; width: number; height: number } | null; evidence_text: string; limitations: string; suggested_check: string }
export interface ImageClueAction { request_id: string; decision: 'confirm' | 'reject'; title?: string; risk_level?: 'low' | 'medium' | 'high' | 'critical'; reason?: string }
export interface ImageClueDecision { id: string; run_id: string; clue_index: number; decision: 'confirm' | 'reject'; actor_id: string; at: string; request_id: string; reason: string | null; issue_id: string | null }
export interface ImageClueRun {
  id: string; project_id: string; actor_id: string; request_id: string; capability: string; state: 'queued' | 'running' | 'succeeded' | 'failed'; error_code?: string | null; attempts: number; reused_run_id?: string | null
  image: { id: string; sha256: string; time_verified: boolean; location_verified: boolean }; checks: ImageCheck[]; decisions: ImageClueDecision[]
  output?: { clues: ImageClueCandidate[]; advisory_only: boolean; result_label: string; image_sha256: string; observation_id: string; recognition_job_id: string } | null
  source_trace: { run_id: string; model: string | null; provider: string | null; usage: Record<string, number> | null; attempts: number; prompt_version: string; schema_version: string; input_sha256: string }
  reservation_basis: string
}
export const imageClues = {
  create: (body: ImageClueRequest): Promise<{ data: ImageClueRun }> => client.post('/ai-runs/image-clues', body, { timeout: 8000 }),
  get: (id: string): Promise<{ data: ImageClueRun }> => client.get(`/ai-runs/image-clues/${encodeURIComponent(id)}`, { timeout: 8000 }),
  list: (project_id: string, image_id: string): Promise<{ data: ImageClueRun[] }> => client.get('/ai-runs/image-clues', { params: { project_id, image_id } }),
  decide: (id: string, index: number, body: ImageClueAction): Promise<{ data: ImageClueDecision }> => client.post(`/ai-runs/image-clues/${encodeURIComponent(id)}/${index}/decision`, body, { timeout: 8000 }),
}
