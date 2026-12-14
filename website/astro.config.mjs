// @ts-check
import sitemap from '@astrojs/sitemap'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'astro/config'

// Astro does not read .env inside this file, so load it by hand (Node >= 21.7). Real environment variables win.
try {
  process.loadEnvFile()
} catch {
  /* no .env file: fine */
}

// The deployed address of THIS site (not the portal). Needed for canonical links and the sitemap.
const site = process.env.PUBLIC_SITE_URL || 'http://localhost:4321'
// A local production-equivalent build may opt in for QA. Publishing still needs owner approval.
const indexingEnabled = process.env.SITE_INDEXING_ENABLED === 'true'

// https://astro.build/config
export default defineConfig({
  site,
  integrations: indexingEnabled ? [sitemap()] : [],
  vite: {
    plugins: [tailwindcss()],
    define: { __SITE_INDEXING_ENABLED__: JSON.stringify(indexingEnabled) },
  },
  // every page is /name/ (a folder with index.html) in dev and in the build, so canonical URLs never disagree
  trailingSlash: 'always',
  // normal HTML whitespace rules (Astro 7 would default to JSX-style, which glues inline siblings together)
  compressHTML: true,
})
