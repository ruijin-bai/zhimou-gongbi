/** 单位仅作为人工填写候选，不匹配工程归属或换算量值。 */
import client from './client'

export const vocabularyApi = {
  units: () => client.get('/vocabulary/units') as Promise<{ code: number; data: { units: string[] } }>,
}
