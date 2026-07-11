/** DemoProvider — 演示模式 Context */
import React, { createContext, useContext, useState, useCallback } from 'react'

interface DemoContextValue {
  active: boolean
  start: () => void
  stop: () => void
  step: number
  next: () => void
  prev: () => void
  goto: (step: number) => void
}

const DemoContext = createContext<DemoContextValue | undefined>(undefined)

const TOTAL_STEPS = 5

export const DemoProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [active, setActive] = useState(false)
  const [step, setStep] = useState(0)

  const start = useCallback(() => { setActive(true); setStep(0) }, [])
  const stop = useCallback(() => { setActive(false); setStep(0) }, [])
  const next = useCallback(() => setStep((s) => Math.min(s + 1, TOTAL_STEPS - 1)), [])
  const prev = useCallback(() => setStep((s) => Math.max(s - 1, 0)), [])
  const goto = useCallback((s: number) => setStep(s), [])

  return (
    <DemoContext.Provider value={{ active, start, stop, step, next, prev, goto }}>
      {children}
    </DemoContext.Provider>
  )
}

export const useDemo = (): DemoContextValue => {
  const ctx = useContext(DemoContext)
  if (!ctx) throw new Error('useDemo must be used within DemoProvider')
  return ctx
}
