/** Working title - change it here, in index.html and in ../website/src/lib/site.ts. */
export const APP_NAME = 'EventLens'

/**
 * Where the marketing website lives (the separate `website/` project). The portal only links to it;
 * it never loads anything from it. Set VITE_SITE_URL for production builds.
 */
export const SITE_URL: string = import.meta.env.VITE_SITE_URL ?? 'http://localhost:4321'
