import client from './client'

export const exportApi = {
  evidencePackage: (params: { project_id: string; workpoint_id?: string; date_from?: string; date_to?: string }) =>
    client.get('/export/evidence-package', { params, responseType: 'blob' }) as Promise<Blob>,
}
