/**
 * 预警处置台的纯逻辑（T14）
 *
 * 为什么抽成纯函数：处置台最容易出的两类问题是
 * ① 界面上给了"当前状态不允许"的按钮（点下去才报 409），
 * ② "关闭"被误当成"点一下就好"，而它需要**非提交人**复查并写结论 —— 自查自纠等于没查。
 * 这两件事都能脱离 DOM 判定，所以写在这里并被单测覆盖。
 *
 * ⚠️ 这里**不引入任何运行期 import**：本模块要被 `node --test` 直接执行（TS 类型剥离），
 * 运行时解析相对路径不带扩展名会失败。动作表因此在本模块内定义，
 * 展示用的标签/颜色仍在 `utils/constants.ts`（由组件引入，不进本模块的依赖链）。
 */

/** 与本模块一致的动作集合（与后端 WarningService._ALLOWED_TRANSITIONS 对齐） */
export const WARNING_ALLOWED_ACTIONS: Record<string, string[]> = {
  open: ['acknowledge', 'dismiss'],
  acknowledged: ['start', 'dismiss'],
  in_progress: ['submit_review', 'dismiss'],
  pending_review: ['close', 'start'],
  closed: ['reopen'],
  dismissed: ['start'],
}

/** 动作 → 文案与提示（组件渲染用；不参与判定） */
export const WARNING_ACTION_LABELS: Record<string, { label: string; hint: string }> = {
  acknowledge: { label: '确认知悉', hint: '确认已看到这条预警' },
  start: { label: '开始处置', hint: '进入处置状态' },
  submit_review: { label: '提交复查', hint: '处置完成，交他人复查' },
  close: { label: '复查通过并关闭', hint: '需由非提交人复查后关闭，并填写复查结论' },
  reopen: { label: '重开', hint: '复查发现未根治，重新进入处置（轮次 +1）' },
  dismiss: { label: '判为误报', hint: '需写明原因' },
  return_review: { label: '退回处置', hint: '独立复查后写明原因，进入下一轮处置' },
}

export interface WarningLike {
  status: string
  evidence_sufficient: boolean
  round: number
  owner_id?: string | null
  version?: number
  linked_issue_id?: string | null
  events?: Array<{ action: string; actor_id: string | null; round?: number }>
}

/** 当前状态下可用的动作（顺序即按钮顺序） */
export function allowedActions(warning: WarningLike): string[] {
  if (warning.linked_issue_id) return []
  // 新版本使用明确动作；无 version 的旧纯逻辑调用仍保留旧动作别名。
  if (warning.version !== undefined && warning.status === 'pending_review') return ['close', 'return_review']
  if (warning.version !== undefined && warning.status === 'dismissed') return ['reopen']
  return WARNING_ALLOWED_ACTIONS[warning.status] ?? []
}

/** 把动作收窄为后端接受的字面量联合，避免调用处传错字符串 */
export type WarningAction =
  | 'acknowledge' | 'start' | 'submit_review' | 'close' | 'return_review' | 'reopen' | 'dismiss'

/** 当前状态下的可用动作（已收窄类型） */
export function allowedWarningActions(warning: WarningLike): WarningAction[] {
  return allowedActions(warning) as WarningAction[]
}

/** 动作是否需要填写说明（后端也会强校验，这里只是不让人白填一遍） */
export function actionRequiresNote(action: string): boolean {
  return ['dismiss', 'close', 'return_review', 'reopen', 'submit_review'].includes(action)
}

/** 找到最后一次"提交复查"的人（用于提前拦住自查自纠） */
export function lastReviewerId(warning: WarningLike): string | null {
  const events = warning.events ?? []
  for (let i = events.length - 1; i >= 0; i -= 1) {
    if (events[i].action === 'submit_review' && (warning.version === undefined || events[i].round === warning.round)) return events[i].actor_id ?? null
  }
  return null
}

export type ActionBlock = { action: string; reason: string }

/**
 * 能"扫描/流转预警"的角色 —— 与后端权限矩阵一致（`p6:manage`）。
 *
 * 为什么要在这里再写一遍：T14 岗位走查实测发现，项目经理（project_manager）只有 `p6:view`，
 * 但预警处置台对 project_manager 开放了入口和按钮，点下去才吃 403
 * —— 现场会以为"系统坏了"。前端必须提前按角色把动作收起来并说明原因。
 *
 * ⚠️ 权限的权威来源仍是后端 `app/core/permissions.py`；这里只是**展示层**的提前拦截，
 * 不代表可以放宽后端校验。矩阵变化时两处必须一起改。
 */
export const WARNING_MANAGE_ROLES: readonly string[] = ['manager', 'admin']

