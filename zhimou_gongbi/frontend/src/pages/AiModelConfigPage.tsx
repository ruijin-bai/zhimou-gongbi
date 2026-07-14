/** AiModelConfigPage — 系统设置 · 模型配置（AI 识别多模态大模型，保存即热更新） */
import React, { useState, useEffect, useCallback } from 'react'
import {
  Box, Card, CardContent, Typography, Chip, TextField, MenuItem,
  FormControl, InputLabel, Select, Alert, Stack, Button,
} from '@mui/material'
import PageHeader from '../components/common/PageHeader'
import { aiConfigApi } from '../api/aiConfig'
import { useAuth } from '../hooks/useAuth'

const PROVIDER_OPTIONS = [
  { value: 'jiaorong', label: '交融 MaaS（jiaorong-qwen3-vl 多模态）' },
  { value: 'glm-4v', label: '智谱 GLM-4V' },
  { value: 'qwen-vl', label: '通义千问 VL' },
  { value: 'gpt-4o', label: 'GPT-4o (OpenAI)' },
]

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

            <TextField
              label="模型名（可选）"
              value={aiForm.model}
              placeholder="如 jiaorong-qwen3-vl-32b-instruct，留空用供应商默认"
              onChange={(e) => setAiForm({ ...aiForm, model: e.target.value })}
            />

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
