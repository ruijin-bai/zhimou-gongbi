import React from 'react'
import ReactDOM from 'react-dom/client'
import MobileApp from './MobileApp'
import './mobile.css'
import './workbench.css'
import './capture.css'
import './release.css'

// The visual viewport shrinks when the software keyboard covers the page.
const viewport = window.visualViewport
if (viewport) {
  const updateKeyboard = () => {
    const editing = document.activeElement?.matches('textarea, input:not([type="file"]):not([type="checkbox"]):not([type="radio"])')
    document.documentElement.classList.toggle('mobile-keyboard-open', !!editing && window.innerHeight - viewport.height > 120)
  }
  viewport.addEventListener('resize', updateKeyboard)
  document.addEventListener('focusin', updateKeyboard)
  document.addEventListener('focusout', () => requestAnimationFrame(updateKeyboard))
}

// 开发态不注册缓存，避免 Vite 源码/HMR 被旧 Service Worker 截获。
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/mobile/sw.js', { scope: '/mobile/', updateViaCache:'none' }).then(registration => {
      const notify = () => {
        if (!registration.waiting || document.querySelector('.mobile-update-notice')) return
        const notice = document.createElement('div')
        notice.className = 'mobile-update-notice'
        notice.setAttribute('role', 'status')
        notice.textContent = '新版本可用，更新后下次打开生效。'
        const button = document.createElement('button')
        button.textContent = '更新'
        button.onclick = () => {registration.waiting?.postMessage({type:'ACTIVATE_UPDATE'}); notice.remove()}
        notice.append(button)
        document.body.append(notice)
      }
      notify()
      registration.addEventListener('updatefound', () => {
        registration.installing?.addEventListener('statechange', notify)
      })
    }).catch(() => undefined)
  })
}

ReactDOM.createRoot(document.getElementById('mobile-root')!).render(
  <React.StrictMode>
    <MobileApp />
  </React.StrictMode>,
)
