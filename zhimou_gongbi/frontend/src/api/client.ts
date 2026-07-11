/**
 * Axios 实例 + JWT 拦截器
 * 请求自动携带 Token，401 自动重定向登录
 */
import axios, { AxiosInstance, AxiosRequestConfig, InternalAxiosRequestConfig } from 'axios'

const BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api/v1'

const client: AxiosInstance = axios.create({
  baseURL: BASE_URL,
  timeout: 60000,
  headers: {
    'Content-Type': 'application/json',
  },
})

// 请求拦截器：自动添加 JWT Token
client.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const token = localStorage.getItem('token')
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error),
)

// 响应拦截器：统一处理响应 + 401 重定向
client.interceptors.response.use(
  (response) => {
    // 统一响应格式 {code, message, data}
    const data = response.data
    if (data && typeof data.code !== 'undefined') {
      if (data.code === 200) {
        return data
      } else {
        return Promise.reject(new Error(data.message || '请求失败'))
      }
    }
    return data
  },
  (error) => {
    if (error.response) {
      const { status, data } = error.response

      if (status === 401) {
        // Token 过期或无效，清除并重定向
        localStorage.removeItem('token')
        localStorage.removeItem('user')
        if (window.location.pathname !== '/login') {
          window.location.href = '/login'
        }
        return Promise.reject(new Error('登录已过期，请重新登录'))
      }

      const message = data?.message || `请求错误 (${status})`
      const err = new Error(message) as Error & { code?: number; data?: any }
      err.code = status
      err.data = data
      return Promise.reject(err)
    }
    return Promise.reject(new Error('网络错误，请检查连接'))
  },
)

export default client
