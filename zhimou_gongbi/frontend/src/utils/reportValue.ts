/** Format the frozen decimal text without passing monetary cents through a float. */
export function reportDecimal(value: string | number | null | undefined): string {
  if (value == null) return '未知'
  const text = String(value)
  const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(text)
  if (!match) return '未知'
  return match[1] + match[2].replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (match[3] != null ? `.${match[3]}` : '')
}
