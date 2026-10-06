type IconName = 'arrow' | 'chevron' | 'info' | 'refresh' | 'upload' | 'document' | 'question' | 'bulb'
const paths: Record<IconName, string> = {
  document: 'M7 3h7l4 4v14H7zM14 3v5h4M10 12h5M10 16h5',
  question: 'M9 8a3 3 0 0 1 6 0c0 2-3 2-3 5M12 17h.01',
  bulb: 'M9 18h6M10 21h4M9 15c0-2-3-3-3-7a6 6 0 0 1 12 0c0 4-3 5-3 7v1H9z',
  arrow: 'M4 12h16M14 6l6 6-6 6',
  chevron: 'm6 9 6 6 6-6',
  info: 'M12 11v6M12 7h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0',
  refresh: 'M20 7v5h-5M4 17v-5h5M6.1 6.1A8 8 0 0 1 20 12M4 12a8 8 0 0 0 13.9 5.9',
  upload: 'M12 16V3m-5 5 5-5 5 5M4 15v5a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-5',
}
export function ProgressIcon({ name, className = '' }: { name: IconName; className?: string }) {
  return <svg className={`pi-icon ${className}`} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]}/></svg>
}
