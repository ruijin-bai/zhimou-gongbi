import { Box, Chip, Stack, Typography } from '@mui/material'
import type { P6RiskResponse } from '../../api/p6RiskApi'
import { p6ImpactGraph } from '../../utils/p6ImpactGraph'

const relationNames = { FS: '完成→开始', SS: '开始→开始', FF: '完成→完成', SF: '开始→完成' }

export default function P6ImpactMap({ data, disabled, onSelect }: {
  data: P6RiskResponse; disabled: boolean; onSelect: (id: string) => void
}) {
  const graph = p6ImpactGraph(data)
  const byId = new Map(graph.nodes.map(node => [node.id, node]))
  const milestoneCount = data.successors.filter(task => task.is_milestone === true).length
  return <Stack spacing={1} data-testid="p6-impact-map">
    <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
      <Typography variant="subtitle2">交接与里程碑关系图</Typography>
      <Chip size="small" variant="outlined" label={`已解析后继 ${data.successors.length}`} />
      <Chip size="small" color="primary" variant="outlined" label={`其中里程碑 ${milestoneCount}`} />
    </Stack>
    <Typography variant="caption" color="text.secondary">从当前异常沿固定计划的已解析依赖查看交接。节点可点击；横向关系表示依赖，不表示时间或正式关键路径。</Typography>
    {graph.edges.length > 0 ? <Box role="region" aria-label="交接关系图，可横向及纵向滚动" tabIndex={0} sx={{ overflow: 'auto', maxWidth: '100%', maxHeight: 360, border: '1px solid #E2E8F0', bgcolor: '#F7F9FC' }}>
      <Box sx={{ position: 'relative', width: graph.width, height: graph.height }}>
        <svg width={graph.width} height={graph.height} aria-label="来源依赖连线" role="img" style={{ position: 'absolute', inset: 0 }}>
          <defs><marker id="p6-impact-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#8293A3" /></marker></defs>
          {graph.edges.map(edge => {
            const from = byId.get(edge.predecessor_id)!, to = byId.get(edge.successor_id)!
            const x1 = from.x + 200, y1 = from.y + 30, x2 = to.x, y2 = to.y + 30
            const middle = (x1 + x2) / 2
            const lag = edge.lag_hours == null ? '滞后待核' : `${edge.lag_hours}h`
            return <g key={edge.relation_id} data-testid="p6-impact-edge" data-relation-id={edge.relation_id}>
              <title>{`${from.label} → ${to.label}；${relationNames[edge.relation_type]}；${lag}；${edge.statement}`}</title>
              <path d={`M ${x1} ${y1} C ${middle} ${y1}, ${middle} ${y2}, ${x2 - 3} ${y2}`} fill="none" stroke="#8293A3" strokeWidth="1.5" markerEnd="url(#p6-impact-arrow)" />
              <rect x={middle - 46} y={(y1 + y2) / 2 - 10} width="92" height="20" fill="#F7F9FC" />
              <text x={middle} y={(y1 + y2) / 2 + 4} textAnchor="middle" fill="#526677" fontSize="11">{edge.relation_type} · {lag}</text>
            </g>
          })}
        </svg>
        {graph.nodes.map(node => <Box key={node.id} component="button" type="button" disabled={disabled} aria-label={`研判${node.label}`} data-testid="p6-impact-node" data-task-id={node.id}
          onClick={() => onSelect(node.id)} sx={{ position: 'absolute', left: node.x, top: node.y, width: 200, minHeight: 60, p: 1, textAlign: 'left', bgcolor: '#fff', border: '1px solid', borderColor: node.root && data.severity !== 'info' ? '#D49683' : node.milestone || node.root ? '#1565A0' : '#CBD5E1', borderLeftWidth: 3, borderRadius: 1, cursor: 'pointer', '&:hover': { bgcolor: '#EDF4FA' }, '&:focus-visible': { outline: '2px solid #1565A0', outlineOffset: 2 }, '&:disabled': { opacity: .6, cursor: 'default' } }}>
          <Typography component="span" variant="caption" sx={{ display: 'block', color: node.root && data.severity !== 'info' ? '#8F4934' : '#1565A0' }}>{node.root ? '当前研判作业' : node.milestone ? node.milestoneType === 'start' ? '开始里程碑' : node.milestoneType === 'finish' ? '完成里程碑' : '里程碑' : '后续交接'}</Typography>
          <Typography component="span" variant="body2" fontWeight={600} sx={{ display: 'block', lineHeight: 1.4, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={node.label}>{node.label}</Typography>
        </Box>)}
      </Box>
    </Box> : <Typography variant="body2" color="text.secondary">暂无可在概览中完整展示的依赖路径，请查看下方后继与来源明细。</Typography>}
    {(graph.omittedSuccessors > 0 || graph.invalidPaths > 0 || data.network.truncated || data.network.has_cycle || data.network.unresolved_relation_count > 0) && <Typography variant="caption" color="warning.dark">{[
      graph.omittedSuccessors > 0 && `概览未展示 ${graph.omittedSuccessors} 个已返回后继，完整内容见下方`,
      graph.invalidPaths > 0 && `${graph.invalidPaths} 条返回路径结构待核，未连图`,
      data.network.truncated && '源依赖范围未完整返回', data.network.has_cycle && '源关系包含循环',
      data.network.unresolved_relation_count > 0 && `${data.network.unresolved_relation_count} 条源关系尚未解析`,
    ].filter(Boolean).join('；')}。图中未显示不代表没有影响。</Typography>}
  </Stack>
}
