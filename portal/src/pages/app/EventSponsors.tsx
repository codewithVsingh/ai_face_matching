import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useOutletContext } from 'react-router'
import { events, sponsorsApi, workspacesApi } from '../../api/photographer'
import type { EventItem, LogoPosition, Overlay, OverlayBody, Sponsor, TextPosition } from '../../api/types'
import { Alert, Badge, Button, Card, CheckField, ConfirmDialog, EmptyState, PageSpinner, Switch, TextField, useToast } from '../../components/ui'
import { can } from '../../lib/events'
import { cn } from '../../lib/format'
import { useActiveWorkspace } from '../../lib/workspace'
import { EventAddOn } from '../../features/billing/EventAddOn'
import { PresetsBar } from '../../features/overlay/WatermarkPresets'

const TEXT_POSITIONS: { id: TextPosition; label: string }[] = [
  { id: 'tiled', label: 'Repeated across the photo' },
  { id: 'band', label: 'A strip along the bottom' },
  { id: 'center', label: 'Centre' },
  { id: 'top_left', label: 'Top left' },
  { id: 'top_center', label: 'Top centre' },
  { id: 'top_right', label: 'Top right' },
  { id: 'middle_left', label: 'Middle left' },
  { id: 'middle_right', label: 'Middle right' },
  { id: 'bottom_left', label: 'Bottom left' },
  { id: 'bottom_center', label: 'Bottom centre' },
  { id: 'bottom_right', label: 'Bottom right' },
]
const LOGO_GRID: LogoPosition[][] = [
  ['top_left', 'top_center', 'top_right'],
  ['middle_left', 'center', 'middle_right'],
  ['bottom_left', 'bottom_center', 'bottom_right'],
]
const prettyPos = (p: string) => p.replace('_', ' ')
const MAX_SPONSORS = 6

/** Sponsors and branding: who is thanked on the guest gallery, and the look of the stamp over guest photos. */
export default function EventSponsors() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const list = useQuery({ queryKey: ['sponsors', event.id], queryFn: () => sponsorsApi.list(event.id) })
  return (
    <div className="space-y-5">
      {event.sponsor_strip === false && (
        <Alert tone="warn">
          <p className="mb-2">Showing sponsors on this event needs the Sponsor Strip add-on.</p>
          <EventAddOn eventId={event.id} addon="sponsor" />
        </Alert>
      )}
      <p className="max-w-2xl text-[15px] text-muted">
        Thank your sponsors on the guest gallery and put a logo or your name on the photos guests see. Originals and your own views are never stamped.
      </p>
      {list.isPending && <PageSpinner />}
      {list.error && <Alert>{list.error.message}</Alert>}
      {list.data && <SponsorList eventId={event.id} items={list.data} />}
      <OverlayEditor event={event} />
    </div>
  )
}

