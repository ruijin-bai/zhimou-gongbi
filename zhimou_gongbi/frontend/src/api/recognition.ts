/** 识别 API — recognize/results/review/status */
import client from './client'
import type { RecognitionResult, AIStatus, RecognitionJob } from '../types'

export const recognitionApi = {
  getStatus: () =>
    client.get('/recognition/status') as Promise<{ code: number; data: AIStatus }>,

  recognize: (imageId: string) =>
    client.post('/recognition/recognize', { image_id: imageId }) as Promise<{ code: number; data: RecognitionResult }>,

  recognizeBatch: (imageIds: string[]) =>
    client.post('/recognition/recognize-batch', { image_ids: imageIds }) as Promise<{ code: number; data: RecognitionResult[] }>,

  getResult: (imageId: string) =>
    client.get(`/recognition/results/${imageId}`) as Promise<{ code: number; data: RecognitionResult }>,

  updateResult: (resultId: string, data: Partial<RecognitionResult>) =>
    client.patch(`/recognition/results/${resultId}`, data) as Promise<{ code: number; data: RecognitionResult }>,

  confirmResult: (resultId: string, note?: string) =>
    client.post(`/recognition/results/${resultId}/confirm`, { note: note || null }) as Promise<{ code: number; data: RecognitionResult }>,

  rejectResult: (resultId: string, note: string) =>
    client.post(`/recognition/results/${resultId}/reject`, { note }) as Promise<{ code: number; data: RecognitionResult }>,

  getJobs: (imageId: string) =>
    client.get('/recognition/jobs', { params: { image_id: imageId, page_size: 1 } }) as Promise<{ code: number; data: { items: RecognitionJob[] } }>,

  retryJob: (jobId: string) =>
    client.post(`/recognition/jobs/${jobId}/retry`) as Promise<{ code: number; data: RecognitionResult }>,
}
