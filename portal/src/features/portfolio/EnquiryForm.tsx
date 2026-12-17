import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { publicPortfolioApi } from '../../api/portfolio'
import { ApiError } from '../../api/http'
import { Alert, Button, CheckField, TextAreaField, TextField } from '../../components/ui'

type Props = { slug: string; studioName: string; notice: string; noticeVersion: number; interests: string[] }

/**
 * The pricing / date enquiry on a portfolio page. It becomes a lead in the studio's CRM (source "Portfolio"),
 * with the same consent tick and notice wording as the studio's own enquiry form. Nothing is sent until the
 * person ticks the box and presses the button.
 */
export function EnquiryForm({ slug, studioName, notice, noticeVersion, interests }: Props) {
  const [f, setF] = useState({ name: '', email: '', phone: '', event_type: '', wanted_date: '', location: '', message: '', consent: false, website: '' })
  const send = useMutation({
    mutationFn: () =>
      publicPortfolioApi.enquire(slug, {
        name: f.name.trim(),
        email: f.email.trim(),
        phone: f.phone.trim() || null,
        event_type: f.event_type || null,
        wanted_date: f.wanted_date || null,
        location: f.location.trim() || null,
        message: f.message.trim() || null,
        consent: f.consent,
        notice_version: noticeVersion,
        website: f.website,
      }),
  })
  if (send.isSuccess)
    return (
      <div role="status" className="pf-card">
        <p className="pf-card-title">Thank you</p>
        <p className="pf-card-text">Your message has been passed to {studioName}. They will reply to the e-mail address you gave.</p>
      </div>
    )
  const ready = !!(f.name.trim() && f.email.trim() && f.consent)
  const tooMany = send.error instanceof ApiError && send.error.status === 429
  return (
    <form
      aria-label="Enquiry"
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
          <span className="mb-1.5 block font-medium">What are you interested in? (optional)</span>
          <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9 text-[15px]" value={f.event_type} onChange={(e) => setF({ ...f, event_type: e.target.value })}>
            <option value="">Choose…</option>
            {interests.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </label>
        <TextField label="Date, if you know it (optional)" type="date" value={f.wanted_date} onChange={(e) => setF({ ...f, wanted_date: e.target.value })} />
      </div>
      <TextField label="Place (optional)" value={f.location} maxLength={160} onChange={(e) => setF({ ...f, location: e.target.value })} />
      <TextAreaField label="Your message (optional)" rows={4} value={f.message} maxLength={1500} onChange={(e) => setF({ ...f, message: e.target.value })} />
      {/* A field only a script fills in; people never see it. */}
      <div aria-hidden="true" className="absolute -left-[9999px] h-0 w-0 overflow-hidden">
        <label>
          Website
          <input tabIndex={-1} autoComplete="off" value={f.website} onChange={(e) => setF({ ...f, website: e.target.value })} />
        </label>
      </div>
      <div className="pf-notice">
        <p className="whitespace-pre-wrap">{notice}</p>
        <CheckField className="mt-3" label="I have read this and agree that you may contact me about my enquiry." checked={f.consent} onChange={(e) => setF({ ...f, consent: e.target.checked })} />
      </div>
      {send.error && <Alert>{tooMany ? 'Too many tries. Please wait a little and try again.' : send.error.message}</Alert>}
      <div>
        <Button type="submit" size="lg" loading={send.isPending} disabled={!ready}>
          Send enquiry
        </Button>
      </div>
    </form>
  )
}

/** The editor's stand-in: shows where the form goes and what it asks for, and sends nothing. */
export function SampleEnquiry() {
  return (
    <div className="pf-card" aria-label="Sample of the enquiry form">
      <p className="pf-card-title">Enquiry form (sample)</p>
      <p className="pf-card-text">Visitors give their name, e-mail and a few details, and tick a box to agree. It arrives in your Studio CRM as a new lead from “Portfolio”. This is only a sample: nothing here can be sent.</p>
    </div>
  )
}
