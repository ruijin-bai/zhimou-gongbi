/** 按建议类型给出落到业务对象的主操作；没有专用操作时返回 undefined（用通用"采纳"） */
import React from 'react'
import { Button } from '@mui/material'
import type { Suggestion } from '../../api/siteloop'
import HazardConfirmButton from './HazardConfirmButton'
import PriceApplyButton from './PriceApplyButton'

const AUDIT_KINDS = new Set(['duplicate_report', 'exceeds_target', 'outlier_quantity', 'evidence_date_mismatch', 'evidence_reused'])

export const actionFor = (s: Suggestion, onDone: () => void, navigate?: (to: string) => void): React.ReactNode | undefined => {
  if (AUDIT_KINDS.has(s.kind) && s.subject_type === 'daily_log' && s.subject_id) {
    const go = () => (navigate ? navigate(`/review?focus=${s.subject_id}`) : window.location.assign(`/review?focus=${s.subject_id}`))
    return <Button size="small" variant="contained" onClick={go}>去审核台核对</Button>
  }
  if (s.kind === 'safety_hazard' || s.kind === 'quality_issue' || s.kind === 'schedule_risk') return <HazardConfirmButton s={s} onDone={onDone} />
  if (s.kind === 'missing_price' && s.proposed_action?.type === 'apply_price') return <PriceApplyButton s={s} onDone={onDone} />
  return undefined
}
