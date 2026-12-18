import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import { SOCIAL_KEYS } from '../api/portfolio'
import type { PortfolioContent, PortfolioState, PublicPortfolio } from '../api/portfolio'
import { metaFor } from '../features/portfolio/meta'
import { contentProblem, emptyContent, photoIds, publishProblem, tidy } from '../features/portfolio/model'
import { describeActivity } from '../lib/activity'
import { queryClient } from '../lib/session'
import { forgetWorkspace } from '../lib/workspace'
import { PhotoPicker } from '../features/portfolio/PhotoPicker'
import PortfolioPage from '../pages/PortfolioPage'
import { mockFetch, renderApp } from './utils'

beforeEach(() => forgetWorkspace())
afterEach(() => {
  vi.unstubAllGlobals()
  queryClient.clear()
  document.head.querySelectorAll('[data-portfolio-meta]').forEach((n) => n.remove())
})

const P1 = '11111111-1111-4111-8111-111111111111'
const P2 = '22222222-2222-4222-8222-222222222222'
const G1 = '33333333-3333-4333-8333-333333333333'

const content = (over: Partial<PortfolioContent> = {}): PortfolioContent => ({
  ...emptyContent(),
  headline: 'Stories told in light',
  tagline: 'Weddings and portraits',
  photographer_name: 'Asha Rao',
  bio: 'I photograph people the way they are.\n\nBased in Pune.',
  services: [{ title: 'Wedding day', text: 'Full-day coverage', from_text: 'from 80,000' }],
  galleries: [{ id: G1, title: 'Weddings', text: '', photo_ids: [P1, P2] }],
  contact: { show_email: true, show_phone: false, show_website: false, location_text: 'Pune', map_url: null },
  ...over,
})

const state = (over: Partial<PortfolioState> = {}): PortfolioState => ({
  slug: 'rao-studio',
  public_path: '/p/rao-studio',
  status: 'draft',
  live: false,
  version: 0,
  indexable: false,
  enquiry_enabled: true,
  draft: content(),
  published_content: null,
  published_at: null,
  draft_updated_at: '2026-12-17T08:00:00Z',
  missing_photos: [],
  authorization: { version: '2026-12-v1', text: 'I have the right to show every photo on this page to the public.', last_confirmed_at: null, last_photo_count: null },
  custom_domain: null,
  profile: { name: 'Rao Studio', email: 'hello@example.com', phone: null, website: null, social: { instagram: 'https://instagram.com/raostudio' }, has_logo: false },
  ...over,
})

const pub = (over: Partial<PublicPortfolio> = {}): PublicPortfolio => ({
  slug: 'rao-studio',
  version: 1,
  indexable: false,
  studio: { name: 'Rao Studio', has_logo: false, brand_color: null, email: 'hello@example.com', phone: null, website: null, social: { instagram: 'https://instagram.com/raostudio' } },
  content: content({ social: ['instagram'] }),
  enquiry: { enabled: true, notice: 'We use your details only to reply to this enquiry.', notice_version: 3, interests: ['Wedding day', 'Other'] },
  ...over,
})

describe('what the editor checks before the server does', () => {
  it('counts every chosen photo once, whichever place it is chosen for', () => {
    const c = content({ hero_asset_id: P1, seo: { title: '', description: '', image_asset_id: P2 } })
    expect(photoIds(c)).toEqual([P1, P2])
  })

  it('needs a headline and no unavailable photo before publishing', () => {
    expect(publishProblem(content({ headline: '  ' }), [])).toMatch(/headline/)
    expect(publishProblem(content(), [P1])).toMatch(/no longer available/)
    expect(publishProblem(content(), [])).toBeNull()
  })

  it('refuses a testimonial without the person’s permission, and a gallery without a title', () => {
    const t = { quote: 'Lovely', name: 'Meera', detail: '', permission: false }
    expect(contentProblem(content({ testimonials: [t] }))).toMatch(/agreed to be quoted/)
    expect(contentProblem(content({ testimonials: [{ ...t, permission: true }] }))).toBeNull()
    expect(contentProblem(content({ galleries: [{ id: G1, title: ' ', text: '', photo_ids: [] }] }))).toMatch(/title/)
    expect(contentProblem(content({ contact: { ...content().contact, map_url: 'http://maps.example.com/x' } }))).toMatch(/https/)
  })

  it('drops blank rows when it tidies, so tidying alone is not an unsaved change', () => {
    const c = tidy(content({ services: [{ title: '  ', text: 'x', from_text: '' }, { title: ' Day ', text: '', from_text: '' }] }))
    expect(c.services).toEqual([{ title: 'Day', text: '', from_text: '' }])
  })
})

