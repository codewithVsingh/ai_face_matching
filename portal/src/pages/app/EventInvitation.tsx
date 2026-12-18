import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { Link, useOutletContext } from 'react-router'
import { invitationApi } from '../../api/photographer'
import type { EventItem, HeadingFontId, InvitationContent, InvitationState, InvitationTemplate, ModeId, PublicInvitationContent } from '../../api/types'
import { Alert, Badge, Button, Card, ConfirmDialog, ErrorState, PageSpinner, TextAreaField, TextField, buttonClass } from '../../components/ui'
import { DEVICES, ScaledFrame } from '../../features/gallery/GalleryPreview'
import type { Device } from '../../features/gallery/GalleryPreview'
import { FONTS, HEADING_CHOICES } from '../../features/gallery/fonts'
import { HEADING_LABEL } from '../../features/gallery/themes'
import { useStudioInvitation } from '../../features/invitation/hooks'
import { InvitationView } from '../../features/invitation/InvitationView'
import { STATUS, browserZone, contentProblem, publishProblem, sameContent, tidyContent, toLocalInput, workingContent, zoneChoices } from '../../features/invitation/invitationModel'
import { RulesCard } from '../../features/invitation/RulesCard'
import { ShareCard } from '../../features/invitation/ShareCard'
import { COVER_LAYOUTS, MODES, TEMPLATES, templateById } from '../../features/invitation/templates'
import { cn } from '../../lib/format'
import { useAssets } from './queries'
import { FeatureNotice } from '../../features/billing/FeatureNotice'

const selectCls = 'select-control h-11 w-full rounded-lg border border-line-strong bg-surface pl-3 pr-9 text-[15px]'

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

function Section({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">{title}</h2>
      {hint && <p className="mt-1 text-sm text-muted">{hint}</p>}
      <div className="mt-3 space-y-4">{children}</div>
    </Card>
  )
}

/** A sample of the RSVP card, so the preview shows where it goes. It does nothing. */
function SampleRsvp() {
  return (
    <section className="iv-card iv-rsvp" aria-label="Sample of the reply card">
      <h3 className="iv-h2">Will you come?</h3>
      <p className="iv-note">Guests reply here (this is only a sample). You will see their answers on the Replies page.</p>
      <div className="iv-choices" aria-hidden="true">
        <span className="iv-choice">Yes, I’ll be there</span>
        <span className="iv-choice">Maybe</span>
        <span className="iv-choice">Sorry, I can’t make it</span>
      </div>
    </section>
  )
}

