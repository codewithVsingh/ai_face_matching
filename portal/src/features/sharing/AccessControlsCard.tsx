import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { eventAccess } from '../../api/photographer'
import type { EventAccess, EventItem } from '../../api/types'
import { Alert, Button, Card, Switch, TextField, useToast } from '../../components/ui'

/** A random 4-digit PIN from the browser's own random source (not Math.random). */
export function randomPin(): string {
  const buf = new Uint32Array(1)
  crypto.getRandomValues(buf)
  return String(buf[0] % 10000).padStart(4, '0')
}

/** "2027-01-31" in the viewer's own calendar, from a stored instant. */
export function toDateInput(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

/** The gallery closes at the END of the chosen day (23:59 on the studio's clock). */
export function fromDateInput(day: string): string | null {
  return day ? new Date(`${day}T23:59:00`).toISOString() : null
}

/**
 * Phase 25: who may open the gallery and what they may do with the photos. Shown only to members who
 * may switch downloads. A PIN is a deterrent for a shared link, not strong security, and "view only"
 * cannot stop a screenshot: the card says so instead of promising more.
 */
export function AccessControlsCard({ event }: { event: Pick<EventItem, 'id'> }) {
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['event-access', event.id], queryFn: () => eventAccess.get(event.id) })
  const [viewPin, setViewPin] = useState('')
  const [downloadPin, setDownloadPin] = useState('')
  const [expires, setExpires] = useState('')
  const [viewOnly, setViewOnly] = useState(false)
  useEffect(() => {
    if (!q.data) return
    setViewPin(q.data.view_pin ?? '')
    setDownloadPin(q.data.download_pin ?? '')
    setExpires(toDateInput(q.data.gallery_expires_at))
    setViewOnly(q.data.view_only)
  }, [q.data])

  const save = useMutation({
    mutationFn: () => {
      const cur = q.data as EventAccess
      const body: Partial<EventAccess> = {}
      if (viewPin !== (cur.view_pin ?? '')) body.view_pin = viewPin || null
      if (downloadPin !== (cur.download_pin ?? '')) body.download_pin = downloadPin || null
      if (expires !== toDateInput(cur.gallery_expires_at)) body.gallery_expires_at = fromDateInput(expires)
      if (viewOnly !== cur.view_only) body.view_only = viewOnly
      return eventAccess.put(event.id, body)
    },
    onSuccess: (fresh) => {
      qc.setQueryData(['event-access', event.id], fresh)
      qc.invalidateQueries({ queryKey: ['events'] })
      qc.invalidateQueries({ queryKey: ['event', event.id] })
      toast.show('Access settings saved.', 'success')
    },
  })

  if (q.isPending) return null
  if (q.error || !q.data) return <Alert>{q.error?.message ?? 'Could not load access settings.'}</Alert>
  const cur = q.data
  const dirty =
    viewPin !== (cur.view_pin ?? '') ||
    downloadPin !== (cur.download_pin ?? '') ||
    expires !== toDateInput(cur.gallery_expires_at) ||
    viewOnly !== cur.view_only
  const badPin = (v: string) => v !== '' && !/^\d{4,8}$/.test(v)
  const tomorrow = toDateInput(new Date(Date.now() + 86_400_000).toISOString())

  return (
    <Card aria-label="Access controls">
      <h2 className="font-display text-lg font-semibold">Access controls</h2>
      <p className="mt-1 text-sm text-muted">
        These apply to every link of this {'gallery'}. Leave a box empty for “none”.
      </p>
      <div className="mt-4 grid gap-5 sm:grid-cols-2">
        <div>
          <TextField
            label="PIN to open the gallery"
            inputMode="numeric"
            autoComplete="off"
            maxLength={8}
            value={viewPin}
            onChange={(e) => setViewPin(e.target.value.replace(/\D+/g, '').slice(0, 8))}
            hint="Guests type it after opening the link. 4 to 8 digits."
            error={badPin(viewPin) ? 'A PIN is 4 to 8 digits.' : null}
          />
          <PinTools value={viewPin} onChange={setViewPin} name="gallery PIN" />
        </div>
        <div>
          <TextField
            label="PIN to download"
            inputMode="numeric"
            autoComplete="off"
            maxLength={8}
            value={downloadPin}
            onChange={(e) => setDownloadPin(e.target.value.replace(/\D+/g, '').slice(0, 8))}
            hint="Asked once, before the first download. Only matters on links that allow downloads."
            error={badPin(downloadPin) ? 'A PIN is 4 to 8 digits.' : null}
          />
          <PinTools value={downloadPin} onChange={setDownloadPin} name="download PIN" />
        </div>
        <div>
          <TextField
            label="Gallery closes on"
            type="date"
            min={tomorrow}
            value={expires}
            onChange={(e) => setExpires(e.target.value)}
            hint="After this day guests see “this gallery has expired”. You keep every photo and can pick a later day."
          />
          {expires && (
            <button type="button" className="mt-1 text-xs font-medium text-brand-700 underline" onClick={() => setExpires('')}>
              Clear the date
            </button>
          )}
        </div>
        <div>
          <p className="mb-1.5 text-sm font-medium">View only</p>
          <Switch checked={viewOnly} onChange={setViewOnly} label="View only" statusText={viewOnly ? 'On: downloads are off for every link' : 'Off: each link decides'} />
          <p className="mt-1.5 text-xs text-muted">Turns every download button off and makes photos harder to save with a right-click or long-press. It cannot stop a screenshot.</p>
        </div>
      </div>
      {save.error && <Alert className="mt-4">{save.error.message}</Alert>}
      <div className="mt-5 flex items-center gap-3">
        <Button onClick={() => save.mutate()} loading={save.isPending} disabled={!dirty || badPin(viewPin) || badPin(downloadPin)}>
          Save access settings
        </Button>
        <p className="text-xs text-muted">A PIN keeps casual visitors out of a shared link. It is not strong security: use a password link for that.</p>
      </div>
    </Card>
  )
}

function PinTools({ value, onChange, name }: { value: string; onChange: (v: string) => void; name: string }) {
  const toast = useToast()
  return (
    <div className="mt-1.5 flex flex-wrap gap-3 text-xs font-medium">
      <button type="button" className="text-brand-700 underline" onClick={() => onChange(randomPin())}>
        Make a random {name}
      </button>
      {value && (
        <>
          <button
            type="button"
            className="text-brand-700 underline"
            onClick={() => {
              void navigator.clipboard?.writeText(value)
              toast.show('PIN copied.', 'success')
            }}
          >
            Copy
          </button>
          <button type="button" className="text-muted underline" onClick={() => onChange('')}>
            Remove
          </button>
        </>
      )}
    </div>
  )
}