function SponsorList({ eventId, items }: { eventId: string; items: Sponsor[] }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [name, setName] = useState('')
  const [url, setUrl] = useState('')
  const [autoFetch, setAutoFetch] = useState(true)
  const [removing, setRemoving] = useState<Sponsor | null>(null)
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['sponsors', eventId] })
    void qc.invalidateQueries({ queryKey: ['overlay', eventId] })
    void qc.invalidateQueries({ queryKey: ['lead-config', eventId] })
  }
  const add = useMutation({
    mutationFn: async () => {
      const created = await sponsorsApi.add(eventId, { name: name.trim(), url: url.trim() || null })
      let fetched: 'ok' | 'none' | 'failed' = 'none'
      if (created.url && autoFetch) {
        try {
          await sponsorsApi.fetchLogo(eventId, created.id)
          fetched = 'ok'
        } catch {
          fetched = 'failed'
        }
      }
      return { created, fetched }
    },
    onSuccess: ({ fetched }) => {
      setName('')
      setUrl('')
      refresh()
      if (fetched === 'ok') {
        toast.show('Sponsor added and logo fetched from website!', 'success')
      } else if (fetched === 'failed') {
        toast.show('Sponsor added, but no logo could be auto-fetched. You can upload one manually.', 'info')
      } else {
        toast.show('Sponsor added. Add a logo to show it on the gallery.', 'success')
      }
    },
  })
  const remove = useMutation({
    mutationFn: (id: string) => sponsorsApi.remove(eventId, id),
    onSuccess: () => {
      setRemoving(null)
      refresh()
      toast.show('Sponsor removed.', 'success')
    },
  })
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Sponsors</h2>
      <p className="mb-3 mt-1 text-sm text-muted">Up to {MAX_SPONSORS}. A web address must start with https://. Logos can be PNG, JPEG or WebP.</p>
      {items.length === 0 ? (
        <EmptyState title="No sponsors yet">Add the first one below.</EmptyState>
      ) : (
        <ul className="divide-y divide-line">
          {items.map((s) => (
            <SponsorRow key={s.id} eventId={eventId} s={s} onChanged={refresh} onRemove={() => setRemoving(s)} />
          ))}
        </ul>
      )}
      {items.length < MAX_SPONSORS && (
        <form
          className="mt-4 space-y-2.5"
          onSubmit={(e) => {
            e.preventDefault()
            if (name.trim()) add.mutate()
          }}
        >
          <div className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
            <TextField label="Sponsor name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} required />
            <TextField label="Web address (optional)" value={url} placeholder="https://" inputMode="url" onChange={(e) => setUrl(e.target.value)} />
            <Button type="submit" loading={add.isPending} disabled={!name.trim()}>
              Add sponsor
            </Button>
          </div>
          {url.trim().startsWith('https://') && (
            <CheckField
              label="Automatically fetch logo from website or LinkedIn"
              checked={autoFetch}
              onChange={(e) => setAutoFetch(e.target.checked)}
            />
          )}
        </form>
      )}
      {add.error && <Alert className="mt-3">{add.error.message}</Alert>}
      <ConfirmDialog
        open={!!removing}
        title={`Remove ${removing?.name ?? 'this sponsor'}?`}
        confirmLabel="Remove"
        danger
        busy={remove.isPending}
        error={remove.error?.message}
        onConfirm={() => removing && remove.mutate(removing.id)}
        onClose={() => setRemoving(null)}
      >
        <p>It disappears from the gallery and from any overlay or lead card that used it.</p>
      </ConfirmDialog>
    </Card>
  )
}

