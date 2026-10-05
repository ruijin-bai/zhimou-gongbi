/** 按建议类型给出落到业务对象的主操作；没有专用操作时返回 undefined（用通用"采纳"） */
import React from 'react'
import type { Suggestion } from '../../api/siteloop'
import HazardConfirmButton from './HazardConfirmButton'
import PriceApplyButton from './PriceApplyButton'

export const actionFor = (s: Suggestion, onDone: () => void): React.ReactNode | undefined => {
  if (s.kind === 'safety_hazard' || s.kind === 'quality_issue' || s.kind === 'schedule_risk') return <HazardConfirmButton s={s} onDone={onDone} />
  if (s.kind === 'missing_price' && s.proposed_action?.type === 'apply_price') return <PriceApplyButton s={s} onDone={onDone} />
  return undefined
}
