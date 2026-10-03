/** DailyLogTable — 日报列表表格 + 状态Tab + 行操作（阶段 4：基于 DataTable 基座） */
import React from 'react'
import {
  Tabs, Tab, Box, IconButton, Tooltip, Chip, Card, CardContent, Stack,
  Typography, Button, useMediaQuery, useTheme,
} from '@mui/material'
import EditIcon from '@mui/icons-material/Edit'
import VisibilityIcon from '@mui/icons-material/Visibility'
import { useAuth } from '../../hooks/useAuth'
import { useNavigate } from 'react-router-dom'
import type { DailyLog } from '../../types'
import DataTable from '../common/DataTable'
import StatusBadge from '../common/StatusBadge'
import { DAILY_LOG_STATUS_LABELS, DAILY_LOG_STATUS_COLORS } from '../../utils/constants'
import { formatDate } from '../../utils/dateUtils'
import { colors } from '../../theme/tokens'

interface Props {
  logs: DailyLog[]
  statusFilter: string
  onStatusChange: (status: string) => void
  /** 批量复核：勾选中的日报 id（仅待复核状态可勾） */
  selected?: string[]
  onSelectedChange?: (ids: string[]) => void
  /** 排序：date=按日期倒序；attention=卡点优先（证据不全排前面） */
  sortMode?: 'date' | 'attention'
  onSortChange?: (mode: 'date' | 'attention') => void
  /** Tabs 计数（与列表同 scope 一次聚合取得）*/
  counts?: Record<string, number>
}

/** 卡点标记：把"缺什么"直接标在列表上 —— 复核人不用点进去才发现证据不全 */
const AttentionBadge: React.FC<{ log: DailyLog }> = ({ log }) => {
  const missing = log.missing || []
  if (!missing.length) return null
  return (
    <Tooltip title={`待补：${missing.join('、')}`}>
      <Chip
        size="small"
        label={missing.length >= 3 ? `卡点 ${missing.length} 项` : `缺${missing[0]}`}
        sx={{ bgcolor: colors.errorBg, color: colors.error, cursor: 'help', height: 20 }}
      />
    </Tooltip>
  )
}

const STATUS_TABS = [
  { value: '', label: '全部' },
  { value: 'draft', label: '草稿' },
  { value: 'pending_review', label: '待复核' },
  { value: 'submitted', label: '已批准' },
  { value: 'returned', label: '已退回' },
]

