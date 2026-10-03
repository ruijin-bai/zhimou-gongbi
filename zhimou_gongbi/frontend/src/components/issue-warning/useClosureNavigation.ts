import { useLayoutEffect } from 'react'
import { useUIContext } from '../../store/UIContext'

/** 同一办理弹窗聚合自身及内联关联草稿；不以导航代替业务提交。 */
export function useClosureNavigation(dirty: boolean, busy: boolean) {
  const { setUnsavedChanges, requestNavigation } = useUIContext()
  // Register the committed draft before a following Escape/click can run.
  useLayoutEffect(() => {
    setUnsavedChanges(dirty || busy, undefined, {
      blocked: busy,
      message: busy ? '办理动作正在提交，请等待结果后再离开。' : '本次办理内容尚未提交。请继续编辑并使用对应业务按钮提交，或明确放弃本次输入。',
    })
    const beforeUnload = (event: BeforeUnloadEvent) => { if (dirty || busy) { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', beforeUnload)
    return () => { setUnsavedChanges(false); window.removeEventListener('beforeunload', beforeUnload) }
  }, [dirty, busy, setUnsavedChanges])
  return requestNavigation
}
