import type { APIRoute } from 'astro'
import { INDEXING_ENABLED } from '../lib/site'

// Generated (not a static file) so the sitemap address always matches the configured `site`.
export const GET: APIRoute = ({ site }) =>
  new Response(`User-agent: *\nAllow: /\n${INDEXING_ENABLED ? `\nSitemap: ${new URL('sitemap-index.xml', site)}\n` : '\n# Indexing disabled: every HTML page carries noindex.\n'}`, {
    headers: { 'Content-Type': 'text/plain; charset=utf-8' },
  })
