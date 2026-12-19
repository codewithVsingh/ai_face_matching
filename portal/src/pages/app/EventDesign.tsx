import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { useOutletContext } from 'react-router'
import { designApi, guestPreview } from '../../api/photographer'
import type { BodyFontId, DesignConfig, DesignState, EventItem, HeadingFontId, ModeId, PhotoGap, PhotoSize, ThemeId } from '../../api/types'
import { Alert, Badge, Button, Card, CheckField, ConfirmDialog, ErrorState, PageSpinner, TextAreaField, TextField, useToast } from '../../components/ui'
import { CoverFramingBox } from '../../features/gallery/CoverFramingBox'
import { CoverPickerDialog } from '../../features/gallery/CoverPickerDialog'
import { DEVICES, GalleryPreview, ScaledFrame } from '../../features/gallery/GalleryPreview'
import type { Device } from '../../features/gallery/GalleryPreview'
import { TemplatesCard } from '../../features/gallery/TemplatesCard'
import { BODY_CHOICES, HEADING_CHOICES } from '../../features/gallery/fonts'
import {
  ACCENT_PRESETS,
  BODY_LABEL,
  COVER_LAYOUTS,
  DEFAULT_LOOK,
  HEADING_LABEL,
  MODES,
  PHOTO_GAPS,
  PHOTO_LAYOUTS,
  PHOTO_SIZES,
  THEMES,
  resolveMode,
  themeById,
} from '../../features/gallery/themes'
import { cn } from '../../lib/format'
import { useUnsavedGuard } from '../../lib/unsavedGuard'
import { useActiveWorkspace, useWorkspaceProfile } from '../../lib/workspace'
import { useAssets, useCollections } from './queries'

const DEFAULT_DESIGN: DesignConfig = { ...DEFAULT_LOOK, v: 1, cover_asset_id: null }
const selectCls = 'select-control h-10 w-full rounded-lg border border-line-strong bg-surface pl-3 pr-9 text-sm'
const STATUS: Record<DesignState['status'], { label: string; tone: 'neutral' | 'good' | 'warn'; note: string }> = {
  never_published: { label: 'Not published yet', tone: 'neutral', note: 'Guests see the classic look until you publish a design.' },
  published: { label: 'Published', tone: 'good', note: 'Guests see this design.' },
  draft: { label: 'Draft with unpublished changes', tone: 'warn', note: 'Guests still see the published design (or the classic look). Publish to change what they see.' },
}

type Choice<T extends string> = { id: T; label: string; blurb?: string; swatch?: string[] }

