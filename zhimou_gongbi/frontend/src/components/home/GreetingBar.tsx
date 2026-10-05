/** GreetingBar — 今日工作标题与管理员工作视角。 */
import React from 'react'
import { Box, ToggleButton, ToggleButtonGroup } from '@mui/material'
import PageHeader from '../common/PageHeader'
import { useAuth } from '../../hooks/useAuth'
export type HomeView = 'field' | 'review' | 'exec' | 'delivery'
const VIEW_LABEL: Record<HomeView, string> = { field: '现场填报', review: '审核复核', exec: '风险跟进', delivery: '资料交付' }
const PURPOSE: Record<HomeView, string> = { field: '少填一次，继续记录与提交', review: '办理独立复核、后台关联与现场整改', exec: '看产值、重点事项和待办', delivery: '查看已提交报告及冻结来源' }
interface Props { view: HomeView; onViewChange: (view: HomeView) => void; switchable: boolean; action?: React.ReactNode }
const GreetingBar: React.FC<Props> = ({ view, onViewChange, switchable, action }) => {
  const { user } = useAuth()
  const date = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'short' }).format(new Date())
  return <Box><PageHeader title="今日工作" subtitle={`${date} · ${user?.full_name || user?.username || ''} · ${PURPOSE[view]}`} action={action} />{switchable && <ToggleButtonGroup value={view} exclusive size="small" onChange={(_, value) => { if (value) onViewChange(value) }} aria-label="管理员工作视角" sx={{ mb: 2, flexWrap: 'wrap' }}>{(Object.keys(VIEW_LABEL) as HomeView[]).map(key => <ToggleButton key={key} value={key}>{VIEW_LABEL[key]}</ToggleButton>)}</ToggleButtonGroup>}</Box>
}
export default GreetingBar
export { VIEW_LABEL }