const DailyLogTable: React.FC<Props> = ({
  logs, statusFilter, onStatusChange, selected = [], onSelectedChange,
  sortMode = 'date', onSortChange, counts,
}) => {
  const navigate = useNavigate()
  const { canReview, canCreateRecords } = useAuth()
  const openLog = (log: DailyLog) => navigate(canReview && log.status === 'pending_review' ? `/review?focus=${log.id}` : `/daily-logs/${log.id}`)
  const actionLabel = (log: DailyLog) => canReview && log.status === 'pending_review' ? '核对证据' : canCreateRecords && ['draft', 'returned'].includes(log.status) ? '继续填写' : '查看日报'
  const theme = useTheme()
  // 现场 100% 用手机：桌面表格在 390px 会横向溢出，必须走卡片布局
  const isMobile = useMediaQuery(theme.breakpoints.down('sm'))
  const selectable = Boolean(onSelectedChange)

  const columns: DataTableCols = [
    { key: 'date', label: '日期', render: (l) => <span style={{ color: colors.textPrimary }}>{formatDate(l.date)}</span> },
    { key: 'construction_part', label: '施工部位', render: (l) => (
      <span title={l.construction_part || l.workpoint_name || ''} style={{ color: colors.textSecondary, display: 'inline-block', maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
        {l.construction_part || l.workpoint_name || '未填写'}
      </span>
    ) },
    { key: 'process', label: '工序', render: (l) => (
      <span title={l.process || ''} style={{ color: colors.textSecondary, display: 'inline-block', maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
        {l.process || '-'}
      </span>
    ) },
    { key: 'status', label: '状态', render: (l) => (
      <Stack spacing={0.3}>
        <Stack direction="row" spacing={0.5} alignItems="center">
          <StatusBadge status={l.status} labels={DAILY_LOG_STATUS_LABELS} colors={DAILY_LOG_STATUS_COLORS} />
          <AttentionBadge log={l} />
        </Stack>
        {/* 退回原因摘要：技术员不点进去就知道为什么被退回 */}
        {l.status === 'returned' && l.last_return?.reason && (
          <Tooltip title={l.last_return.reason}>
            <span style={{ color: '#8A5A00', fontSize: 11.5, maxWidth: 190, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', display: 'inline-block' }}>
              {l.last_return.reason}
            </span>
          </Tooltip>
        )}
      </Stack>
    ) },
    { key: 'quantity', label: '工程量/产值', render: (l) => (
      <span style={{ color: colors.textSecondary, whiteSpace: 'nowrap' }}>
        {l.quantity_done != null ? `${l.quantity_done} ${l.quantity_unit || ''}` : '-'}
        {l.daily_output_value != null ? ` · ¥${Math.round(l.daily_output_value).toLocaleString()}` : ''}
      </span>
    ) },
    { key: 'image_count', label: '影像数', align: 'center', render: (l) => <span style={{ color: colors.textPrimary }}>{l.image_count}</span> },
    { key: 'submitted_at', label: '提交时间', render: (l) => (
      <span style={{ color: colors.textSecondary }}>{l.submitted_at ? formatDate(l.submitted_at, 'YYYY-MM-DD HH:mm') : '-'}</span>
    ) },
  ]

  return (
    <Box>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2, borderBottom: `1px solid ${colors.border}`, flexWrap: 'wrap' }}>
        <Tabs
          variant="scrollable" scrollButtons="auto" allowScrollButtonsMobile
          value={statusFilter} onChange={(_, v) => onStatusChange(v)}
          sx={{ flex: 1, minWidth: 0, '& .MuiTabs-indicator': { bgcolor: colors.primary } }}
        >
          {STATUS_TABS.map((tab) => {
            const cnt = counts ? (tab.value === '' ? counts.all : counts[tab.value]) : undefined
            const label = cnt === undefined ? tab.label : `${tab.label} ${cnt}`
            return (
              <Tab
                key={tab.value}
                value={tab.value}
                label={label}
                sx={{ color: colors.textSecondary, '&.Mui-selected': { color: colors.primary } }}
              />
            )
          })}
        </Tabs>
        {/* 卡点优先：复核时最需要处理的（证据不全）排到最前，不必在完备记录里翻找 */}
        {onSortChange && (
          <Tooltip title="证据不全的日报排在最前（缺影像 → 缺完成情况 → 缺人数/机械/工程量），便于优先处理">
            <Button
              size="small"
              variant={sortMode === 'attention' ? 'contained' : 'outlined'}
              onClick={() => onSortChange(sortMode === 'attention' ? 'date' : 'attention')}
              sx={{ mb: 1, flexShrink: 0 }}
            >
              {sortMode === 'attention' ? '卡点优先（已启用）' : '卡点优先'}
            </Button>
          </Tooltip>
        )}
      </Box>

      {isMobile ? (
        <Stack spacing={1}>
          {logs.map((log) => (
            <Card key={log.id} variant="outlined" sx={{ bgcolor: colors.surface }}>
              <CardContent sx={{ p: 1.5, '&:last-child': { pb: 1.5 } }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.5 }}>
                  {selectable && log.status === 'pending_review' && (
                    <input
                      type="checkbox"
                      checked={selected.includes(log.id)}
                      onChange={() => onSelectedChange?.(selected.includes(log.id) ? selected.filter((x) => x !== log.id) : [...selected, log.id])}
                      aria-label="选择本日报"
                      style={{ marginLeft: -4 }}
                    />
                  )}
                  <Typography variant="body2" sx={{ fontWeight: 700, color: colors.textPrimary, flex: 1 }}>
                    {formatDate(log.date)}
                  </Typography>
                  <AttentionBadge log={log} />
                  <StatusBadge status={log.status} labels={DAILY_LOG_STATUS_LABELS} colors={DAILY_LOG_STATUS_COLORS} />
                </Box>
                <Typography variant="body2" sx={{ color: colors.textPrimary, overflow: 'hidden', textOverflow: 'ellipsis', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>
                  {log.construction_part || log.workpoint_name || '未填写施工部位'}
                </Typography>
                {log.process && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{log.process}</Typography>}
                <Typography variant="caption" sx={{ color: colors.textSecondary, display: 'block', mt: 0.5 }}>
                  影像 {log.image_count} 张
                  {log.quantity_done != null ? ` · ${log.quantity_done} ${log.quantity_unit || ''}` : ''}
                  {log.submitted_at ? ` · 提交 ${formatDate(log.submitted_at, 'MM-DD HH:mm')}` : ''}
                </Typography>
                {log.status === 'returned' && log.last_return?.reason && (
                  <Typography variant="caption" sx={{ color: '#8A5A00', display: 'block', mt: 0.4, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    退回：{log.last_return.reason}
                  </Typography>
                )}
                <Button
                  fullWidth size="small" variant="outlined" sx={{ mt: 1 }}
                  onClick={() => openLog(log)}
                >
                  {actionLabel(log)}
                </Button>
              </CardContent>
            </Card>
          ))}
          {logs.length === 0 && (
            <Typography variant="body2" sx={{ p: 4, textAlign: 'center', color: colors.textSecondary, border: `1px solid ${colors.border}`, borderRadius: 1 }}>
              暂无数据
            </Typography>
          )}
        </Stack>
      ) : (
        <DataTable
          columns={columns}
          rows={logs}
          total={logs.length}
          rowKey={(l) => l.id}
          emptyText="暂无数据"
          selectable={selectable}
          selected={selected}
          onSelectedChange={onSelectedChange}
          isRowSelectable={(l) => l.status === 'pending_review'}
          rowActions={(l) => (
            <Tooltip title={actionLabel(l)}>
              <IconButton size="small" onClick={() => openLog(l)}>
                {canCreateRecords && ['draft', 'returned'].includes(l.status) ? <EditIcon fontSize="small" /> : <VisibilityIcon fontSize="small" />}
              </IconButton>
            </Tooltip>
          )}
        />
      )}
    </Box>
  )
}

type DataTableCols = import('../common/DataTable').DataTableColumn<DailyLog>[]
export default DailyLogTable
