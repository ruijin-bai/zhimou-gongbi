/** 数据资产 API：仅聚合已审核日报，保证统计可追溯。 */
import client from './client'
import type { DataAssetOverview } from '../types'

export const dataAssetsApi = {
  overview: (params: { project_id?: string; workpoint_id?: string; date_from?: string; date_to?: string; fact_cutoff?: string } = {}) =>
    client.get('/data-assets/overview', { params }) as Promise<{ code: number; data: DataAssetOverview }>,
}
