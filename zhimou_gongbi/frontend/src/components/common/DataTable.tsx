/** DataTable — 高频列表基座（阶段 4）。

分层原则（白总 2026-09-20）：本组件只负责表格基础设施，
业务筛选条件 / 状态语义 / 特殊单元格 / 业务按钮由业务页自己负责。
禁止向本组件添加业务逻辑 props 使其变成万能巨型组件。

职责：loading / empty / error / 分页 / 排序（受控）/ 列配置 / 行选择 / 行操作插槽 / 批量操作插槽。
视觉：紧凑工程风格（边框分区、无阴影，tokens.tableDensity）。
*/
import React from 'react'
import {
  Box, CircularProgress, Table, TableBody, TableCell, TableContainer,
  TableHead, TablePagination, TableRow, TableSortLabel, Typography,
} from '@mui/material'
import { colors, border } from '../../theme/tokens'

export interface DataTableColumn<T> {
  key: string
  label: string
  align?: 'left' | 'right' | 'center'
  width?: number | string
  /** 是否可排序（排序为受控模式：点击触发 onSortChange，由业务页请求服务端） */
  sortable?: boolean
  /** 自定义单元格渲染；缺省直接显示 row[key] 的字符串化值 */
  render?: (row: T) => React.ReactNode
}

export interface DataTableProps<T> {
  columns: DataTableColumn<T>[]
  rows: T[]
  /** 行唯一键提取（批量选择与行 key 用） */
  rowKey: (row: T) => string
  /** 三态：loading 显示骨架行；error 显示错误行；两者皆空且 rows 空显示空态 */
  loading?: boolean
  error?: string | null
  emptyText?: string

  /** 服务端分页（受控）；不传 total 则按 rows 客户端分页 */
  page?: number
  pageSize?: number
  total?: number
  onPageChange?: (page: number) => void

  /** 服务端排序（受控） */
  sortBy?: string
  sortDir?: 'asc' | 'desc'
  onSortChange?: (key: string, dir: 'asc' | 'desc') => void

  /** 行选择（受控，存 rowKey 结果） */
  selectable?: boolean
  selected?: string[]
  onSelectedChange?: (selected: string[]) => void
  /** 行级可选性（如"仅待复核行可勾"）；返回 false 的行 checkbox 禁用且不计入全选 */
  isRowSelectable?: (row: T) => boolean

  /** 行操作插槽：每行最后一列渲染 */
  rowActions?: (row: T) => React.ReactNode
  /** 整行点击（如台账行跳转原日报）；与行内按钮共存 */
  onRowClick?: (row: T) => void
  /** 批量操作插槽：选中行 > 0 时在表格上方渲染 */
  batchActions?: (selected: string[]) => React.ReactNode
  /** 业务筛选条件区插槽：表格上方渲染（本组件不做业务筛选） */
  toolbar?: React.ReactNode
}

