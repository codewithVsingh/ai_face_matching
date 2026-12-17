import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useParams } from 'react-router'
import { publicCrmApi } from '../../api/crm'
import { ApiError } from '../../api/http'
import { Alert, Button, CheckField, PageSpinner, TextAreaField, TextField } from '../../components/ui'
import { APP_NAME } from '../../lib/brand'

function useNoIndex() {
  useEffect(() => {
    const meta = document.createElement('meta')
    meta.name = 'robots'
    meta.content = 'noindex, nofollow'
    document.head.appendChild(meta)
    return () => {
      meta.remove()
    }
  }, [])
}

export function PublicNotice({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <main className="mx-auto max-w-md px-4 py-20 text-center">
      <h1 className="font-display text-2xl font-semibold">{title}</h1>
      {children && <p className="mt-2 text-muted">{children}</p>}
    </main>
  )
}

/** `/enquire/:token` - the studio's own enquiry form. No sign-in; same answer for everyone; not indexed. */
export default function EnquiryPage() {
  useNoIndex()
  const { token = '' } = useParams()
  const page = useQuery({ queryKey: ['enquiry-page', token], queryFn: () => publicCrmApi.enquiryPage(token), retry: false })
  const [f, setF] = useState({ name: '', email: '', phone: '', event_type: '', wanted_date: '', location: '', message: '', consent: false, website: '' })
  const send = useMutation({
    mutationFn: () =>
      publicCrmApi.sendEnquiry(token, {
        name: f.name.trim(),
        email: f.email.trim(),
        phone: f.phone.trim() || null,
        event_type: f.event_type || null,
        wanted_date: f.wanted_date || null,
        location: f.location.trim() || null,
        message: f.message.trim() || null,
        consent: f.consent,
        notice_version: page.data?.notice_version ?? 0,
        website: f.website,
      }),
  })
  if (page.isPending) return <PageSpinner label="Opening the form" />
  if (page.error || !page.data) {
    const gone = page.error instanceof ApiError && page.error.status === 404
    return gone ? <PublicNotice title="This link is not working">It may have been replaced or switched off. Ask the studio for the current link.</PublicNotice> : <PublicNotice title="The form could not be opened">Check your connection and try again.</PublicNotice>
  }
  const p = page.data
  if (send.isSuccess)
    return (
      <PublicNotice title="Thank you">
        Your message has been passed to {p.studio_name}. They will reply to the e-mail address you gave.
      </PublicNotice>
    )
  const ready = f.name.trim() && f.email.trim() && f.consent
  return (
    <main className="mx-auto max-w-xl px-4 py-10">
      <header className="mb-6 flex items-center gap-3">
        {p.has_logo && <img src={publicCrmApi.enquiryLogo(token)} alt="" className="h-12 w-auto max-w-[8rem] object-contain" />}
        <div>
          <p className="section-eyebrow">ENQUIRY</p>
          <h1 className="font-display text-2xl font-semibold" style={p.brand_color ? { color: p.brand_color } : undefined}>
            {p.studio_name}
          </h1>
        </div>
      </header>
      <p className="mb-5 text-[15px] text-muted">Tell us a little about what you have in mind and we will get back to you.</p>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (ready) send.mutate()
        }}
      >
        <TextField label="Your name" value={f.name} required maxLength={160} autoComplete="name" onChange={(e) => setF({ ...f, name: e.target.value })} />
        <TextField label="E-mail" type="email" value={f.email} required maxLength={254} autoComplete="email" onChange={(e) => setF({ ...f, email: e.target.value })} />
        <TextField label="Phone (optional)" type="tel" value={f.phone} maxLength={40} autoComplete="tel" onChange={(e) => setF({ ...f, phone: e.target.value })} />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="text-sm">
            <span className="mb-1.5 block font-medium">Type of event (optional)</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9 text-[15px]" value={f.event_type} onChange={(e) => setF({ ...f, event_type: e.target.value })}>
              <option value="">Choose…</option>
              {p.event_types.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </label>
          <TextField label="Date, if you know it (optional)" type="date" value={f.wanted_date} onChange={(e) => setF({ ...f, wanted_date: e.target.value })} />
        </div>
        <TextField label="Place (optional)" value={f.location} maxLength={200} onChange={(e) => setF({ ...f, location: e.target.value })} />
        <TextAreaField label="Your message (optional)" rows={5} value={f.message} maxLength={2000} onChange={(e) => setF({ ...f, message: e.target.value })} />
        {/* A field only a script fills in; people never see it. */}
        <div aria-hidden="true" className="absolute -left-[9999px] h-0 w-0 overflow-hidden">
          <label>
            Website
            <input tabIndex={-1} autoComplete="off" value={f.website} onChange={(e) => setF({ ...f, website: e.target.value })} />
          </label>
        </div>
        <div className="rounded-lg bg-paper p-4">
          <p className="whitespace-pre-wrap text-sm">{p.notice}</p>
          <CheckField className="mt-3" label="I have read this and agree that you may contact me about my enquiry." checked={f.consent} onChange={(e) => setF({ ...f, consent: e.target.checked })} />
        </div>
        {send.error && <Alert>{send.error instanceof ApiError && send.error.status === 429 ? 'Too many tries. Please wait a little and try again.' : send.error.message}</Alert>}
        <Button type="submit" size="lg" loading={send.isPending} disabled={!ready}>
          Send enquiry
        </Button>
      </form>
      <p className="mt-8 text-center text-sm text-muted">{APP_NAME}</p>
    </main>
  )
}
