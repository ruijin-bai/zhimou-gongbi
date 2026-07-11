/**
 * @deprecated PartTree — 施工部位结构树（已废弃）
 * 方案 A 后节点即工点，分部分项树由 WorkpointTree 承载。
 * 本文件仅保留以避免误删，已无任何引用，请勿在新代码中使用。
 */
import React from 'react'
import { Box, Typography, IconButton, Collapse, List, ListItem, ListItemText, ListItemIcon } from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import ChevronRightIcon from '@mui/icons-material/ChevronRight'
import AddIcon from '@mui/icons-material/Add'
import type { ConstructionPart } from '../../types'

interface Props {
  parts: ConstructionPart[]
  onAddPart?: (parentId?: string) => void
  onSelectPart?: (part: ConstructionPart) => void
}

const PartTree: React.FC<Props> = ({ parts, onAddPart, onSelectPart }) => {
  const [expanded, setExpanded] = React.useState<Set<string>>(new Set())

  const toggleExpand = (id: string) => {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const renderTree = (nodes: ConstructionPart[], level = 0): React.ReactNode => {
    return nodes.map((node) => {
      const hasChildren = node.children && node.children.length > 0
      const isExpanded = expanded.has(node.id)

      return (
        <Box key={node.id}>
          <ListItem
            button
            onClick={() => {
              if (hasChildren) toggleExpand(node.id)
              onSelectPart?.(node)
            }}
            sx={{ pl: level * 2 + 1, borderBottom: '1px solid #E2E8F0' }}
          >
            <ListItemIcon sx={{ minWidth: 32 }}>
              {hasChildren ? (
                isExpanded ? <ExpandMoreIcon sx={{ color: '#5A6675', fontSize: 20 }} /> : <ChevronRightIcon sx={{ color: '#5A6675', fontSize: 20 }} />
              ) : (
                <Box sx={{ width: 20 }} />
              )}
            </ListItemIcon>
            <ListItemText
              primary={node.name}
              primaryTypographyProps={{ color: '#1F2933', fontSize: 13 }}
            />
            {onAddPart && (
              <IconButton size="small" onClick={(e) => { e.stopPropagation(); onAddPart(node.id) }} sx={{ color: '#5A6675' }}>
                <AddIcon fontSize="small" />
              </IconButton>
            )}
          </ListItem>
          {hasChildren && (
            <Collapse in={isExpanded} timeout="auto" unmountOnExit>
              <List disablePadding>
                {renderTree(node.children!, level + 1)}
              </List>
            </Collapse>
          )}
        </Box>
      )
    })
  }

  return (
    <Box>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
        <Typography variant="subtitle2" sx={{ color: '#5A6675' }}>施工部位结构</Typography>
        {onAddPart && (
          <IconButton size="small" onClick={() => onAddPart()} sx={{ color: '#1565A0' }}>
            <AddIcon />
          </IconButton>
        )}
      </Box>
      <List dense sx={{ bgcolor: '#FFFFFF', borderRadius: 1, py: 0 }}>
        {parts.length > 0 ? renderTree(parts) : (
          <ListItem>
            <ListItemText primary="暂无施工部位" primaryTypographyProps={{ color: '#5A6675', fontSize: 13 }} />
          </ListItem>
        )}
      </List>
    </Box>
  )
}

export default PartTree
