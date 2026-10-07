/** Server evidence dates are naive UTC; convert that day to datetime-local input. */
export function diaryCaptureLocalTime(day: string, now = new Date()): string {
  const instant = new Date(`${day}T${now.toISOString().slice(11, 16)}:00Z`)
  if (!Number.isFinite(instant.getTime()) || instant.toISOString().slice(0, 10) !== day) {
    throw new Error('施工日期无效，未更改采集时间')
  }
  const local = new Date(instant.getTime() - instant.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
}
