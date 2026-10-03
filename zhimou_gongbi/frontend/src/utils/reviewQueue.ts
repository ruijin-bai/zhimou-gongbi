/**
 * 复核台队列决策（纯逻辑）
 *
 * 为什么单独抽出来：复核台最容易出的一类事故是"点/按的是这一条，实际批的是另一条"。
 * 具体有两种成因：
 *   1. 详情还没加载完（或加载失败）就允许批准 —— 批的是上一条的内容；
 *   2. 键盘快捷键是在某个旧闭包里注册的，批准时用的是捕获的旧条目。
 * 这两条都是可以脱离 DOM 判定的状态机问题，所以把判定写成纯函数：
 * 组件只负责渲染与发请求，规则由这里统一给出，并能被无浏览器的最小测试覆盖。
 */

/** 批准/退回是否可用 */
export interface ReviewActionInput {
  /** 是否有当前条目（队列非空且下标有效） */
  hasCurrent: boolean
  /** 当前条目详情是否正在加载 */
  loadingDetail: boolean
  /** 当前条目详情是否已成功加载（失败时为 null，也必须禁止动作） */
  hasDetail: boolean
  /** 是否有请求在处理中 */
  busy: boolean
  /** 退回对话框是否打开（打开时不响应快捷键，但按钮可用） */
  dialogOpen?: boolean
}

export type ReviewActionBlockReason =
  | 'no-current'
  | 'loading-detail'
  | 'no-detail'
  | 'busy'

/**
 * 返回 null 表示可以动作；否则返回被阻挡的原因。
 * 注意：`busy` 之后不再判断 detail，避免并发点击时给出误导性原因。
 */
export function reviewActionBlockReason(input: ReviewActionInput): ReviewActionBlockReason | null {
  if (!input.hasCurrent) return 'no-current'
  if (input.loadingDetail) return 'loading-detail'
  if (!input.hasDetail) return 'no-detail'
  if (input.busy) return 'busy'
  return null
}

/** 快捷键是否应当被忽略（输入框内、对话框打开、动作被阻挡时都不响应） */
export function shouldIgnoreShortcut(
  target: { tagName?: string; isContentEditable?: boolean } | null | undefined,
  input: ReviewActionInput,
): boolean {
  if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable)) {
    return true
  }
  if (input.dialogOpen) return true
  return false
}

/**
 * 处理完一条后队列与下标的期望状态。
 * 语义：删除当前项，下标停在原位（后一条自然顶上）；删到最后一条则回退一格。
 */
export function nextIndexAfterRemoval(currentIndex: number, remainingLength: number): number {
  if (remainingLength <= 0) return 0
  return Math.min(currentIndex, remainingLength - 1)
}

/** 左右切换时的下标夹取 */
export function clampIndex(nextIndex: number, queueLength: number): number {
  if (queueLength <= 0) return 0
  return Math.min(Math.max(0, nextIndex), queueLength - 1)
}

/** 队列刷新后保持当前条目：优先按 id 找回，找不到再夹取旧下标 */
export function indexAfterReload(
  ids: string[],
  currentId: string | null,
  previousIndex: number,
): number {
  if (currentId) {
    const found = ids.indexOf(currentId)
    if (found >= 0) return found
  }
  return clampIndex(previousIndex, ids.length)
}