/** A row of big radio cards: one choice of a few, each with a short explanation. */
function Choices<T extends string>({ legend, value, options, onChange, cols = 'sm:grid-cols-2' }: { legend: string; value: T; options: Choice<T>[]; onChange: (v: T) => void; cols?: string }) {
  return (
    <fieldset>
      <legend className="mb-2 text-sm font-medium">{legend}</legend>
      <div className={cn('grid gap-2', cols)}>
        {options.map((o) => (
          <label key={o.id} className="flex cursor-pointer items-start gap-3 rounded-lg border border-line p-3 has-[:checked]:border-brand-600 has-[:checked]:bg-brand-50 has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-brand-600">
            <input type="radio" className="sr-only" name={legend} checked={value === o.id} onChange={() => onChange(o.id)} />
            {o.swatch && (
              <span aria-hidden="true" className="mt-0.5 flex shrink-0 overflow-hidden rounded border border-line-strong">
                {o.swatch.map((c) => (
                  <span key={c} className="block h-6 w-3.5" style={{ background: c }} />
                ))}
              </span>
            )}
            <span>
              <span className="block text-sm font-medium">{o.label}</span>
              {o.blurb && <span className="block text-xs text-muted">{o.blurb}</span>}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">{title}</h2>
      <div className="mt-3 space-y-4">{children}</div>
    </Card>
  )
}

const same = (a: DesignConfig, b: DesignConfig) => JSON.stringify(a) === JSON.stringify(b)

/** The gallery design: choose a look, see it on three screen sizes, save a draft, publish when ready. */
export default function EventDesign() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const { active } = useActiveWorkspace()
  const profile = useWorkspaceProfile()
  const state = useQuery({ queryKey: ['design', event.id], queryFn: () => designApi.get(event.id) })
  const collections = useCollections(event.id)
  const photos = useAssets(event.id, { status: 'ready' }, {})
  const [form, setForm] = useState<DesignConfig>(DEFAULT_DESIGN)
  const [device, setDevice] = useState<Device>('desktop')
  const [confirm, setConfirm] = useState<null | 'publish' | 'discard' | 'restore'>(null)
  const [pickerOpen, setPickerOpen] = useState(false)

  // load what the server has; reload after every save, publish, discard or restore
  const data = state.data
  const syncKey = data ? `${data.status}|${data.version}|${data.draft_updated_at}` : ''
  useEffect(() => {
    if (data) setForm(data.working)
  }, [syncKey]) // eslint-disable-line react-hooks/exhaustive-deps
  const dirty = !!data && !same(form, data.working)

  // an unsaved design is lost on reload: say so
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const leaveGuard = useUnsavedGuard(dirty)

  const set = <K extends keyof DesignConfig>(k: K, v: DesignConfig[K]) => setForm((f) => ({ ...f, [k]: v }))
  const done = (next: DesignState, message: string) => {
    qc.setQueryData(['design', event.id], next)
    qc.invalidateQueries({ queryKey: ['design', event.id] })
    toast.show(message, 'success')
  }
  const save = useMutation({ mutationFn: () => designApi.saveDraft(event.id, form), onSuccess: (s) => done(s, 'Draft saved. Guests still see the published design.') })
  const publish = useMutation({
    mutationFn: async () => {
      if (dirty) await designApi.saveDraft(event.id, form)
      return designApi.publish(event.id)
    },
    onSuccess: (s) => {
      setConfirm(null)
      done(s, 'Published. Guests now see this design.')
    },
    onError: () => setConfirm(null),
  })
  const discard = useMutation({
    mutationFn: () => designApi.discard(event.id),
    onSuccess: (s) => {
      setConfirm(null)
      done(s, 'Draft discarded.')
    },
  })
  const restore = useMutation({
    mutationFn: () => designApi.restorePrevious(event.id),
    onSuccess: (s) => {
      setConfirm(null)
      done(s, 'The earlier version is live again.')
    },
  })
  const openDraft = useMutation({
    mutationFn: async () => {
      const w = window.open('', '_blank') // inside the click, so the browser does not block it
      try {
        if (dirty) await designApi.saveDraft(event.id, form) // the preview shows what is SAVED
        const r = await guestPreview.start(event.id, { design: 'draft' })
        qc.invalidateQueries({ queryKey: ['design', event.id] })
        if (w) w.location.href = r.path
        else window.location.assign(r.path)
      } catch (e) {
        w?.close()
        throw e
      }
    },
  })

  const items = useMemo(() => photos.data?.pages.flatMap((p) => p.items).filter((a) => a.status === 'ready' && !a.deleted) ?? [], [photos.data])
  const sample = items.slice(0, 15).map((a) => ({ id: a.id, thumb_url: a.thumb_url, width: a.width, height: a.height }))
  const coverPhoto = form.cover_asset_id ? items.find((a) => a.id === form.cover_asset_id) : undefined
  const cover =
    coverPhoto?.preview_url ??
    (form.cover_asset_id
      ? `/api/assets/${form.cover_asset_id}/preview`
      : event.cover_asset_id
        ? `/api/assets/${event.cover_asset_id}/preview`
        : (event.cover_url ?? items[0]?.preview_url ?? null))
  const pickCoverAsset = (id: string | null) =>
    setForm((f) => ({
      ...f,
      cover_asset_id: id,
      cover_x: f.cover_asset_id === id ? f.cover_x : 50,
      cover_y: f.cover_asset_id === id ? f.cover_y : 50,
    }))
  const quickChoices = items.slice(0, 11)
  const customOutsideQuick = !!form.cover_asset_id && !quickChoices.some((a) => a.id === form.cover_asset_id)
  const sets = collections.data ?? []
  const featured = form.featured_collection_ids
    .map((id) => sets.find((c) => c.id === id))
    .filter((c): c is NonNullable<typeof c> => !!c)
    .map((c) => ({ id: c.id, title: c.title, photo_count: c.visible_count, cover_url: c.cover_url }))
  const brand = profile.data?.brand_color ?? null

  if (state.isPending) return <PageSpinner label="Loading the design" />
  if (state.error || !data) return <ErrorState message={state.error?.message} onRetry={() => state.refetch()} />
  const st = STATUS[data.status]
  const theme = themeById(form.theme)
  const busy = save.isPending || publish.isPending || discard.isPending || restore.isPending || openDraft.isPending
  const frame = DEVICES.find((d) => d.id === device)!
  const addable = sets.filter((c) => !form.featured_collection_ids.includes(c.id))
  const move = (i: number, d: -1 | 1) => {
    const ids = [...form.featured_collection_ids]
    const j = i + d
    if (j < 0 || j >= ids.length) return
    ;[ids[i], ids[j]] = [ids[j]!, ids[i]!]
    set('featured_collection_ids', ids)
  }
  const error = save.error ?? publish.error ?? discard.error ?? restore.error ?? openDraft.error

  return (
    <div className="space-y-5">
      {leaveGuard}
      <div className="flex flex-wrap items-center gap-3">
        <Badge tone={st.tone}>{st.label}</Badge>
        {dirty && <Badge tone="warn">Unsaved changes</Badge>}
        <p className="text-sm text-muted">{st.note}</p>
      </div>
      <p className="max-w-3xl text-[15px] text-muted">
        Changes you make here are a <strong>draft</strong>: guests keep seeing the published design until you publish. Who can open the gallery (links, private collections, hidden photos) is not part of the design and takes effect immediately.
      </p>
      {error && <Alert>{error.message}</Alert>}

      <div className="grid gap-5 2xl:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
        <div className="space-y-4">
          <TemplatesCard eventId={event.id} orgId={event.org_id} form={form} dirty={dirty} onApplied={(s) => done(s, 'Template applied to the draft. Publish when you are happy with it.')} />
          <Section title="Theme">
            <Choices<ThemeId>
              legend="Theme"
              value={form.theme}
              onChange={(v) => set('theme', v)}
              cols="grid-cols-1"
              options={THEMES.map((t) => ({ id: t.id, label: t.label, blurb: t.blurb, swatch: [t.light.paper, t.light.ink, t.light.accent] }))}
            />
          </Section>

          <Section title="Cover">
            <Choices legend="Cover layout" value={form.cover_layout} onChange={(v) => set('cover_layout', v)} options={COVER_LAYOUTS} />
            <div>
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-medium">Cover photo</p>
                <Button size="sm" variant="secondary" onClick={() => setPickerOpen(true)}>
                  Choose from album…
                </Button>
              </div>
              <div role="radiogroup" aria-label="Cover photo" className="grid grid-cols-4 gap-1.5">
                <button type="button" role="radio" aria-checked={form.cover_asset_id === null} onClick={() => pickCoverAsset(null)} className={cn('grid aspect-square place-items-center rounded-lg border p-1 text-center text-xs', form.cover_asset_id === null ? 'border-brand-600 bg-brand-50' : 'border-line')}>
                  Automatic
                </button>
                {customOutsideQuick && form.cover_asset_id && (
                  <button type="button" role="radio" aria-checked={true} aria-label="Selected cover photo" onClick={() => setPickerOpen(true)} className="aspect-square overflow-hidden rounded-lg border-2 border-brand-600">
                    <img src={`/api/assets/${form.cover_asset_id}/thumb`} alt="" className="size-full object-cover" />
                  </button>
                )}
                {(customOutsideQuick ? quickChoices.slice(0, 10) : quickChoices).map((a, i) => (
                  <button key={a.id} type="button" role="radio" aria-checked={form.cover_asset_id === a.id} aria-label={`Use photo ${i + 1} as the cover`} onClick={() => pickCoverAsset(a.id)} className={cn('aspect-square overflow-hidden rounded-lg border-2', form.cover_asset_id === a.id ? 'border-brand-600' : 'border-transparent')}>
                    <img src={a.thumb_url} alt="" className="size-full object-cover" />
                  </button>
                ))}
              </div>
              <p className="mt-1 text-xs text-muted">Automatic uses the event cover, else the first highlight, else the first photo a guest can see.</p>
            </div>
            <CoverFramingBox
              src={cover}
              layout={form.cover_layout}
              x={form.cover_x ?? 50}
              y={form.cover_y ?? 50}
              onChange={(cx, cy) => setForm((f) => ({ ...f, cover_x: cx, cover_y: cy }))}
              titlePreview={form.headline ?? event.name}
            />
            <TextField label="Headline" value={form.headline ?? ''} maxLength={120} placeholder={event.name} hint="Replaces the event name at the top. Plain text." onChange={(e) => set('headline', e.target.value || null)} />
            <TextAreaField label="Description" value={form.description ?? ''} maxLength={1500} rows={4} hint="Shown under the cover. Leave empty to use the event’s own description." onChange={(e) => set('description', e.target.value || null)} />
          </Section>

          <Section title="Typography and colour">
            <label className="block text-sm font-medium">
              Headings
              <select className={`${selectCls} mt-1`} value={form.heading_font} onChange={(e) => set('heading_font', e.target.value as HeadingFontId)}>
                {HEADING_CHOICES.map((f) => (
                  <option key={f} value={f}>
                    {f === 'theme' ? `Theme default (${theme.heading ? HEADING_LABEL[theme.heading] : 'classic serif'})` : HEADING_LABEL[f]}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-sm font-medium">
              Text
              <select className={`${selectCls} mt-1`} value={form.body_font} onChange={(e) => set('body_font', e.target.value as BodyFontId)}>
                {BODY_CHOICES.map((f) => (
                  <option key={f} value={f}>
                    {f === 'theme' ? 'Theme default (sans-serif)' : BODY_LABEL[f]}
                  </option>
                ))}
              </select>
            </label>
            <Choices<ModeId> legend="Light or dark" value={form.mode} onChange={(v) => set('mode', v)} cols="grid-cols-3" options={MODES.map((m) => ({ id: m.id, label: m.id === 'theme' ? `Theme (${themeById(form.theme).defaultMode})` : m.label }))} />
            <div>
              <p className="mb-1 text-sm font-medium">Accent colour</p>
              <div className="flex flex-wrap items-center gap-2">
                <input type="color" aria-label="Accent colour" value={form.accent ?? theme[resolveMode(form)].accent} onChange={(e) => set('accent', e.target.value)} className="h-10 w-14 rounded border border-line-strong bg-surface" />
                <span className="text-sm tabular-nums">{form.accent ?? 'automatic'}</span>
                <Button size="sm" variant="ghost" disabled={form.accent === null} onClick={() => set('accent', null)}>
                  Use automatic
                </Button>
              </div>
              <div role="group" aria-label="Ready-made accent colours" className="mt-2 flex flex-wrap items-center gap-2">
                {ACCENT_PRESETS.map((a) => (
                  <button key={a.id} type="button" aria-label={`Use ${a.label} as the accent colour`} aria-pressed={form.accent === a.color} onClick={() => set('accent', a.color)} className={cn('size-7 rounded-full border-2', form.accent === a.color ? 'border-ink' : 'border-line-strong')} style={{ background: a.color }} />
                ))}
              </div>
              <p className="mt-1 text-xs text-muted">
                Automatic = {brand ? `your workspace brand colour (${brand})` : 'the theme’s own accent'}. Colours that would make button text hard to read are darkened for you.
              </p>
            </div>
          </Section>

          <Section title="Photos">
            <Choices legend="Photo layout" value={form.photo_layout} onChange={(v) => set('photo_layout', v)} cols="grid-cols-1" options={PHOTO_LAYOUTS} />
            <Choices<PhotoSize> legend="Photo size" value={form.photo_size} onChange={(v) => set('photo_size', v)} cols="sm:grid-cols-3" options={PHOTO_SIZES} />
            <Choices<PhotoGap> legend="Space between photos" value={form.photo_gap} onChange={(v) => set('photo_gap', v)} cols="sm:grid-cols-3" options={PHOTO_GAPS} />
            <CheckField label="Let guests switch layout" hint="Shows the grid / masonry / editorial buttons on album pages." checked={form.allow_layout_switch} onChange={(e) => set('allow_layout_switch', e.target.checked)} />
            <CheckField label="Show the event date" checked={form.show_date} onChange={(e) => set('show_date', e.target.checked)} />
            <CheckField label="Show the location" checked={form.show_location} onChange={(e) => set('show_location', e.target.checked)} />
            <CheckField label="Slideshow in the full-screen viewer" checked={form.slideshow} onChange={(e) => set('slideshow', e.target.checked)} />
            {form.slideshow && (
              <label className="block text-sm font-medium">
                Seconds per photo
                <select className={`${selectCls} mt-1 max-w-32`} value={form.slideshow_seconds} onChange={(e) => set('slideshow_seconds', Number(e.target.value))}>
                  {[3, 4, 5, 6, 7, 8, 9, 10].map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <CheckField
              label="Show the Share button"
              hint="Hides the share button in the viewer. It does not stop anyone taking a screenshot or saving a photo you allow them to download: only the download setting of each link controls saving."
              checked={form.allow_sharing}
              onChange={(e) => set('allow_sharing', e.target.checked)}
            />
          </Section>

          <Section title="Featured collections">
            {sets.length === 0 ? (
              <p className="text-sm text-muted">Create collections first (Collections tab), then feature up to six of them on the gallery home.</p>
            ) : (
              <>
                <ol className="space-y-1.5" aria-label="Featured collections, in order">
                  {form.featured_collection_ids.map((id, i) => {
                    const c = sets.find((x) => x.id === id)
                    return (
                      <li key={id} className="flex items-center gap-2 rounded-lg border border-line px-3 py-2 text-sm">
                        <span className="min-w-0 flex-1 truncate">
                          {c?.title ?? 'Removed collection'}
                          {c?.private && <span className="ml-2 text-xs text-muted">private: only on its own link</span>}
                        </span>
                        <Button size="sm" variant="ghost" aria-label={`Move ${c?.title ?? 'collection'} up`} disabled={i === 0} onClick={() => move(i, -1)}>
                          ↑
                        </Button>
                        <Button size="sm" variant="ghost" aria-label={`Move ${c?.title ?? 'collection'} down`} disabled={i === form.featured_collection_ids.length - 1} onClick={() => move(i, 1)}>
                          ↓
                        </Button>
                        <Button size="sm" variant="ghost" aria-label={`Stop featuring ${c?.title ?? 'collection'}`} onClick={() => set('featured_collection_ids', form.featured_collection_ids.filter((x) => x !== id))}>
                          Remove
                        </Button>
                      </li>
                    )
                  })}
                </ol>
                {form.featured_collection_ids.length < 6 && addable.length > 0 && (
                  <label className="block text-sm font-medium">
                    Feature a collection
                    <select className={`${selectCls} mt-1`} value="" onChange={(e) => e.target.value && set('featured_collection_ids', [...form.featured_collection_ids, e.target.value])}>
                      <option value="">Choose…</option>
                      {addable.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.title}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <p className="text-xs text-muted">Guests only see the featured collections their link can open. A private collection is never shown on a link that was not made for it.</p>
              </>
            )}
          </Section>
        </div>

        <div className="order-first min-w-0 space-y-3 2xl:order-none 2xl:sticky 2xl:top-4 2xl:self-start">
          <div role="group" aria-label="Preview size" className="flex flex-wrap items-center gap-2">
            {DEVICES.map((d) => (
              <Button key={d.id} size="sm" variant={device === d.id ? 'primary' : 'secondary'} aria-pressed={device === d.id} onClick={() => setDevice(d.id)}>
                {d.label} {d.width}
              </Button>
            ))}
            <Button size="sm" variant="ghost" onClick={() => setForm(DEFAULT_DESIGN)}>
              Reset to classic
            </Button>
          </div>
          <ScaledFrame width={frame.width} label={`${frame.label} preview of the gallery home`}>
            <GalleryPreview
              look={form}
              studioName={active?.org_name ?? 'Your studio'}
              brandColor={brand}
              eventName={event.name}
              eventDate={event.event_date}
              eventLocation={event.location ?? null}
              eventDescription={event.description ?? null}
              cover={cover}
              photos={sample}
              featured={featured}
            />
          </ScaledFrame>
          <p className="text-xs text-muted">The preview uses your own photos and the same layout code as the guest page. Some details (names, counts) are sample text.</p>
        </div>
      </div>

      <div className="sticky bottom-3 z-10 flex flex-wrap items-center gap-1.5 max-sm:static rounded-xl border border-line-strong bg-surface p-2 shadow-md">
        <Button size="sm" onClick={() => save.mutate()} loading={save.isPending} disabled={!dirty || busy}>
          Save draft
        </Button>
        <Button size="sm" onClick={() => setConfirm('publish')} disabled={(!dirty && !data.has_draft) || busy}>
          Publish…
        </Button>
        <Button size="sm" variant="secondary" onClick={() => openDraft.mutate()} loading={openDraft.isPending} disabled={(!dirty && !data.has_draft) || busy || event.state !== 'active'}>
          Open draft as a guest
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setConfirm('discard')} disabled={(!data.has_draft && !dirty) || busy}>
          {data.has_draft ? 'Discard draft' : 'Discard changes'}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setConfirm('restore')} disabled={!data.has_previous || busy}>
          Restore previous version
        </Button>
      </div>

      <ConfirmDialog
        open={confirm === 'publish'}
        title="Publish this design?"
        confirmLabel="Publish"
        busy={publish.isPending}
        error={publish.error?.message}
        onConfirm={() => publish.mutate()}
        onClose={() => setConfirm(null)}
      >
        Guests who open any link to this gallery will see this design straight away{dirty ? ' (your unsaved changes are saved first)' : ''}. You can restore the previous version afterwards.
      </ConfirmDialog>
      <ConfirmDialog
        open={confirm === 'discard'}
        title="Discard your changes?"
        confirmLabel="Discard"
        danger
        busy={discard.isPending}
        error={discard.error?.message}
        onConfirm={() => (data.has_draft ? discard.mutate() : (setForm(data.working), setConfirm(null)))}
        onClose={() => setConfirm(null)}
      >
        The design goes back to {data.published ? 'what is published' : 'the classic look'}. This cannot be undone.
      </ConfirmDialog>
      <ConfirmDialog
        open={confirm === 'restore'}
        title="Go back to the previous version?"
        confirmLabel="Restore it"
        busy={restore.isPending}
        error={restore.error?.message}
        onConfirm={() => restore.mutate()}
        onClose={() => setConfirm(null)}
      >
        The version that was live before the last publish becomes live again, straight away. Your current one is kept so you can switch back.
      </ConfirmDialog>
      <CoverPickerDialog
        open={pickerOpen}
        eventId={event.id}
        selectedId={form.cover_asset_id}
        onClose={() => setPickerOpen(false)}
        onSelect={(a) => pickCoverAsset(a.id)}
        onUseAutomatic={() => pickCoverAsset(null)}
      />
    </div>
  )
}
