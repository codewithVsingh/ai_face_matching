import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useParams } from 'react-router'
import { docPass, publicCrmApi } from '../../api/crm'
import type { PublicDoc } from '../../api/crm'
import { ApiError } from '../../api/http'
import { Alert, Button, CheckField, PageSpinner, TextAreaField, TextField } from '../../components/ui'
import { DocumentView } from '../../features/crm/DocumentView'
import { PayNow } from '../../features/crm/PayNow'
import { APP_NAME } from '../../lib/brand'
import { saveBlob } from '../../features/guest/download'
import { formatDateTime } from '../../lib/format'
import { PublicNotice } from './EnquiryPage'

function Decision({ token, d }: { token: string; d: PublicDoc }) {
  const qc = useQueryClient()
  const [name, setName] = useState('')
  const [note, setNote] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [declining, setDeclining] = useState(false)
  const decide = useMutation({
    mutationFn: (decision: 'accepted' | 'declined' | 'agreed') => publicCrmApi.decide(token, { decision, name: decision === 'agreed' ? name.trim() : undefined, note: note.trim() || undefined, confirm }),
    onSuccess: (r) => qc.setQueryData(['public-doc', token], r),
  })
  if (d.decision) {
    const text = d.decision === 'accepted' ? 'You accepted this quotation' : d.decision === 'declined' ? 'You declined this quotation' : `Agreed by ${d.decided_name ?? 'you'}`
    return (
      <section className="mt-6 rounded-lg border border-line bg-paper p-4" role="status">
        <p className="font-medium">
          {text}
          {d.decided_at ? ` on ${formatDateTime(d.decided_at)}` : ''}.
        </p>
        {d.kind === 'contract' && d.fingerprint && <p className="mt-1 break-all text-xs text-muted">Fingerprint of the agreed text: {d.fingerprint}</p>}
        <p className="mt-1 text-sm text-muted">The studio can see your reply. If something is wrong, contact them directly.</p>
      </section>
    )
  }
  if (!d.can_decide) {
    return d.expired ? <p className="mt-6 rounded-lg bg-paper p-4 text-[15px]">This quotation is past its valid date. Please ask the studio for a new one.</p> : null
  }
  if (d.kind === 'quote')
    return (
      <section className="no-print mt-6 space-y-3 rounded-lg border border-line p-4">
        <h2 className="font-display text-lg font-semibold">Your reply</h2>
        <CheckField label="I have read this quotation and I confirm my reply." checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
        {declining && <TextAreaField label="Anything you would like to tell the studio (optional)" rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />}
        {decide.error && <Alert>{decide.error.message}</Alert>}
        <div className="flex flex-wrap gap-2">
          <Button loading={decide.isPending} disabled={!confirm} onClick={() => decide.mutate('accepted')}>
            Accept quotation
          </Button>
          {declining ? (
            <Button variant="secondary" disabled={!confirm || decide.isPending} onClick={() => decide.mutate('declined')}>
              Confirm: decline
            </Button>
          ) : (
            <Button variant="secondary" onClick={() => setDeclining(true)}>
              Decline
            </Button>
          )}
        </div>
      </section>
    )
  if (d.kind === 'contract')
    return (
      <section className="no-print mt-6 space-y-3 rounded-lg border border-line p-4">
        <h2 className="font-display text-lg font-semibold">Agree to this contract</h2>
        <TextField label="Type your full name" value={name} maxLength={160} autoComplete="name" onChange={(e) => setName(e.target.value)} />
        <CheckField label="I have read the contract above and I agree to it." checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
        <p className="text-sm text-muted">We record your typed name, the time and a fingerprint of this exact text. We do not record your address or device. This is a simple record of agreement, not a certified electronic signature.</p>
        {decide.error && <Alert>{decide.error.message}</Alert>}
        <Button loading={decide.isPending} disabled={!confirm || name.trim().length < 2} onClick={() => decide.mutate('agreed')}>
          Agree to the contract
        </Button>
      </section>
    )
  return null
}

