/** 22.7: a password on a client's document and on a report, the lead board's drag and drop, receipts and the accounting export,
 *  the calendar address, portfolio captions and the stamp. */
import { fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { docPass } from '../api/crm'
import { queryClient } from '../lib/session'
import { emptyContent, tidy } from '../features/portfolio/model'
import DocumentPage from '../pages/crm/DocumentPage'
import ReportPage from '../pages/report/ReportPage'
import { mockFetch, renderApp } from './utils'

beforeEach(() => {
  sessionStorage.clear()
})
afterEach(() => {
  vi.unstubAllGlobals()
  queryClient.clear()
})

const locked = { status: 401, body: { detail: { code: 'password_required', message: 'This page has a password.' } } }
const invoice = {
  kind: 'invoice', number: 'INV-0001', title: 'Wedding cover', studio_name: 'Rao Studio', has_logo: false, brand_color: null,
  client_name: 'Asha', client_address: null, client_tax_id: null, currency: 'INR', lines: [], subtotal_minor: 500000, tax_minor: 0,
  total_minor: 500000, body: '', issued_on: '2026-12-01', due_on: null, expired: false, decision: null, decided_at: null, decided_name: null,
  can_decide: false, fingerprint: null, status: 'unpaid', paid_minor: 0, balance_minor: 500000, payment_instructions: null, online_pay: null,
}
const atDoc = () => renderApp(<Routes><Route path="d/:token" element={<DocumentPage />} /></Routes>, '/d/tok')

describe('a client’s document with a password', () => {
  it('asks for the password, opens with the pass it is given and remembers it for this tab', async () => {
    const user = userEvent.setup()
    let open = false
    const net = mockFetch({
      'GET /api/doc/tok': () => (open ? { body: invoice } : locked),
      'POST /api/doc/tok/unlock': ({ body }: { body: unknown }) => {
        if (JSON.parse(String(body)).password !== 'correct horse') return { status: 403, body: { detail: 'That password is not right' } }
        open = true
        return { body: { pass: '1893456000.abc' } }
      },
    } as never)
    atDoc()
    expect(await screen.findByRole('heading', { name: 'This page has a password' })).toBeInTheDocument()
    expect(screen.queryByText('Wedding cover')).toBeNull()
    await user.type(screen.getByLabelText('Password'), 'wrong one')
    await user.click(screen.getByRole('button', { name: 'Open' }))
    expect(await screen.findByText('That password is not right.')).toBeInTheDocument()
    await user.clear(screen.getByLabelText('Password'))
    await user.type(screen.getByLabelText('Password'), 'correct horse')
    await user.click(screen.getByRole('button', { name: 'Open' }))
    expect(await screen.findAllByText('Wedding cover')).not.toHaveLength(0)
    expect(docPass.get('tok')).toBe('1893456000.abc')
    const reload = net.calls.filter((c) => c.key === 'GET /api/doc/tok').at(-1)!
    expect(reload.headers['X-Doc-Pass']).toBe('1893456000.abc')
  })

  it('downloads the PDF with the pass', async () => {
    const user = userEvent.setup()
    docPass.set('tok', '1893456000.abc')
    const saved = vi.fn()
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:x', revokeObjectURL: () => undefined }))
    const net = mockFetch({
      'GET /api/doc/tok': { body: invoice },
      'GET /api/doc/tok/pdf': { body: {} },
    } as never)
    HTMLAnchorElement.prototype.click = saved
    atDoc()
    await user.click(await screen.findByRole('button', { name: 'Download PDF' }))
    await waitFor(() => expect(saved).toHaveBeenCalled())
    expect(net.calls.find((c) => c.key === 'GET /api/doc/tok/pdf')!.headers['X-Doc-Pass']).toBe('1893456000.abc')
  })
})

describe('a report with a password', () => {
  it('asks for it, then shows the report', async () => {
    const user = userEvent.setup()
    let open = false
    mockFetch({
      'GET /api/report/tok.1': () => (open ? { body: { event_name: 'Summit', event_date: null, first: '2026-12-01', last: '2026-12-30', tz: 'UTC', grain: 'day', visits: 0, unique_visitors: 0, sources: { qr: 0, alert_email: 0, other: 0, link: 0 }, registrations: {}, discovery: {}, downloads: {}, funnel: {}, series: [], definitions: {} } } : locked),
      'POST /api/report/tok.1/unlock': () => {
        open = true
        return { body: { pass: '1893456000.zzz' } }
      },
    } as never)
    renderApp(<Routes><Route path="r/:token" element={<ReportPage />} /></Routes>, '/r/tok.1')
    expect(await screen.findByRole('heading', { name: 'This report has a password' })).toBeInTheDocument()
    await user.type(screen.getByLabelText('Password'), 'correct horse')
    await user.click(screen.getByRole('button', { name: 'Open the report' }))
    expect(await screen.findByRole('heading', { name: 'Summit' })).toBeInTheDocument()
  })
})

describe('portfolio captions and the stamp', () => {
  it('keeps captions only for photos that are in the gallery and says whether the stamp is on', () => {
    const c = { ...emptyContent(), galleries: [{ id: 'g', title: 'Weddings', text: '', photo_ids: ['a', 'b'], captions: { a: '  First dance ', b: '  ', z: 'gone' } }] }
    const out = tidy(c)
    expect(out.galleries[0]!.captions).toEqual({ a: 'First dance' })
    expect(out.watermark).toBe(false)
    expect(tidy({ ...c, watermark: true }).watermark).toBe(true)
    // the server returns the same shape, so saving does not look like an unsaved change
    expect(JSON.stringify(tidy(out))).toBe(JSON.stringify(out))
  })
})

describe('the lead board', () => {
  const caps = ['workspace.view', 'events.create', 'storage.view', 'crm.view', 'crm.manage']
  const me = {
    id: 'u1', email: 'asha@example.com', display_name: 'Asha Rao', account_type: 'studio' as const, can_create_workspace: true,
    memberships: [{ org_id: 'o1', org_name: 'Rao Studio', role: 'photographer', role_label: 'Photographer', onboarding_status: 'completed', logo_url: null, capabilities: caps }],
  }
  const lead = { id: 'l1', name: 'Meera Shah', stage: 'new', source: 'enquiry_form', event_type: null, wanted_date: null, budget_minor: null, follow_up_overdue: false, next_follow_up: null }
  const shell = {
    'GET /api/auth/me': { body: me },
    'GET /api/notifications': { body: { items: [], unread: 0 } },
    'GET /api/account/usage': { body: { total_bytes: 0, organizations: [] } },
    'GET /api/events': { body: [] },
    'GET /api/workspaces/o1': { status: 404, body: {} },
    'GET /api/workspaces/o1/crm/leads': { body: [lead] },
    'GET /api/workspaces/o1/crm/settings': { body: { currency: 'INR' } },
  }

  it('moves a card to another column when it is dropped there, and asks why before Lost', async () => {
    const sent: unknown[] = []
    mockFetch({
      ...shell,
      'POST /api/workspaces/o1/crm/leads/l1/stage': ({ body }: { body: unknown }) => (sent.push(JSON.parse(String(body))), { body: { ...lead, stage: 'contacted' } }),
    } as never)
    const { AppRoutes } = await import('../App')
    renderApp(<AppRoutes />, '/app/crm/leads')
    const card = (await screen.findByText('Meera Shah')).closest('li')!
    expect(card).toHaveAttribute('draggable', 'true')
    const data: Record<string, string> = {}
    const dataTransfer = { setData: (k: string, v: string) => void (data[k] = v), getData: (k: string) => data[k] ?? '', effectAllowed: '' }
    fireEvent.dragStart(card, { dataTransfer })
    const column = screen.getByRole('region', { name: /^Contacted/ })
    fireEvent.dragOver(column, { dataTransfer })
    fireEvent.drop(column, { dataTransfer })
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).toMatchObject({ stage: 'contacted' })
    // dropping on Lost does not move it yet: the dialog asks why first
    fireEvent.drop(screen.getByRole('region', { name: /^Lost/ }), { dataTransfer })
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    expect(sent).toHaveLength(1)
  })

  it('does not let someone without CRM write access drag', async () => {
    mockFetch({ ...shell, 'GET /api/auth/me': { body: { ...me, memberships: [{ ...me.memberships[0], capabilities: ['workspace.view', 'events.create', 'storage.view', 'crm.view'] }] } } } as never)
    const { AppRoutes } = await import('../App')
    renderApp(<AppRoutes />, '/app/crm/leads')
    const card = (await screen.findByText('Meera Shah')).closest('li')!
    expect(card).toHaveAttribute('draggable', 'false')
  })
})

