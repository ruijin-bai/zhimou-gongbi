/**
 * ProjectContext — 项目状态管理
 * currentProject（当前选中项目）/ projects（项目列表）/ setCurrentProject
 * 切换项目时自动保存到 localStorage，并触发 key 变化强制刷新
 *
 * 数据隔离收敛：后端已按角色过滤 /projects，前端仅消费结果。非 admin 仅可见其归属项目。
 */
import React, { createContext, useContext, useState, useEffect, useCallback, useRef } from 'react'
import type { Project } from '../types'
import { projectsApi } from '../api/projects'
import { useAuth } from '../hooks/useAuth'

interface ProjectContextValue {
  projects: Project[]
  currentProject: Project | null
  setCurrentProject: (project: Project) => void
  loading: boolean
  error: string
  refreshProjects: () => Promise<void>
  /** 当 currentProject.id 变化时自增，用于强制重新渲染页面 */
  projectKey: number
  /** 是否允许切换项目（admin 或多项目授权时启用） */
  canSwitchProject: boolean
  /** 非 admin 且未分配项目时为真，前端应提示"联系管理员" */
  noProjectAssigned: boolean
}

const ProjectContext = createContext<ProjectContextValue | undefined>(undefined)

export const ProjectProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAdmin, user, token } = useAuth()
  const scope = user && token ? JSON.stringify([user.id, token]) : ''
  const activeScope = useRef(scope)
  activeScope.current = scope
  const [projectState, setProjectState] = useState<{
    scope: string; projects: Project[]; currentProject: Project | null; loading: boolean; error: string
  }>({ scope: '', projects: [], currentProject: null, loading: true, error: '' })
  const requestId = useRef(0)
  const [projectKey, setProjectKey] = useState(0)
  // A new credential hides the previous authorization snapshot during render,
  // before effects clear state or cancel acceptance of pending list responses.
  const matchesScope = projectState.scope === scope
  const projects = matchesScope ? projectState.projects : []
  const currentProject = matchesScope ? projectState.currentProject : null
  const loading = matchesScope ? projectState.loading : !!scope
  const error = matchesScope ? projectState.error : ''

  // 后端决定授权列表；账号或凭据变化都使旧列表失效。
  const refreshProjects = useCallback(async () => {
    const request = ++requestId.current
    const fresh = () => activeScope.current === scope && request === requestId.current
    if (!scope) {
      setProjectState({ scope, projects: [], currentProject: null, loading: false, error: '' })
      return
    }
    setProjectState(current => current.scope === scope ? { ...current, loading: true, error: '' } :
      { scope, projects: [], currentProject: null, loading: true, error: '' })
    try {
      const res = await projectsApi.list()
      if (!fresh()) return
      const list = res.data || []

      // 从 localStorage 恢复上次选择的项目（若不在当前列表中则回退至第一项）
      const storedId = localStorage.getItem('currentProjectId')
      let initial: Project | null = null
      if (storedId) {
        initial = list.find((p) => p.id === storedId) || null
      }
      if (!initial && list.length > 0) {
        // 首次进入默认落到「日报最多」的项目，避免打开看板是一片空数据的冷启动体验
        initial = [...list].sort((a, b) => (b.daily_log_count || 0) - (a.daily_log_count || 0))[0]
      }
      setProjectState({ scope, projects: list, currentProject: initial, loading: false, error: '' })
      if (initial) {
        localStorage.setItem('currentProjectId', initial.id)
      } else {
        localStorage.removeItem('currentProjectId')
      }
    } catch {
      if (!fresh()) return
      setProjectState({ scope, projects: [], currentProject: null, loading: false, error: '项目列表加载失败，请重试。' })
      // 暂时取数失败不等于撤销授权，也不抹掉上次选择；重试仍需后端授权列表核对。
    }
  }, [scope])

  useEffect(() => {
    void refreshProjects()
    return () => { ++requestId.current }
  }, [refreshProjects])

  const setCurrentProject = useCallback((project: Project) => {
    if (!scope || activeScope.current !== scope || projectState.scope !== scope) return
    const selected = projectState.projects.find(item => item.id === project.id)
    if (!selected) return
    setProjectState(current => current.scope === scope ? { ...current, currentProject: selected } : current)
    localStorage.setItem('currentProjectId', selected.id)
    // 自增 key，触发依赖 projectKey 的组件重新渲染
    setProjectKey((k) => k + 1)
  }, [scope, projectState.scope, projectState.projects])

  // 仅多项目时可切换，单项目时锁定
  const canSwitchProject = isAdmin || projects.length > 1
  const noProjectAssigned = !isAdmin && !loading && !error && projects.length === 0

  return (
    <ProjectContext.Provider
      value={{
        projects,
        currentProject,
        setCurrentProject,
        loading,
        error,
        refreshProjects,
        projectKey,
        canSwitchProject,
        noProjectAssigned,
      }}
    >
      {children}
    </ProjectContext.Provider>
  )
}

export const useProject = (): ProjectContextValue => {
  const ctx = useContext(ProjectContext)
  if (!ctx) throw new Error('useProject must be used within ProjectProvider')
  return ctx
}
