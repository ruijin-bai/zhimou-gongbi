/**
 * WorkpointPicker — 全系统统一的分项选择器
 *
 * ## 为什么要统一
 *
 * 莱基项目有 602 个工点 / 548 个末级分项，分项名称是整句英文 BOQ 描述。
 * 此前各页面各自为政：影像筛选、数据资产、问题台账都是
 * `workpoints.map(wp => <MenuItem>{wp.name}</MenuItem>)` —— 直接把 602 项
 * 塞进 MUI Select，**没有搜索框**，用户只能滚动翻完 602 项。影像上传则是
 * 逐级下钻，要点满 5 层。这就是现场「一选 BOQ 就头疼」的直接来源。
 *
 * ## 本组件的三条设计
 *
 * 1. **搜索直达**：一次输入即可跨全部分项命中（名称 / 清单编码 / 层级路径），
 *    不用先想清楚它在哪一层。结果按章节分组，选中即用。
 * 2. **看得见来路**：每个选项下方显示完整层级路径（如
 *    `MAIN LINE-LOT1 › BILL NO. 2 场地清理 › ...`），让用户确认没选错——
 *    BOQ 名称长得像，没有路径根本分不清「清表」是主线还是互通的。
 * 3. **中英辅助（仅章节层）**：合同清单章节（BILL NO.x）是标准工程术语，
 *    在路径里补中文便于定位。**未命中的一律只显示英文原文，绝不臆造翻译**；
 *    分项描述级保持英文，避免误译。
 *
 * 用法与 MUI TextField 一致，可直接替换原 Select：
 *   <WorkpointPicker workpoints={list} value={id} onChange={setId} label="分项" />
 */
import React, { useMemo } from 'react'
import { Autocomplete, Box, Chip, TextField, Typography } from '@mui/material'

/** 合同清单章节的中文辅助（标准工程术语；未命中则只显示英文原文，不臆造） */
const CHAPTER_ZH: Array<[RegExp, string]> = [
  [/site\s*clearance/i, '场地清理'],
  [/earthwork/i, '土方工程'],
  [/swampy/i, '软基处理'],
  [/culvert/i, '涵洞'],
  [/drain/i, '排水'],
  [/pavement/i, '路面工程'],
  [/bridge/i, '桥梁工程'],
  [/traffic\s*safety/i, '交通安全设施'],
  [/excavat/i, '开挖'],
  [/abutment|pier/i, '桥台桥墩'],
  [/superstructure/i, '上部结构'],
  [/substructure/i, '下部结构'],
  [/pile/i, '桩基'],
  [/main\s*line/i, '主线'],
  [/interchange/i, '互通'],
]

const chapterZh = (name: string) => {
  const hits = CHAPTER_ZH.filter(([re]) => re.test(name)).map(([, zh]) => zh)
  if (!hits.length) return ''
  // 去重后按匹配顺序拼接，最多 3 段，避免路径过长
  return [...new Set(hits)].slice(0, 3).join('/')
}

interface Item {
  id: string
  name: string
  code: string
  /** 完整层级路径，如 "MAIN LINE-LOT1 › BILL NO. 2 场地清理 › ..." */
  path: string
  /** 所属章节（父节点名，带中文辅助） */
  chapter: string
  isLeaf: boolean
  /** 搜索用的扁平文本 */
  haystack: string
}

export interface WorkpointPickerProps {
  workpoints: Array<{
    id: string
    name: string
    code?: string | null
    parent_id?: string | null
    hierarchy_level?: number
    unit_price?: number | null
    quantity_unit?: string | null
  }>
  value: string
  onChange: (id: string) => void
  label?: string
  placeholder?: string
  /** 允许「不选择」——筛选场景用（如「全部分项」） */
  allowEmpty?: boolean
  emptyLabel?: string
  /** 只允许选末级（可填报）分项；上传、建日报等场景必须为 true */
  leafOnly?: boolean
  /** 常用/最近使用的分项 id，置顶显示 */
  recentIds?: string[]
  size?: 'small' | 'medium'
  helperText?: string
  disabled?: boolean
  sx?: object
}

/** 单屏最多渲染的条数：602 项全量渲染会明显卡顿，靠搜索收窄即可 */
const MAX_RENDER = 80

