import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router'
import { portfolioApi, SOCIAL_KEYS } from '../../api/portfolio'
import type { PfGallery, PortfolioContent, PortfolioState } from '../../api/portfolio'
import type { BodyFontId, HeadingFontId, ModeId, ThemeId } from '../../api/types'
import { Alert, Badge, Button, Card, CheckField, ConfirmDialog, Dialog, ErrorState, PageHeader, PageSpinner, PermissionDenied, TextAreaField, TextField } from '../../components/ui'
import { DEVICES, ScaledFrame } from '../../features/gallery/GalleryPreview'
import type { Device } from '../../features/gallery/GalleryPreview'
import { BODY_CHOICES, FONTS, HEADING_CHOICES } from '../../features/gallery/fonts'
import { BODY_LABEL, HEADING_LABEL, MODES, THEMES, themeById } from '../../features/gallery/themes'
import { AddressCard } from '../../features/portfolio/AddressCard'
import { SampleEnquiry } from '../../features/portfolio/EnquiryForm'
import { LIMITS, SOCIAL_LABEL, STATUS, contentProblem, photoIds, publishProblem, sameContent, tidy, workingContent } from '../../features/portfolio/model'
import { PhotoPicker } from '../../features/portfolio/PhotoPicker'
import { PortfolioView } from '../../features/portfolio/PortfolioView'
import { cn, formatDateTime } from '../../lib/format'
import { useActiveWorkspace } from '../../lib/workspace'

const selectCls = 'select-control h-11 w-full rounded-lg border border-line-strong bg-surface pl-3 pr-9 text-[15px]'
const inputCls = 'form-control h-11 min-w-0 w-full rounded-lg border border-line-strong bg-surface px-3 text-[15px]'

const TABS = [
  { id: 'studio', label: 'Studio and bio' },
  { id: 'work', label: 'Galleries' },
  { id: 'services', label: 'Services' },
  { id: 'words', label: 'Testimonials' },
  { id: 'contact', label: 'Contact' },
  { id: 'look', label: 'Look' },
  { id: 'address', label: 'Address and search' },
] as const
type TabId = (typeof TABS)[number]['id']

function Section({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">{title}</h2>
      {hint && <p className="mt-1 text-sm text-muted">{hint}</p>}
      <div className="mt-3 space-y-4">{children}</div>
    </Card>
  )
}

const replaceAt = <T,>(list: T[], i: number, v: T) => list.map((x, j) => (j === i ? v : x))
const move = <T,>(list: T[], i: number, by: -1 | 1) => {
  const j = i + by
  if (j < 0 || j >= list.length) return list
  const next = [...list]
  ;[next[i], next[j]] = [next[j]!, next[i]!]
  return next
}
const newId = () => (typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : '00000000-0000-4000-8000-' + Math.random().toString(16).slice(2, 14).padEnd(12, '0'))

/** A chosen photo in the editor: the same web-size copy a visitor would get, or a clear note when it is no longer allowed. */
function Chosen({ org, id, missing, label, onRemove, onMoveLeft, onMoveRight }: { org: string; id: string; missing: boolean; label: string; onRemove: () => void; onMoveLeft?: () => void; onMoveRight?: () => void }) {
  return (
    <li className="relative">
      <div className={cn('aspect-square overflow-hidden rounded-lg border-2', missing ? 'border-rose-700' : 'border-transparent')}>
        {missing ? (
          <div className="grid size-full place-items-center bg-rose-50 p-1 text-center text-[11px] text-rose-700">No longer available</div>
        ) : (
          <img src={portfolioApi.staffPhoto(org, id, 'thumb')} alt="" loading="lazy" className="size-full object-cover" />
        )}
      </div>
      <div className="mt-1 flex justify-between gap-1">
        <button type="button" aria-label={`Move ${label} earlier`} disabled={!onMoveLeft} onClick={onMoveLeft} className="rounded px-1.5 text-sm disabled:opacity-30">
          ‹
        </button>
        <button type="button" aria-label={`Remove ${label}`} onClick={onRemove} className="rounded px-1.5 text-xs text-rose-700 underline">
          Remove
        </button>
        <button type="button" aria-label={`Move ${label} later`} disabled={!onMoveRight} onClick={onMoveRight} className="rounded px-1.5 text-sm disabled:opacity-30">
          ›
        </button>
      </div>
    </li>
  )
}

