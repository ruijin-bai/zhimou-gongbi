/** 日报模板 API */
import client from './client'
import type { DailyLogTemplate, TemplateSection } from '../types'

export const templatesApi = {
  /** 获取项目应使用的日报栏目配置（编辑端；无模板时后端回退内置默认） */
  getActive: (projectId?: string | null) =>
    client.get('/templates/active', { params: { project_id: projectId || undefined } }),

  /** 模板列表（管理端） */
  list: () => client.get('/templates'),

  /** 新建模板（管理端） */
  create: (data: { name: string; project_id?: string | null; sections: TemplateSection[] }) =>
    client.post('/templates', data),

  /** 更新模板（管理端） */
  update: (id: string, data: Partial<DailyLogTemplate>) => client.patch(`/templates/${id}`, data),

  /** 删除模板（管理端） */
  remove: (id: string) => client.delete(`/templates/${id}`),
}
