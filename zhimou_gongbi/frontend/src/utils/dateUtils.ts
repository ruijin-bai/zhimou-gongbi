/** 日期工具 */
import dayjs from 'dayjs'
import { weekRangeOf } from './weekRange'

export const formatDate = (date: string | Date | null, format = 'YYYY-MM-DD'): string => {
  if (!date) return '-'
  return dayjs(date).format(format)
}

export const formatDateTime = (date: string | Date | null): string => {
  if (!date) return '-'
  return dayjs(date).format('YYYY-MM-DD HH:mm:ss')
}

export const getWeekRange = (date: string | Date = new Date()): [string, string] => {
  // 阶段 5 纠偏：委托 weekRange.ts 权威实现（ISO 周一；dayjs startOf('week') 默认周日导致周日当天口径漂移）
  return weekRangeOf(typeof date === 'string' ? new Date(date + 'T12:00:00') : date)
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
