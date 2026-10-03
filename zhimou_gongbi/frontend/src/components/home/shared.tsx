/**
 * 工作台共用件 —— 角色化首页的统一积木
 *
 * 设计原则（本次换血的核心）：
 * 1. **一屏给答案，不给菜单**：每块内容要么是"我现在要做的"，要么是"我需要知道的决策依据"，
 *    不放"你可以去看看 XX"这类指路牌。
 * 2. **数量即入口**：任何数字都能点进去看明细，不做纯展示型指标。
 * 3. **空状态说人话**：没有数据时告诉用户"为什么没有、下一步做什么"，不出现空白灰框。
 */
import React from 'react'
import { Box, Button, Card, CardContent, Skeleton, Stack, Typography } from '@mui/material'
import { Link as RouterLink } from 'react-router-dom'
import ArrowForwardIcon from '@mui/icons-material/ArrowForward'

/** 统一阴影与圆角：比旧版更轻，避免页面"糊成一片灰" */
export const SURFACE_SHADOW = '0 1px 3px rgba(16,24,40,0.06), 0 1px 2px rgba(16,24,40,0.04)'
export const SURFACE_RADIUS = 1.5

/* ------------------------------------------------------------------ */
/* SectionCard — 分区卡片                                              */
/* ------------------------------------------------------------------ */

interface SectionCardProps {
  title: string
  /** 一句话说明这块在回答什么问题（不要写成功能说明） */
  hint?: string
  /** 右上角操作区，如「查看全部」 */
  action?: React.ReactNode
  children: React.ReactNode
  /** 去掉内边距（表格类内容自己控制） */
  flush?: boolean
  sx?: object
}

export const SectionCard: React.FC<SectionCardProps> = ({ title, hint, action, children, flush, sx }) => (
  <Card sx={{ boxShadow: SURFACE_SHADOW, borderRadius: SURFACE_RADIUS, height: '100%', ...sx }}>
    <CardContent sx={flush ? { p: 0, '&:last-child': { pb: 0 } } : undefined}>
      <Stack
        direction={{ xs: 'column', sm: 'row' }}
        alignItems="flex-start"
        justifyContent="space-between"
        spacing={2}
        sx={flush ? { px: 2.5, pt: 2.25, pb: 1.5 } : { mb: 2 }}
      >
        <Box sx={{ minWidth: 0, flex: 1, width: { xs: '100%', sm: 'auto' } }}>
          <Typography sx={{ fontWeight: 700, color: '#1F2933', fontSize: 15, lineHeight: 1.4 }}>
            {title}
          </Typography>
          {hint && (
            <Typography sx={{ color: '#7B8794', fontSize: 12, mt: 0.25 }}>{hint}</Typography>
          )}
        </Box>
        {action && <Box sx={{ flexShrink: 0, maxWidth: '100%', width: { xs: '100%', sm: 'auto' } }}>{action}</Box>}
      </Stack>
      {children}
    </CardContent>
  </Card>
)

/* ------------------------------------------------------------------ */
/* ListRow — 可点的信息行                                              */
/* ------------------------------------------------------------------ */

interface ListRowProps {
  /** 左侧主标识（如序号、日期、色块） */
  leading?: React.ReactNode
  title: React.ReactNode
  /** 次要说明，通常放来源/口径 */
  meta?: React.ReactNode
  /** 右侧主操作 */
  action?: React.ReactNode
  onClick?: () => void
  /** 强调态：需要立刻处理的行 */
  emphasis?: boolean
  disabled?: boolean
}

export const ListRow: React.FC<ListRowProps> = ({
  leading, title, meta, action, onClick, emphasis, disabled,
}) => (
  <Box
    onClick={disabled ? undefined : onClick}
    sx={{
      display: 'flex', alignItems: 'center', gap: 1.5,
      px: 2, py: 1.25,
      borderTop: '1px solid #EDF1F5',
      cursor: onClick && !disabled ? 'pointer' : 'default',
      opacity: disabled ? 0.55 : 1,
      transition: 'background-color .12s',
      ...(onClick && !disabled ? { '&:hover': { bgcolor: '#F8FAFC' } } : {}),
      ...(emphasis ? { boxShadow: 'inset 3px 0 0 #E07B39' } : {}),
    }}
  >
    {leading && <Box sx={{ flexShrink: 0, display: 'flex', alignItems: 'center' }}>{leading}</Box>}
    <Box sx={{ minWidth: 0, flex: 1 }}>
      <Typography
        sx={{
          color: '#1F2933', fontSize: 13.5, fontWeight: 600, lineHeight: 1.45,
          overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
        }}
        title={typeof title === 'string' ? title : undefined}
      >
        {title}
      </Typography>
      {meta && (
        <Typography sx={{ color: '#7B8794', fontSize: 11.5, mt: 0.25, lineHeight: 1.4 }}>
          {meta}
        </Typography>
      )}
    </Box>
    {action && <Box sx={{ flexShrink: 0 }}>{action}</Box>}
  </Box>
)

