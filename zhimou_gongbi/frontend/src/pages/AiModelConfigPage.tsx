/** AiModelConfigPage — 系统管理 · 模型配置（AI 识别多模态大模型，保存即热更新） */
import React, { useState, useEffect, useCallback } from 'react'
import {
  Box, Card, CardContent, Typography, Chip, TextField, MenuItem,
  FormControl, InputLabel, Select, Alert, Stack, Button,
} from '@mui/material'
import PageHeader from '../components/common/PageHeader'
import { aiConfigApi } from '../api/aiConfig'
import { useAuth } from '../hooks/useAuth'

const PROVIDER_OPTIONS = [
  { value: 'jiaorong', label: '交融' },
  { value: 'glm-4v', label: '智谱 GLM-4V' },
  { value: 'qwen-vl', label: '通义千问 VL' },
  { value: 'gpt-4o', label: 'GPT-4o (OpenAI)' },
]

// 各供应商可选的多模态模型白名单（防止误填文本模型导致图片识别超时失败）
// 注：kimi 系为文本模型，不支持图像输入，严禁用于图片识别
const MODEL_OPTIONS: Record<string, { value: string; label: string; note?: string }[]> = {
  jiaorong: [
    { value: 'jiaorong-qwen3-vl-32b-instruct', label: 'Qwen3-VL-32B（推荐，多模态）' },
    { value: 'jiaorong-glm-4.6v', label: 'GLM-4.6V（多模态）' },
  ],
  'glm-4v': [
    { value: 'glm-4v', label: 'GLM-4V（默认）' },
    { value: 'glm-4v-plus', label: 'GLM-4V-Plus' },
  ],
  'qwen-vl': [
    { value: 'qwen-vl-plus', label: 'Qwen-VL-Plus' },
    { value: 'qwen-vl-max', label: 'Qwen-VL-Max' },
  ],
  'gpt-4o': [
    { value: 'gpt-4o', label: 'GPT-4o（默认）' },
    { value: 'gpt-4o-mini', label: 'GPT-4o-mini' },
  ],
}