const WorkpointPicker: React.FC<WorkpointPickerProps> = ({
  workpoints, value, onChange, label = '分项',
  placeholder = '输入清单编码或名称搜索（可直接搜中文章节）',
  allowEmpty = false, emptyLabel = '全部分项', leafOnly = false,
  recentIds = [], size = 'small', helperText, disabled, sx,
}) => {
  const items = useMemo<Item[]>(() => {
    const byId = new Map(workpoints.map((w) => [w.id, w]))
    const childIds = new Set(
      workpoints.filter((w) => w.parent_id).map((w) => w.parent_id as string),
    )

    /** 自底向上拼层级路径（含章节中文辅助） */
    const pathOf = (w: { id: string; name: string; parent_id?: string | null }) => {
      const segments: string[] = []
      let cur: { id: string; name: string; parent_id?: string | null } | undefined = w
      let guard = 0
      while (cur && guard++ < 8) {
        const zh = chapterZh(cur.name)
        segments.unshift(zh ? `${cur.name}（${zh}）` : cur.name)
        cur = cur.parent_id ? byId.get(cur.parent_id) : undefined
      }
      return segments.join(' › ')
    }

    return workpoints.map((w) => {
      const isLeaf = !childIds.has(w.id)
      const path = pathOf(w)
      const chapter = path.split(' › ').slice(-2, -1)[0] || path
      return {
        id: w.id,
        name: w.name,
        code: w.code || '',
        path,
        chapter,
        isLeaf,
        haystack: `${w.name} ${w.code || ''} ${path} ${chapterZh(w.name)}`.toLowerCase(),
      }
    })
  }, [workpoints])

  const options = useMemo(() => {
    const pool = leafOnly ? items.filter((i) => i.isLeaf) : items
    if (!recentIds.length) return pool
    const rank = new Map(recentIds.map((id, idx) => [id, idx]))
    // 常用的置顶，其余保持原顺序
    return [...pool].sort((a, b) => {
      const ra = rank.has(a.id) ? rank.get(a.id)! : 999
      const rb = rank.has(b.id) ? rank.get(b.id)! : 999
      return ra - rb
    })
  }, [items, leafOnly, recentIds])

  /** 选项列表：allowEmpty 时在首位插入「全部」项（用空字符串表示） */
  const optionIds = useMemo(() => {
    const ids = options.map((i) => i.id)
    return allowEmpty ? ['', ...ids] : ids
  }, [options, allowEmpty])

  const selected = options.find((i) => i.id === value) || null

  return (
    <Autocomplete
      size={size}
      disabled={disabled}
      options={optionIds}
      value={selected ? selected.id : allowEmpty ? '' : null}
      onChange={(_, id) => onChange(id || '')}
      getOptionLabel={(id) => {
        if (!id) return allowEmpty ? emptyLabel : ''
        const item = options.find((i) => i.id === id)
        return item ? item.name : ''
      }}
      isOptionEqualToValue={(a, b) => a === b}
      filterOptions={(ids, state) => {
        const q = state.inputValue.trim().toLowerCase()
        const empty = ids.filter((id) => !id)
        const pool = ids
          .filter(Boolean)
          .map((id) => options.find((i) => i.id === id))
          .filter((i): i is Item => Boolean(i))
        const hit = q ? pool.filter((i) => i.haystack.includes(q)) : pool
        return [...empty, ...hit.slice(0, MAX_RENDER).map((i) => i.id)]
      }}
      noOptionsText="没有匹配的分项"
      clearOnEscape
      renderInput={(params) => (
        <TextField
          {...params}
          label={label}
          placeholder={placeholder}
          helperText={helperText}
        />
      )}
      renderOption={(props, id) => {
        if (!id) {
          return (
            <li {...props} key="__all__" style={{ padding: '8px 12px' }}>
              <Typography variant="body2" sx={{ color: '#5A6675', fontStyle: 'italic' }}>
                {emptyLabel}
              </Typography>
            </li>
          )
        }
        const item = options.find((i) => i.id === id)
        if (!item) return null
        const isRecent = recentIds.includes(id)
        return (
          <li {...props} key={id} style={{ display: 'block', padding: '8px 12px' }}>
            <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 0.5 }}>
              <Typography
                variant="body2"
                sx={{
                  color: '#1F2933', fontWeight: item.isLeaf ? 400 : 600,
                  display: '-webkit-box', WebkitLineClamp: 2,
                  WebkitBoxOrient: 'vertical', overflow: 'hidden', minWidth: 0,
                }}
              >
                {item.name}
              </Typography>
              {isRecent && <Chip size="small" label="常用" sx={{ height: 16, fontSize: 10, color: '#E07B39' }} />}
              {!item.isLeaf && <Chip size="small" label="汇总节点" sx={{ height: 16, fontSize: 10 }} />}
            </Box>
            <Typography
              variant="caption"
              sx={{ color: '#5A6675', display: 'block', mt: 0.25, fontSize: 11, lineHeight: 1.4 }}
            >
              {item.path || item.code || '（无层级）'}
            </Typography>
          </li>
        )
      }}
      sx={{ minWidth: 260, flex: 1, ...sx }}
    />
  )
}

export default WorkpointPicker
