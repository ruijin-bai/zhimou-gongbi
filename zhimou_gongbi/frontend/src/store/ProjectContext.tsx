/**
 * ProjectContext — 项目状态管理
 * currentProject（当前选中项目）/ projects（项目列表）/ setCurrentProject
 * 切换项目时自动保存到 localStorage，并触发 key 变化强制刷新
 */
import React, { createContext, useContext, useState, useEffect, useCallback } from 'react'
import type { Project } from '../types'
import { projectsApi } from '../api/projects'

interface ProjectContextValue {
  projects: Project[]
  currentProject: Project | null
  setCurrentProject: (project: Project) => void
  loading: boolean
  /** 当 currentProject.id 变化时自增，用于强制重新渲染页面 */
  projectKey: number
}

const ProjectContext = createContext<ProjectContextValue | undefined>(undefined)

export const ProjectProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [projects, setProjects] = useState<Project[]>([])
  const [currentProject, setCurrentProjectState] = useState<Project | null>(null)
  const [loading, setLoading] = useState(true)
  const [projectKey, setProjectKey] = useState(0)

  // 初始化：加载项目列表
  useEffect(() => {
    projectsApi.list().then((res) => {
      const list = res.data || []
      setProjects(list)

      // 从 localStorage 恢复上次选择的项目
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
      }
      setLoading(false)
    }).catch(() => {
      setLoading(false)
    })
  }, [])

  const setCurrentProject = useCallback((project: Project) => {
    setCurrentProjectState(project)
    localStorage.setItem('currentProjectId', project.id)
    // 自增 key，触发依赖 projectKey 的组件重新渲染
    setProjectKey((k) => k + 1)
  }, [])

  return (
    <ProjectContext.Provider
      value={{
        projects,
        currentProject,
        setCurrentProject,
        loading,
        projectKey,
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
