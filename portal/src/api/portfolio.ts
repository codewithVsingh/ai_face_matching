import type { BodyFontId, HeadingFontId, ModeId, ThemeId } from './types'
import { api } from './http'

/** Phase 21: the studio's public portfolio. Types mirror `backend/app/portfolio.py`. */

export type PfService = { title: string; text: string; from_text: string }
/** `captions`: photo id -> the line under the photo (also read out by screen readers); 140 characters */
export type PfGallery = { id: string; title: string; text: string; photo_ids: string[]; captions?: Record<string, string> }
export type PfTestimonial = { quote: string; name: string; detail: string; permission: boolean }
export type PfPerson = { name: string; role: string; bio: string }
export type PfContact = { show_email: boolean; show_phone: boolean; show_website: boolean; location_text: string; map_url: string | null }
export type PfSeo = { title: string; description: string; image_asset_id: string | null }

export const SOCIAL_KEYS = ['instagram', 'facebook', 'youtube', 'x', 'linkedin', 'tiktok', 'pinterest'] as const
export type SocialKey = (typeof SOCIAL_KEYS)[number]

export type PortfolioContent = {
  v: 1
  theme: ThemeId
  heading_font: HeadingFontId
  body_font: BodyFontId
  accent: string | null
  mode: ModeId
  headline: string
  tagline: string
  photographer_name: string
  bio: string
  hero_asset_id: string | null
  services: PfService[]
  galleries: PfGallery[]
  testimonials: PfTestimonial[]
  people: PfPerson[]
  contact: PfContact
  social: SocialKey[]
  enquiry_title: string
  enquiry_intro: string
  /** stamp the studio's name on the photos shown on the page */
  watermark?: boolean
  seo: PfSeo
}

export type PortfolioStatus = 'draft' | 'published' | 'changes' | 'unpublished'

export type PortfolioState = {
  slug: string
  public_path: string
  status: PortfolioStatus
  live: boolean
  version: number
  indexable: boolean
  enquiry_enabled: boolean
  draft: PortfolioContent
  published_content: PortfolioContent | null
  published_at: string | null
  draft_updated_at: string | null
  missing_photos: string[]
  authorization: { version: string; text: string; last_confirmed_at: string | null; last_photo_count: number | null }
  custom_domain: { name: string; state: 'not_set_up' | 'plan' | 'waiting' | 'live'; note: string; target?: string | null } | null
  profile: { name: string; email: string | null; phone: string | null; website: string | null; social: Record<string, string>; has_logo: boolean }
}

export type PortfolioSettings = { slug?: string; indexable?: boolean; enquiry_enabled?: boolean; custom_domain?: string }

export type PublicPortfolio = {
  slug: string
  version: number
  indexable: boolean
  studio: { name: string; has_logo: boolean; brand_color: string | null; email: string | null; phone: string | null; website: string | null; social: Record<string, string> }
  content: PortfolioContent
  enquiry: { enabled: boolean; notice: string; notice_version: number; interests: string[] }
}

export type PortfolioEnquiryBody = {
  name: string
  email: string
  phone: string | null
  event_type: string | null
  wanted_date: string | null
  location: string | null
  message: string | null
  consent: boolean
  notice_version: number
  website: string
}

const base = (org: string) => `/api/workspaces/${org}/portfolio`

export const portfolioApi = {
  get: (org: string) => api<PortfolioState>(base(org)),
  saveDraft: (org: string, c: PortfolioContent) => api<PortfolioState>(`${base(org)}/draft`, { method: 'PUT', json: c }),
  settings: (org: string, s: PortfolioSettings) => api<PortfolioState>(`${base(org)}/settings`, { method: 'PATCH', json: s }),
  slugCheck: (org: string, slug: string) => api<{ slug: string; available: boolean; problem: string | null }>(`${base(org)}/slug-check?slug=${encodeURIComponent(slug)}`),
  publish: (org: string, version: string) => api<PortfolioState>(`${base(org)}/publish`, { method: 'POST', json: { confirm: true, version } }),
  unpublish: (org: string) => api<PortfolioState>(`${base(org)}/unpublish`, { method: 'POST' }),
  /** the studio's own preview copy of a chosen photo (web size) */
  staffPhoto: (org: string, id: string, size: 'thumb' | 'preview') => `${base(org)}/photo/${id}?size=${size}`,
}

export const publicPortfolioApi = {
  get: (slug: string) => api<PublicPortfolio>(`/api/portfolio/${encodeURIComponent(slug)}`),
  photo: (slug: string, id: string, size: 'thumb' | 'preview') => `/api/portfolio/${encodeURIComponent(slug)}/photo/${id}?size=${size}`,
  logo: (slug: string) => `/api/portfolio/${encodeURIComponent(slug)}/logo`,
  enquire: (slug: string, b: PortfolioEnquiryBody) => api<{ ok: boolean }>(`/api/portfolio/${encodeURIComponent(slug)}/enquiry`, { method: 'POST', json: b }),
}
