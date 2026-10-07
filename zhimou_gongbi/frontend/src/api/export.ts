import client, { getLiveToken } from './client'
import { validateArchiveDownload } from '../utils/downloadArtifact'

/** 通过 fetch + Authorization 头下载文件（token 不进 URL），并触发浏览器保存。 */
export async function downloadFile(url: string, filename: string) {
  const token = getLiveToken()
  const res = await fetch(url, { headers: token ? { Authorization: `Bearer ${token}` } : undefined })
  if (!res.ok) throw new Error(`下载失败 (${res.status})`)
  const blob = await res.blob()
  await validateArchiveDownload(blob)
  if (token !== getLiveToken()) throw new Error('账号已切换，请重新下载')
  const objectUrl = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = objectUrl
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(objectUrl)
}

export const exportApi = {
  evidencePackage: (params: { project_id: string; workpoint_id?: string; date_from?: string; date_to?: string; record_scope?: 'project_records' | 'approved_records'; fact_cutoff?: string }) =>
    client.get('/export/evidence-package', { params, responseType: 'blob' }) as Promise<Blob>,

  /** 报表打包：Excel（多页签：报表/分项明细/问题台账/影像证据）+ AI 综述 + 影像文件 */
  reportPackage: (reportId: string, kind: 'weekly' | 'monthly') =>
    downloadFile(
      `/api/v1/export/report-package?report_id=${reportId}&kind=${kind}`,
      `施工${kind === 'weekly' ? '周报' : '月报'}_报表打包_${reportId.slice(0, 8)}.zip`,
    ),

  /** 仅报表 Excel */
  reportExcel: (reportId: string, kind: 'weekly' | 'monthly') =>
    downloadFile(
      `/api/v1/export/${kind}/${reportId}`,
      `施工${kind === 'weekly' ? '周报' : '月报'}_${reportId.slice(0, 8)}.xlsx`,
    ),
}
