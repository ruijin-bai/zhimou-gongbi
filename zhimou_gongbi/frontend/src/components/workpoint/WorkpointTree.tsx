/** WorkpointTree — 分部分项工程多级树（展开/选中/行内+右键增删改） */
import React, { useState } from 'react'
import {
  Box, List, ListItemButton, ListItemIcon, ListItemText, IconButton, Chip, Collapse, Menu, MenuItem, Typography,
} from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import ChevronRightIcon from '@mui/icons-material/ChevronRight'
import AddIcon from '@mui/icons-material/Add'
import EditIcon from '@mui/icons-material/Edit'
import DeleteIcon from '@mui/icons-material/Delete'
import type { WorkpointNode, NodeType } from '../../types'
import { NODE_TYPE_LABELS } from '../../types'

interface Props {
  nodes: WorkpointNode[]
  selectedId?: string | null
  onSelect: (node: WorkpointNode) => void
  onAddChild: (parent: WorkpointNode) => void
  onEdit: (node: WorkpointNode) => void
  onDelete: (node: WorkpointNode) => void
}

const NODE_TYPE_COLORS: Record<NodeType, string> = {
  single_item: '#8E44AD',
  unit: '#1565A0',
  division: '#2E7D5B',
  subdivision: '#5A6675',
  inspection_batch: '#8A6D3B',
}

const WorkpointTree: React.FC<Props> = ({ nodes, selectedId, onSelect, onAddChild, onEdit, onDelete }) => {
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const [menu, setMenu] = useState<{ anchorEl: HTMLElement; node: WorkpointNode } | null>(null)

  const toggleExpand = (id: string) => {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const handleContextMenu = (e: React.MouseEvent, node: WorkpointNode) => {
    e.preventDefault()
    setMenu({ anchorEl: e.currentTarget as HTMLElement, node })
  }

  const closeMenu = () => setMenu(null)

  const renderNodes = (list: WorkpointNode[], level = 0): React.ReactNode => {
    if (!list || list.length === 0) return null
    return list.map((node) => {
      const hasChildren = node.children && node.children.length > 0
      const isExpanded = expanded.has(node.id)
      const isSelected = selectedId === node.id
      const typeColor = NODE_TYPE_COLORS[node.node_type] || '#5A6675'
      return (
        <Box key={node.id}>
          <ListItemButton
            selected={isSelected}
            onClick={() => {
              if (hasChildren) toggleExpand(node.id)
              onSelect(node)
            }}
            onContextMenu={(e) => handleContextMenu(e, node)}
            sx={{
              pl: level * 2 + 1,
              borderBottom: '1px solid #E2E8F0',
              backgroundColor: isSelected ? '#E8F1FB' : 'transparent',
              '&.Mui-selected': { backgroundColor: '#E8F1FB' },
              '&:hover': { backgroundColor: isSelected ? '#E8F1FB' : '#F5F7FA' },
            }}
          >
            <ListItemIcon sx={{ minWidth: 32 }}>
              {hasChildren ? (
                isExpanded
                  ? <ExpandMoreIcon sx={{ color: '#5A6675', fontSize: 20 }} />
                  : <ChevronRightIcon sx={{ color: '#5A6675', fontSize: 20 }} />
              ) : (
                <Box sx={{ width: 20 }} />
              )}
            </ListItemIcon>
            <ListItemText
              primary={
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, minWidth: 0 }}>
                  <Typography
                    variant="body2"
                    noWrap
                    sx={{ color: '#1F2933', fontWeight: isSelected ? 600 : 400, flex: 1, minWidth: 0 }}
                  >
                    {node.name}
                  </Typography>
                  <Chip
                    label={NODE_TYPE_LABELS[node.node_type]}
                    size="small"
                    sx={{ height: 18, fontSize: 11, bgcolor: `${typeColor}1A`, color: typeColor, flexShrink: 0 }}
                  />
                </Box>
              }
              secondary={
                node.progress_percent != null
                  ? `形象进度 ${node.progress_percent}%`
                  : undefined
              }
              primaryTypographyProps={{ component: 'div' }}
              secondaryTypographyProps={{ sx: { color: '#90A0B0', fontSize: 11 } }}
            />
            <Box sx={{ display: 'flex', alignItems: 'center', ml: 0.5 }}>
              <IconButton
                size="small"
                title="加子节点"
                onClick={(e) => { e.stopPropagation(); onAddChild(node) }}
                sx={{ color: '#1565A0' }}
              >
                <AddIcon fontSize="small" />
              </IconButton>
              <IconButton
                size="small"
                title="编辑"
                onClick={(e) => { e.stopPropagation(); onEdit(node) }}
                sx={{ color: '#5A6675' }}
              >
                <EditIcon fontSize="small" />
              </IconButton>
              <IconButton
                size="small"
                title="删除"
                onClick={(e) => { e.stopPropagation(); onDelete(node) }}
                sx={{ color: '#C0392B' }}
              >
                <DeleteIcon fontSize="small" />
              </IconButton>
            </Box>
          </ListItemButton>
          {hasChildren && (
            <Collapse in={isExpanded} timeout="auto" unmountOnExit>
              <List disablePadding>
                {renderNodes(node.children, level + 1)}
              </List>
            </Collapse>
          )}
        </Box>
      )
    })
  }

  return (
    <Box>
      <List dense sx={{ bgcolor: '#FFFFFF', borderRadius: 1, py: 0 }}>
        {nodes && nodes.length > 0 ? (
          renderNodes(nodes)
        ) : (
          <ListItemButton disabled>
            <ListItemText
              primary="暂无分部分项，点击右上角「新建分部分项」开始"
              primaryTypographyProps={{ color: '#90A0B0', fontSize: 13 }}
            />
          </ListItemButton>
        )}
      </List>

      <Menu
        anchorEl={menu?.anchorEl}
        open={!!menu}
        onClose={closeMenu}
        anchorOrigin={{ vertical: 'top', horizontal: 'right' }}
        transformOrigin={{ vertical: 'top', horizontal: 'left' }}
      >
        <MenuItem
          onClick={() => { if (menu) onAddChild(menu.node); closeMenu() }}
        >
          <AddIcon fontSize="small" style={{ marginRight: 8, color: '#1565A0' }} /> 加子节点
        </MenuItem>
        <MenuItem
          onClick={() => { if (menu) onEdit(menu.node); closeMenu() }}
        >
          <EditIcon fontSize="small" style={{ marginRight: 8, color: '#5A6675' }} /> 编辑
        </MenuItem>
        <MenuItem
          onClick={() => { if (menu) onDelete(menu.node); closeMenu() }}
          sx={{ color: '#C0392B' }}
        >
          <DeleteIcon fontSize="small" style={{ marginRight: 8 }} /> 删除
        </MenuItem>
      </Menu>
    </Box>
  )
}

export default WorkpointTree
