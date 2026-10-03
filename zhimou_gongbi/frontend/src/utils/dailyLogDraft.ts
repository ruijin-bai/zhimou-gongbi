/**
 * 日报草稿本地保护（桌面端）
 *
 * 为什么需要：日报表单是「长文 + 结构化字段」的混合录入，技术员往往先写正文再补
 * 影像。补影像会触发详情刷新（`log.updated_at` 变化会重置表单），正文如果只存在
 * 组件 state 里就整段丢了；刷新、误关标签页、断网同理。
 *
 * 设计约束：
 * - 按**日报 ID** 分片存储，互不覆盖；同时保存该条日报的 `updated_at` 作为
 *   服务器版本基线，用于判断"这条在我编辑期间被别人改过"。
 * - 只存表单字段文本，不存 token / 用户 / 项目等敏感信息。
 * - 版本化 schema，旧版本直接忽略而不是猜测迁移。
 * - 任何读写失败（隐私模式、配额满、脏数据）都必须静默降级为"没有草稿"，
 *   绝不能因为本地存储异常阻断填报或让保存按钮假成功。
 */

const STORAGE_PREFIX = 'zhimou.dailyLogDraft'
const SCHEMA_VERSION = 1 as const

/** 一条日报的本地草稿 */
export interface DailyLogDraft {
  v: typeof SCHEMA_VERSION
  logId: string
  /** 服务器版本基线：与当前详情不一致说明远端已更新（可能别人的复核结果） */
  serverUpdatedAt: string
  /** 表单字段 -> 文本值 */
  values: Record<string, string>
  savedAt: string
}

export type DraftRecovery =
  | { kind: 'none' }
  | { kind: 'stale' }
  | { kind: 'invalid' }
  | { kind: 'recoverable'; draft: DailyLogDraft; changedKeys: string[] }
  | { kind: 'conflict'; draft: DailyLogDraft; changedKeys: string[] }

const keyFor = (logId: string): string => `${STORAGE_PREFIX}.${logId}`

const safeStorage = (): Storage | null => {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return null
    // 隐私模式 / 禁用存储：探测一次，失败即降级
    const probe = `${STORAGE_PREFIX}.__probe`
    window.localStorage.setItem(probe, '1')
    window.localStorage.removeItem(probe)
    return window.localStorage
  } catch {
    return null
  }
}

const isDraft = (raw: unknown, logId: string): raw is DailyLogDraft => {
  if (!raw || typeof raw !== 'object') return false
  const d = raw as Partial<DailyLogDraft>
  return (
    d.v === SCHEMA_VERSION &&
    d.logId === logId &&
    typeof d.serverUpdatedAt === 'string' &&
    typeof d.savedAt === 'string' &&
    !!d.values &&
    typeof d.values === 'object'
  )
}

/** 写入草稿。返回是否真的写成功（失败不抛错，由调用方决定是否提示）。 */
export function saveDraft(
  logId: string,
  serverUpdatedAt: string,
  values: Record<string, string>,
): boolean {
  const store = safeStorage()
  if (!store) return false
  const draft: DailyLogDraft = {
    v: SCHEMA_VERSION,
    logId,
    serverUpdatedAt: serverUpdatedAt || '',
    values: { ...values },
    savedAt: new Date().toISOString(),
  }
  try {
    store.setItem(keyFor(logId), JSON.stringify(draft))
    return true
  } catch {
    return false
  }
}

/** 读取草稿。任何异常/脏数据都按"没有草稿"处理。 */
export function readDraft(logId: string): DailyLogDraft | null {
  const store = safeStorage()
  if (!store) return null
  let raw: string | null
  try {
    raw = store.getItem(keyFor(logId))
  } catch {
    return null
  }
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw)
    return isDraft(parsed, logId) ? parsed : null
  } catch {
    return null
  }
}

/** 清除草稿（保存成功、提交成功或用户显式丢弃时调用）。 */
export function clearDraft(logId: string): void {
  const store = safeStorage()
  if (!store) return
  try {
    store.removeItem(keyFor(logId))
  } catch {
    /* 清理失败不应阻断主流程 */
  }
}

/** 与服务器当前值逐字段比较，返回"本地有改动"的字段名（稳定排序）。 */
export function changedKeys(
  draftValues: Record<string, string>,
  serverValues: Record<string, string>,
): string[] {
  const keys = new Set([...Object.keys(draftValues), ...Object.keys(serverValues)])
  const changed: string[] = []
  keys.forEach((k) => {
    const l = (draftValues[k] ?? '').trim()
    const s = (serverValues[k] ?? '').trim()
    if (l !== s) changed.push(k)
  })
  return changed.sort()
}

/**
 * 判断草稿能否恢复。
 * - `recoverable`：草稿比服务器新，且服务器版本基线一致 -> 可以直接恢复本地值
 * - `conflict`：编辑期间远端已更新 -> 不能悄悄覆盖，必须让用户明确选择
 * - `stale`：草稿与服务器内容完全一致 -> 没有恢复价值，直接清掉
 * - `none` / `invalid`：没有草稿或草稿已损坏
 */
export function evaluateDraft(
  logId: string,
  serverUpdatedAt: string,
  serverValues: Record<string, string>,
): DraftRecovery {
  const draft = readDraft(logId)
  if (!draft) return { kind: 'none' }
  const changed = changedKeys(draft.values, serverValues)
  if (changed.length === 0) return { kind: 'stale' }
  if (draft.serverUpdatedAt && serverUpdatedAt && draft.serverUpdatedAt !== serverUpdatedAt) {
    return { kind: 'conflict', draft, changedKeys: changed }
  }
  return { kind: 'recoverable', draft, changedKeys: changed }
}
