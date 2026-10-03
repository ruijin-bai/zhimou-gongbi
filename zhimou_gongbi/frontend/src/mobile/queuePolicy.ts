/**
 * 手机端待传队列的归属与重传规则（纯逻辑）
 *
 * 为什么单独抽成纯函数：队列里躺的是**别人账号拍的照片**。
 * 弱网续传一旦不看归属，换个人登录同一台手机，就会把上一位技术员的现场影像
 * 以自己的身份传进影像库 —— 采集人被替换、责任落错人、而且原始记录无法解释。
 * 这类判定必须能脱离浏览器被测试覆盖，所以统一写在这里，UI 只做展示与调用。
 */

/** 队列里的一条上传任务（与 QueuedUpload 的判定相关字段） */
export interface QueueItemAttribution {
  id: string
  /** 采集账号 id（历史队列可能缺失） */
  ownerId?: string | null
  ownerName?: string | null
  projectId: string
  /** 业务侧稳定幂等键的根：一次采集任务一个 */
  clientRecordId?: string | null
  files?: unknown[]
}

export type SyncBlockReason =
  | 'ok'
  | 'legacy-unassigned'
  | 'other-account'
  | 'project-mismatch'
  | 'no-files'

export interface SyncPlanItem {
  /** 这条队列记录能否上传 */
  canSync: boolean
  reason: SyncBlockReason
  /** 上传时必须使用的幂等键（每个文件一个，稳定且可重算） */
  idempotencyKeys: string[]
  /** 需要用户显式决策时的说明文案 */
  message?: string
}

/** 幂等键根：优先用采集时写入的 clientRecordId；历史数据回退到队列记录 id。 */
export function recordKey(item: QueueItemAttribution): string {
  const record = (item.clientRecordId || '').trim()
  return record || item.id
}

/**
 * 单个文件的幂等键。
 * 约定：`<recordKey>#<fileIndex>`；同一批第 N 个文件在任何一次重试里都是同一个键，
 * 服务端据此把"结果未知后的重传"收敛为同一条 site_image 记录。
 * 上限 80 字符是 site_images.idempotency_key 的列宽，超长按后缀截断。
 */
export function fileIdempotencyKey(item: QueueItemAttribution, fileIndex: number): string {
  const base = `ml:${recordKey(item)}#${fileIndex}`
  if (base.length <= 80) return base
  const tail = `#${fileIndex}`
  return `${base.slice(0, 80 - tail.length - 8)}~${recordKey(item).slice(-6)}${tail}`
}

/**
 * 判断一条队列记录当前能不能上传。
 * - 没有 ownerId：历史队列，**不能**自动归属，必须由用户在界面上显式处理；
 * - ownerId 与当前账号不同：属于其他账号的采集，禁止用当前身份上传；
 * - 项目与当前选中项目不一致：弱网换项目后容易传错工地，禁止自动上传；
 * - 没有文件：数据已损坏（例如浏览器清理了 Blob），提示移除而不是假装同步成功。
 */
export function planQueueItem(
  item: QueueItemAttribution,
  current: { userId: string | null; projectId: string | null },
): SyncPlanItem {
  const files = item.files || []
  if (files.length === 0) {
    return {
      canSync: false,
      reason: 'no-files',
      idempotencyKeys: [],
      message: '本机记录里的影像文件已丢失，无法续传；请重新拍摄或移除该条。',
    }
  }
  if (!item.ownerId) {
    return {
      canSync: false,
      reason: 'legacy-unassigned',
      idempotencyKeys: [],
      message: '这条待传数据没有采集账号信息，系统不会自动猜测归属。请选择归属后再上传，或直接移除。',
    }
  }
  if (!current.userId || item.ownerId !== current.userId) {
    return {
      canSync: false,
      reason: 'other-account',
      idempotencyKeys: [],
      message: '这条待传数据属于其它账号的采集，不能用当前账号上传。请切换回原账号续传。',
    }
  }
  if (!current.projectId || item.projectId !== current.projectId) {
    return {
      canSync: false,
      reason: 'project-mismatch',
      idempotencyKeys: [],
      message: '这条待传数据属于其它项目，请先在顶部切回该项目再续传。',
    }
  }
  return {
    canSync: true,
    reason: 'ok',
    idempotencyKeys: files.map((_, index) => fileIdempotencyKey(item, index)),
  }
}

/** 队列分区：可直接续传 / 需要用户决策（含原因） */
export interface QueuePartition<T extends QueueItemAttribution> {
  syncable: { item: T; plan: SyncPlanItem }[]
  blocked: { item: T; plan: SyncPlanItem }[]
}

export function partitionQueue<T extends QueueItemAttribution>(
  items: T[],
  current: { userId: string | null; projectId: string | null },
): QueuePartition<T> {
  const partition: QueuePartition<T> = { syncable: [], blocked: [] }
  for (const item of items) {
    const plan = planQueueItem(item, current)
    if (plan.canSync) partition.syncable.push({ item, plan })
    else partition.blocked.push({ item, plan })
  }
  return partition
}

/** 待传数量按采集账号分组，供"这台手机上还压着谁的活"展示 */
export function pendingByOwner(items: QueueItemAttribution[]): Record<string, number> {
  const counts: Record<string, number> = {}
  for (const item of items) {
    const key = item.ownerId || '__unassigned__'
    counts[key] = (counts[key] || 0) + 1
  }
  return counts
}

/**
 * 上传成功后的队列动作。
 * 只有服务端**已确认入库**（返回了对应数量的影像记录）才允许移除；
 * 数量不符时保留并标记待处理，避免"显示同步成功但库里没有"。
 */
export function resolveUploadOutcome(
  expectedCount: number,
  returnedCount: number,
): { remove: boolean; warning: string | null } {
  if (returnedCount >= expectedCount) return { remove: true, warning: null }
  return {
    remove: false,
    warning: `服务端只确认了 ${returnedCount}/${expectedCount} 个文件，本条保留在待传队列以便续传。`,
  }
}

/** 本机存储写入失败的统一提示（配额不足/隐私模式/文件丢失） */
export function storageFailureMessage(error: unknown): string {
  const name = (error as { name?: string } | null)?.name || ''
  if (name === 'QuotaExceededError' || name === 'NS_ERROR_DOM_QUOTA_REACHED') {
    return '本机存储空间不足，影像没有存到待传队列。请先上传或清理本机数据后重试。'
  }
  return '本机暂存失败（浏览器可能禁用了本地存储）。请保持联网直接上传，或先处理浏览器设置。'
}