export function DataTable<T>(props: DataTableProps<T>) {
  const {
    columns, rows, rowKey, loading, error, emptyText = '暂无数据',
    page, pageSize = 20, total, onPageChange,
    sortBy, sortDir, onSortChange,
    selectable, selected = [], onSelectedChange, isRowSelectable,
    rowActions, batchActions, toolbar, onRowClick,
  } = props

  const clientPaging = total === undefined
  const [innerPage, setInnerPage] = React.useState(0)
  const currentPage = clientPaging ? innerPage : page ?? 0
  const pagedRows = clientPaging
    ? rows.slice(currentPage * pageSize, currentPage * pageSize + pageSize)
    : rows

  const selectableRows = isRowSelectable ? pagedRows.filter(isRowSelectable) : pagedRows
  const allChecked = selectableRows.length > 0 && selectableRows.every((r) => selected.includes(rowKey(r)))
  const someChecked = pagedRows.some((r) => selected.includes(rowKey(r)))

  const toggleAll = () => {
    if (!onSelectedChange) return
    const pageKeys = selectableRows.map(rowKey)
    const next = allChecked
      ? selected.filter((k) => !pageKeys.includes(k))
      : Array.from(new Set([...selected, ...pageKeys]))
    onSelectedChange(next)
  }

  const toggleRow = (key: string) => {
    if (!onSelectedChange) return
    onSelectedChange(
      selected.includes(key) ? selected.filter((k) => k !== key) : [...selected, key],
    )
  }

  const handleSort = (key: string) => {
    if (!onSortChange) return
    const nextDir = sortBy === key && sortDir === 'asc' ? 'desc' : 'asc'
    onSortChange(key, nextDir)
  }

  return (
    <Box>
      {(toolbar || (selectable && batchActions && selected.length > 0)) && (
        <Box sx={{ mb: 1, display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
          {toolbar}
          {selectable && batchActions && selected.length > 0 && batchActions(selected)}
        </Box>
      )}
      <TableContainer sx={{ border: border.thin, borderRadius: 1, backgroundColor: colors.surface }}>
        <Table size="small">
          <TableHead>
            <TableRow>
              {selectable && (
                <TableCell padding="checkbox">
                  <input
                    type="checkbox"
                    checked={allChecked}
                    ref={(el) => { if (el) el.indeterminate = someChecked && !allChecked }}
                    onChange={toggleAll}
                    aria-label="全选本页"
                  />
                </TableCell>
              )}
              {columns.map((c) => (
                <TableCell key={c.key} align={c.align || 'left'} width={c.width}>
                  {c.sortable && onSortChange ? (
                    <TableSortLabel
                      active={sortBy === c.key}
                      direction={sortBy === c.key ? sortDir : 'asc'}
                      onClick={() => handleSort(c.key)}
                    >
                      {c.label}
                    </TableSortLabel>
                  ) : c.label}
                </TableCell>
              ))}
              {rowActions && <TableCell align="right" width={120}>操作</TableCell>}
            </TableRow>
          </TableHead>
          <TableBody>
            {loading ? (
              <TableRow>
                <TableCell colSpan={columns.length + (selectable ? 1 : 0) + (rowActions ? 1 : 0)}>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, py: 2 }}>
                    <CircularProgress size={18} />
                    <Typography variant="body2" sx={{ color: colors.textSecondary }}>加载中…</Typography>
                  </Box>
                </TableCell>
              </TableRow>
            ) : error ? (
              <TableRow>
                <TableCell colSpan={columns.length + (selectable ? 1 : 0) + (rowActions ? 1 : 0)}>
                  <Typography variant="body2" sx={{ color: colors.error, py: 1 }}>{error}</Typography>
                </TableCell>
              </TableRow>
            ) : pagedRows.length === 0 ? (
              <TableRow>
                <TableCell colSpan={columns.length + (selectable ? 1 : 0) + (rowActions ? 1 : 0)}>
                  <Typography variant="body2" sx={{ color: colors.textSecondary, py: 2, textAlign: 'center' }}>
                    {emptyText}
                  </Typography>
                </TableCell>
              </TableRow>
            ) : (
              pagedRows.map((row) => {
                const key = rowKey(row)
                return (
                  <TableRow
                    key={key}
                    hover
                    selected={selected.includes(key)}
                    onClick={onRowClick ? () => onRowClick(row) : undefined}
                    sx={onRowClick ? { cursor: 'pointer' } : undefined}
                  >
                    {selectable && (
                      <TableCell padding="checkbox">
                        <input
                          type="checkbox"
                          checked={selected.includes(key)}
                          disabled={isRowSelectable ? !isRowSelectable(row) : false}
                          onChange={() => toggleRow(key)}
                          aria-label="选择本行"
                        />
                      </TableCell>
                    )}
                    {columns.map((c) => (
                      <TableCell key={c.key} align={c.align || 'left'}>
                        {c.render ? c.render(row) : String((row as Record<string, unknown>)[c.key] ?? '')}
                      </TableCell>
                    ))}
                    {rowActions && <TableCell align="right">{rowActions(row)}</TableCell>}
                  </TableRow>
                )
              })
            )}
          </TableBody>
        </Table>
      </TableContainer>
      {clientPaging ? (
        <TablePagination
          component="div"
          count={rows.length}
          page={currentPage}
          rowsPerPage={pageSize}
          onPageChange={(_, p) => setInnerPage(p)}
          rowsPerPageOptions={[]}
          labelDisplayedRows={({ from, to, count }) => `${from}-${to} / 共 ${count} 条`}
        />
      ) : (
        onPageChange && total !== undefined && (
          <TablePagination
            component="div"
            count={total}
            page={currentPage}
            rowsPerPage={pageSize}
            onPageChange={(_, p) => onPageChange(p)}
            rowsPerPageOptions={[]}
            labelDisplayedRows={({ from, to, count }) => `${from}-${to} / 共 ${count} 条`}
          />
        )
      )}
    </Box>
  )
}

export default DataTable