function SponsorRow({ eventId, s, onChanged, onRemove }: { eventId: string; s: Sponsor; onChanged: () => void; onRemove: () => void }) {
  const toast = useToast()
  const file = useRef<HTMLInputElement>(null)
  const patch = useMutation({
    mutationFn: (b: Partial<Pick<Sponsor, 'show_in_gallery' | 'use_in_overlay'>>) => sponsorsApi.patch(eventId, s.id, b),
    onSuccess: () => {
      onChanged()
      toast.show('Sponsor updated.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const upload = useMutation({
    mutationFn: (f: File) => sponsorsApi.setLogo(eventId, s.id, f),
    onSuccess: () => {
      onChanged()
      toast.show('Logo saved.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const dropLogo = useMutation({
    mutationFn: () => sponsorsApi.removeLogo(eventId, s.id),
    onSuccess: () => {
      onChanged()
      toast.show('Logo removed.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const fetchLogo = useMutation({
    mutationFn: () => sponsorsApi.fetchLogo(eventId, s.id),
    onSuccess: () => {
      onChanged()
      toast.show('Logo fetched from website.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  return (
    <li className="flex flex-wrap items-center gap-4 py-3">
      <div className="flex size-16 shrink-0 items-center justify-center rounded-lg border border-line bg-paper">
        {s.has_logo && s.logo_url ? <img src={s.logo_url} alt={`${s.name} logo`} className="max-h-14 max-w-14 object-contain" /> : <span className="text-xs text-muted">No logo</span>}
      </div>
      <div className="min-w-0 flex-1">
        <p className="font-medium">{s.name}</p>
        {s.url && <p className="truncate text-sm text-muted">{s.url}</p>}
        <div className="mt-1 flex flex-wrap gap-x-5 gap-y-1">
          <CheckField label="Show on the gallery" checked={s.show_in_gallery} disabled={patch.isPending} onChange={(e) => patch.mutate({ show_in_gallery: e.target.checked })} />
          <CheckField label="Use its logo on photos" checked={s.use_in_overlay} disabled={patch.isPending || !s.has_logo} onChange={(e) => patch.mutate({ use_in_overlay: e.target.checked })} />
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <input
          ref={file}
          type="file"
          accept="image/png,image/jpeg,image/webp"
          className="sr-only"
          aria-label={`Logo file for ${s.name}`}
          onChange={(e) => {
            const f = e.target.files?.[0]
            e.target.value = ''
            if (f) upload.mutate(f)
          }}
        />
        <Button variant="secondary" size="sm" loading={upload.isPending} onClick={() => file.current?.click()}>
          {s.has_logo ? 'Replace logo' : 'Upload logo'}
        </Button>
        {s.url && (
          <Button
            variant="secondary"
            size="sm"
            loading={fetchLogo.isPending}
            disabled={upload.isPending}
            onClick={() => fetchLogo.mutate()}
          >
            {s.has_logo ? 'Refresh from URL' : 'Fetch logo'}
          </Button>
        )}
        {s.has_logo && (
          <Button variant="ghost" size="sm" loading={dropLogo.isPending} onClick={() => dropLogo.mutate()}>
            Remove logo
          </Button>
        )}
        <Button variant="ghost" size="sm" onClick={onRemove}>
          Remove
        </Button>
      </div>
    </li>
  )
}

function OverlayEditor({ event }: { event: EventItem }) {
  const q = useQuery({ queryKey: ['overlay', event.id], queryFn: () => sponsorsApi.overlay(event.id) })
  if (q.isPending) return <PageSpinner />
  if (q.error || !q.data) return <Alert>{q.error?.message ?? 'Could not load the overlay.'}</Alert>
  return <OverlayForm key={event.id} event={event} saved={q.data} />
}

const bodyOf = (o: Overlay): OverlayBody => ({
  text_position: o.text_position,
  text_opacity: o.text_opacity,
  logo_source: o.logo_source,
  sponsor_id: o.sponsor_id,
  logo_position: o.logo_position,
  logo_opacity: o.logo_opacity,
  logo_scale: o.logo_scale,
  padding: o.padding,
})

function OverlayForm({ event, saved }: { event: EventItem; saved: Overlay }) {
  const eventId = event.id
  const watermarkText = event.watermark_text
  const qc = useQueryClient()
  const toast = useToast()
  const { active, can: canWorkspace } = useActiveWorkspace()
  const canEditWm = can(event, 'event.edit') || can(event, 'settings.manage')
  const canUploadStudioLogo = canWorkspace('workspace.manage')
  const studioLogoInput = useRef<HTMLInputElement>(null)

  const [wmText, setWmText] = useState(watermarkText ?? '')
  const [lastWmText, setLastWmText] = useState(watermarkText ?? '')
  const wmSave = useMutation({
    mutationFn: (value: string | null) => events.patch(eventId, { watermark_text: value }),
    onSuccess: (ev) => {
      qc.setQueryData(['event', eventId], ev)
      qc.invalidateQueries({ queryKey: ['events'] })
      qc.invalidateQueries({ queryKey: ['overlay', eventId] })
      setWmText(ev.watermark_text ?? '')
      if (ev.watermark_text) setLastWmText(ev.watermark_text)
      toast.show(ev.watermark_text ? 'Watermark saved.' : 'Watermark turned off.', 'success')
    },
  })
  const wmOn = Boolean(watermarkText)
  const wmDirty = wmText.trim() !== (watermarkText ?? '')
  const fallbackWm = (active?.org_name ?? '').replace(/[^\x20-\xFF]/g, '').trim().slice(0, 60) || '© Studio'
  const handleWmToggle = () => {
    if (wmOn) {
      if (wmText.trim()) setLastWmText(wmText.trim())
      else if (watermarkText) setLastWmText(watermarkText)
      wmSave.mutate(null)
    } else {
      const next = wmText.trim() || lastWmText.trim() || fallbackWm
      setWmText(next)
      wmSave.mutate(next)
    }
  }

  const [b, setB] = useState<OverlayBody>(() => bodyOf(saved))
  const [logoRev, setLogoRev] = useState(0)
  const dirty = JSON.stringify(b) !== JSON.stringify(bodyOf(saved))
  const [preview, setPreview] = useState<string | null>(null)
  const [previewError, setPreviewError] = useState(false)
  const set = (patch: Partial<OverlayBody>) => setB((x) => ({ ...x, ...patch }))

  const uploadStudioLogo = useMutation({
    mutationFn: async (f: File) => {
      const ws = await workspacesApi.uploadLogo(event.org_id, f)
      const nextBody: OverlayBody = { ...b, logo_source: 'workspace', sponsor_id: null }
      const updated = await sponsorsApi.saveOverlay(eventId, nextBody)
      return { ws, updated }
    },
    onSuccess: ({ ws, updated }) => {
      qc.setQueryData(['workspace', ws.id], ws)
      qc.setQueryData(['overlay', eventId], updated)
      qc.invalidateQueries({ queryKey: ['workspace-profile'] })
      qc.invalidateQueries({ queryKey: ['me'] })
      setB(bodyOf(updated))
      setLogoRev((n) => n + 1)
      toast.show('Studio logo uploaded and applied to overlay.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })

  // a preview of the settings on a sample picture, refreshed shortly after the last change; nothing is saved
  useEffect(() => {
    let live = true
    let url: string | null = null
    const t = window.setTimeout(() => {
      sponsorsApi
        .previewOverlay(eventId, b)
        .then((blob) => {
          if (!live) return
          url = URL.createObjectURL(blob)
          setPreview(url)
          setPreviewError(false)
        })
        .catch(() => live && setPreviewError(true))
    }, 350)
    return () => {
      live = false
      window.clearTimeout(t)
      if (url) URL.revokeObjectURL(url)
    }
  }, [eventId, b, watermarkText, saved.workspace_logo])
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])
  const save = useMutation({
    mutationFn: () => sponsorsApi.saveOverlay(eventId, b),
    onSuccess: (o) => {
      qc.setQueryData(['overlay', eventId], o)
      toast.show('Overlay saved. Guests see it on their next photo.', 'success')
    },
  })
  const logoChoices = [
    { id: 'none', label: 'No logo' },
    ...(saved.workspace_logo ? [{ id: 'workspace', label: 'My workspace logo' }] : []),
    ...saved.sponsors_with_logo.map((s) => ({ id: `sponsor:${s.id}`, label: s.name })),
  ]
  const choice = b.logo_source === 'sponsor' && b.sponsor_id ? `sponsor:${b.sponsor_id}` : b.logo_source
  const hasLogo = b.logo_source !== 'none'
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Watermark &amp; photo overlay</h2>
      <p className="mb-4 mt-1 text-sm text-muted">
        What guests see stamped on previews and web ZIP downloads—you can enable text, a logo, or both together. Original-quality downloads and your own views stay clean.
      </p>
      <PresetsBar
        event={event}
        form={b}
        dirty={dirty}
        onApplied={(o) => {
          setB(bodyOf(o))
          setWmText(o.watermark_text ?? '')
          if (o.watermark_text) setLastWmText(o.watermark_text)
        }}
      />
      <div className="grid gap-6 lg:grid-cols-[1fr_1fr]">
        <div className="space-y-5">
          <fieldset className="space-y-3 rounded-xl border border-line bg-paper/50 p-4">
            <div className="flex items-center justify-between gap-3">
              <legend className="font-medium">Watermark text</legend>
              {canEditWm ? (
                <Switch
                  checked={wmOn}
                  disabled={wmSave.isPending}
                  label="Toggle watermark text"
                  statusText={wmOn ? 'On' : 'Off'}
                  onChange={handleWmToggle}
                />
              ) : (
                <Badge tone={wmOn ? 'accent' : 'neutral'}>{wmOn ? 'On' : 'Off'}</Badge>
              )}
            </div>
            {canEditWm && (
              <div className="flex flex-wrap items-end gap-2">
                <TextField
                  className="min-w-44 flex-1"
                  label="Text"
                  value={wmText}
                  onChange={(e) => setWmText(e.target.value)}
                  maxLength={60}
                  placeholder="© Studio Rao 2026"
                  error={wmSave.error?.message}
                />
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  loading={wmSave.isPending}
                  disabled={!wmDirty}
                  onClick={() => wmSave.mutate(wmText.trim() || null)}
                >
                  Save text
                </Button>
              </div>
            )}
            <label className="block text-sm">
              <span className="mb-1 block font-medium">Where the text goes</span>
              <select className="select-control w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={b.text_position} onChange={(e) => set({ text_position: e.target.value as TextPosition })}>
                {TEXT_POSITIONS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </label>
            <div>
              <p className="mb-1 text-sm font-medium" id="text-pos">
                Pick a spot
              </p>
              <div role="radiogroup" aria-labelledby="text-pos" className="grid w-40 grid-cols-3 gap-1">
                {LOGO_GRID.flat().map((p) => (
                  <button
                    key={p}
                    type="button"
                    role="radio"
                    aria-checked={b.text_position === p}
                    aria-label={`Text ${prettyPos(p)}`}
                    onClick={() => set({ text_position: p as TextPosition })}
                    className={cn('h-9 rounded border', b.text_position === p ? 'border-brand-600 bg-brand-100' : 'border-line bg-paper')}
                  />
                ))}
              </div>
            </div>
            <Slider label="Text strength" value={b.text_opacity} min={10} max={100} unit="%" onChange={(v) => set({ text_opacity: v })} />
            {((b.text_position !== 'tiled' && b.text_position !== 'band') || hasLogo) && (
              <>
                <CheckField label="Automatic distance from the edge" checked={b.padding === null} onChange={(e) => set({ padding: e.target.checked ? null : 3 })} />
                {b.padding !== null && <Slider label="Distance from the edge" value={b.padding} min={0} max={15} unit="% of the shorter side" onChange={(v) => set({ padding: v })} />}
              </>
            )}
          </fieldset>
          <fieldset className="space-y-3 rounded-xl border border-line bg-paper/50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <legend className="font-medium">Logo</legend>
              {canUploadStudioLogo && (
                <>
                  <input
                    ref={studioLogoInput}
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    className="sr-only"
                    aria-label="Upload studio logo"
                    onChange={(e) => {
                      const f = e.target.files?.[0]
                      e.target.value = ''
                      if (f) uploadStudioLogo.mutate(f)
                    }}
                  />
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    loading={uploadStudioLogo.isPending}
                    onClick={() => studioLogoInput.current?.click()}
                  >
                    {saved.workspace_logo ? 'Replace studio logo' : 'Upload studio logo'}
                  </Button>
                </>
              )}
            </div>
            {uploadStudioLogo.error && <Alert>{uploadStudioLogo.error.message}</Alert>}
            {saved.workspace_logo && (
              <div className="flex items-center gap-3 rounded-lg border border-line bg-surface px-3 py-2">
                <img
                  src={`/api/workspaces/${event.org_id}/logo?v=${logoRev}`}
                  alt="Studio logo"
                  className="size-9 rounded border border-line bg-paper object-contain"
                />
                <span className="text-xs font-medium text-ink">Studio logo ready</span>
              </div>
            )}
            <label className="block text-sm">
              <span className="mb-1 block font-medium">Which logo</span>
              <select
                className="select-control w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9"
                value={choice}
                onChange={(e) => {
                  const v = e.target.value
                  if (v.startsWith('sponsor:')) set({ logo_source: 'sponsor', sponsor_id: v.slice(8) })
                  else set({ logo_source: v as 'none' | 'workspace', sponsor_id: null })
                }}
              >
                {logoChoices.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.label}
                  </option>
                ))}
              </select>
            </label>
            {hasLogo && (
              <>
                <div>
                  <p className="mb-1 text-sm font-medium" id="logo-pos">
                    Where the logo goes
                  </p>
                  <div role="radiogroup" aria-labelledby="logo-pos" className="grid w-40 grid-cols-3 gap-1">
                    {LOGO_GRID.flat().map((p) => (
                      <button
                        key={p}
                        type="button"
                        role="radio"
                        aria-checked={b.logo_position === p}
                        aria-label={prettyPos(p)}
                        onClick={() => set({ logo_position: p })}
                        className={cn('h-9 rounded border', b.logo_position === p ? 'border-brand-600 bg-brand-100' : 'border-line bg-paper')}
                      />
                    ))}
                  </div>
                </div>
                <Slider label="Logo strength" value={b.logo_opacity} min={10} max={100} unit="%" onChange={(v) => set({ logo_opacity: v })} />
                <Slider label="Logo size" value={b.logo_scale} min={8} max={40} unit="% of the width" onChange={(v) => set({ logo_scale: v })} />
              </>
            )}
            <p className="text-xs text-muted">
              {canUploadStudioLogo ? (
                <>
                  Use <strong>Upload studio logo</strong> above for your workspace logo (also editable in{' '}
                  <Link to="/app/brand" className="text-brand-700 underline">
                    Brand
                  </Link>
                  ), or add a sponsor above and click <strong>Upload logo</strong> to stamp a sponsor’s logo alongside text.
                </>
              ) : (
                'Add a sponsor above and click Upload logo to stamp a sponsor’s logo, or ask a studio owner/admin to upload a workspace logo in Brand.'
              )}
            </p>
          </fieldset>
          {save.error && <Alert>{save.error.message}</Alert>}
          <div className="flex gap-2">
            <Button loading={save.isPending} disabled={!dirty} onClick={() => save.mutate()}>
              Save overlay
            </Button>
            <Button variant="ghost" disabled={!dirty} onClick={() => setB(bodyOf(saved))}>
              Undo changes
            </Button>
            {dirty && <Badge tone="warn">Not saved</Badge>}
          </div>
        </div>
        <div>
          <p className="mb-2 text-sm font-medium">Preview on a sample picture</p>
          <div className="overflow-hidden rounded-xl border border-line bg-paper">
            {preview ? <img src={preview} alt="Sample picture with the overlay as guests will see it" className="h-auto w-full" /> : <div className="grid aspect-[3/2] place-items-center text-sm text-muted">{previewError ? 'The preview is not available.' : 'Making the preview…'}</div>}
          </div>
          <p className="mt-2 text-xs text-muted">A made-up picture, not one of your photos. Nothing is saved until you press Save.</p>
        </div>
      </div>
    </Card>
  )
}

function Slider({ label, value, min, max, unit, onChange }: { label: string; value: number; min: number; max: number; unit: string; onChange: (v: number) => void }) {
  return (
    <label className="block text-sm">
      <span className="mb-1 flex justify-between font-medium">
        {label}
        <span className="font-normal text-muted tabular-nums">
          {value} {unit}
        </span>
      </span>
      <input type="range" className="w-full" min={min} max={max} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  )
}
