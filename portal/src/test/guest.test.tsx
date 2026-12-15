import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import GuestEnter from '../pages/guest/GuestEnter'
import GuestFind from '../pages/guest/GuestFind'
import { mockFetch, renderApp } from './utils'

// canvas/createImageBitmap do not exist in jsdom: the "resize + strip metadata" step is a pass-through here
vi.mock('../features/selfie/imageUtils', async (orig) => ({ ...(await orig<typeof import('../features/selfie/imageUtils')>()), toSelfieJpeg: async (b: Blob) => b }))

afterEach(() => vi.unstubAllGlobals())

const session = (over: object = {}) => ({
  event: { id: 'e1', name: 'Wedding', event_date: null, location: null, description: null, cover_url: null },
  studio: { name: 'Test Studio', logo_url: null, website: null, social_links: {}, brand_color: null },
  access: { kind: 'link', album_scoped: false, preview: false },
  albums_count: 1,
  highlights_count: 0,
  album_id: null,
  can_download: false,
  download_quality: 'web',
  expires_at: '2030-01-01T00:00:00Z',
  face_search: { available: true, consent_given: false, searches_remaining: 10, photos_pending: 0 },
  ...over,
})
const asset = (id: string) => ({ id, album_id: null, width: 100, height: 100, captured_at: null, thumb_url: `/t/${id}`, preview_url: `/p/${id}`, download_url: null, favorite: false })
const notice = { version: 'v1', purpose: 'selfie_search', text: 'We compare your selfie with this event only.' }

describe('guest entry (/g/:token)', () => {
  const ui = (
    <Routes>
      <Route path="/g/:token" element={<GuestEnter />} />
      <Route path="/guest" element={<p>THE GALLERY</p>} />
    </Routes>
  )

  it('opens the gallery for a valid link and leaves the token behind', async () => {
    const m = mockFetch({ 'POST /api/guest/enter': { body: session() } })
    renderApp(ui, '/g/secret-token-123')
    expect(await screen.findByText('THE GALLERY')).toBeInTheDocument()
    expect(JSON.parse(m.calls[0]!.body as string)).toEqual({ token: 'secret-token-123' })
    expect(m.calls).toHaveLength(1) // StrictMode double-run must not create two sessions
  })

  it('asks for the password on a password link, then enters', async () => {
    let n = 0
    const m = mockFetch({
      'POST /api/guest/enter': ({ body }) => {
        n++
        const pw = JSON.parse(body as string).password
        return pw === 'party-time' ? { body: session() } : { status: 401, body: { detail: { code: 'password_required', message: 'needs password' } } }
      },
    })
    renderApp(ui, '/g/tok-12345678')
    expect(await screen.findByRole('heading', { name: /password protected/i })).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Password'), 'party-time')
    await userEvent.click(screen.getByRole('button', { name: /open gallery/i }))
    expect(await screen.findByText('THE GALLERY')).toBeInTheDocument()
    expect(n).toBe(2)
    expect(JSON.parse(m.calls[1]!.body as string)).toEqual({ token: 'tok-12345678', password: 'party-time' })
  })

  it('says so when the password is wrong and keeps the form', async () => {
    mockFetch({
      'POST /api/guest/enter': ({ body }) =>
        JSON.parse(body as string).password
          ? { status: 401, body: { detail: { code: 'wrong_password', message: 'Wrong password' } } }
          : { status: 401, body: { detail: { code: 'password_required', message: 'x' } } },
    })
    renderApp(ui, '/g/tok-12345678')
    await userEvent.type(await screen.findByLabelText('Password'), 'nope')
    await userEvent.click(screen.getByRole('button', { name: /open gallery/i }))
    expect(await screen.findByText(/isn’t right/i)).toBeInTheDocument()
    expect(screen.queryByText('THE GALLERY')).not.toBeInTheDocument()
  })

  it('shows one friendly message for invalid, expired or revoked links', async () => {
    mockFetch({ 'POST /api/guest/enter': { status: 404, body: { detail: 'This link is not valid any more' } } })
    renderApp(ui, '/g/whatever-token')
    expect(await screen.findByRole('heading', { name: /link isn’t working/i })).toBeInTheDocument()
  })

  it('explains rate limiting', async () => {
    mockFetch({ 'POST /api/guest/enter': { status: 429, body: { detail: 'Too many attempts. Try again later.' } } })
    renderApp(ui, '/g/whatever-token')
    expect(await screen.findByText(/too many attempts/i)).toBeInTheDocument()
  })
})

