import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { watermarkPresetsApi } from '../../api/photographer'
import type { EventItem, Overlay, OverlayBody, PresetConfig, WatermarkPreset } from '../../api/types'
import { Alert, Badge, Button, CheckField, ConfirmDialog, PromptDialog, useToast } from '../../components/ui'

const selectCls = 'select-control h-9 rounded-lg border border-line-strong bg-surface pl-3 pr-9 text-sm'

/** What a preset stores, taken from the overlay form. A sponsor's logo belongs to one event, so it is left out. */
export function presetFrom(b: OverlayBody, text: string | null): PresetConfig {
  return {
    text,
    text_position: b.text_position,
    text_opacity: b.text_opacity,
    logo_source: b.logo_source === 'workspace' ? 'workspace' : 'none',
    logo_position: b.logo_position,
    logo_opacity: b.logo_opacity,
    logo_scale: b.logo_scale,
    padding: b.padding,
  }
}

function usePresets(orgId: string) {
  return useQuery({ queryKey: ['watermark-presets', orgId], queryFn: () => watermarkPresetsApi.list(orgId) })
}

/** After a preset was applied: the event's overlay, watermark text and lists all changed. */
function useAppliedRefresh(eventId: string) {
  const qc = useQueryClient()
  return (o: Overlay) => {
    qc.setQueryData(['overlay', eventId], o)
    void qc.invalidateQueries({ queryKey: ['event', eventId] })
    void qc.invalidateQueries({ queryKey: ['events'] })
  }
}

type BarProps = {
  event: EventItem
  /** the overlay form as it is now (saved as a preset when asked) */
  form: OverlayBody
  /** the form has changes that are not saved: applying a preset would replace them */
  dirty: boolean
  onApplied: (o: Overlay) => void
}

/** Presets in the overlay editor: apply one, keep the current setup as one, rename, delete, set the default. */
export function PresetsBar({ event, form, dirty, onApplied }: BarProps) {
  const orgId = event.org_id
  const qc = useQueryClient()
  const toast = useToast()
  const refreshEvent = useAppliedRefresh(event.id)
  const q = usePresets(orgId)
  const [chosen, setChosen] = useState('')
  const [saving, setSaving] = useState(false)
  const [withText, setWithText] = useState(false)
  const [renaming, setRenaming] = useState<WatermarkPreset | null>(null)
  const [deleting, setDeleting] = useState<WatermarkPreset | null>(null)
  const [confirmApply, setConfirmApply] = useState(false)
  const refresh = () => qc.invalidateQueries({ queryKey: ['watermark-presets', orgId] })
  const list = q.data ?? []

  const apply = useMutation({
    mutationFn: () => watermarkPresetsApi.apply(event.id, chosen),
    onSuccess: (o) => {
      setConfirmApply(false)
      refreshEvent(o)
      onApplied(o)
      toast.show('Preset applied. Guests see it on their next photo.', 'success')
    },
    onError: () => setConfirmApply(false),
  })
  const create = useMutation({
    mutationFn: (name: string) => watermarkPresetsApi.create(orgId, name, presetFrom(form, withText ? event.watermark_text : null)),
    onSuccess: (p) => {
      setSaving(false)
      setChosen(p.id)
      void refresh()
      toast.show(`Saved “${p.name}” as a preset.`, 'success')
    },
  })
  const rename = useMutation({
    mutationFn: (name: string) => watermarkPresetsApi.update(orgId, renaming!.id, { name }),
    onSuccess: () => {
      setRenaming(null)
      void refresh()
    },
  })
  const setDefault = useMutation({
    mutationFn: (p: WatermarkPreset) => watermarkPresetsApi.update(orgId, p.id, { is_default: !p.is_default }),
    onSuccess: (p) => {
      void refresh()
      toast.show(p.is_default ? `“${p.name}” will be applied to every new event.` : 'New events start without a preset.', 'success')
    },
  })
  const remove = useMutation({
    mutationFn: () => watermarkPresetsApi.remove(orgId, deleting!.id),
    onSuccess: () => {
      if (chosen === deleting?.id) setChosen('')
      setDeleting(null)
      void refresh()
      toast.show('Preset deleted. Events that used it keep their stamp.', 'success')
    },
    onError: () => setDeleting(null),
  })
  const error = apply.error ?? setDefault.error ?? remove.error

  return (
    <section aria-label="Watermark presets" className="mb-5 space-y-3 rounded-xl border border-line bg-paper/50 p-4">
      <div>
        <h3 className="font-medium">Presets</h3>
        <p className="text-xs text-muted">Save a setup once and use it on any event. A preset is copied into the event, so changing it later does not change galleries that already used it.</p>
      </div>
      {error && <Alert>{error.message}</Alert>}
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Choose a preset" className={`${selectCls} min-w-44`} value={chosen} onChange={(e) => setChosen(e.target.value)} disabled={q.isPending || list.length === 0}>
          <option value="">{q.isPending ? 'Loading…' : list.length === 0 ? 'No presets yet' : 'Choose a preset…'}</option>
          {list.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
              {p.is_default ? ' (default)' : ''}
            </option>
          ))}
        </select>
        <Button size="sm" disabled={!chosen || apply.isPending} loading={apply.isPending} onClick={() => (dirty ? setConfirmApply(true) : apply.mutate())}>
          Apply to this event
        </Button>
        <Button size="sm" variant="secondary" onClick={() => setSaving(true)}>
          Save current setup as preset…
        </Button>
      </div>
      {list.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer font-medium">Manage presets ({list.length})</summary>
          <ul className="mt-2 divide-y divide-line">
            {list.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span className="flex min-w-0 items-center gap-2">
                  <span className="truncate">{p.name}</span>
                  {p.is_default && <Badge tone="accent">Default for new events</Badge>}
                </span>
                <span className="flex flex-wrap gap-1">
                  <Button size="sm" variant="ghost" loading={setDefault.isPending && setDefault.variables?.id === p.id} onClick={() => setDefault.mutate(p)} aria-label={`${p.is_default ? 'Stop using' : 'Use'} ${p.name} as the default for new events`}>
                    {p.is_default ? 'Remove default' : 'Make default'}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setRenaming(p)} aria-label={`Rename ${p.name}`}>
                    Rename
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setDeleting(p)} aria-label={`Delete ${p.name}`}>
                    Delete
                  </Button>
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
      <PromptDialog
        open={saving}
        title="Save as preset"
        label="Preset name"
        confirmLabel="Save preset"
        busy={create.isPending}
        error={create.error?.message}
        onSubmit={(n) => create.mutate(n)}
        onClose={() => setSaving(false)}
      />
      <PromptDialog open={renaming !== null} title="Rename preset" label="Preset name" initial={renaming?.name ?? ''} confirmLabel="Rename" busy={rename.isPending} error={rename.error?.message} onSubmit={(n) => rename.mutate(n)} onClose={() => setRenaming(null)} />
      <ConfirmDialog open={deleting !== null} title="Delete this preset?" confirmLabel="Delete preset" danger busy={remove.isPending} onConfirm={() => remove.mutate()} onClose={() => setDeleting(null)}>
        <p>“{deleting?.name}” will be removed from your workspace. Events that already used it keep their stamp.</p>
      </ConfirmDialog>
      <ConfirmDialog open={confirmApply} title="Replace your unsaved changes?" confirmLabel="Apply preset" busy={apply.isPending} onConfirm={() => apply.mutate()} onClose={() => setConfirmApply(false)}>
        <p>The form has changes that are not saved. Applying the preset saves its settings on this event and those changes are lost.</p>
      </ConfirmDialog>
      {event.watermark_text && (
        <CheckField label="Include my watermark text when I save a preset" hint={`Text: “${event.watermark_text}”. Leave this off to keep each event’s own text.`} checked={withText} onChange={(e) => setWithText(e.target.checked)} />
      )}
    </section>
  )
}

