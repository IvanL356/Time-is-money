/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_URL: string
  readonly VITE_ASSISTANT_URL: string
  readonly VITE_ASSISTANT_MOCK: string
  readonly VITE_PUBLIC_URL: string
  readonly VITE_ASSISTANT_DEBUG: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}