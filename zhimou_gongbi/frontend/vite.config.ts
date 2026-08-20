import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Vite 配置 — 代理 /api → 后端服务
export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    strictPort: true,
    host: true,
    proxy: {
      '/api': {
        // 开发环境使用独立端口，避免本机遗留的 8000 服务抢占请求。
        target: process.env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8001',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
    chunkSizeWarningLimit: 1500,
    rollupOptions: {
      input: {
        main: 'index.html',
        mobile: 'mobile/index.html',
      },
    },
  },
})
