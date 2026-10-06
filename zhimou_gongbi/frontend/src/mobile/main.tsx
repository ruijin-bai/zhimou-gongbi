import React from 'react'
import ReactDOM from 'react-dom/client'
import MobileApp from './MobileApp'
import './mobile.css'
import './workbench.css'
import './capture.css'

// 开发态不注册缓存，避免 Vite 源码/HMR 被旧 Service Worker 截获。
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/mobile/sw.js', { scope: '/mobile/' }).catch(() => undefined)
  })
}

ReactDOM.createRoot(document.getElementById('mobile-root')!).render(
  <React.StrictMode>
    <MobileApp />
  </React.StrictMode>,
)