describe('the photo picker', () => {
  it('asks for no photos until an event is known, offers only shown-able photos, and never ticks one for you', async () => {
    const user = userEvent.setup()
    const asset = (id: string, over: Record<string, unknown> = {}) => ({ id, event_id: 'e1', status: 'ready', hidden: false, deleted: false, thumb_url: `/t/${id}`, ...over })
    const { calls } = mockFetch({
      'GET /api/events': { body: [{ id: 'e1', name: 'Mehta wedding' }] },
      'GET /api/events/e1/assets': { body: { items: [asset('a1'), asset('a2', { hidden: true }), asset('a3', { deleted: true }), asset('a4')], total: 4 } },
    })
    const picked: string[][] = []
    renderApp(<PhotoPicker open title="Choose photos" taken={['a4']} room={5} onClose={() => {}} onPick={(ids) => picked.push(ids)} />)
    const grid = await screen.findByRole('group', { name: 'Available photos' })
    await waitFor(() => expect(within(grid).getAllByRole('button')).toHaveLength(2)) // the hidden and trashed ones are not offered
    expect(calls.some((c) => c.key.includes('//'))).toBe(false)
    expect(screen.getByRole('button', { name: /^Add\s*photos$/ })).toBeDisabled()
    expect(within(grid).getByRole('button', { name: 'Photo 2 (already added)' })).toBeDisabled()
    await user.click(within(grid).getByRole('button', { name: 'Photo 1' }))
    await user.click(screen.getByRole('button', { name: 'Add 1 photo' }))
    expect(picked).toEqual([['a1']])
  })
})

