/** 词表治理采用CAS；填报候选仍用原来的只读GET。 */
import client from './client'

export type DictionaryCategory = 'crew' | 'unit' | 'process'
export interface DictionaryConfig {
  project_id: string
  scope: 'project_dictionary_only'
  categories: Record<DictionaryCategory, { values: string[]; revision: number; updated_at: string | null }>
}
export const dictionariesApi = {
  config: (projectId: string) => client.get(`/projects/${projectId}/dictionaries/config-view`) as Promise<{ code: number; data: DictionaryConfig }>,
  update: (projectId: string, category: DictionaryCategory, values: string[], expectedRevision: number) =>
    client.put(`/projects/${projectId}/dictionaries/${category}`, { values, expected_revision: expectedRevision }) as Promise<{ code: number; data: { category: DictionaryCategory; values: string[]; revision: number } }>,
}