/* ------------------------------------------------------------------ */
/* EmptyHint — 空状态                                                  */
/* ------------------------------------------------------------------ */

interface EmptyHintProps {
  text: string
  /** 告诉用户"接下来能做什么"，避免只有一句"暂无数据" */
  hint?: string
  action?: React.ReactNode
}

export const EmptyHint: React.FC<EmptyHintProps> = ({ text, hint, action }) => (
  <Box sx={{ py: 3.5, px: 2.5, textAlign: 'center' }}>
    <Typography sx={{ color: '#5A6675', fontSize: 13 }}>{text}</Typography>
    {hint && <Typography sx={{ color: '#9AA5B1', fontSize: 11.5, mt: 0.5 }}>{hint}</Typography>}
    {action && <Box sx={{ mt: 1.5 }}>{action}</Box>}
  </Box>
)

/* ------------------------------------------------------------------ */
/* LoadingRows — 骨架                                                  */
/* ------------------------------------------------------------------ */

export const LoadingRows: React.FC<{ rows?: number; height?: number }> = ({ rows = 3, height = 52 }) => (
  <Box sx={{ px: 2.5, pb: 2 }}>
    {Array.from({ length: rows }).map((_, i) => (
      <Skeleton key={i} variant="rounded" height={height} sx={{ mb: 1, borderRadius: 1 }} />
    ))}
  </Box>
)

/* ------------------------------------------------------------------ */
/* StatBlock — 指标块（数量即入口）                                     */
/* ------------------------------------------------------------------ */

interface StatBlockProps {
  label: string
  value: number | string | null
  unit?: string
  /** 口径说明：这个数字是怎么算出来的（B 端必须交代，否则用户不敢用） */
  hint?: string
  color?: string
  to?: string
  /** 零值置灰，避免"一片红"造成疲劳 */
  muteWhenZero?: boolean
  emphasis?: boolean
}

export const StatBlock: React.FC<StatBlockProps> = ({
  label, value, unit, hint, color = '#1565A0', to, muteWhenZero = true, emphasis,
}) => {
  const isZero = value === 0 || value === '0'
  const isNil = value === null || value === undefined
  const shown = isNil ? '—' : value
  const tint = (isZero && muteWhenZero) || isNil ? '#9AA5B1' : color
  const clickable = !!to && !isNil && !(isZero && muteWhenZero)

  return (
    <Box
      component={clickable ? RouterLink : 'div'}
      to={clickable ? to : undefined}
      sx={{
        display: 'block', textDecoration: 'none',
        p: 2, borderRadius: 2,
        bgcolor: emphasis ? tint + '0D' : '#FAFBFC',
        border: '1px solid', borderColor: emphasis ? tint + '33' : '#EDF1F5',
        transition: 'border-color .15s, background-color .15s',
        ...(clickable ? { '&:hover': { borderColor: tint + '66', bgcolor: tint + '0A' } } : {}),
      }}
    >
      <Typography sx={{ color: '#5A6675', fontSize: 12, fontWeight: 500, mb: 0.5 }}>
        {label}
      </Typography>
      <Stack direction="row" alignItems="baseline" spacing={0.5}>
        <Typography sx={{ color: tint, fontSize: 26, fontWeight: 700, lineHeight: 1.1, fontVariantNumeric: 'tabular-nums' }}>
          {shown}
        </Typography>
        {unit && !isNil && (
          <Typography sx={{ color: '#7B8794', fontSize: 12, fontWeight: 500 }}>{unit}</Typography>
        )}
      </Stack>
      {hint && (
        <Typography sx={{ color: '#9AA5B1', fontSize: 11, mt: 0.75, lineHeight: 1.4 }}>
          {hint}
        </Typography>
      )}
    </Box>
  )
}

/* ------------------------------------------------------------------ */
/* MoreLink — 「查看全部」链接                                         */
/* ------------------------------------------------------------------ */

export const MoreLink: React.FC<{ to: string; text?: string }> = ({ to, text = '查看全部' }) => (
  <Button
    component={RouterLink}
    to={to}
    size="small"
    endIcon={<ArrowForwardIcon sx={{ fontSize: 14 }} />}
    sx={{ fontSize: 12, color: '#1565A0', minWidth: 0, py: 0 }}
  >
    {text}
  </Button>
)

/* ------------------------------------------------------------------ */
/* ProgressBar — 进度条                                                */
/* ------------------------------------------------------------------ */

interface ProgressBarProps {
  done: number
  total: number
  /** 进度条颜色（默认主蓝） */
  color?: string
  height?: number
}

export const ProgressBar: React.FC<ProgressBarProps> = ({ done, total, color = '#1565A0', height = 6 }) => {
  const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0
  return (
    <Box sx={{ width: '100%', height, bgcolor: '#E8EDF2', borderRadius: height / 2, overflow: 'hidden' }}>
      <Box
        sx={{
          width: `${pct}%`, height: '100%', bgcolor: color,
          borderRadius: height / 2, transition: 'width .4s ease',
        }}
      />
    </Box>
  )
}
