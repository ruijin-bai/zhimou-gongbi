/** AiModelConfigPage — 系统管理 · 模型配置（AI 识别多模态大模型，保存即热更新） */
import React, { useState, useEffect, useCallback, useRef } from 'react'
import {
  Box, Paper, Grid, Typography, Chip, TextField, MenuItem,
  FormControl, InputLabel, Select, Alert, Stack, Button,
} from '@mui/material'
import PageHeader from '../components/common/PageHeader'
import { aiConfigApi } from '../api/aiConfig'
import { useAuth } from '../hooks/useAuth'
import { useUIContext } from '../store/UIContext'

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
  const { setUnsavedChanges, requestNavigation } = useUIContext()
  const baseline = useRef(JSON.stringify({ provider: 'jiaorong', api_key: '', api_base_url: '', model: '' }))
  const [aiCfg, setAiCfg] = useState<any>(null)
  const [aiForm, setAiForm] = useState({ provider: 'jiaorong', api_key: '', api_base_url: '', model: '' })
  const [aiSaving, setAiSaving] = useState(false)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [aiMsg, setAiMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null)

  const loadAi = useCallback(async () => {
    setLoading(true)
    setLoadError('')
    try {
      const res = await aiConfigApi.get()
      const d = res.data
      setAiCfg(d)
      baseline.current = JSON.stringify({ provider: d.provider || 'jiaorong', api_key: '', api_base_url: d.api_base_url || '', model: d.model || '' })
      setAiForm({
        provider: d.provider || 'jiaorong',
        api_key: '', // 不回显明文
        api_base_url: d.api_base_url || '',
        model: d.model || '',
      })
    } catch {
      setLoadError('配置加载失败，请重试。')
    } finally { setLoading(false) }
  }, [])

  useEffect(() => { if (isAdmin) loadAi() }, [isAdmin, loadAi])

  const handleSaveAi = async () => {
    if (aiSaving || loading || !aiForm.model) return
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
      baseline.current = JSON.stringify({ ...aiForm, api_key: '' })
      setAiForm((f) => ({ ...f, api_key: '' }))
      setAiMsg({ type: 'ok', text: res.message || 'AI 配置已保存并热更新' })
    } catch (err: any) {
      setAiMsg({ type: 'err', text: err?.message || '保存失败' })
    } finally {
      setAiSaving(false)
    }
  }

  const formState = JSON.stringify(aiForm)
  useEffect(() => {
    if (loading) return
    const dirty = formState !== baseline.current
    setUnsavedChanges(dirty || aiSaving, undefined, aiSaving ? { message: '模型配置正在保存，请等待完成。', blocked: true } : undefined)
    const guard = (event: BeforeUnloadEvent) => { if (dirty || aiSaving) { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', guard)
    return () => { setUnsavedChanges(false); window.removeEventListener('beforeunload', guard) }
  }, [formState, loading, aiSaving, setUnsavedChanges])

  if (!isAdmin) {
    return <Box><Typography sx={{ color: '#5A6675' }}>仅管理员可访问模型配置</Typography></Box>
  }

  return <Box>
    <PageHeader title="模型配置" subtitle="管理现场影像识别所用的 AI 服务与连接信息" />
    {loadError && <Alert severity="error" action={<Button onClick={() => requestNavigation(loadAi)}>重试</Button>} sx={{ mb: 2 }}>{loadError}</Alert>}
    {aiMsg && <Alert severity={aiMsg.type === 'ok' ? 'success' : 'error'} sx={{ mb: 2 }} onClose={() => setAiMsg(null)}>{aiMsg.text}</Alert>}
    <Grid container spacing={2}>
      <Grid item xs={12} md={8}>
        <Paper variant="outlined" component="form" onSubmit={e => { e.preventDefault(); if (!aiSaving && !loading) handleSaveAi() }} sx={{ p: 2.5 }}>
          <Typography fontWeight={700} sx={{ mb: 0.5 }}>影像识别服务</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>选择供应商及视觉模型。保存会直接更新服务端配置，后续识别请求使用新配置；此操作不经过配置草稿审批。</Typography>
          <Stack spacing={2.5}>
            <Grid container spacing={2}>
              <Grid item xs={12} sm={6}><FormControl fullWidth disabled={loading || aiSaving}><InputLabel>AI 供应商</InputLabel><Select label="AI 供应商" value={aiForm.provider} onChange={e => setAiForm(f => ({ ...f, provider: e.target.value, model: '' }))}>{PROVIDER_OPTIONS.map(o => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}</Select></FormControl></Grid>
              <Grid item xs={12} sm={6}><FormControl fullWidth disabled={loading || aiSaving}><InputLabel>视觉模型</InputLabel><Select label="视觉模型" value={aiForm.model} onChange={e => setAiForm(f => ({ ...f, model: e.target.value }))}>{(MODEL_OPTIONS[aiForm.provider] || []).map(o => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}{aiForm.model && !(MODEL_OPTIONS[aiForm.provider] || []).some(o => o.value === aiForm.model) && <MenuItem value={aiForm.model}>{aiForm.model}（已有配置，请核对兼容性）</MenuItem>}</Select></FormControl></Grid>
            </Grid>
            <Box sx={{ pt: 2, borderTop: '1px solid', borderColor: 'divider' }}><Typography variant="subtitle2" fontWeight={700} sx={{ mb: 2 }}>连接信息</Typography><Stack spacing={2}>
              <TextField label="服务地址" value={aiForm.api_base_url} placeholder="https://c4ai.ccccltd.cn/api/compatible/v1" onChange={e => setAiForm(f => ({ ...f, api_base_url: e.target.value }))} disabled={loading || aiSaving} helperText="使用供应商提供的兼容接口地址。" />
              <TextField label="API Key" type="password" autoComplete="off" value={aiForm.api_key} placeholder={aiCfg?.api_key_set ? `已配置（${aiCfg.api_key_masked}），留空保留现有 Key` : '请输入 API Key'} helperText="仅在更换密钥时填写，留空保留现有密钥；不显示已保存密钥的明文。" onChange={e => setAiForm(f => ({ ...f, api_key: e.target.value }))} disabled={loading || aiSaving} />
            </Stack></Box>
            <Stack direction="row" justifyContent="flex-end"><Button type="submit" variant="contained" disabled={loading || aiSaving || !aiForm.model}>{aiSaving ? '保存中…' : '保存并应用配置'}</Button></Stack>
          </Stack>
        </Paper>
      </Grid>
      <Grid item xs={12} md={4}>
        <Paper variant="outlined" sx={{ p: 2.5 }}>
          <Typography fontWeight={700} sx={{ mb: 2 }}>当前配置状态</Typography>
          <Chip size="small" color={aiCfg?.status?.available ? 'success' : 'default'} variant="outlined" label={loading ? '加载中' : aiCfg?.status?.available ? '服务配置可用' : '服务尚未就绪'} sx={{ mb: 2 }} />
          <Stack spacing={1.5}>
            <Box><Typography variant="caption" color="text.secondary">已保存供应商</Typography><Typography variant="body2">{PROVIDER_OPTIONS.find(o => o.value === aiCfg?.provider)?.label || aiCfg?.provider || '未配置'}</Typography></Box>
            <Box><Typography variant="caption" color="text.secondary">已保存模型</Typography><Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{aiCfg?.model || '未配置'}</Typography></Box>
            <Box><Typography variant="caption" color="text.secondary">密钥</Typography><Typography variant="body2">{aiCfg?.api_key_set ? '已配置' : '未配置'}</Typography></Box>
          </Stack>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 2.5, pt: 2, borderTop: '1px solid', borderColor: 'divider' }}>配置状态来自服务端，不代表已完成模型连接测试。保存不会重新识别历史资料；实际调用结果与失败原因请在影像证据中查看，AI 结果仍需人工确认。</Typography>
        </Paper>
      </Grid>
    </Grid>
  </Box>
}
export default AiModelConfigPage