const AiModelConfigPage: React.FC = () => {
  const { isAdmin } = useAuth()
  const [aiCfg, setAiCfg] = useState<any>(null)
  const [aiForm, setAiForm] = useState({ provider: 'jiaorong', api_key: '', api_base_url: '', model: '' })
  const [aiSaving, setAiSaving] = useState(false)
  const [aiMsg, setAiMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null)

  const loadAi = useCallback(async () => {
    try {
      const res = await aiConfigApi.get()
      const d = res.data
      setAiCfg(d)
      setAiForm({
        provider: d.provider || 'jiaorong',
        api_key: '', // 不回显明文
        api_base_url: d.api_base_url || '',
        model: d.model || '',
      })
    } catch {
      // 忽略：非管理员或无配置
    }
  }, [])

  useEffect(() => { if (isAdmin) loadAi() }, [isAdmin, loadAi])

  const handleSaveAi = async () => {
    setAiSaving(true)
    setAiMsg(null)
    try {
      const res = await aiConfigApi.update({
        provider: aiForm.provider,
        api_key: aiForm.api_key,
        api_base_url: aiForm.api_base_url,
        model: aiForm.model,
      })
      setAiCfg(res.data)
      setAiForm((f) => ({ ...f, api_key: '' }))
      setAiMsg({ type: 'ok', text: res.message || 'AI 配置已保存并热更新' })
    } catch (err: any) {
      setAiMsg({ type: 'err', text: err?.message || '保存失败' })
    } finally {
      setAiSaving(false)
    }
  }

  if (!isAdmin) {
    return <Box><Typography sx={{ color: '#5A6675' }}>仅管理员可访问模型配置</Typography></Box>
  }

  return (
    <Box>
      <PageHeader title="模型配置" subtitle="AI 识别多模态大模型 · 保存即热更新" />
      <Card sx={{ mb: 2 }}>
        <CardContent>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5, flexWrap: 'wrap' }}>
            <Typography variant="h6" sx={{ color: '#1F2933' }}>模型配置（AI 识别）</Typography>
            {aiCfg?.status && (
              <Chip
                size="small"
                label={aiCfg.status.mode === 'real' ? '真实 AI 调用' : '规则引擎降级'}
                sx={{
                  bgcolor: aiCfg.status.mode === 'real' ? 'rgba(46,125,91,0.12)' : 'rgba(245,124,0,0.12)',
                  color: aiCfg.status.mode === 'real' ? '#2E7D5B' : '#E65100',
                }}
              />
            )}
          </Box>
          <Typography variant="body2" sx={{ color: '#5A6675', mb: 2 }}>
            在此配置多模态大模型。保存后立即生效，无需重启服务。API Key 仅存储于服务端数据库，本页不回显明文。
          </Typography>

          {aiMsg && (
            <Alert severity={aiMsg.type === 'ok' ? 'success' : 'error'} sx={{ mb: 2 }} onClose={() => setAiMsg(null)}>
              {aiMsg.text}
            </Alert>
          )}

          <Stack spacing={2} sx={{ maxWidth: 640 }}>
            <FormControl fullWidth>
              <InputLabel>AI 供应商</InputLabel>
              <Select
                label="AI 供应商"
                value={aiForm.provider}
                onChange={(e) => setAiForm({ ...aiForm, provider: e.target.value })}
              >
                {PROVIDER_OPTIONS.map((o) => (
                  <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>
                ))}
              </Select>
            </FormControl>

            <TextField
              label="API Key"
              type="password"
              autoComplete="off"
              value={aiForm.api_key}
              placeholder={aiCfg?.api_key_set ? `已配置（${aiCfg.api_key_masked}），留空表示不修改` : '请输入 API Key'}
              helperText="交融 MaaS 使用 ZHIMOU_AI_API_KEY；留空表示不修改现有 Key"
              onChange={(e) => setAiForm({ ...aiForm, api_key: e.target.value })}
            />

            <TextField
              label="API Base URL"
              value={aiForm.api_base_url}
              placeholder="如 https://c4ai.ccccltd.cn/api/compatible/v1"
              onChange={(e) => setAiForm({ ...aiForm, api_base_url: e.target.value })}
            />

            <FormControl fullWidth>
              <InputLabel>多模态模型（图片识别专用）</InputLabel>
              <Select
                label="多模态模型（图片识别专用）"
                value={aiForm.model}
                onChange={(e) => setAiForm({ ...aiForm, model: e.target.value })}
                // 切换供应商时若当前模型不在新白名单，清空
                onOpen={() => {
                  const allowed = (MODEL_OPTIONS[aiForm.provider] || []).map((o) => o.value)
                  if (aiForm.model && !allowed.includes(aiForm.model)) {
                    setAiForm((f) => ({ ...f, model: '' }))
                  }
                }}
              >
                {(MODEL_OPTIONS[aiForm.provider] || []).map((o) => (
                  <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>
                ))}
                {/* 当前已存但不在白名单的旧值（兼容历史配置），红字标注 */}
                {aiForm.model && !(MODEL_OPTIONS[aiForm.provider] || []).some((o) => o.value === aiForm.model) && (
                  <MenuItem value={aiForm.model} sx={{ color: '#C0392B' }}>
                    ⚠️ {aiForm.model}（非多模态模型，图片识别会失败，请改选上方选项）
                  </MenuItem>
                )}
              </Select>
              <Typography variant="caption" sx={{ color: '#E65100', mt: 0.5, display: 'block' }}>
                仅可选多模态视觉模型；文本模型（如 kimi 系）不支持图像输入，会导致识别超时失败。
              </Typography>
            </FormControl>

            <Box>
              <Button variant="contained" onClick={handleSaveAi} disabled={aiSaving}>
                {aiSaving ? '保存中…' : '保存并热更新'}
              </Button>
            </Box>

            {aiCfg?.status && (
              <Typography variant="caption" sx={{ color: '#5A6675' }}>
                当前供应商：{aiCfg.status.provider} ｜ Key 已配置：{aiCfg.status.api_key_configured ? '是' : '否'} ｜ 可用：{aiCfg.status.available ? '是' : '否'}
              </Typography>
            )}
          </Stack>
        </CardContent>
      </Card>
    </Box>
  )
}

export default AiModelConfigPage