describe('Find my photos', () => {
  const selfieFile = () => new File([new Uint8Array(20)], 'me.jpg', { type: 'image/jpeg' })
  const pick = () => userEvent.upload(screen.getByLabelText('Choose a selfie from your device'), selfieFile())
  const base = (extra: Record<string, unknown> = {}, s = session()) => ({
    'GET /api/guest/session': { body: s },
    'GET /api/guest/matches': { body: { count: 0, matches: [] } },
    'GET /api/guest/consent-notice': { body: notice },
    ...extra,
  })

  it('will not search until the guest has read and accepted the notice', async () => {
    const m = mockFetch(base({ 'POST /api/guest/search': { body: { count: 0, matches: [] } } }))
    renderApp(<GuestFind />)
    expect(await screen.findByText(notice.text)).toBeInTheDocument()
    await pick()
    const find = screen.getByRole('button', { name: /find my photos/i })
    expect(find).toBeDisabled() // selfie chosen but no consent
    await userEvent.click(screen.getByRole('checkbox', { name: /agree to face matching/i }))
    expect(find).toBeEnabled()
    expect(m.calls.some((c) => c.key === 'POST /api/guest/search')).toBe(false)
  })

  it('sends the selfie as the raw request body with the consent flag and notice version, then shows results', async () => {
    const m = mockFetch(base({ 'POST /api/guest/search': { body: { count: 2, matches: [asset('a'), asset('b')] } } }))
    renderApp(<GuestFind />)
    await screen.findByText(notice.text)
    await pick()
    await userEvent.click(screen.getByRole('checkbox', { name: /agree to face matching/i }))
    await userEvent.click(screen.getByRole('button', { name: /find my photos/i }))
    expect(await screen.findByRole('heading', { name: /found 2 photos of you/i })).toBeInTheDocument()

    const call = m.fn.mock.calls.find(([u]) => String(u).startsWith('/api/guest/search'))!
    expect(String(call[0])).toContain('consent=true')
    expect(String(call[0])).toContain('notice_version=v1')
    expect(call[1]?.body).toBeInstanceOf(Blob) // raw image, not multipart
    expect(new Headers(call[1]?.headers).get('Content-Type')).toBe('image/jpeg')
    // the preview of the selfie is gone once the search is done
    expect(screen.queryByAltText(/your selfie/i)).not.toBeInTheDocument()
  })

  it('does not ask again when consent was already given in this visit', async () => {
    mockFetch(base({}, session({ face_search: { available: true, consent_given: true, searches_remaining: 9 } })))
    renderApp(<GuestFind />)
    await screen.findByRole('heading', { name: 'Find my photos' })
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    await pick()
    expect(screen.getByRole('button', { name: /find my photos/i })).toBeEnabled()
  })

  it.each([
    ['multiple_faces', /more than one face/i],
    ['no_face', /couldn’t find a face/i],
  ])('turns the server reason %s into advice the guest can act on', async (reason, expected) => {
    mockFetch(base({ 'POST /api/guest/search': { status: 422, body: { detail: { code: 'selfie_rejected', reason, message: 'rejected' } } } }))
    renderApp(<GuestFind />)
    await screen.findByText(notice.text)
    await pick()
    await userEvent.click(screen.getByRole('checkbox', { name: /agree to face matching/i }))
    await userEvent.click(screen.getByRole('button', { name: /find my photos/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(expected)
    expect(screen.getByRole('button', { name: /find my photos/i })).toBeInTheDocument() // can try again
  })

  it('shows a clear message instead of the search form when the event has face matching off', async () => {
    mockFetch(base({}, session({ face_search: { available: false, consent_given: false, searches_remaining: 10 } })))
    renderApp(<GuestFind />)
    expect(await screen.findByText(/isn’t available for this event/i)).toBeInTheDocument()
    expect(screen.queryByLabelText('Choose a selfie from your device')).not.toBeInTheDocument()
  })

  it('withdrawing consent calls the server and returns to the search form', async () => {
    let withdrawn = false
    const m = mockFetch({
      'GET /api/guest/session': () => ({ body: session({ face_search: { available: true, consent_given: !withdrawn, searches_remaining: 9 } }) }),
      'GET /api/guest/matches': () => ({ body: withdrawn ? { count: 0, matches: [] } : { count: 1, matches: [asset('a')] } }),
      'GET /api/guest/consent-notice': { body: notice },
      'POST /api/guest/consent/withdraw': () => {
        withdrawn = true
        return { status: 204 }
      },
    })
    renderApp(<GuestFind />)
    await userEvent.click(await screen.findByRole('button', { name: /delete results/i }))
    await userEvent.click(await screen.findByRole('button', { name: /withdraw and delete/i }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/guest/consent/withdraw')).toBe(true))
    expect(await screen.findByRole('heading', { name: 'Find my photos' })).toBeInTheDocument()
    expect(await screen.findByRole('checkbox', { name: /agree to face matching/i })).not.toBeChecked() // must agree again
  })

  it('leaves no selfie preview or stale error on the page after consent is withdrawn', async () => {
    let withdrawn = false
    mockFetch({
      'GET /api/guest/session': () => ({ body: session({ face_search: { available: true, consent_given: !withdrawn, searches_remaining: 9 } }) }),
      'GET /api/guest/matches': () => ({ body: withdrawn ? { count: 0, matches: [] } : { count: 1, matches: [asset('a')] } }),
      'GET /api/guest/consent-notice': { body: notice },
      'POST /api/guest/search': { status: 422, body: { detail: { code: 'selfie_rejected', reason: 'multiple_faces', message: 'rejected' } } },
      'POST /api/guest/consent/withdraw': () => {
        withdrawn = true
        return { status: 204 }
      },
    })
    renderApp(<GuestFind />)
    await userEvent.click(await screen.findByRole('button', { name: /try another selfie/i }))
    await pick()
    await userEvent.click(screen.getByRole('button', { name: /find my photos/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/more than one face/i)
    expect(screen.getByAltText(/your selfie/i)).toBeInTheDocument() // still held so the guest can retry

    await userEvent.click(screen.getByRole('button', { name: /back to my results/i }))
    await userEvent.click(await screen.findByRole('button', { name: /delete results/i }))
    await userEvent.click(await screen.findByRole('button', { name: /withdraw and delete/i }))

    expect(await screen.findByRole('checkbox', { name: /agree to face matching/i })).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.queryByAltText(/your selfie/i)).not.toBeInTheDocument()
  })
})