describe('the public portfolio page', () => {
  const at = (slug = 'rao-studio') => renderApp(<Routes><Route path="p/:slug" element={<PortfolioPage />} /></Routes>, `/p/${slug}`)

  it('shows only what was published, with photos from the portfolio’s own address and nothing from another site', async () => {
    mockFetch({ 'GET /api/portfolio/rao-studio': { body: pub() } })
    const { container } = at()
    expect(await screen.findByRole('heading', { name: 'Stories told in light', level: 1 })).toBeInTheDocument()
    const imgs = Array.from(container.querySelectorAll('img')).map((i) => i.getAttribute('src'))
    expect(imgs).toEqual([`/api/portfolio/rao-studio/photo/${P1}?size=thumb`, `/api/portfolio/rao-studio/photo/${P2}?size=thumb`])
    expect(container.querySelectorAll('iframe, script[src], link[href^="http"]').length).toBe(0)
    // the e-mail address is shown because it was ticked and copied at publish; the phone was not
    expect(screen.getByRole('link', { name: 'hello@example.com' })).toHaveAttribute('href', 'mailto:hello@example.com')
    expect(screen.queryByText(/\+91/)).toBeNull()
    expect(screen.getByRole('link', { name: 'Instagram' })).toHaveAttribute('rel', expect.stringContaining('noopener'))
    expect(screen.getByRole('heading', { name: 'Services' })).toBeInTheDocument()
  })

  it('asks search engines not to list the page until the studio chose to be listed', async () => {
    mockFetch({ 'GET /api/portfolio/rao-studio': { body: pub() } })
    at()
    await screen.findByRole('heading', { name: 'Stories told in light' })
    await waitFor(() => expect(document.head.querySelector('meta[name="robots"]')?.getAttribute('content')).toBe('noindex, nofollow'))
    expect(document.head.querySelector('link[rel="canonical"]')?.getAttribute('href')).toBe(`${window.location.origin}/p/rao-studio`)
    expect(document.title).toBe('Stories told in light | Rao Studio')
  })

  it('changes the app’s own robots tag instead of adding a second, conflicting one', async () => {
    const own = document.createElement('meta')
    own.name = 'robots'
    own.content = 'noindex, nofollow'
    document.head.appendChild(own)
    mockFetch({ 'GET /api/portfolio/rao-studio': { body: pub({ indexable: true }) } })
    const view = at()
    await screen.findByRole('heading', { name: 'Stories told in light' })
    await waitFor(() => expect(own.content).toBe('index, follow'))
    expect(document.head.querySelectorAll('meta[name="robots"]')).toHaveLength(1)
    view.unmount()
    expect(own.content).toBe('noindex, nofollow')
    own.remove()
  })

  it('writes index, share and structured data only for a page that is listed, and never a hidden contact', () => {
    const listed = metaFor(pub({ indexable: true, studio: { ...pub().studio, email: null } }), 'https://example.com')
    expect(listed.robots).toBe('index, follow')
    expect(JSON.stringify(listed.jsonLd)).not.toContain('@example.com')
    expect(listed.jsonLd).toMatchObject({ '@type': 'ProfessionalService', url: 'https://example.com/p/rao-studio' })
    const withShare = metaFor(pub({ content: content({ seo: { title: 'T', description: 'D', image_asset_id: P2 } }) }), 'https://example.com')
    expect(withShare.title).toBe('T')
    expect(withShare.image).toBe(`https://example.com/api/portfolio/rao-studio/photo/${P2}?size=preview`)
    expect(metaFor(pub({ indexable: false }), 'https://example.com').robots).toBe('noindex, nofollow')
  })

  it('says “not available” for a draft, a switched-off page and an unknown address alike', async () => {
    mockFetch({ 'GET /api/portfolio/nope': { status: 404, body: { detail: 'Portfolio not found' } } })
    at('nope')
    expect(await screen.findByText('This page is not available')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Send enquiry' })).toBeNull()
  })

  it('keeps Send off until a name, an address and the tick are given, then sends the notice version it showed', async () => {
    const user = userEvent.setup()
    const { calls } = mockFetch({ 'GET /api/portfolio/rao-studio': { body: pub() }, 'POST /api/portfolio/rao-studio/enquiry': { body: { ok: true } } })
    at()
    const send = await screen.findByRole('button', { name: 'Send enquiry' })
    expect(send).toBeDisabled()
    await user.type(screen.getByLabelText('Your name'), 'Meera Nair')
    await user.type(screen.getByLabelText('E-mail'), 'meera@example.com')
    expect(send).toBeDisabled()
    await user.click(screen.getByRole('checkbox', { name: /I have read this/ }))
    expect(send).toBeEnabled()
    await user.click(send)
    expect(await screen.findByText('Thank you')).toBeInTheDocument()
    const body = JSON.parse(String(calls.find((c) => c.key === 'POST /api/portfolio/rao-studio/enquiry')?.body))
    expect(body).toMatchObject({ name: 'Meera Nair', email: 'meera@example.com', consent: true, notice_version: 3, website: '' })
  })

  it('leaves the enquiry form out when the studio switched it off', async () => {
    mockFetch({ 'GET /api/portfolio/rao-studio': { body: pub({ enquiry: { enabled: false, notice: '', notice_version: 1, interests: [] } }) } })
    at()
    await screen.findByRole('heading', { name: 'Stories told in light' })
    expect(screen.queryByRole('button', { name: 'Send enquiry' })).toBeNull()
  })

  it('opens a photo in a viewer with its own words for screen readers', async () => {
    const user = userEvent.setup()
    mockFetch({ 'GET /api/portfolio/rao-studio': { body: pub() } })
    HTMLDialogElement.prototype.showModal ??= function () { this.setAttribute('open', '') }
    at()
    await user.click(await screen.findByRole('button', { name: 'Open photo 2 of 2 in Weddings' }))
    const img = await waitFor(() => {
      const el = document.querySelector('dialog[data-lightbox] img')
      expect(el).not.toBeNull()
      return el as HTMLImageElement
    })
    expect(img.getAttribute('src')).toBe(`/api/portfolio/rao-studio/photo/${P2}?size=preview`)
    expect(img.getAttribute('alt')).toBe('Weddings, photo 2 of 2')
  })
})

describe('the portfolio editor inside the app', () => {
  const caps = (extra: string[]) => ['workspace.view', 'events.create', 'storage.view', ...extra]
  const me = (capabilities: string[]) => ({
    id: 'u1',
    email: 'asha@example.com',
    display_name: 'Asha Rao',
    account_type: 'studio' as const,
    can_create_workspace: true,
    memberships: [{ org_id: 'o1', org_name: 'Rao Studio', role: 'owner', role_label: 'Studio owner', onboarding_status: 'completed', logo_url: null, capabilities }],
  })
  const shell = (m: unknown) => ({
    'GET /api/auth/me': { body: m },
    'GET /api/notifications': { body: { items: [], unread: 0 } },
    'GET /api/account/usage': { body: { total_bytes: 0, organizations: [] } },
    'GET /api/events': { body: [] },
    'GET /api/workspaces/o1': { status: 404, body: {} },
  })
  const owner = me(caps(['portfolio.manage']))

  it('shows the Portfolio item only to someone who may manage it', async () => {
    mockFetch(shell(me(caps([]))))
    renderApp(<AppRoutes />, '/app')
    await screen.findAllByText('Rao Studio')
    expect(screen.queryByRole('link', { name: 'Portfolio' })).toBeNull()
    vi.unstubAllGlobals()
    queryClient.clear()
    mockFetch(shell(owner))
    renderApp(<AppRoutes />, '/app')
    expect((await screen.findAllByRole('link', { name: 'Portfolio' })).length).toBeGreaterThan(0)
  })

  it('gives a plain refusal to a member without permission, and never asks the server for the portfolio', async () => {
    const { calls } = mockFetch(shell(me(caps([]))))
    renderApp(<AppRoutes />, '/app/portfolio')
    expect(await screen.findByText('The portfolio is managed by the studio owner')).toBeInTheDocument()
    expect(calls.some((c) => c.key.includes('/portfolio'))).toBe(false)
  })

  it('opens as a draft, keeps Save off until something changes, and saves exactly what was typed', async () => {
    const user = userEvent.setup()
    let saved = state()
    const { calls } = mockFetch({
      ...shell(owner),
      'GET /api/workspaces/o1/portfolio': () => ({ body: saved }),
      'PUT /api/workspaces/o1/portfolio/draft': ({ body }) => {
        saved = state({ draft: JSON.parse(String(body)) as PortfolioContent, draft_updated_at: '2026-12-17T09:00:00Z' })
        return { body: saved }
      },
    })
    renderApp(<AppRoutes />, '/app/portfolio')
    expect(await screen.findByText('Draft')).toBeInTheDocument()
    const save = screen.getByRole('button', { name: 'Save draft' })
    expect(save).toBeDisabled()
    const headline = screen.getByLabelText('Headline')
    await user.clear(headline)
    await user.type(headline, 'Light and people')
    expect(screen.getByText('Unsaved changes')).toBeInTheDocument()
    await user.click(save)
    await waitFor(() => expect(calls.some((c) => c.key === 'PUT /api/workspaces/o1/portfolio/draft')).toBe(true))
    const sent = JSON.parse(String(calls.find((c) => c.key === 'PUT /api/workspaces/o1/portfolio/draft')?.body)) as PortfolioContent
    expect(sent.headline).toBe('Light and people')
    expect(sent.galleries[0]?.photo_ids).toEqual([P1, P2])
    await waitFor(() => expect(screen.queryByText('Unsaved changes')).toBeNull())
  })

  it('previews at phone, tablet and desktop width with the studio’s own photo address', async () => {
    const user = userEvent.setup()
    mockFetch({ ...shell(owner), 'GET /api/workspaces/o1/portfolio': { body: state() } })
    renderApp(<AppRoutes />, '/app/portfolio')
    const frame = await screen.findByRole('group', { name: 'Mobile preview of the portfolio' })
    expect(Array.from(frame.querySelectorAll('img')).map((i) => i.getAttribute('src'))).toContain(`/api/workspaces/o1/portfolio/photo/${P1}?size=thumb`)
    await user.click(screen.getByRole('button', { name: /Desktop 1280/ }))
    expect(screen.getByRole('group', { name: 'Desktop preview of the portfolio' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Tablet 820/ }))
    expect(screen.getByRole('group', { name: 'Tablet preview of the portfolio' })).toBeInTheDocument()
    expect(screen.getByText(/The enquiry form is a sample/)).toBeInTheDocument()
  })

  it('will not publish without the ticked statement, and sends the version of the wording it showed', async () => {
    const user = userEvent.setup()
    let now = state()
    const { calls } = mockFetch({
      ...shell(owner),
      'GET /api/workspaces/o1/portfolio': () => ({ body: now }),
      'POST /api/workspaces/o1/portfolio/publish': () => {
        now = state({ status: 'published', live: true, version: 1, published_at: '2026-12-17T10:00:00Z' })
        return { body: now }
      },
    })
    renderApp(<AppRoutes />, '/app/portfolio')
    await user.click(await screen.findByRole('button', { name: 'Publish…' }))
    const dlg = await screen.findByRole('dialog', { name: 'Publish your portfolio?' })
    const go = within(dlg).getByRole('button', { name: 'Publish' })
    expect(go).toBeDisabled()
    expect(dlg).toHaveTextContent(/2 photos you chose/)
    expect(dlg).toHaveTextContent(/Search engines are asked not to list it/)
    await user.click(within(dlg).getByRole('checkbox', { name: /I have the right to show every photo/ }))
    expect(go).toBeEnabled()
    await user.click(go)
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /api/workspaces/o1/portfolio/publish')).toBe(true))
    expect(JSON.parse(String(calls.find((c) => c.key === 'POST /api/workspaces/o1/portfolio/publish')?.body))).toEqual({ confirm: true, version: '2026-12-v1' })
    expect(await screen.findByText('Published')).toBeInTheDocument()
  })

  it('cannot publish with no headline, and says why', async () => {
    mockFetch({ ...shell(owner), 'GET /api/workspaces/o1/portfolio': { body: state({ draft: content({ headline: '' }) }) } })
    renderApp(<AppRoutes />, '/app/portfolio')
    const publish = await screen.findByRole('button', { name: 'Publish…' })
    expect(publish).toBeDisabled()
    expect(screen.getByText('Give the page a headline before publishing.')).toBeInTheDocument()
  })

  it('tells the studio when a chosen photo is already off the page, and blocks publishing until it is removed', async () => {
    mockFetch({ ...shell(owner), 'GET /api/workspaces/o1/portfolio': { body: state({ missing_photos: [P2] }) } })
    renderApp(<AppRoutes />, '/app/portfolio')
    expect(await screen.findByText(/1 chosen photo is hidden, in the trash or removed/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Publish…' })).toBeDisabled()
  })

  it('shows a custom domain as waiting for the DNS record, with the record to add, never as working', async () => {
    const user = userEvent.setup()
    mockFetch({
      ...shell(owner),
      'GET /api/workspaces/o1/portfolio': { body: state({ custom_domain: { name: 'photos.raostudio.example', state: 'waiting', note: 'Add a CNAME record.', target: 'sites.eventlens.example' } }) },
    })
    renderApp(<AppRoutes />, '/app/portfolio')
    await user.click(await screen.findByRole('tab', { name: 'Address and search' }))
    expect(await screen.findByText('Waiting for DNS')).toBeInTheDocument()
    expect(screen.getByText('Waiting for your DNS record')).toBeInTheDocument()
    expect(screen.getByText('sites.eventlens.example')).toBeInTheDocument()
    expect(screen.getByDisplayValue('photos.raostudio.example')).toBeInTheDocument()
    expect(screen.queryByText(/is live|is active|secure connection/i)).toBeNull()
  })

  it('checks that an address is free as it is typed, and turns search listing on only by an explicit switch', async () => {
    const user = userEvent.setup()
    const { calls } = mockFetch({
      ...shell(owner),
      'GET /api/workspaces/o1/portfolio': { body: state() },
      'GET /api/workspaces/o1/portfolio/slug-check': ({ url }) => ({ body: { slug: new URL(url, 'http://x').searchParams.get('slug'), available: !url.includes('taken'), problem: url.includes('taken') ? 'That address is taken. Please choose another' : null } }),
      'PATCH /api/workspaces/o1/portfolio/settings': ({ body }) => ({ body: state({ indexable: (JSON.parse(String(body)) as { indexable?: boolean }).indexable ?? false }) }),
    })
    renderApp(<AppRoutes />, '/app/portfolio')
    await user.click(await screen.findByRole('tab', { name: 'Address and search' }))
    const field = await screen.findByLabelText('Web address')
    await user.clear(field)
    await user.type(field, 'Taken One')
    expect(await screen.findByText('That address is taken. Please choose another')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Use this address' })).toBeDisabled()
    expect(calls.find((c) => c.key.endsWith('slug-check'))).toBeDefined()
    const sw = screen.getByRole('switch', { name: 'Let search engines list this page' })
    expect(sw).toHaveAttribute('aria-checked', 'false')
    await user.click(sw)
    await waitFor(() => expect(JSON.parse(String(calls.find((c) => c.key === 'PATCH /api/workspaces/o1/portfolio/settings')?.body))).toEqual({ indexable: true }))
  })

  it('shows only the contact details that exist, and offers only the social links the profile has', async () => {
    const user = userEvent.setup()
    mockFetch({ ...shell(owner), 'GET /api/workspaces/o1/portfolio': { body: state() } })
    renderApp(<AppRoutes />, '/app/portfolio')
    await user.click(await screen.findByRole('tab', { name: 'Contact' }))
    expect(screen.getByRole('checkbox', { name: /Show my e-mail/ })).toBeEnabled()
    expect(screen.getByRole('checkbox', { name: /Show my phone/ })).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: 'Instagram' })).toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'TikTok' })).toBeNull()
    expect(SOCIAL_KEYS).toContain('tiktok')
  })
})

describe('activity wording', () => {
  it('describes portfolio actions in plain words, with counts but no names, addresses or domains', () => {
    expect(describeActivity({ action: 'portfolio.published', decision: 'allow', details: { photos: 12, version: 2 } })).toBe('Published the portfolio (12 photos, version 2)')
    expect(describeActivity({ action: 'portfolio.unpublished', decision: 'allow', details: {} })).toBe('Switched the portfolio off')
    expect(describeActivity({ action: 'portfolio.settings_changed', decision: 'allow', details: { changed: ['slug', 'custom_domain'] } })).toBe('Changed the portfolio address, custom domain')
  })
})
