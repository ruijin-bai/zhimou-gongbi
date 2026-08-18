/**
 * ProjectContext — 项目状态管理
 * currentProject（当前选中项目）/ projects（项目列表）/ setCurrentProject
 * 切换项目时自动保存到 localStorage，并触发 key 变化强制刷新
 *
 * 数据隔离收敛：后端已按角色过滤 /projects，前端仅消费结果。非 admin 仅可见其归属项目。
 */
import React, { createContext, useContext, useState, useEffect, useCallback } from 'react'
import type { Project } from '../types'
import { projectsApi } from '../api/projects'
import { useAuth } from '../hooks/useAuth'

interface ProjectContextValue {
  projects: Project[]
  currentProject: Project | null
  setCurrentProject: (project: Project) => void
  loading: boolean
  /** 当 currentProject.id 变化时自增，用于强制重新渲染页面 */
  projectKey: number
  /** 是否允许切换项目（admin 或多项目授权时启用） */
  canSwitchProject: boolean
  /** 非 admin 且未分配项目时为真，前端应提示"联系管理员" */
  noProjectAssigned: boolean
}

const ProjectContext = createContext<ProjectContextValue | undefined>(undefined)

export const ProjectProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAdmin, user } = useAuth()
  const [projects, setProjects] = useState<Project[]>([])
  const [currentProject, setCurrentProjectState] = useState<Project | null>(null)
  const [loading, setLoading] = useState(true)
  const [projectKey, setProjectKey] = useState(0)

  // 加载项目列表（后端已按角色过滤；user 变化时重新加载）
  useEffect(() => {
    if (!user) {
      setProjects([])
      setCurrentProjectState(null)
      setLoading(false)
      return
    }
    // 切换账号时立即清除上一账号的项目，避免页面先用旧项目请求再被后端纠正。
    setProjects([])
    setCurrentProjectState(null)
    setLoading(true)
    projectsApi.list().then((res) => {
      const list = res.data || []
      setProjects(list)

      // 从 localStorage 恢复上次选择的项目（若不在当前列表中则回退至第一项）
      const storedId = localStorage.getItem('currentProjectId')
      let initial: Project | null = null
      if (storedId) {
        initial = list.find((p) => p.id === storedId) || null
      }
      if (!initial && list.length > 0) {
        initial = list[0]
      }
      if (initial) {
        setCurrentProjectState(initial)
        localStorage.setItem('currentProjectId', initial.id)
      } else {
        setCurrentProjectState(null)
        localStorage.removeItem('currentProjectId')
      }
      setLoading(false)
    }).catch(() => {
      setProjects([])
      setCurrentProjectState(null)
      setLoading(false)
    })
  }, [user?.id])

  const setCurrentProject = useCallback((project: Project) => {
    setCurrentProjectState(project)
    localStorage.setItem('currentProjectId', project.id)
    // 自增 key，触发依赖 projectKey 的组件重新渲染
    setProjectKey((k) => k + 1)
  }, [])

  // 仅多项目时可切换，单项目时锁定
  const canSwitchProject = isAdmin || projects.length > 1
  const noProjectAssigned = !isAdmin && projects.length === 0

  return (
    <ProjectContext.Provider
      value={{
        projects,
        currentProject,
        setCurrentProject,
        loading,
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
