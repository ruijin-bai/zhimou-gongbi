/** 日期工具 */
import dayjs from 'dayjs'

export const formatDate = (date: string | Date | null, format = 'YYYY-MM-DD'): string => {
  if (!date) return '-'
  return dayjs(date).format(format)
}

export const formatDateTime = (date: string | Date | null): string => {
  if (!date) return '-'
  return dayjs(date).format('YYYY-MM-DD HH:mm:ss')
}

export const getWeekRange = (date: string | Date = new Date()): [string, string] => {
  const d = dayjs(date)
  const monday = d.startOf('week').add(1, 'day') // 周一
  const sunday = monday.add(6, 'day')
  return [monday.format('YYYY-MM-DD'), sunday.format('YYYY-MM-DD')]
}

export const getMonthString = (date: string | Date = new Date()): string => {
  return dayjs(date).format('YYYY-MM')
}

export const today = (): string => dayjs().format('YYYY-MM-DD')

export const daysAgo = (n: number): string => dayjs().subtract(n, 'day').format('YYYY-MM-DD')

export const dateRange = (start: string, end: string): string[] => {
  const result: string[] = []
  let current = dayjs(start)
  const endDay = dayjs(end)
  while (current <= endDay) {
    result.push(current.format('YYYY-MM-DD'))
    current = current.add(1, 'day')
  }
  return result
}
