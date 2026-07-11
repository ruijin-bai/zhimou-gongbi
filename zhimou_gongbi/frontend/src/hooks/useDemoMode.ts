/** 演示模式 Hook */
import { useUIContext } from '../store/UIContext'

export const useDemoMode = () => {
  const { demoMode, toggleDemoMode, demoStep, setDemoStep } = useUIContext()

  const nextStep = () => setDemoStep(demoStep + 1)
  const prevStep = () => setDemoStep(Math.max(0, demoStep - 1))
  const resetSteps = () => setDemoStep(0)

  return {
    demoMode,
    toggleDemoMode,
    demoStep,
    nextStep,
    prevStep,
    resetSteps,
  }
}
