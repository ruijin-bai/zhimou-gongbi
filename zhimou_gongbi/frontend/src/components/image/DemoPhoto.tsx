import type { ReactNode } from 'react'
export function Photo({ asset, className = '', children }: { asset: number; className?: string; children?: ReactNode }) {
  return <div role={children ? 'group' : 'img'} aria-label={`${['挖掘机与运输车辆', '桥墩钢筋安装', '桥墩模板', '路基碾压', '混凝土浇筑', '桥面施工'][asset]} · AI生成示意影像`} className={`pd-photo ${className}`} style={{ backgroundPosition: `${asset % 2 ? 100 : 0}% ${Math.floor(asset / 2) * 50}%` }}>{children}</div>
}