describe('receipts and the accounting export', () => {
  it('builds the right file addresses', async () => {
    const { crmApi } = await import('../api/crm')
    expect(crmApi.accountingUrl('o1', 'invoices', '2026-04-01', '2027-03-31')).toBe('/api/workspaces/o1/crm/accounting.csv?what=invoices&from=2026-04-01&to=2027-03-31')
    expect(crmApi.accountingUrl('o1', 'expenses')).toBe('/api/workspaces/o1/crm/accounting.csv?what=expenses')
    expect(crmApi.receiptUrl('o1', 'e1')).toBe('/api/workspaces/o1/crm/expenses/e1/receipt')
    expect(crmApi.docPdfUrl('o1', 'd1')).toBe('/api/workspaces/o1/crm/docs/d1/pdf')
  })

  it('sends a receipt as a multipart form with one field called file', async () => {
    const { crmApi } = await import('../api/crm')
    const net = mockFetch({ 'PUT /api/workspaces/o1/crm/expenses/e1/receipt': { body: { id: 'e1', receipt_name: 'bill.png' } } } as never)
    await crmApi.setReceipt('o1', 'e1', new File(['x'], 'bill.png', { type: 'image/png' }))
    const body = net.calls[0]!.body as FormData
    expect(body).toBeInstanceOf(FormData)
    expect((body.get('file') as File).name).toBe('bill.png')
  })
})

