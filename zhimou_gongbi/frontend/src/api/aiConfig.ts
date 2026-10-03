/**
 * aiConfig — 系统 AI 模型/API 配置（仅管理员）
 * GET  /system/ai-config  脱敏配置 + 运行时状态
 * PUT  /system/ai-config  保存并热更新
 */
import client from './client'

export interface AIConfigStatus {
  provider: string
  mode: 'real' | 'fallback'
  available: boolean
  api_key_configured: boolean
}

export interface AIConfig {
  provider: string
  api_key_set: boolean
  api_key_masked: string
  api_base_url: string
  model: string
  status: AIConfigStatus
}

export interface AIConfigUpdate {
  provider: string
  api_key?: string
  api_base_url: string
  model: string
}

export const aiConfigApi = {
  get: () => client.get('/system/ai-config') as Promise<{ code: number; message: string; data: AIConfig }>,
  update: (data: AIConfigUpdate) => client.put('/system/ai-config', data) as Promise<{ code: number; message: string; data: AIConfig }>,
}
