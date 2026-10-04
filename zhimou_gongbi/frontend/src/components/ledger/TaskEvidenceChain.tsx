import { Box, ButtonBase, Chip, Paper, Stack, Typography } from '@mui/material'
import type { TaskCenterItem, TaskPlanMapping } from '../../api/factLedger'
import { colors } from '../../theme/tokens'
import { taskEvidenceStages, type EvidenceStageId } from '../../utils/taskEvidencePresentation'

export default function TaskEvidenceChain({ item, plans, onSelect }: {
  item: TaskCenterItem
  plans: TaskPlanMapping[]
  onSelect: (stage: EvidenceStageId) => void
}) {
  return <Paper variant="outlined" sx={{ mt: 2, mb: 2, overflow: 'hidden' }} aria-label="施工任务业务证据链">
    <Box sx={{ p: 1.5, bgcolor: colors.surfaceAlt, borderBottom: '1px solid', borderColor: 'divider' }}>
      <Typography variant="subtitle2">从计划依据到报告交付</Typography>
      <Typography variant="caption" color="text.secondary">点击环节核对依据；每个环节单独核查，影像引用不代表验收，暂无待办不代表无风险。</Typography>
    </Box>
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'repeat(2, minmax(0, 1fr))', lg: 'repeat(5, minmax(0, 1fr))' } }}>
      {taskEvidenceStages(item, plans).map((stage, index) => <ButtonBase key={stage.id} onClick={() => onSelect(stage.id)}
        data-testid={`task-chain-${stage.id}`} aria-label={`${stage.title}：${stage.status}`}
        sx={{ p: { xs: 1, sm: 1.5 }, gridColumn: { xs: stage.id === 'report' ? '1 / -1' : 'auto', sm: 'auto' }, alignItems: 'flex-start', justifyContent: 'flex-start', textAlign: 'left', border: '1px solid', borderColor: 'divider', minWidth: 0,
          '&:hover': { bgcolor: colors.surfaceAlt }, '&.Mui-focusVisible': { outline: '2px solid', outlineColor: colors.primary, outlineOffset: -2 } }}>
        <Box sx={{ width: '100%', overflowWrap: 'anywhere' }}>
          <Stack direction="row" gap={.5} alignItems="center" sx={{ mb: { xs: .5, sm: 1 } }}>
            <Typography variant="caption" fontWeight={700} color="primary.main">0{index + 1}</Typography>
            <Typography variant="subtitle2" sx={{ fontSize: { xs: 12, sm: 14 } }}>{stage.title}</Typography>
          </Stack>
          <Chip size="small" variant="outlined" color={stage.attention ? 'warning' : 'default'} label={stage.status} sx={{ mb: { xs: 0, sm: 1 }, maxWidth: '100%', height: 'auto', minHeight: 24, '& .MuiChip-label': { whiteSpace: 'normal', py: .25 } }} />
          <Typography variant="caption" color="text.secondary" sx={{ display: { xs: 'none', sm: 'block' } }}>{stage.detail}</Typography>
        </Box>
      </ButtonBase>)}
    </Box>
  </Paper>
}
