import { useEffect, useState } from 'react'
import { factLedgerApi, type ConstructionTask } from '../../api/factLedger'
import { checkConstructionTasks } from '../../utils/constructionTaskChoices'
import { useClosureContext } from './closureContext'

/** 当前配置用于明确选择和名称展示，不替代历史实绩或原决定快照。 */
export function useConstructionTasks() {
  const { key, projectId, isCurrent } = useClosureContext()
  const [retry, setRetry] = useState(0)
  const scope = `${key}:${retry}`
  const [read, setRead] = useState<{ scope: string; items: ConstructionTask[]; error: string } | null>(null)
  useEffect(() => {
    let active = true
    if (!projectId || !isCurrent(key)) return
    factLedgerApi.listTasks({ project_id: projectId, include_closed: true }).then(res => {
      if (active && isCurrent(key)) setRead({ scope, items: checkConstructionTasks(res.data?.items, projectId), error: '' })
    }).catch(error => {
      if (active && isCurrent(key)) setRead({ scope, items: [], error: error?.message || '施工任务读取失败，请重新读取' })
    })
    return () => { active = false }
  }, [scope, projectId, key, isCurrent])
  const current = read?.scope === scope && isCurrent(key) ? read : null
  return { items: current?.items || [], loading: !current, error: current?.error || '', retry: () => setRetry(value => value + 1) }
}