/** The invitation: write it, see it on a phone, save a draft, publish when ready. */
export default function EventInvitation() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const gallery = event.kind === 'gallery'
  const q = useStudioInvitation(event.id, !gallery)
  const photos = useAssets(event.id, { status: 'ready' }, {})
  const zone = useMemo(() => browserZone(), [])
  const data = q.data
  const [form, setForm] = useState<InvitationContent>(() => workingContent(undefined, zone))
  const [device, setDevice] = useState<Device>('mobile')
  const [confirm, setConfirm] = useState<null | 'publish' | 'unpublish' | 'discard'>(null)

  const syncKey = data ? `${data.status}|${data.version}|${data.draft_updated_at}|${data.published_at}` : ''
  useEffect(() => {
    if (data) setForm(workingContent(data, zone))
  }, [syncKey]) // eslint-disable-line react-hooks/exhaustive-deps
  const server = useMemo(() => workingContent(data, zone), [data, zone])
  const dirty = !!data && !sameContent(tidyContent(form), tidyContent(server))

  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const set = <K extends keyof InvitationContent>(k: K, v: InvitationContent[K]) => setForm((f) => ({ ...f, [k]: v }))
  const take = (s: InvitationState) => {
    qc.setQueryData(['invitation', event.id], s)
    void qc.invalidateQueries({ queryKey: ['invitation', event.id] })
  }
  const clientProblem = contentProblem(form)
  const save = useMutation({ mutationFn: () => invitationApi.saveDraft(event.id, tidyContent(form)), onSuccess: take })
  const publish = useMutation({
    mutationFn: async () => {
      if (dirty || !data?.draft) await invitationApi.saveDraft(event.id, tidyContent(form))
      return invitationApi.publish(event.id)
    },
    onSuccess: (s) => {
      setConfirm(null)
      take(s)
    },
    onError: () => setConfirm(null),
  })
  const unpublish = useMutation({
    mutationFn: () => invitationApi.unpublish(event.id),
    onSuccess: (s) => {
      setConfirm(null)
      take(s)
    },
    onError: () => setConfirm(null),
  })

  const items = useMemo(() => photos.data?.pages.flatMap((p) => p.items).filter((a) => a.status === 'ready' && !a.deleted) ?? [], [photos.data])

  if (gallery)
    return (
      <Alert tone="neutral">
        Invitations are for events. This is a standalone gallery, so it has no invitation. To invite people to something, create an event.
      </Alert>
    )
  if (q.isPending) return <PageSpinner label="Loading the invitation" />
  if (q.error || !data) return <ErrorState message={q.error?.message} onRetry={() => q.refetch()} />

  const canManage = data.can_manage
  const st = STATUS[data.status]
  const busy = save.isPending || publish.isPending || unpublish.isPending
  const error = save.error ?? publish.error ?? unpublish.error
  const blocker = clientProblem ?? publishProblem(form)
  const preview: PublicInvitationContent = { ...form, title: form.title?.trim() || event.name, hosts: form.hosts.filter((h) => h.trim()) }
  const frame = DEVICES.find((d) => d.id === device)!
  const theme = templateById(form.template)
  const toggle = (id: string) => {
    const has = form.photo_ids.includes(id)
    if (!has && form.photo_ids.length >= 6) return
    set('photo_ids', has ? form.photo_ids.filter((x) => x !== id) : [...form.photo_ids, id])
  }
  const replaceAt = <T,>(list: T[], i: number, v: T) => list.map((x, j) => (j === i ? v : x))

  return (
    <div className="space-y-5">
      <FeatureNotice feature="invitations" />
      <div className="flex flex-wrap items-center gap-3">
        <Badge tone={st.tone}>{st.label}</Badge>
        {dirty && <Badge tone="warn">Unsaved changes</Badge>}
        <p className="text-sm text-muted">{st.note}</p>
      </div>
      <p className="max-w-3xl text-[15px] text-muted">
        An invitation is a small web page you share <strong>before</strong> the event, with its own link. It is separate from your photo gallery: opening it never shows a photo of the event. The text and look below are a <strong>draft</strong> until you publish; the reply rules and the password apply straight away.
      </p>
      {!canManage && <Alert tone="neutral">You can look at this invitation and its replies, but only the studio team and the organizer can change it.</Alert>}
      {error && <Alert>{error.message}</Alert>}

      <div className="grid gap-5 2xl:grid-cols-[minmax(0,28rem)_minmax(0,1fr)]">
        <fieldset disabled={!canManage || busy} className="m-0 min-w-0 space-y-4 border-0 p-0">
          <Section title="Template and look">
            <Choices<InvitationTemplate>
              legend="Template"
              value={form.template}
              onChange={(v) => set('template', v)}
              cols="grid-cols-1"
              options={TEMPLATES.map((t) => ({ id: t.id, label: t.label, blurb: t.blurb, swatch: [t.light.paper, t.light.ink, t.light.accent] }))}
            />
            <Choices legend="Top of the page" value={form.cover_layout} onChange={(v) => set('cover_layout', v)} cols="grid-cols-1" options={COVER_LAYOUTS} />
            <label className="block text-sm font-medium">
              Headings
              <select className={`${selectCls} mt-1.5`} value={form.heading_font} onChange={(e) => set('heading_font', e.target.value as HeadingFontId)}>
                {HEADING_CHOICES.map((f) => (
                  <option key={f} value={f}>
                    {f === 'theme' ? `Template default (${FONTS[theme.heading].label})` : HEADING_LABEL[f]}
                  </option>
                ))}
              </select>
            </label>
            <Choices<ModeId> legend="Light or dark" value={form.mode} onChange={(v) => set('mode', v)} cols="grid-cols-3" options={MODES.map((m) => ({ id: m.id, label: m.id === 'theme' ? `Template (${theme.defaultMode})` : m.label }))} />
            <div>
              <p className="mb-1 text-sm font-medium">Accent colour</p>
              <div className="flex flex-wrap items-center gap-2">
                <input type="color" aria-label="Accent colour" value={form.accent ?? theme[theme.defaultMode].accent} onChange={(e) => set('accent', e.target.value)} className="h-10 w-14 rounded border border-line-strong bg-surface" />
                <span className="text-sm tabular-nums">{form.accent ?? 'automatic'}</span>
                <Button size="sm" variant="ghost" disabled={form.accent === null} onClick={() => set('accent', null)}>
                  Use automatic
                </Button>
              </div>
              <p className="mt-1 text-xs text-muted">Colours that would make button text hard to read are darkened for you.</p>
            </div>
          </Section>

          <Section title="The invitation" hint="Plain text only. Leave the title empty to use the event’s name.">
            <TextField label="Title" value={form.title ?? ''} maxLength={120} placeholder={event.name} onChange={(e) => set('title', e.target.value)} />
            <TextField label="Line under the title" value={form.tagline ?? ''} maxLength={160} placeholder="Two families, one evening" onChange={(e) => set('tagline', e.target.value)} />
            <div>
              <p className="mb-1.5 text-sm font-medium">Hosts</p>
              <ul className="space-y-2">
                {form.hosts.map((h, i) => (
                  <li key={i} className="flex gap-2">
                    <input aria-label={`Host ${i + 1}`} className="form-control h-11 min-w-0 flex-1 rounded-lg border border-line-strong bg-surface px-3 text-[15px]" value={h} maxLength={80} onChange={(e) => set('hosts', replaceAt(form.hosts, i, e.target.value))} />
                    <Button size="sm" variant="ghost" aria-label={`Remove host ${i + 1}`} onClick={() => set('hosts', form.hosts.filter((_, j) => j !== i))}>
                      Remove
                    </Button>
                  </li>
                ))}
              </ul>
              {form.hosts.length < 4 && (
                <Button size="sm" variant="secondary" className="mt-2" onClick={() => set('hosts', [...form.hosts, ''])}>
                  Add a host
                </Button>
              )}
            </div>
            <TextAreaField label="A message" rows={5} maxLength={1500} value={form.message ?? ''} onChange={(e) => set('message', e.target.value)} hint="A few lines from the hosts. A blank line starts a new paragraph." />
          </Section>

          <Section title="When and where">
            <div className="grid gap-4 sm:grid-cols-2">
              <TextField label="Starts" type="datetime-local" value={toLocalInput(form.starts_at)} onChange={(e) => set('starts_at', e.target.value || null)} />
              <TextField label="Ends (optional)" type="datetime-local" value={toLocalInput(form.ends_at)} onChange={(e) => set('ends_at', e.target.value || null)} />
            </div>
            <div>
              <TextField label="Time zone at the venue" list="iv-zones" value={form.timezone} onChange={(e) => set('timezone', e.target.value)} hint="Times are shown as the clock at the venue reads, whatever country the guest is in. Use a name like Asia/Kolkata." />
              <datalist id="iv-zones">
                {zoneChoices(form.timezone)
                  .slice(0, 400)
                  .map((z) => (
                    <option key={z} value={z} />
                  ))}
              </datalist>
            </div>
            <TextField label="Venue" value={form.venue_name ?? ''} maxLength={120} onChange={(e) => set('venue_name', e.target.value)} />
            <TextAreaField label="Address" rows={2} maxLength={300} value={form.address ?? ''} onChange={(e) => set('address', e.target.value)} />
            <TextField label="Maps link (optional)" inputMode="url" value={form.maps_url ?? ''} maxLength={500} placeholder="https://maps.app.goo.gl/…" onChange={(e) => set('maps_url', e.target.value)} hint="A link from Google Maps, Apple Maps or OpenStreetMap. Guests open it in their maps app; nothing from a maps site is loaded on the page." />
          </Section>

          <Section title="Schedule and details" hint="Up to 12 schedule lines and 4 “good to know” notes.">
            <div>
              <p className="mb-1.5 text-sm font-medium">Schedule</p>
              <ul className="space-y-3">
                {form.schedule.map((s, i) => (
                  <li key={i} className="grid gap-2 rounded-lg border border-line p-3 sm:grid-cols-[11rem_1fr_9rem_auto]">
                    <input type="datetime-local" aria-label={`Schedule ${i + 1}: time`} className="form-control h-11 rounded-lg border border-line-strong bg-surface px-2 text-sm" value={toLocalInput(s.at)} onChange={(e) => set('schedule', replaceAt(form.schedule, i, { ...s, at: e.target.value }))} />
                    <input aria-label={`Schedule ${i + 1}: title`} placeholder="What happens" maxLength={80} className="form-control h-11 rounded-lg border border-line-strong bg-surface px-3 text-[15px]" value={s.title} onChange={(e) => set('schedule', replaceAt(form.schedule, i, { ...s, title: e.target.value }))} />
                    <input aria-label={`Schedule ${i + 1}: place`} placeholder="Where (optional)" maxLength={80} className="form-control h-11 rounded-lg border border-line-strong bg-surface px-3 text-[15px]" value={s.place ?? ''} onChange={(e) => set('schedule', replaceAt(form.schedule, i, { ...s, place: e.target.value }))} />
                    <Button size="sm" variant="ghost" aria-label={`Remove schedule line ${i + 1}`} onClick={() => set('schedule', form.schedule.filter((_, j) => j !== i))}>
                      Remove
                    </Button>
                  </li>
                ))}
              </ul>
              {form.schedule.length < 12 && (
                <Button size="sm" variant="secondary" className="mt-2" onClick={() => set('schedule', [...form.schedule, { at: form.starts_at ?? '', title: '', place: null }])}>
                  Add a schedule line
                </Button>
              )}
            </div>
            <div>
              <p className="mb-1.5 text-sm font-medium">Good to know</p>
              <ul className="space-y-3">
                {form.details.map((d, i) => (
                  <li key={i} className="grid gap-2 rounded-lg border border-line p-3 sm:grid-cols-[10rem_1fr_auto]">
                    <input aria-label={`Note ${i + 1}: label`} placeholder="Dress code" maxLength={40} className="form-control h-11 rounded-lg border border-line-strong bg-surface px-3 text-[15px]" value={d.label} onChange={(e) => set('details', replaceAt(form.details, i, { ...d, label: e.target.value }))} />
                    <input aria-label={`Note ${i + 1}: text`} placeholder="Festive, light colours" maxLength={300} className="form-control h-11 rounded-lg border border-line-strong bg-surface px-3 text-[15px]" value={d.text} onChange={(e) => set('details', replaceAt(form.details, i, { ...d, text: e.target.value }))} />
                    <Button size="sm" variant="ghost" aria-label={`Remove note ${i + 1}`} onClick={() => set('details', form.details.filter((_, j) => j !== i))}>
                      Remove
                    </Button>
                  </li>
                ))}
              </ul>
              {form.details.length < 4 && (
                <Button size="sm" variant="secondary" className="mt-2" onClick={() => set('details', [...form.details, { label: '', text: '' }])}>
                  Add a note
                </Button>
              )}
            </div>
            <TextField label="Contact line (optional)" value={form.contact_line ?? ''} maxLength={160} placeholder="Questions? Call Rohan on …" onChange={(e) => set('contact_line', e.target.value)} hint="Shown at the bottom of the page for anyone who has the link." />
          </Section>

          <Section title="Photos" hint="Pick a cover and up to six photos from this event to show on the page. Only these photos can be seen through the invitation link, in web size and without a watermark.">
            {items.length === 0 ? (
              <p className="text-sm text-muted">There are no ready photos in this event yet. Upload some in the Photo Drive to use them here, or leave the invitation without photos.</p>
            ) : (
              <>
                <div>
                  <p className="mb-2 text-sm font-medium">Cover photo</p>
                  <div role="radiogroup" aria-label="Cover photo" className="grid grid-cols-4 gap-1.5">
                    <button type="button" role="radio" aria-checked={form.cover_asset_id === null} onClick={() => set('cover_asset_id', null)} className={cn('grid aspect-square place-items-center rounded-lg border p-1 text-center text-xs', form.cover_asset_id === null ? 'border-brand-600 bg-brand-50' : 'border-line')}>
                      None
                    </button>
                    {items.slice(0, 11).map((a, i) => (
                      <button key={a.id} type="button" role="radio" aria-checked={form.cover_asset_id === a.id} aria-label={`Use photo ${i + 1} as the cover`} onClick={() => set('cover_asset_id', a.id)} className={cn('aspect-square overflow-hidden rounded-lg border-2', form.cover_asset_id === a.id ? 'border-brand-600' : 'border-transparent')}>
                        <img src={a.thumb_url} alt="" className="size-full object-cover" />
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <p className="mb-2 text-sm font-medium">Photos on the page ({form.photo_ids.length} of 6)</p>
                  <div className="grid grid-cols-4 gap-1.5" role="group" aria-label="Photos on the page">
                    {items.slice(0, 24).map((a, i) => {
                      const on = form.photo_ids.includes(a.id)
                      return (
                        <button key={a.id} type="button" aria-pressed={on} aria-label={`Photo ${i + 1} on the page`} disabled={!on && form.photo_ids.length >= 6} onClick={() => toggle(a.id)} className={cn('aspect-square overflow-hidden rounded-lg border-2 disabled:opacity-40', on ? 'border-brand-600' : 'border-transparent')}>
                          <img src={a.thumb_url} alt="" className="size-full object-cover" />
                        </button>
                      )
                    })}
                  </div>
                  <p className="mt-1 text-xs text-muted">If you later move a chosen photo to the trash, it disappears from the page.</p>
                </div>
              </>
            )}
          </Section>
        </fieldset>

        <div className="order-first min-w-0 space-y-3 2xl:order-none 2xl:sticky 2xl:top-4 2xl:self-start">
          <div role="group" aria-label="Preview size" className="flex flex-wrap items-center gap-2">
            {DEVICES.map((d) => (
              <Button key={d.id} size="sm" variant={device === d.id ? 'primary' : 'secondary'} aria-pressed={device === d.id} onClick={() => setDevice(d.id)}>
                {d.label} {d.width}
              </Button>
            ))}
          </div>
          <ScaledFrame width={frame.width} label={`${frame.label} preview of the invitation`}>
            <InvitationView
              preview
              content={preview}
              photoSrc={(id, size) => `/api/assets/${id}/${size === 'thumb' ? 'thumb' : 'preview'}`}
            >
              <SampleRsvp />
            </InvitationView>
          </ScaledFrame>
          <p className="text-xs text-muted">This is the same page guests get, drawn with your draft and your own photos. The reply card is a sample.</p>
        </div>
      </div>

      <RulesCard key={`${data.rules.has_password}|${data.rules.capacity_total}|${data.rules.rsvp_deadline_at}|${data.rules.max_guests_per_reply}|${data.rules.remind_days_before}|${data.rules.rsvp_enabled}`} eventId={event.id} state={data} canManage={canManage} onState={take} />

      {canManage && <ShareCard event={event} state={data} onState={take} />}

      <Card>
        <h2 className="font-display text-lg font-semibold">Replies</h2>
        <p className="mt-1 text-sm text-muted" data-testid="reply-totals">
          {data.totals.replies === 0
            ? 'No replies yet.'
            : `${data.totals.replies} ${data.totals.replies === 1 ? 'reply' : 'replies'}: ${data.totals.yes} yes (${data.totals.yes_guests} ${data.totals.yes_guests === 1 ? 'person' : 'people'}), ${data.totals.maybe} maybe, ${data.totals.no} no.`}
          {data.totals.capacity_left !== null && ` ${data.totals.capacity_left} of ${data.totals.capacity} places left.`}
        </p>
        <Link to="replies" className={buttonClass('secondary', 'sm', 'mt-3')}>
          See the replies
        </Link>
      </Card>

      {canManage && (
        <div className="sticky bottom-3 z-10 flex flex-wrap items-center gap-1.5 rounded-xl border border-line-strong bg-surface p-2 shadow-md max-sm:static">
          <Button size="sm" onClick={() => save.mutate()} loading={save.isPending} disabled={!dirty || busy || !!clientProblem}>
            Save draft
          </Button>
          <Button size="sm" onClick={() => setConfirm('publish')} disabled={busy || !!blocker || (!dirty && data.status === 'published')}>
            {data.status === 'published' || data.status === 'changes' ? 'Publish changes…' : 'Publish…'}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setConfirm('unpublish')} disabled={busy || !data.live}>
            Switch the link off…
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setConfirm('discard')} disabled={busy || !dirty}>
            Discard changes
          </Button>
          {(blocker || clientProblem) && <span className="px-2 text-sm text-muted">{blocker}</span>}
        </div>
      )}

      <ConfirmDialog open={confirm === 'publish'} title="Publish this invitation?" confirmLabel="Publish" busy={publish.isPending} error={publish.error?.message} onConfirm={() => publish.mutate()} onClose={() => setConfirm(null)}>
        Anyone with the invitation link will see this straight away{dirty ? ' (your unsaved changes are saved first)' : ''}. You can change it and publish again whenever you like; replies already received are kept.
      </ConfirmDialog>
      <ConfirmDialog open={confirm === 'unpublish'} title="Switch the invitation link off?" confirmLabel="Switch it off" danger busy={unpublish.isPending} error={unpublish.error?.message} onConfirm={() => unpublish.mutate()} onClose={() => setConfirm(null)}>
        The link shows “not available” until you publish again. Replies you have received are kept.
      </ConfirmDialog>
      <ConfirmDialog
        open={confirm === 'discard'}
        title="Discard your changes?"
        confirmLabel="Discard"
        danger
        onConfirm={() => {
          setForm(server)
          setConfirm(null)
        }}
        onClose={() => setConfirm(null)}
      >
        The form goes back to the last saved draft. This cannot be undone.
      </ConfirmDialog>
    </div>
  )
}
