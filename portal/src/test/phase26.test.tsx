import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { DesignConfig, DesignState, DesignTemplate, EventItem, Overlay, WatermarkPreset } from '../api/types'
import { GalleryHero } from '../features/gallery/GalleryHero'
import { BODY_CHOICES, FONTS, HEADING_CHOICES } from '../features/gallery/fonts'
import { ACCENT_PRESETS, COVER_LAYOUTS, DEFAULT_LOOK, THEMES, galleryStyle } from '../features/gallery/themes'
import { WatermarkStep } from '../features/overlay/WatermarkPresets'
import { contrastRatio } from '../features/gallery/color'
import { queryClient } from '../lib/session'
import EventDesign from '../pages/app/EventDesign'
import EventSponsors from '../pages/app/EventSponsors'
import { mockFetch, renderApp } from './utils'

beforeEach(() => queryClient.clear())
afterEach(() => vi.unstubAllGlobals())

const EV = { id: 'e1', org_id: 'o1', name: 'Wedding', event_date: '2026-12-05', location: 'Udaipur', state: 'active', face_search_enabled: true, watermark_text: 'Studio', created_at: '2026-12-01T00:00:00Z', asset_count: 3, access: ['event.view', 'settings.manage', 'event.edit'] } as unknown as EventItem
const host = (el: React.ReactElement, ev: EventItem = EV) => (
  <Routes>
    <Route element={<Outlet context={{ event: ev }} />}>
      <Route index element={el} />
    </Route>
  </Routes>
)
const cfg = (over: Partial<DesignConfig> = {}): DesignConfig => ({ ...DEFAULT_LOOK, v: 1, cover_asset_id: null, ...over })
const dstate = (over: Partial<DesignState> = {}): DesignState => ({ status: 'never_published', working: cfg(), published: null, has_draft: false, has_previous: false, version: 0, published_at: null, draft_updated_at: null, ...over })
const shell = {
  'GET /api/auth/me': { body: { id: 'u1', email: 'asha@example.com', display_name: 'Asha', memberships: [{ org_id: 'o1', org_name: 'Rao Studio', role: 'owner', role_label: 'Owner', onboarding_status: 'completed', logo_url: null, capabilities: ['workspace.view', 'workspace.manage'] }] } },
  'GET /api/notifications': { body: { items: [], unread: 0 } },
  'GET /api/account/usage': { body: { total_bytes: 0, organizations: [] } },
  'GET /api/events/e1/albums': { body: [] },
  'GET /api/events/e1/collections': { body: [] },
  'GET /api/events/e1/assets': { body: { total: 0, items: [] } },
}
const tpl = (id: string, name: string, over: object = {}): DesignTemplate => {
  const { cover_x: _x, cover_y: _y, headline: _h, description: _d, featured_collection_ids: _f, ...look } = DEFAULT_LOOK
  return { id, name, config: { ...look, theme: 'linen', ...over }, created_at: '2026-12-19T00:00:00Z', updated_at: '2026-12-19T00:00:00Z' }
}
const body = (m: ReturnType<typeof mockFetch>, key: string) => JSON.parse(String(m.calls.find((c) => c.key === key)?.body))
const calls = (m: ReturnType<typeof mockFetch>, key: string) => m.calls.filter((c) => c.key === key).length

// ---------------------------------------------------------------------------------------------
// the wider catalogue
// ---------------------------------------------------------------------------------------------
describe('the wider look catalogue', () => {
  it('has twelve themes, seven cover layouts and the new fonts, every one drawable', () => {
    expect(THEMES).toHaveLength(12)
    expect(COVER_LAYOUTS.map((c) => c.id)).toEqual(['full', 'split', 'centered', 'minimal', 'framed', 'stacked', 'banner'])
    for (const f of [...HEADING_CHOICES, ...BODY_CHOICES]) if (f !== 'theme') expect(FONTS[f].label).toBeTruthy()
    for (const t of THEMES) if (t.heading) expect(FONTS[t.heading]).toBeDefined()
  })

  it('offers six ready-made accent colours that keep button text readable', () => {
    expect(ACCENT_PRESETS).toHaveLength(6)
    for (const a of ACCENT_PRESETS) expect(contrastRatio('#ffffff', (galleryStyle({ ...DEFAULT_LOOK, accent: a.color }, null).style as Record<string, string>)['--g-accent']!)).toBeGreaterThanOrEqual(4.5)
  })

  it('paints photo size and gap only when they are not the usual ones', () => {
    expect(galleryStyle(DEFAULT_LOOK, null).style).toEqual({}) // medium + normal = today's gallery, untouched
    const s = galleryStyle({ ...DEFAULT_LOOK, photo_size: 'small', photo_gap: 'wide' }, null).style as Record<string, string>
    expect(s['--tile']).toBe('7.25rem')
    expect(s['--g-gap']).toBe('1rem')
    const l = galleryStyle({ ...DEFAULT_LOOK, photo_size: 'large', photo_gap: 'tight' }, null).style as Record<string, string>
    expect(l['--tile']).toBe('13.5rem')
    expect(l['--g-gap']).toBe('0.2rem')
  })

  it.each([
    ['framed', '.gal-hero--framed'],
    ['stacked', '.gal-hero--stacked'],
    ['banner', '.gal-hero--banner'],
  ] as const)('the %s cover layout shows the photo, title, place and buttons', (layout, selector) => {
    const { container } = renderApp(<GalleryHero layout={layout} studio="Lumen" title="Priya & Arjun" when="5 Dec 2026" where="Udaipur" cover="/cover.jpg" coverX={30} coverY={40} actions={<a href="/x">Go</a>} />)
    expect(container.querySelector(selector)).not.toBeNull()
    expect(screen.getByRole('heading', { level: 1, name: 'Priya & Arjun' })).toBeInTheDocument()
    expect(screen.getByText('Udaipur')).toBeInTheDocument()
    expect(container.querySelector('img')).toHaveStyle({ objectPosition: '30% 40%' })
  })
})

