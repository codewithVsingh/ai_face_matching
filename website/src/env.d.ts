/// <reference types="astro/client" />
declare const __SITE_INDEXING_ENABLED__: boolean

interface ImportMetaEnv {
  readonly PUBLIC_PORTAL_URL?: string
  readonly PUBLIC_CONTACT_EMAIL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