function PasswordGate({ token, onOpen }: { token: string; onOpen: () => void }) {
  const [password, setPassword] = useState('')
  const unlock = useMutation({
    mutationFn: () => publicCrmApi.unlock(token, password),
    onSuccess: (r) => {
      docPass.set(token, r.pass)
      onOpen()
    },
  })
  const wrong = unlock.error instanceof ApiError && unlock.error.status === 403
  const limited = unlock.error instanceof ApiError && unlock.error.status === 429
  return (
    <main className="mx-auto max-w-md space-y-4 px-4 py-16">
      <form
        className="space-y-3 rounded-lg border border-line p-5"
        onSubmit={(e) => {
          e.preventDefault()
          if (password) unlock.mutate()
        }}
      >
        <h1 className="font-display text-xl font-semibold">This page has a password</h1>
        <p className="text-sm text-muted">The studio will have told you the password. It is only used to open this page.</p>
        <TextField label="Password" type="password" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} />
        {unlock.error && <Alert>{limited ? 'Too many tries. Please wait a while and try again.' : wrong ? 'That password is not right.' : 'That did not work. Please try again.'}</Alert>}
        <Button type="submit" loading={unlock.isPending} disabled={!password}>
          Open
        </Button>
      </form>
    </main>
  )
}

/** the studio logo: a plain image, or (behind a password) fetched with the pass and shown from memory */
function useLogo(token: string, has: boolean): string | null {
  const locked = !!docPass.get(token)
  const blob = useQuery({ queryKey: ['public-doc-logo', token], queryFn: () => publicCrmApi.logoBlob(token), enabled: has && locked, retry: false, staleTime: Infinity })
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    if (!blob.data) return
    const u = URL.createObjectURL(blob.data)
    setUrl(u)
    return () => URL.revokeObjectURL(u)
  }, [blob.data])
  if (!has) return null
  return locked ? url : publicCrmApi.docLogo(token)
}

function PdfButton({ token, name }: { token: string; name: string }) {
  const get = useMutation({ mutationFn: () => publicCrmApi.pdf(token), onSuccess: (b) => saveBlob(b, name) })
  return (
    <>
      <Button variant="secondary" loading={get.isPending} onClick={() => get.mutate()}>
        Download PDF
      </Button>
      {get.error && <span role="alert" className="text-sm text-red-700">Could not make the PDF. Try again.</span>}
    </>
  )
}

/** `/d/:token` - a quotation, contract or invoice a studio shared. The link is the credential; every bad link answers the same. */
export default function DocumentPage() {
  const { token = '' } = useParams()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['public-doc', token], queryFn: () => publicCrmApi.doc(token), retry: false })
  const logo = useLogo(token, !!q.data?.has_logo)
  useEffect(() => {
    const meta = document.createElement('meta')
    meta.name = 'robots'
    meta.content = 'noindex, nofollow'
    document.head.appendChild(meta)
    return () => {
      meta.remove()
    }
  }, [])
  if (q.isPending) return <PageSpinner label="Opening the document" />
  if (q.error instanceof ApiError && q.error.status === 401 && q.error.code === 'password_required') {
    return <PasswordGate token={token} onOpen={() => void qc.invalidateQueries({ queryKey: ['public-doc', token] })} />
  }
  if (q.error || !q.data) {
    const gone = q.error instanceof ApiError && q.error.status === 404
    return gone ? <PublicNotice title="This link is not working">It may have been replaced or withdrawn. Ask the studio for the current link.</PublicNotice> : <PublicNotice title="The document could not be opened">Check your connection and try again.</PublicNotice>
  }
  const d = q.data
  return (
    <main className="crm-print-area mx-auto max-w-3xl space-y-4 px-4 py-8">
      <div className="no-print flex items-center justify-between">
        <p className="font-display text-lg font-semibold">{APP_NAME}</p>
        <div className="flex flex-wrap items-center gap-2">
          <PdfButton token={token} name={`${d.number ?? 'document'}.pdf`} />
          <Button variant="secondary" onClick={() => window.print()}>
            Print
          </Button>
        </div>
      </div>
      <DocumentView
        doc={{
          kind: d.kind,
          number: d.number,
          title: d.title,
          studio_name: d.studio_name,
          logoUrl: logo,
          brand_color: d.brand_color,
          client_name: d.client_name,
          client_address: d.client_address,
          client_tax_id: d.client_tax_id,
          currency: d.currency,
          lines: d.lines,
          subtotal_minor: d.subtotal_minor,
          tax_minor: d.tax_minor,
          total_minor: d.total_minor,
          body: d.body,
          issued_on: d.issued_on,
          due_on: d.due_on,
          status: d.status,
          paid_minor: d.paid_minor,
          balance_minor: d.balance_minor,
          payment_instructions: d.payment_instructions,
        }}
      >
        <Decision token={token} d={d} />
        <PayNow token={token} d={d} />
      </DocumentView>
      <p className="no-print text-center text-sm text-muted">Shared privately by {d.studio_name}. Only people with this link can open it.</p>
    </main>
  )
}
