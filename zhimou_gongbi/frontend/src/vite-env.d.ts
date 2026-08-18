/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL: string
  /** 显式允许在非开发构建展示演示账号；默认不展示。 */
  readonly VITE_SHOW_DEMO_CREDENTIALS?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
