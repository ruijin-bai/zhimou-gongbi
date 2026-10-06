import { useEffect, useState } from 'react'
import { today } from '../utils/dateUtils'

/** Local calendar date; resumes immediately after a background tab or midnight. */
export function useCurrentDate() {
  const [date, setDate] = useState(today)
  useEffect(() => {
    const refresh = () => setDate(today())
    const timer = window.setInterval(refresh, 30000)
    window.addEventListener('focus', refresh)
    document.addEventListener('visibilitychange', refresh)
    return () => { window.clearInterval(timer); window.removeEventListener('focus', refresh); document.removeEventListener('visibilitychange', refresh) }
  }, [])
  return date
}
