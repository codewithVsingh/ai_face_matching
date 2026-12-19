import { useRef, useState } from 'react'
import { guest } from '../../api/guest'
import { Alert, Button, CheckField } from '../../components/ui'
import { useGuestSession } from '../../lib/session'

type Row = { name: string; state: 'sent' | 'failed'; message?: string }

/**
 * Phase 27.1: a guest adds their own photos. Each one waits hidden until the host approves it; the page says so
 * before anything is sent, and the sentence is ticked again on every visit (nothing is remembered about the guest).
 */
export default function GuestUpload() {
  const s = useGuestSession().data
  const pick = useRef<HTMLInputElement>(null)
  const [agreed, setAgreed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [rows, setRows] = useState<Row[]>([])
  if (!s) return null
  if (!s.upload_allowed)
    return (
      <div className="guest-page max-w-2xl">
        <h1 className="guest-serif text-3xl">Add photos</h1>
        <p className="mt-2 text-sm text-muted">This link does not take photos.</p>
      </div>
    )
  const send = async (files: File[]) => {
    setBusy(true)
    const out: Row[] = []
    for (const f of files) {
      try {
        await guest.addPhoto(f)
        out.push({ name: f.name, state: 'sent' })
      } catch (e) {
        out.push({ name: f.name, state: 'failed', message: e instanceof Error ? e.message : 'Could not send this photo.' })
      }
      setRows([...out])
    }
    setBusy(false)
    if (pick.current) pick.current.value = ''
  }
  const sent = rows.filter((r) => r.state === 'sent').length
  return (
    <div className="guest-page max-w-2xl space-y-4">
      <div>
        <h1 className="guest-serif text-3xl">Add photos</h1>
        <p className="mt-1 text-sm text-muted">
          Share your own photos from {s.event.name} with {s.studio.name}. The host looks at each one first, and nobody else sees it until they approve it.
        </p>
      </div>
      <CheckField
        label="I took these photos or have the right to share them."
        hint="People in them may be found by face search once approved, and anyone can ask for a photo to be removed."
        checked={agreed}
        onChange={(e) => setAgreed(e.target.checked)}
      />
      <div>
        <input
          ref={pick}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          multiple
          className="sr-only"
          aria-label="Choose photos"
          onChange={(e) => {
            const f = Array.from(e.target.files ?? [])
            if (f.length) void send(f)
          }}
        />
        <Button disabled={!agreed || busy} loading={busy} onClick={() => pick.current?.click()}>
          Choose photos
        </Button>
        <p className="mt-1.5 text-xs text-muted">JPEG, PNG or WebP. Up to 25 MB each.</p>
      </div>
      {rows.length > 0 && (
        <div className="space-y-2" aria-live="polite">
          {sent > 0 && !busy && <Alert tone="good">Thanks. The host will review your {sent === 1 ? 'photo' : 'photos'}.</Alert>}
          <ul role="list" className="divide-y divide-line rounded-xl border border-line text-sm">
            {rows.map((r, i) => (
              <li key={i} className="flex items-center justify-between gap-3 px-3 py-2">
                <span className="min-w-0 truncate">{r.name}</span>
                <span className={r.state === 'sent' ? 'text-muted' : 'text-red-700'}>{r.state === 'sent' ? 'Sent for review' : r.message}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