/** A single chosen photo (cover or share image) with Choose / Remove. */
function OnePhoto({ org, label, id, missing, onChoose, onClear }: { org: string; label: string; id: string | null; missing: boolean; onChoose: () => void; onClear: () => void }) {
  return (
    <div>
      <p className="mb-1.5 text-sm font-medium">{label}</p>
      <div className="flex items-center gap-3">
        <div className="size-20 shrink-0 overflow-hidden rounded-lg border border-line bg-paper">
          {id && !missing && <img src={portfolioApi.staffPhoto(org, id, 'thumb')} alt="" className="size-full object-cover" />}
          {id && missing && <div className="grid size-full place-items-center p-1 text-center text-[11px] text-rose-700">No longer available</div>}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" onClick={onChoose}>
            {id ? 'Change photo' : 'Choose a photo'}
          </Button>
          {id && (
            <Button size="sm" variant="ghost" onClick={onClear}>
              Remove
            </Button>
          )}
        </div>
      </div>
    </div>
  )
}

type Pick = null | { kind: 'hero' } | { kind: 'share' } | { kind: 'gallery'; id: string }

/** The studio's portfolio: write it, see it on a phone / tablet / desktop, save a draft, publish when ready. */
export default function Portfolio() {
  const { active, can } = useActiveWorkspace()
  const org = active?.org_id ?? ''
  const allowed = can('portfolio.manage')
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['portfolio', org], queryFn: () => portfolioApi.get(org), enabled: !!org && allowed })
  const data = q.data
  const [form, setForm] = useState<PortfolioContent>(() => workingContent(undefined))
  const [tab, setTab] = useState<TabId>('studio')
  const [device, setDevice] = useState<Device>('mobile')
  const [confirm, setConfirm] = useState<null | 'publish' | 'unpublish' | 'discard'>(null)
  const [agreed, setAgreed] = useState(false)
  const [pick, setPick] = useState<Pick>(null)

  const syncKey = data ? `${data.status}|${data.version}|${data.draft_updated_at}|${data.published_at}` : ''
  useEffect(() => {
    if (data) setForm(workingContent(data))
  }, [syncKey]) // eslint-disable-line react-hooks/exhaustive-deps
  const server = useMemo(() => tidy(workingContent(data)), [data])
  const dirty = !!data && !sameContent(tidy(form), server)

  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const set = <K extends keyof PortfolioContent>(k: K, v: PortfolioContent[K]) => setForm((f) => ({ ...f, [k]: v }))
  const take = (s: PortfolioState) => {
    qc.setQueryData(['portfolio', org], s)
    void qc.invalidateQueries({ queryKey: ['portfolio', org] })
  }
  const save = useMutation({ mutationFn: () => portfolioApi.saveDraft(org, tidy(form)), onSuccess: take })
  const publish = useMutation({
    mutationFn: async () => {
      if (dirty) await portfolioApi.saveDraft(org, tidy(form))
      return portfolioApi.publish(org, data!.authorization.version)
    },
    onSuccess: (s) => {
      setConfirm(null)
      setAgreed(false)
      take(s)
    },
  })
  const unpublish = useMutation({
    mutationFn: () => portfolioApi.unpublish(org),
    onSuccess: (s) => {
      setConfirm(null)
      take(s)
    },
  })
  const photoSrc = useCallback((id: string, size: 'thumb' | 'preview') => portfolioApi.staffPhoto(org, id, size), [org])

  if (!active) return <PageSpinner label="Loading" />
  if (!allowed)
    return (
      <>
        <PageHeader title="Portfolio" />
        <PermissionDenied title="The portfolio is managed by the studio owner">The owner can give you permission to build it in Team.</PermissionDenied>
      </>
    )
  if (q.isPending) return <PageSpinner label="Loading your portfolio" />
  if (q.error || !data) return <ErrorState message={q.error?.message} onRetry={() => q.refetch()} />

  const missing = new Set(data.missing_photos)
  const st = STATUS[data.status]
  const clientProblem = contentProblem(form)
  const blocker = clientProblem ?? publishProblem(tidy(form), data.missing_photos)
  const busy = save.isPending || publish.isPending || unpublish.isPending
  const error = save.error ?? publish.error ?? unpublish.error
  const total = photoIds(form).length
  const theme = themeById(form.theme)
  const frame = DEVICES.find((d) => d.id === device)!
  const preview = tidy(form)
  const studioInfo = { name: data.profile.name, brand_color: null, email: form.contact.show_email ? data.profile.email : null, phone: form.contact.show_phone ? data.profile.phone : null, website: form.contact.show_website ? data.profile.website : null, social: data.profile.social }
  const addPhotos = (galleryId: string, ids: string[]) => setForm((f) => ({ ...f, galleries: f.galleries.map((g) => (g.id === galleryId ? { ...g, photo_ids: [...new Set([...g.photo_ids, ...ids])].slice(0, LIMITS.perGallery) } : g)) }))
  const patchGallery = (id: string, p: Partial<PfGallery>) => setForm((f) => ({ ...f, galleries: f.galleries.map((g) => (g.id === id ? { ...g, ...p } : g)) }))
  const pickGallery = pick?.kind === 'gallery' ? form.galleries.find((g) => g.id === pick.id) : undefined

  return (
    <div className="space-y-5">
      <PageHeader title="Portfolio" subtitle="Your own public page: your best work, your services and an enquiry form that feeds your Studio CRM." />
      <div className="flex flex-wrap items-center gap-3">
        <Badge tone={st.tone}>{st.label}</Badge>
        {dirty && <Badge tone="warn">Unsaved changes</Badge>}
        <p className="text-sm text-muted">{st.note}</p>
        {data.published_at && <p className="text-sm text-muted">Last published {formatDateTime(data.published_at)}.</p>}
      </div>
      <p className="max-w-3xl text-[15px] text-muted">
        This is a customer-facing page for <strong>your</strong> business, separate from EventLens’s own website. It shows <strong>only the photos you choose</strong>, in web size, and nothing from any event unless you pick it. It stays a draft until you publish and confirm you may show those photos.
      </p>
      {error && <Alert>{error.message}</Alert>}
      {data.missing_photos.length > 0 && (
        <Alert tone="warn">
          {data.missing_photos.length} chosen photo{data.missing_photos.length === 1 ? ' is' : 's are'} hidden, in the trash or removed, so {data.missing_photos.length === 1 ? 'it is' : 'they are'} already off your live page. Remove {data.missing_photos.length === 1 ? 'it' : 'them'} below to publish again.
        </Alert>
      )}

      <div className="grid gap-5 xl:grid-cols-[minmax(0,32rem)_minmax(0,1fr)]">
        <div className="min-w-0 space-y-4">
          <div role="tablist" aria-label="Portfolio sections" className="flex flex-wrap gap-1 border-b border-line">
            {TABS.map((t) => (
              <button key={t.id} type="button" role="tab" id={`pf-tab-${t.id}`} aria-selected={tab === t.id} aria-controls="pf-panel" onClick={() => setTab(t.id)} className={cn('-mb-px min-h-11 whitespace-nowrap border-b-2 px-3 text-[15px]', tab === t.id ? 'border-brand-600 font-semibold' : 'border-transparent text-muted hover:text-ink')}>
                {t.label}
              </button>
            ))}
          </div>
          <div id="pf-panel" role="tabpanel" aria-labelledby={`pf-tab-${tab}`} className="space-y-4">
            {tab === 'address' && (
              <>
                <Section title="Address, search engines, enquiries and domain" hint="These take effect straight away; they are not part of the draft.">
                  <AddressCard key={`${data.slug}|${data.custom_domain?.name ?? ''}`} org={org} state={data} canManage={!busy} onState={take} />
                </Section>
                <fieldset disabled={busy} className="m-0 min-w-0 border-0 p-0">
                  <Section title="How it appears in search and link previews" hint="Optional. Leave blank to use your headline and tagline.">
                    <TextField label="Page title" maxLength={70} value={form.seo.title} onChange={(e) => set('seo', { ...form.seo, title: e.target.value })} hint={`${form.seo.title.length} of 70`} />
                    <TextAreaField label="Description" rows={3} maxLength={160} value={form.seo.description} onChange={(e) => set('seo', { ...form.seo, description: e.target.value })} hint={`${form.seo.description.length} of 160`} />
                    <OnePhoto org={org} label="Share picture" id={form.seo.image_asset_id} missing={!!form.seo.image_asset_id && missing.has(form.seo.image_asset_id)} onChoose={() => setPick({ kind: 'share' })} onClear={() => set('seo', { ...form.seo, image_asset_id: null })} />
                  </Section>
                </fieldset>
              </>
            )}

            <fieldset disabled={busy} className={cn('m-0 min-w-0 space-y-4 border-0 p-0', tab === 'address' && 'hidden')}>
              {tab === 'studio' && (
                <>
                  <Section title="Your headline" hint="Plain text only. The first thing a visitor reads.">
                    <TextField label="Headline" value={form.headline} maxLength={120} placeholder="Stories told in light" onChange={(e) => set('headline', e.target.value)} />
                    <TextField label="Line under the headline" value={form.tagline} maxLength={160} placeholder="Weddings and portraits in Pune" onChange={(e) => set('tagline', e.target.value)} />
                    <OnePhoto org={org} label="Cover photo (optional)" id={form.hero_asset_id} missing={!!form.hero_asset_id && missing.has(form.hero_asset_id)} onChoose={() => setPick({ kind: 'hero' })} onClear={() => set('hero_asset_id', null)} />
                  </Section>
                  <Section title="About the photographer">
                    <TextField label="Your name" value={form.photographer_name} maxLength={80} placeholder={data.profile.name} onChange={(e) => set('photographer_name', e.target.value)} />
                    <TextAreaField label="Biography" rows={8} maxLength={LIMITS.bio} value={form.bio} onChange={(e) => set('bio', e.target.value)} hint={`${form.bio.length} of ${LIMITS.bio}. A blank line starts a new paragraph.`} />
                  </Section>
                  <Section title="Team" hint={`Optional. Short cards for the people at your studio (up to ${LIMITS.people}). Text only: no photos of people are added here.`}>
                    <ul className="space-y-3">
                      {form.people.map((p, i) => (
                        <li key={i} className="grid gap-2 rounded-lg border border-line p-3">
                          <input aria-label={`Team member ${i + 1}: name`} placeholder="Name" maxLength={80} className={inputCls} value={p.name} onChange={(e) => set('people', replaceAt(form.people, i, { ...p, name: e.target.value }))} />
                          <input aria-label={`Team member ${i + 1}: role`} placeholder="Role, e.g. Lead photographer" maxLength={80} className={inputCls} value={p.role} onChange={(e) => set('people', replaceAt(form.people, i, { ...p, role: e.target.value }))} />
                          <textarea aria-label={`Team member ${i + 1}: short bio`} placeholder="A sentence or two" maxLength={400} rows={2} className="form-control w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-[15px]" value={p.bio} onChange={(e) => set('people', replaceAt(form.people, i, { ...p, bio: e.target.value }))} />
                          <div>
                            <Button size="sm" variant="ghost" aria-label={`Remove team member ${i + 1}`} onClick={() => set('people', form.people.filter((_, j) => j !== i))}>
                              Remove
                            </Button>
                          </div>
                        </li>
                      ))}
                    </ul>
                    {form.people.length < LIMITS.people && (
                      <Button size="sm" variant="secondary" onClick={() => set('people', [...form.people, { name: '', role: '', bio: '' }])}>
                        Add a team member
                      </Button>
                    )}
                  </Section>
                </>
              )}

              {tab === 'work' && (
                <Section title="Selected work" hint={`Up to ${LIMITS.galleries} galleries, ${LIMITS.perGallery} photos each and ${LIMITS.total} in all. Only the photos you choose are shown; no event or album is ever added as a whole.`}>
                  <p className="text-sm" aria-live="polite">
                    <strong>{total}</strong> of {LIMITS.total} photos chosen.
                  </p>
                  <CheckField label="Stamp my studio name on the photos shown on this page" checked={!!form.watermark} onChange={(e) => set('watermark', e.target.checked)} hint="A small “© name” in the corner of each photo visitors see. Your original files are never shown." />
                  {form.galleries.length === 0 && <p className="rounded-lg border border-dashed border-line-strong p-6 text-center text-sm text-muted">No galleries yet. Add one, then choose the photos you are proud of.</p>}
                  {form.galleries.map((g, gi) => (
                    <div key={g.id} className="space-y-3 rounded-lg border border-line p-3">
                      <TextField label={`Gallery ${gi + 1} title`} value={g.title} maxLength={60} onChange={(e) => patchGallery(g.id, { title: e.target.value })} />
                      <TextField label={`Gallery ${gi + 1} note (optional)`} value={g.text} maxLength={400} onChange={(e) => patchGallery(g.id, { text: e.target.value })} />
                      <ul className="grid grid-cols-4 gap-2 sm:grid-cols-5" aria-label={`Photos in ${g.title || `gallery ${gi + 1}`}`}>
                        {g.photo_ids.map((id, i) => (
                          <Chosen key={id} org={org} id={id} missing={missing.has(id)} label={`photo ${i + 1} of ${g.title || 'this gallery'}`} onRemove={() => patchGallery(g.id, { photo_ids: g.photo_ids.filter((x) => x !== id) })} onMoveLeft={i > 0 ? () => patchGallery(g.id, { photo_ids: move(g.photo_ids, i, -1) }) : undefined} onMoveRight={i < g.photo_ids.length - 1 ? () => patchGallery(g.id, { photo_ids: move(g.photo_ids, i, 1) }) : undefined} />
                        ))}
                      </ul>
                      {g.photo_ids.length > 0 && (
                        <details className="text-sm">
                          <summary className="cursor-pointer font-medium">Captions ({Object.values(g.captions ?? {}).filter(Boolean).length} of {g.photo_ids.length})</summary>
                          <p className="mt-1 text-muted">A line under each photo. It is also what screen readers read out, so describe what the photo shows. Optional.</p>
                          <div className="mt-2 space-y-2">
                            {g.photo_ids.map((id, i) => (
                              <TextField key={id} label={`Caption for photo ${i + 1}`} maxLength={140} value={g.captions?.[id] ?? ''} onChange={(e) => patchGallery(g.id, { captions: { ...g.captions, [id]: e.target.value } })} />
                            ))}
                          </div>
                        </details>
                      )}
                      <div className="flex flex-wrap items-center gap-2">
                        <Button size="sm" variant="secondary" disabled={g.photo_ids.length >= LIMITS.perGallery || total >= LIMITS.total} onClick={() => setPick({ kind: 'gallery', id: g.id })}>
                          Choose photos…
                        </Button>
                        <Button size="sm" variant="ghost" disabled={gi === 0} aria-label={`Move gallery ${gi + 1} up`} onClick={() => set('galleries', move(form.galleries, gi, -1))}>
                          Move up
                        </Button>
                        <Button size="sm" variant="ghost" disabled={gi === form.galleries.length - 1} aria-label={`Move gallery ${gi + 1} down`} onClick={() => set('galleries', move(form.galleries, gi, 1))}>
                          Move down
                        </Button>
                        <Button size="sm" variant="ghost" aria-label={`Remove gallery ${gi + 1}`} onClick={() => set('galleries', form.galleries.filter((x) => x.id !== g.id))}>
                          Remove gallery
                        </Button>
                        <span className="text-xs text-muted">{g.photo_ids.length} of {LIMITS.perGallery}</span>
                      </div>
                    </div>
                  ))}
                  {form.galleries.length < LIMITS.galleries && (
                    <Button size="sm" variant="secondary" onClick={() => set('galleries', [...form.galleries, { id: newId(), title: '', text: '', photo_ids: [] }])}>
                      Add a gallery
                    </Button>
                  )}
                  <p className="text-xs text-muted">If you later hide a photo or move it to the trash, it disappears from the page straight away. A photo you add stays unpublished until you publish again.</p>
                </Section>
              )}

              {tab === 'services' && (
                <Section title="Services" hint={`Up to ${LIMITS.services}. Prices are optional text such as “from 80,000”; nothing is calculated or charged here. Visitors use the enquiry form to ask for a quote.`}>
                  <ul className="space-y-3">
                    {form.services.map((s, i) => (
                      <li key={i} className="grid gap-2 rounded-lg border border-line p-3">
                        <input aria-label={`Service ${i + 1}: name`} placeholder="Wedding day" maxLength={60} className={inputCls} value={s.title} onChange={(e) => set('services', replaceAt(form.services, i, { ...s, title: e.target.value }))} />
                        <input aria-label={`Service ${i + 1}: price note`} placeholder="From 80,000 (optional)" maxLength={40} className={inputCls} value={s.from_text} onChange={(e) => set('services', replaceAt(form.services, i, { ...s, from_text: e.target.value }))} />
                        <textarea aria-label={`Service ${i + 1}: description`} placeholder="What is included" maxLength={400} rows={2} className="form-control w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-[15px]" value={s.text} onChange={(e) => set('services', replaceAt(form.services, i, { ...s, text: e.target.value }))} />
                        <div className="flex gap-2">
                          <Button size="sm" variant="ghost" disabled={i === 0} aria-label={`Move service ${i + 1} up`} onClick={() => set('services', move(form.services, i, -1))}>
                            Move up
                          </Button>
                          <Button size="sm" variant="ghost" disabled={i === form.services.length - 1} aria-label={`Move service ${i + 1} down`} onClick={() => set('services', move(form.services, i, 1))}>
                            Move down
                          </Button>
                          <Button size="sm" variant="ghost" aria-label={`Remove service ${i + 1}`} onClick={() => set('services', form.services.filter((_, j) => j !== i))}>
                            Remove
                          </Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                  {form.services.length < LIMITS.services && (
                    <Button size="sm" variant="secondary" onClick={() => set('services', [...form.services, { title: '', text: '', from_text: '' }])}>
                      Add a service
                    </Button>
                  )}
                </Section>
              )}

              {tab === 'words' && (
                <Section title="Testimonials" hint={`Up to ${LIMITS.testimonials}. Only quote people who have agreed to be quoted on a public page.`}>
                  <ul className="space-y-3">
                    {form.testimonials.map((t, i) => (
                      <li key={i} className="grid gap-2 rounded-lg border border-line p-3">
                        <textarea aria-label={`Testimonial ${i + 1}: quote`} placeholder="What they said" maxLength={500} rows={3} className="form-control w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-[15px]" value={t.quote} onChange={(e) => set('testimonials', replaceAt(form.testimonials, i, { ...t, quote: e.target.value }))} />
                        <input aria-label={`Testimonial ${i + 1}: name`} placeholder="Name, as they want it shown" maxLength={80} className={inputCls} value={t.name} onChange={(e) => set('testimonials', replaceAt(form.testimonials, i, { ...t, name: e.target.value }))} />
                        <input aria-label={`Testimonial ${i + 1}: detail`} placeholder="Wedding, 2026 (optional)" maxLength={80} className={inputCls} value={t.detail} onChange={(e) => set('testimonials', replaceAt(form.testimonials, i, { ...t, detail: e.target.value }))} />
                        <CheckField label="This person agreed to be quoted on my public page" checked={t.permission} onChange={(e) => set('testimonials', replaceAt(form.testimonials, i, { ...t, permission: e.target.checked }))} />
                        <div>
                          <Button size="sm" variant="ghost" aria-label={`Remove testimonial ${i + 1}`} onClick={() => set('testimonials', form.testimonials.filter((_, j) => j !== i))}>
                            Remove
                          </Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                  {form.testimonials.length < LIMITS.testimonials && (
                    <Button size="sm" variant="secondary" onClick={() => set('testimonials', [...form.testimonials, { quote: '', name: '', detail: '', permission: false }])}>
                      Add a testimonial
                    </Button>
                  )}
                </Section>
              )}

              {tab === 'contact' && (
                <>
                  <Section title="What visitors can see" hint="Nothing from your workspace profile is shown unless you tick it. The details are copied when you publish, so editing your profile later does not change the live page by itself.">
                    <CheckField label={`Show my e-mail${data.profile.email ? ` (${data.profile.email})` : ''}`} disabled={!data.profile.email} checked={form.contact.show_email} onChange={(e) => set('contact', { ...form.contact, show_email: e.target.checked })} hint={!data.profile.email ? 'Add a contact e-mail to your studio profile first.' : undefined} />
                    <CheckField label={`Show my phone${data.profile.phone ? ` (${data.profile.phone})` : ''}`} disabled={!data.profile.phone} checked={form.contact.show_phone} onChange={(e) => set('contact', { ...form.contact, show_phone: e.target.checked })} hint={!data.profile.phone ? 'Add a phone number to your studio profile first.' : undefined} />
                    <CheckField label={`Show my website${data.profile.website ? ` (${data.profile.website})` : ''}`} disabled={!data.profile.website} checked={form.contact.show_website} onChange={(e) => set('contact', { ...form.contact, show_website: e.target.checked })} hint={!data.profile.website ? 'Add a website to your studio profile first.' : undefined} />
                    <p className="text-sm text-muted">
                      Change these details in your{' '}
                      <Link to="/app/brand" className="font-medium text-brand-700 underline">
                        studio profile
                      </Link>
                      .
                    </p>
                  </Section>
                  <Section title="Business location" hint="Words only, such as “Pune, Maharashtra”. No map is loaded on your page.">
                    <TextField label="Location" value={form.contact.location_text} maxLength={160} onChange={(e) => set('contact', { ...form.contact, location_text: e.target.value })} />
                    <TextField label="Maps link (optional)" inputMode="url" value={form.contact.map_url ?? ''} maxLength={500} placeholder="https://maps.app.goo.gl/…" onChange={(e) => set('contact', { ...form.contact, map_url: e.target.value })} hint="A link from Google Maps, Apple Maps or OpenStreetMap. Visitors open it in their maps app; nothing from a maps site is loaded on the page." />
                  </Section>
                  <Section title="Social media" hint="Choose which of your profile’s social links to show.">
                    {SOCIAL_KEYS.filter((k) => data.profile.social[k]).length === 0 && <p className="text-sm text-muted">Your studio profile has no social links yet. Add them there first.</p>}
                    {SOCIAL_KEYS.filter((k) => data.profile.social[k]).map((k) => (
                      <CheckField key={k} label={SOCIAL_LABEL[k]} checked={form.social.includes(k)} onChange={(e) => set('social', e.target.checked ? [...form.social, k] : form.social.filter((x) => x !== k))} />
                    ))}
                  </Section>
                  <Section title="Enquiry form wording" hint={data.enquiry_enabled ? 'Shown above the form. Switch the form on or off under Address and search.' : 'The enquiry form is switched off (Address and search).'}>
                    <TextField label="Heading" value={form.enquiry_title} maxLength={80} placeholder="Ask about pricing or a date" onChange={(e) => set('enquiry_title', e.target.value)} />
                    <TextAreaField label="Introduction" rows={3} maxLength={400} value={form.enquiry_intro} placeholder="Tell me a little about what you have in mind and I will reply with availability and prices." onChange={(e) => set('enquiry_intro', e.target.value)} />
                  </Section>
                </>
              )}

              {tab === 'look' && (
                <Section title="Theme and fonts" hint="The same themes and fonts as your event galleries. Fonts are bundled with the app: nothing is loaded from another site.">
                  <fieldset>
                    <legend className="mb-2 text-sm font-medium">Theme</legend>
                    <div className="grid gap-2 sm:grid-cols-2">
                      {THEMES.map((t) => (
                        <label key={t.id} className="flex cursor-pointer items-start gap-3 rounded-lg border border-line p-3 has-[:checked]:border-brand-600 has-[:checked]:bg-brand-50 has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-brand-600">
                          <input type="radio" className="sr-only" name="Theme" checked={form.theme === t.id} onChange={() => set('theme', t.id as ThemeId)} />
                          <span aria-hidden="true" className="mt-0.5 flex shrink-0 overflow-hidden rounded border border-line-strong">
                            {[t[t.defaultMode].paper, t[t.defaultMode].ink, t[t.defaultMode].accent].map((c) => (
                              <span key={c} className="block h-6 w-3.5" style={{ background: c }} />
                            ))}
                          </span>
                          <span>
                            <span className="block text-sm font-medium">{t.label}</span>
                            <span className="block text-xs text-muted">{t.blurb}</span>
                          </span>
                        </label>
                      ))}
                    </div>
                  </fieldset>
                  <label className="block text-sm font-medium">
                    Headings
                    <select className={`${selectCls} mt-1.5`} value={form.heading_font} onChange={(e) => set('heading_font', e.target.value as HeadingFontId)}>
                      {HEADING_CHOICES.map((f) => (
                        <option key={f} value={f}>
                          {f === 'theme' ? `Theme default${theme.heading ? ` (${FONTS[theme.heading].label})` : ''}` : HEADING_LABEL[f]}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block text-sm font-medium">
                    Body text
                    <select className={`${selectCls} mt-1.5`} value={form.body_font} onChange={(e) => set('body_font', e.target.value as BodyFontId)}>
                      {BODY_CHOICES.map((f) => (
                        <option key={f} value={f}>
                          {BODY_LABEL[f]}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block text-sm font-medium">
                    Light or dark
                    <select className={`${selectCls} mt-1.5`} value={form.mode} onChange={(e) => set('mode', e.target.value as ModeId)}>
                      {MODES.map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.id === 'theme' ? `Theme default (${theme.defaultMode})` : m.label}
                        </option>
                      ))}
                    </select>
                  </label>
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
              )}
            </fieldset>
          </div>
        </div>

        <div className="order-first min-w-0 space-y-3 xl:order-none xl:sticky xl:top-4 xl:self-start">
          <div role="group" aria-label="Preview size" className="flex flex-wrap items-center gap-2">
            {DEVICES.map((d) => (
              <Button key={d.id} size="sm" variant={device === d.id ? 'primary' : 'secondary'} aria-pressed={device === d.id} onClick={() => setDevice(d.id)}>
                {d.label} {d.width}
              </Button>
            ))}
          </div>
          <ScaledFrame width={frame.width} label={`${frame.label} preview of the portfolio`}>
            <PortfolioView preview content={preview} studio={studioInfo} logoSrc={data.profile.has_logo ? `/api/workspaces/${org}/logo` : null} photoSrc={photoSrc}>
              {data.enquiry_enabled ? <SampleEnquiry /> : undefined}
            </PortfolioView>
          </ScaledFrame>
          <p className="text-xs text-muted">This is the same page visitors get, drawn with your draft and your own photos (photos that cannot be shown are left out). The enquiry form is a sample.</p>
        </div>
      </div>

      <div className="sticky bottom-3 z-10 flex flex-wrap items-center gap-1.5 rounded-xl border border-line-strong bg-surface p-2 shadow-md max-sm:static">
        <Button size="sm" onClick={() => save.mutate()} loading={save.isPending} disabled={!dirty || busy || !!clientProblem}>
          Save draft
        </Button>
        <Button
          size="sm"
          onClick={() => {
            setAgreed(false)
            setConfirm('publish')
          }}
          disabled={busy || !!blocker || (!dirty && data.status === 'published')}
        >
          {data.status === 'published' || data.status === 'changes' ? 'Publish changes…' : 'Publish…'}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setConfirm('unpublish')} disabled={busy || !data.live}>
          Switch the page off…
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setConfirm('discard')} disabled={busy || !dirty}>
          Discard changes
        </Button>
        {blocker && <span className="px-2 text-sm text-muted">{blocker}</span>}
      </div>

      {pick && (
      <PhotoPicker
        open
        title={pick?.kind === 'hero' ? 'Choose a cover photo' : pick?.kind === 'share' ? 'Choose a share picture' : 'Choose photos for this gallery'}
        single={pick?.kind !== 'gallery'}
        taken={pick?.kind === 'gallery' ? (pickGallery?.photo_ids ?? []) : []}
        room={pick?.kind === 'gallery' ? Math.max(0, Math.min(LIMITS.perGallery - (pickGallery?.photo_ids.length ?? 0), LIMITS.total - total)) : 1}
        onClose={() => setPick(null)}
        onPick={(ids) => {
          if (pick?.kind === 'hero') set('hero_asset_id', ids[0] ?? null)
          if (pick?.kind === 'share') set('seo', { ...form.seo, image_asset_id: ids[0] ?? null })
          if (pick?.kind === 'gallery') addPhotos(pick.id, ids)
          setPick(null)
        }}
      />
      )}

      <Dialog
        open={confirm === 'publish'}
        onClose={() => setConfirm(null)}
        title="Publish your portfolio?"
        size="md"
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirm(null)}>
              Cancel
            </Button>
            <Button loading={publish.isPending} disabled={!agreed} onClick={() => publish.mutate()}>
              Publish
            </Button>
          </>
        }
      >
        <div className="space-y-3 text-[15px]">
          <p className="text-muted">
            Anyone with your address will see this straight away{dirty ? ' (your unsaved changes are saved first)' : ''}: <strong>{total}</strong> photo{total === 1 ? '' : 's'} you chose, in web size.{data.indexable ? ' Search engines may list the page.' : ' Search engines are asked not to list it.'}
          </p>
          <CheckField label={data.authorization.text} checked={agreed} onChange={(e) => setAgreed(e.target.checked)} hint={data.authorization.last_confirmed_at ? `You confirmed this before on ${formatDateTime(data.authorization.last_confirmed_at)}. It is asked again every time you publish, and a record of who confirmed it, when, and for how many photos is kept.` : 'A record of who confirmed this, when, and for how many photos is kept.'} />
          {publish.error && <Alert>{publish.error.message}</Alert>}
        </div>
      </Dialog>
      <ConfirmDialog open={confirm === 'unpublish'} title="Switch the portfolio off?" confirmLabel="Switch it off" danger busy={unpublish.isPending} error={unpublish.error?.message} onConfirm={() => unpublish.mutate()} onClose={() => setConfirm(null)}>
        Your address shows “not available” until you publish again. Your draft and the enquiries you have received are kept.
      </ConfirmDialog>
      <ConfirmDialog
        open={confirm === 'discard'}
        title="Discard your changes?"
        confirmLabel="Discard"
        danger
        onConfirm={() => {
          setForm(workingContent(data))
          setConfirm(null)
        }}
        onClose={() => setConfirm(null)}
      >
        The form goes back to the last saved draft. This cannot be undone.
      </ConfirmDialog>
    </div>
  )
}