// ---------------------------------------------------------------------------------------------
// design templates
// ---------------------------------------------------------------------------------------------
describe('design templates in the editor', () => {
  const routes = (over: Record<string, unknown> = {}) => ({ ...shell, 'GET /api/events/e1/design': { body: dstate() }, 'GET /api/workspaces/o1/design-templates': { body: [tpl('t1', 'Soft evening'), tpl('t2', 'Night out', { theme: 'noir' })] }, ...over }) as never

  it('lists the workspace templates and applies one to the draft only', async () => {
    const applied = dstate({ status: 'draft', has_draft: true, working: cfg({ theme: 'linen', photo_size: 'large' }), draft_updated_at: '2026-12-19T10:00:00Z' })
    let cur = dstate()
    const m = mockFetch(routes({ 'GET /api/events/e1/design': () => ({ body: cur }), 'POST /api/events/e1/design/apply-template': () => ((cur = applied), { body: applied }) }))
    renderApp(host(<EventDesign />), '/')
    const select = await screen.findByLabelText('Apply a template to the draft')
    await waitFor(() => expect(within(select).getByRole('option', { name: /soft evening/i })).toBeInTheDocument())
    expect(screen.getByRole('button', { name: 'Apply to draft' })).toBeDisabled()
    await userEvent.selectOptions(select, 't1')
    await userEvent.click(screen.getByRole('button', { name: 'Apply to draft' }))
    expect(await screen.findByText(/template applied to the draft/i)).toBeInTheDocument()
    expect(body(m, 'POST /api/events/e1/design/apply-template')).toEqual({ template_id: 't1' })
    expect(calls(m, 'POST /api/events/e1/design/publish')).toBe(0) // applying never publishes
    expect(await screen.findByText('Draft with unpublished changes')).toBeInTheDocument()
  })

  it('asks before replacing changes that are not saved yet', async () => {
    const m = mockFetch(routes({ 'POST /api/events/e1/design/apply-template': { body: dstate() } }))
    renderApp(host(<EventDesign />), '/')
    await screen.findByLabelText('Apply a template to the draft')
    await userEvent.click(await screen.findByRole('radio', { name: /cinematic/i })) // an unsaved change
    await waitFor(() => expect(within(screen.getByLabelText('Apply a template to the draft')).getByRole('option', { name: /soft evening/i })).toBeInTheDocument())
    await userEvent.selectOptions(screen.getByLabelText('Apply a template to the draft'), 't1')
    await userEvent.click(screen.getByRole('button', { name: 'Apply to draft' }))
    const dlg = await screen.findByRole('dialog', { name: 'Replace your unsaved changes?' })
    expect(calls(m, 'POST /api/events/e1/design/apply-template')).toBe(0)
    await userEvent.click(within(dlg).getByRole('button', { name: 'Cancel' }))
    expect(calls(m, 'POST /api/events/e1/design/apply-template')).toBe(0)
  })

  it('saves the current choices as a named template', async () => {
    const m = mockFetch(routes({ 'POST /api/workspaces/o1/design-templates': ({ body: b }: { body: unknown }) => ({ status: 201, body: tpl('t9', JSON.parse(String(b)).name) }) }))
    renderApp(host(<EventDesign />), '/')
    await userEvent.click(await screen.findByRole('radio', { name: /noir/i }))
    await userEvent.click(screen.getByRole('button', { name: 'Save current look as template…' }))
    const dlg = await screen.findByRole('dialog', { name: 'Save as template' })
    await userEvent.type(within(dlg).getByLabelText('Template name'), 'My dark look')
    await userEvent.click(within(dlg).getByRole('button', { name: 'Save template' }))
    expect(await screen.findByText(/saved “my dark look” as a template/i)).toBeInTheDocument()
    expect(body(m, 'POST /api/workspaces/o1/design-templates')).toMatchObject({ name: 'My dark look', config: { theme: 'noir' } })
  })

  it('renames and deletes a template, saying a gallery that used it keeps its look', async () => {
    let list = [tpl('t1', 'Soft evening')]
    const m = mockFetch(routes({
      'GET /api/workspaces/o1/design-templates': () => ({ body: list }),
      'PATCH /api/workspaces/o1/design-templates/t1': ({ body: b }: { body: unknown }) => ((list = [tpl('t1', JSON.parse(String(b)).name)]), { body: list[0] }),
      'DELETE /api/workspaces/o1/design-templates/t1': () => ((list = []), { status: 204, body: null }),
    }))
    renderApp(host(<EventDesign />), '/')
    await userEvent.click(await screen.findByText(/manage templates \(1\)/i))
    await userEvent.click(screen.getByRole('button', { name: 'Rename Soft evening' }))
    const dlg = await screen.findByRole('dialog', { name: 'Rename template' })
    const input = within(dlg).getByLabelText('Template name')
    await userEvent.clear(input)
    await userEvent.type(input, 'Evening v2')
    await userEvent.click(within(dlg).getByRole('button', { name: 'Rename' }))
    await waitFor(() => expect(body(m, 'PATCH /api/workspaces/o1/design-templates/t1')).toEqual({ name: 'Evening v2' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Delete Evening v2' }))
    const del = await screen.findByRole('dialog', { name: 'Delete this template?' })
    expect(del).toHaveTextContent(/keep their look/i)
    await userEvent.click(within(del).getByRole('button', { name: 'Delete template' }))
    await waitFor(() => expect(calls(m, 'DELETE /api/workspaces/o1/design-templates/t1')).toBe(1))
  })

  it('lets the photographer choose photo size, gap and a ready-made accent', async () => {
    const m = mockFetch(routes({ 'PUT /api/events/e1/design': { body: dstate({ status: 'draft', has_draft: true }) } }))
    renderApp(host(<EventDesign />), '/')
    await userEvent.click(await screen.findByRole('radio', { name: /^large/i }))
    await userEvent.click(screen.getByRole('radio', { name: /^wide/i }))
    await userEvent.click(screen.getByRole('button', { name: 'Use Ocean as the accent colour' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }))
    await waitFor(() => expect(body(m, 'PUT /api/events/e1/design')).toMatchObject({ photo_size: 'large', photo_gap: 'wide', accent: '#1f5a8a' }))
  })
})

// ---------------------------------------------------------------------------------------------
// watermark presets and the finer editor
// ---------------------------------------------------------------------------------------------
const overlay = (over: Partial<Overlay> = {}): Overlay =>
  ({ watermark_text: 'Studio', text_position: 'tiled', text_opacity: 59, logo_source: 'none', sponsor_id: null, logo_position: 'bottom_right', logo_opacity: 85, logo_scale: 18, padding: null, workspace_logo: false, sponsors_with_logo: [], is_default: true, ...over }) as Overlay
const preset = (id: string, name: string, over: object = {}): WatermarkPreset => ({
  id,
  name,
  is_default: false,
  config: { text: null, text_position: 'band', text_opacity: 70, logo_source: 'none', logo_position: 'bottom_right', logo_opacity: 85, logo_scale: 18, padding: null, ...over },
  created_at: '2026-12-19T00:00:00Z',
  updated_at: '2026-12-19T00:00:00Z',
})

describe('watermark presets in the overlay editor', () => {
  const routes = (over: Record<string, unknown> = {}) =>
    ({
      ...shell,
      'GET /api/events/e1/sponsors': { body: [] },
      'GET /api/events/e1/overlay': { body: overlay() },
      'POST /api/events/e1/overlay/preview': { status: 200, body: new Blob(['x'], { type: 'image/png' }) },
      'GET /api/workspaces/o1/watermark-presets': { body: [preset('p1', 'Strip', {}), preset('p2', 'Corner', { text_position: 'bottom_right' })] },
      ...over,
    }) as never
  const open = async () => {
    renderApp(host(<EventSponsors />), '/')
    await screen.findByRole('heading', { name: 'Watermark & photo overlay' })
  }

  it('applies a preset to the event and shows its settings in the form', async () => {
    const m = mockFetch(routes({ 'POST /api/events/e1/overlay/apply-preset': { body: overlay({ text_position: 'band', text_opacity: 70 }) } }))
    await open()
    const select = await screen.findByLabelText('Choose a preset')
    await waitFor(() => expect(within(select).getByRole('option', { name: 'Strip' })).toBeInTheDocument())
    await userEvent.selectOptions(select, 'p1')
    await userEvent.click(screen.getByRole('button', { name: 'Apply to this event' }))
    expect(await screen.findByText(/preset applied/i)).toBeInTheDocument()
    expect(body(m, 'POST /api/events/e1/overlay/apply-preset')).toEqual({ preset_id: 'p1' })
    expect(screen.getByLabelText('Where the text goes')).toHaveValue('band')
  })

  it('keeps the current setup as a preset without a sponsor logo and without the text unless asked', async () => {
    const m = mockFetch(routes({ 'POST /api/workspaces/o1/watermark-presets': ({ body: b }: { body: unknown }) => ({ status: 201, body: preset('p9', JSON.parse(String(b)).name) }) }))
    await open()
    await userEvent.selectOptions(screen.getByLabelText('Where the text goes'), 'top_center')
    await userEvent.click(screen.getByRole('button', { name: 'Save current setup as preset…' }))
    const dlg = await screen.findByRole('dialog', { name: 'Save as preset' })
    await userEvent.type(within(dlg).getByLabelText('Preset name'), 'Top mark')
    await userEvent.click(within(dlg).getByRole('button', { name: 'Save preset' }))
    expect(await screen.findByText(/saved “top mark” as a preset/i)).toBeInTheDocument()
    const sent = body(m, 'POST /api/workspaces/o1/watermark-presets')
    expect(sent.name).toBe('Top mark')
    expect(sent.config).toMatchObject({ text: null, text_position: 'top_center', logo_source: 'none', padding: null })
  })

  it('sets and clears the default preset for new events', async () => {
    const m = mockFetch(routes({ 'PATCH /api/workspaces/o1/watermark-presets/p1': ({ body: b }: { body: unknown }) => ({ body: { ...preset('p1', 'Strip'), is_default: JSON.parse(String(b)).is_default } }) }))
    await open()
    await userEvent.click(await screen.findByText(/manage presets \(2\)/i))
    await userEvent.click(screen.getByRole('button', { name: 'Use Strip as the default for new events' }))
    await waitFor(() => expect(body(m, 'PATCH /api/workspaces/o1/watermark-presets/p1')).toEqual({ is_default: true }))
  })

  it('picks the text spot on a 3 by 3 grid and sets the distance from the edge', async () => {
    const m = mockFetch(routes({ 'PUT /api/events/e1/overlay': ({ body: b }: { body: unknown }) => ({ body: overlay(JSON.parse(String(b))) }) }))
    await open()
    await userEvent.click(screen.getByRole('radio', { name: 'Text bottom left' }))
    expect(screen.getByLabelText('Where the text goes')).toHaveValue('bottom_left')
    await userEvent.click(screen.getByRole('checkbox', { name: 'Automatic distance from the edge' })) // off: pick a distance
    expect(screen.getByLabelText(/Distance from the edge/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Save overlay' }))
    await waitFor(() => expect(body(m, 'PUT /api/events/e1/overlay')).toMatchObject({ text_position: 'bottom_left', padding: 3 }))
  })

  it('offers no distance control for a repeated or strip stamp', async () => {
    mockFetch(routes())
    await open()
    expect(screen.queryByRole('checkbox', { name: 'Automatic distance from the edge' })).toBeNull()
    await userEvent.selectOptions(screen.getByLabelText('Where the text goes'), 'band')
    expect(screen.queryByRole('checkbox', { name: 'Automatic distance from the edge' })).toBeNull()
  })
})

describe('the watermark line beside the upload buttons', () => {
  it('applies a preset in one click and says originals are never stamped', async () => {
    const m = mockFetch({
      'GET /api/workspaces/o1/watermark-presets': { body: [preset('p1', 'Strip')] },
      'POST /api/events/e1/overlay/apply-preset': { body: overlay({ text_position: 'band' }) },
    } as never)
    renderApp(<WatermarkStep event={EV} />)
    expect(await screen.findByText(/your originals are never stamped/i)).toBeInTheDocument()
    expect(screen.getByText('“Studio”')).toBeInTheDocument()
    await userEvent.selectOptions(await screen.findByLabelText('Watermark preset to apply'), 'p1')
    await userEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(await screen.findByText(/watermark preset applied/i)).toBeInTheDocument()
    expect(body(m, 'POST /api/events/e1/overlay/apply-preset')).toEqual({ preset_id: 'p1' })
  })

  it('points to the preset editor when there are no presets yet', async () => {
    mockFetch({ 'GET /api/workspaces/o1/watermark-presets': { body: [] } } as never)
    renderApp(<WatermarkStep event={EV} />)
    expect(await screen.findByRole('link', { name: 'Create a preset' })).toBeInTheDocument()
    expect(screen.queryByLabelText('Watermark preset to apply')).toBeNull()
  })
})