/** 当前角色是否具备预警处置（扫描/流转）权限 */
export function canManageWarnings(role: string | null | undefined): boolean {
  return !!role && WARNING_MANAGE_ROLES.includes(role)
}

export const ROLE_READONLY_REASON = '预警处置需要管理层权限（当前角色只读）'

/**
 * 返回当前**不可用**的动作及原因。
 * 例：close 在"提交复查的人 == 当前用户"时必须禁用并说明原因，
 * 而不是让用户点了再吃 403（现场会以为系统坏了）。
 *
 * role 传入时额外按权限矩阵收窄：无 p6:manage 的角色所有处置动作都不可用。
 */
export function blockedActions(
  warning: WarningLike,
  currentUserId: string | null,
  role?: string | null,
): ActionBlock[] {
  const blocked: ActionBlock[] = []
  // 角色层面先拦：只读角色不该看到能点的处置按钮
  if (role !== undefined && !canManageWarnings(role)) {
    for (const action of allowedActions(warning)) {
      blocked.push({ action, reason: ROLE_READONLY_REASON })
    }
    return blocked
  }
  for (const action of allowedActions(warning)) {
    if (action === 'close' || action === 'return_review') {
      const reviewer = lastReviewerId(warning)
      if (reviewer === null && action === 'close') {
        blocked.push({ action, reason: '还没有提交复查记录，无法关闭' })
        continue
      }
      if (currentUserId && (reviewer === currentUserId || (warning.version !== undefined && warning.owner_id === currentUserId))) {
        blocked.push({ action, reason: '同一责任人不得独立复查并关闭自己的处置，请由他人复查' })
      }
    }
  }
  return blocked
}

/** 动作是否对当前用户可用 */
export function canAct(
  warning: WarningLike,
  action: string,
  currentUserId: string | null,
  role?: string | null,
): boolean {
  if (!allowedActions(warning).includes(action)) return false
  return !blockedActions(warning, currentUserId, role).some((item) => item.action === action)
}

/** 动作按钮文案与提示 */
export function actionMeta(action: string): { label: string; hint: string } {
  return WARNING_ACTION_LABELS[action] ?? { label: action, hint: '' }
}

export interface WarningSortKey {
  evidence_sufficient: boolean
  severity: string
  status: string
  created_at: string | null
}

const SEVERITY_WEIGHT: Record<string, number> = { critical: 3, warning: 2, info: 1 }

/**
 * 列表排序：**证据不足排最前**（那是资料问题，不补就永远过不了门禁），
 * 再按严重度、创建时间。后端已按此排序，前端重排是为了本地筛选后仍然一致。
 */
export function sortWarnings<T extends WarningSortKey>(items: T[]): T[] {
  return [...items].sort((a, b) => {
    if (a.evidence_sufficient !== b.evidence_sufficient) return a.evidence_sufficient ? 1 : -1
    const severityDiff = (SEVERITY_WEIGHT[b.severity] ?? 0) - (SEVERITY_WEIGHT[a.severity] ?? 0)
    if (severityDiff !== 0) return severityDiff
    return (b.created_at ?? '').localeCompare(a.created_at ?? '')
  })
}

/** 计数器：把"证据不足且未闭环"单独算出来，避免和"实际落后"混成一个数 */
export function summarizeCounts(counts: Record<string, number> | undefined): {
  openTotal: number
  evidenceInsufficient: number
  text: string
} {
  const safe = counts ?? {}
  const openTotal =
    (safe.open ?? 0) + (safe.acknowledged ?? 0) + (safe.in_progress ?? 0) + (safe.pending_review ?? 0)
  const evidenceInsufficient = safe.evidence_insufficient_open ?? 0
  const parts = [`未闭环 ${openTotal} 条`, `已关闭 ${safe.closed ?? 0} 条`, `已判误报 ${safe.dismissed ?? 0} 条`]
  if (evidenceInsufficient > 0) parts.push(`其中证据不足/未报 ${evidenceInsufficient} 条`)
  return { openTotal, evidenceInsufficient, text: parts.join(' · ') }
}

/**
 * 站内通知积压提示（T16：任务积压必须能被发现）。
 *
 * 为什么要在界面上说出来：预警写进 outbox 但没人投递时，界面上完全看不出异常，
 * 现场只会以为"系统没提醒"或"没预警"。所以积压要显式提示，并给出手动补投的去处。
 *
 * 返回 null 表示无需提示（无积压或数据未加载）。
 */
export function backlogNotice(pending: number | null | undefined): string | null {
  if (typeof pending !== 'number' || !Number.isFinite(pending) || pending <= 0) return null
  return `站内通知待发 ${pending} 条：通知尚未投递到人。可由运维在「运维可观测」手动补投，或开启定时投递。`
}