/** A short line beside the upload buttons: which stamp guests will see, and a one-click way to change it. */
export function WatermarkStep({ event }: { event: EventItem }) {
  const q = usePresets(event.org_id)
  const refreshEvent = useAppliedRefresh(event.id)
  const toast = useToast()
  const [chosen, setChosen] = useState('')
  const list = q.data ?? []
  const apply = useMutation({
    mutationFn: () => watermarkPresetsApi.apply(event.id, chosen),
    onSuccess: (o) => {
      refreshEvent(o)
      setChosen('')
      toast.show('Watermark preset applied. Guests see it on their next photo.', 'success')
    },
  })
  if (q.isPending || q.error) return null
  return (
    <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border border-line bg-surface px-3 py-1.5 text-xs text-muted" aria-label="Watermark for guests">
      <span>
        Watermark for guests: <strong className="text-ink">{event.watermark_text ? `“${event.watermark_text}”` : 'none'}</strong>
      </span>
      {list.length > 0 ? (
        <span className="flex flex-wrap items-center gap-2">
          <select aria-label="Watermark preset to apply" className="select-control h-7 rounded-lg border border-line-strong bg-surface pl-2 pr-8 text-xs" value={chosen} onChange={(e) => setChosen(e.target.value)}>
            <option value="">Change preset…</option>
            {list.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          <Button size="sm" variant="secondary" disabled={!chosen} loading={apply.isPending} onClick={() => apply.mutate()}>
            Apply
          </Button>
        </span>
      ) : (
        <Link to="../sponsors" className="font-medium text-brand-700 underline underline-offset-2">
          Create a preset
        </Link>
      )}
      {!event.watermark_text && <span className="text-[11px]">A preset that draws text needs a watermark text first (Sponsors &amp; branding).</span>}
      <span className="text-[11px]">Applied when guests view; your originals are never stamped.</span>
      {apply.error && <span role="alert" className="text-danger">{apply.error.message}</span>}
    </div>
  )
}
