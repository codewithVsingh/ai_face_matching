import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useOutletContext, useSearchParams } from 'react-router'
import { grants as grantsApi } from '../../api/photographer'
import type { CriticalGrantActionPayload, EventItem, Grant, GrantCreated } from '../../api/types'
import {
  Alert,
  Badge,
  Button,
  Card,
  Dialog,
  EmptyState,
  Icon,
  PageSpinner,
  Pager,
  Switch,
  useClientPagination,
  useToast,
} from '../../components/ui'
import { AccessControlsCard } from '../../features/sharing/AccessControlsCard'
import { CriticalGrantActionDialog, LinkReadyDialog, NewLinkDialog } from '../../features/sharing/ShareLinkDialogs'
import { can } from '../../lib/events'
import { formatDate, formatDateTime } from '../../lib/format'
import { useAlbums, useCollections, useGrants } from './queries'

function formatTimeOnly(iso: string | null | undefined): string {
  if (!iso) return ''
  return new Date(iso).toLocaleTimeString(undefined, { timeStyle: 'short' })
}

function InfoTip({ label, children }: { label: string; children: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null)
  const updatePos = (el: HTMLElement) => {
    const r = el.getBoundingClientRect()
    const left = Math.min(window.innerWidth - 280, Math.max(12, r.left - 8))
    setPos({ top: r.bottom + 8, left })
  }
  return (
    <span
      className="relative inline-flex align-middle"
      onMouseEnter={(e) => {
        updatePos(e.currentTarget)
        setOpen(true)
      }}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        type="button"
        aria-label={label}
        aria-expanded={open}
        onClick={(e) => {
          updatePos(e.currentTarget)
          setOpen((v) => !v)
        }}
        onBlur={() => setOpen(false)}
        className="inline-flex size-5 items-center justify-center rounded-full text-muted transition-colors hover:bg-paper hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
      >
        <Icon name="info" className="size-3.5" />
      </button>
      {open && pos && (
        <div
          role="tooltip"
          style={{ top: pos.top, left: pos.left }}
          className="fixed z-[90] w-64 rounded-xl border border-line bg-surface p-3 text-left text-xs leading-relaxed text-ink shadow-xl"
        >
          {children}
        </div>
      )}
    </span>
  )
}

function statusOf(g: Grant): { label: string; tone: 'good' | 'warn' | 'bad' } {
  if (g.revoked_at) return { label: 'Revoked', tone: 'bad' }
  if (g.expires_at && new Date(g.expires_at) <= new Date()) return { label: 'Expired', tone: 'warn' }
  return { label: 'Active', tone: 'good' }
}

export default function EventSharing() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const grants = useGrants(event.id)
  const grantsPage = useClientPagination(grants.data ?? [], 20)
  const albums = useAlbums(event.id)
  const collections = useCollections(event.id)
  const [params, setParams] = useSearchParams()
  const forCollection = params.get('collection') ?? ''
  const canCreate = can(event, 'links.create')
  const canQr = can(event, 'links.qr')
  const canDownloadToggle = can(event, 'links.download_toggle')
  const canOtpToggle = can(event, 'links.otp_toggle')
  const canReplace = can(event, 'links.replace')
  const canRevoke = can(event, 'links.revoke')
  const activity = useQuery({ queryKey: ['activity', event.id], queryFn: () => grantsApi.activity(event.id) })
  // "Make a link for it" on the Collections tab arrives with ?collection=<id>
  const [creating, setCreating] = useState(!!forCollection && canCreate)
  const [created, setCreated] = useState<GrantCreated | null>(null)
  const [legacyExplain, setLegacyExplain] = useState<Grant | null>(null)
  const [revoking, setRevoking] = useState<Grant | null>(null)
  const [replacing, setReplacing] = useState<Grant | null>(null)
  const replace = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: CriticalGrantActionPayload }) =>
      grantsApi.replace(id, payload),
    onSuccess: (fresh) => {
      qc.invalidateQueries({ queryKey: ['grants', event.id] })
      qc.invalidateQueries({ queryKey: ['activity', event.id] })
      setReplacing(null)
      setCreated(fresh)
    },
  })
  const revoke = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: CriticalGrantActionPayload }) =>
      grantsApi.revoke(id, payload),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['grants', event.id] })
      qc.invalidateQueries({ queryKey: ['activity', event.id] })
      setRevoking(null)
      toast.show('Link revoked. Guests using it were signed out.', 'success')
    },
  })
  const reveal = useMutation({
    mutationFn: (id: string) => grantsApi.reveal(id),
    onSuccess: (fresh) => setCreated(fresh),
    onError: (e) => toast.show(e.message, 'error'),
  })
  const patchGrant = useMutation({
    mutationFn: ({ id, body }: { id: string; body: { can_download?: boolean; can_upload?: boolean; require_otp?: boolean } }) =>
      grantsApi.patch(id, body),
    onSuccess: (updated, vars) => {
      qc.invalidateQueries({ queryKey: ['grants', event.id] })
      toast.show(
        vars.body.can_download !== undefined
          ? updated.can_download
            ? 'Guest downloads enabled for this link.'
            : 'Guest downloads turned off for this link.'
          : vars.body.can_upload !== undefined
            ? updated.can_upload
              ? 'Guests can add photos through this link. You approve each one first.'
              : 'Guests can no longer add photos through this link.'
          : updated.require_otp
            ? 'E-mail code required for this link (test mode: nothing is e-mailed yet).'
            : 'E-mail code turned off for this link.',
        'success',
      )
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const scopeTitle = (g: Grant) => {
    if (g.asset_id) return 'One photo'
    if (g.collection_id) {
      const c = collections.data?.find((x) => x.id === g.collection_id)
      return `Collection: ${c?.title ?? 'removed'}${c?.private ? ' (private)' : ''}`
    }
    return g.album_id ? (albums.data?.find((a) => a.id === g.album_id)?.title ?? 'Album') : 'Whole event'
  }
  const a = activity.data

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="flex items-center gap-1.5 text-[15px] text-muted">
          <span>Share gallery links &amp; QR posters, manage downloads, or ask guests for an e-mail code (test mode).</span>
          <InfoTip label="Sharing tips">
            Create separate links for each audience (e.g. venue standees vs family) so you can enable downloads,
            e-mail codes, or revoke individual links independently.
          </InfoTip>
        </p>
        {canCreate && (
          <Button disabled={event.state !== 'active'} onClick={() => setCreating(true)}>
            New link
          </Button>
        )}
      </div>

      {grants.isPending && <PageSpinner />}
      {grants.error && <Alert>{grants.error.message}</Alert>}
      {grants.data?.length === 0 && (
        <EmptyState
          title="No links yet"
          action={
            canCreate ? (
              <Button disabled={event.state !== 'active'} onClick={() => setCreating(true)}>
                Create your first link
              </Button>
            ) : undefined
          }
        >
          Until you create one, nobody but you can see these photos.
        </EmptyState>
      )}

      {grants.data && grants.data.length > 0 && (
        <div
          className="relative overflow-x-auto rounded-2xl border border-line bg-surface shadow-[0_1px_2px_rgb(15_23_42/0.04)]"
          role="region"
          aria-label="Sharing links table"
          tabIndex={0}
        >
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Share links for this event</caption>
            <thead className="border-b border-line bg-paper/45 text-xs uppercase tracking-wider text-muted">
              <tr>
                <th scope="col" className="px-4 py-3 font-medium">
                  Link
                </th>
                <th scope="col" className="whitespace-nowrap px-4 py-3 font-medium">
                  Shows
                </th>
                <th scope="col" className="whitespace-nowrap px-4 py-3 font-medium">
                  Expires
                </th>
                <th scope="col" className="whitespace-nowrap px-4 py-3 font-medium">
                  Status
                </th>
                <th scope="col" className="whitespace-nowrap px-4 py-3 font-medium">
                  In use
                </th>
                <th scope="col" className="whitespace-nowrap px-4 py-3 text-right font-medium">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {grantsPage.items.map((g) => {
                const st = statusOf(g)
                const downloadDesc = g.can_download
                  ? g.download_quality === 'original'
                    ? 'Full-size originals (EXIF stripped)'
                    : 'Web-size downloads (with watermark)'
                  : 'Downloads disabled'
                return (
                  <tr key={g.id} className="transition-colors hover:bg-paper/40">
                    <td className="min-w-[16rem] px-4 py-3.5 align-middle">
                      <div className="flex items-center gap-1.5">
                        <span className="font-semibold text-ink">{g.label ?? 'Untitled link'}</span>
                        {g.kind === 'password' && <Badge tone="neutral">Password</Badge>}
                        {g.proof_client && <Badge tone="accent">Proofing: {g.proofing_title}</Badge>}
                        {g.can_reopen === false && !g.revoked_at && (
                          <Badge tone="warn">Legacy</Badge>
                        )}
                        <InfoTip label={`Details for ${g.label ?? 'link'}`}>
                          <p className="font-semibold text-ink">{g.label ?? 'Untitled link'}</p>
                          <ul className="mt-1.5 space-y-1 text-muted">
                            <li>Access: {g.kind === 'password' ? 'Link + password' : 'Anyone with link'}</li>
                            <li>Downloads: {downloadDesc}</li>
                            <li>Guest photos: {g.can_upload ? 'Allowed (you approve each one)' : 'Not allowed'}</li>
                            <li>E-mail code (test mode): {g.require_otp ? 'Required' : 'Off'}</li>
                            {g.created_by_name && <li>Created by: {g.created_by_name}</li>}
                            {g.can_reopen === false && !g.revoked_at && (
                              <li className="text-amber-700">
                                Created before QR recovery. Replace once to view URL &amp; QR anytime.
                              </li>
                            )}
                            {g.revoked_at && g.revoke_reason && (
                              <li className="text-ink">Reason: {g.revoke_reason}</li>
                            )}
                          </ul>
                        </InfoTip>
                      </div>
                      {g.revoked_at ? (
                        <p className="mt-1 truncate text-xs text-muted">
                          {g.replaced_by_id ? 'Replaced' : 'Revoked'}
                          {g.revoked_by_name ? (
                            <>
                              {' '}
                              by <strong className="font-medium text-ink">{g.revoked_by_name}</strong>
                            </>
                          ) : null}
                          {' · '}
                          {formatDate(g.revoked_at)}
                          {g.revoke_reason ? ` · Reason: ${g.revoke_reason}` : ''}
                        </p>
                      ) : (
                        <div className="mt-2 flex flex-wrap items-center gap-4 text-xs text-muted">
                          <label className="inline-flex items-center gap-1.5 whitespace-nowrap">
                            <Switch
                              checked={g.can_download}
                              disabled={!canDownloadToggle || patchGrant.isPending || event.state !== 'active'}
                              label={`Allow downloads for ${g.label ?? 'link'}`}
                              onChange={(next) => patchGrant.mutate({ id: g.id, body: { can_download: next } })}
                            />
                            <span className="font-medium text-ink">Allow downloads</span>
                          </label>
                          {!g.asset_id && !g.proof_client && !g.collection_id && (
                            <label className="inline-flex items-center gap-1.5 whitespace-nowrap">
                              <Switch
                                checked={Boolean(g.can_upload)}
                                disabled={patchGrant.isPending || event.state !== 'active'}
                                label={`Let guests add photos for ${g.label ?? 'link'}`}
                                onChange={(next) => patchGrant.mutate({ id: g.id, body: { can_upload: next } })}
                              />
                              <span className="font-medium text-ink">Guests add photos</span>
                            </label>
                          )}
                          <label className="inline-flex items-center gap-1.5 whitespace-nowrap">
                            <Switch
                              checked={Boolean(g.require_otp)}
                              disabled={!canOtpToggle || patchGrant.isPending || event.state !== 'active'}
                              label={`Require an e-mail code for ${g.label ?? 'link'}`}
                              onChange={(next) => patchGrant.mutate({ id: g.id, body: { require_otp: next } })}
                            />
                            <span className="font-medium text-ink">E-mail code (test)</span>
                          </label>
                        </div>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 align-middle text-ink">{scopeTitle(g)}</td>
                    <td className="whitespace-nowrap px-4 py-3.5 align-middle">
                      {g.expires_at ? (
                        <div>
                          <span className="block font-medium text-ink">{formatDate(g.expires_at)}</span>
                          <span className="block text-xs text-muted">{formatTimeOnly(g.expires_at)}</span>
                        </div>
                      ) : (
                        <span className="text-muted">Never</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 align-middle">
                      <Badge tone={st.tone}>{st.label}</Badge>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 align-middle">
                      <span className="block font-medium text-ink">
                        {g.active_sessions} guest{g.active_sessions === 1 ? '' : 's'}
                      </span>
                      <span className="mt-0.5 inline-flex items-center gap-1 text-xs text-muted">
                        <span>
                          {g.visits} visit{g.visits === 1 ? '' : 's'} · {g.searches} search{g.searches === 1 ? '' : 'es'}
                        </span>
                        {g.last_visit_at && (
                          <InfoTip label={`Last activity for ${g.label ?? 'link'}`}>
                            Last visit: {formatDateTime(g.last_visit_at)}
                          </InfoTip>
                        )}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 text-right align-middle">
                      {!g.revoked_at && (
                        <div className="inline-flex items-center justify-end gap-1.5">
                          {canQr && (
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => (g.can_reopen !== false ? reveal.mutate(g.id) : setLegacyExplain(g))}
                              loading={reveal.isPending && reveal.variables === g.id}
                              aria-label={`View link and QR for ${g.label ?? 'link'}`}
                            >
                              <Icon name="qr" className="size-3.5" />
                              <span>View link &amp; QR</span>
                            </Button>
                          )}
                          {canReplace && (
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => setReplacing(g)}
                              disabled={event.state !== 'active'}
                              aria-label={`Replace ${g.label ?? 'link'} and make a QR code`}
                            >
                              Replace &amp; QR
                            </Button>
                          )}
                          {canRevoke && (
                            <Button
                              size="sm"
                              variant="ghost"
                              className="text-red-700 hover:bg-red-50 hover:text-red-800"
                              onClick={() => setRevoking(g)}
                              aria-label={`Revoke ${g.label ?? 'link'}`}
                            >
                              Revoke
                            </Button>
                          )}
                        </div>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          <Pager
            offset={grantsPage.offset}
            limit={grantsPage.limit}
            total={grantsPage.total}
            onPage={grantsPage.setOffset}
          />
        </div>
      )}

      {canDownloadToggle && <AccessControlsCard event={event} />}

      {a && (
        <Card>
          <h2 className="font-display text-lg font-semibold">Guest activity</h2>
          <dl className="mt-3 grid grid-cols-2 gap-4 sm:grid-cols-4">
            {[
              ['Visits', a.guest_sessions],
              ['Open right now', a.active_guest_sessions],
              ['Selfie searches', a.searches],
              ['Face-match consents', `${a.consents_active} active / ${a.consents_withdrawn} ended`],
            ].map(([k, v]) => (
              <div key={k}>
                <dt className="text-sm text-muted">{k}</dt>
                <dd className="mt-0.5 text-xl font-semibold">{v}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-3 text-xs text-muted">
            Anonymous counts only — selfies are never stored. For charts, QR scan breakdowns, and downloads see{' '}
            <Link to="../analytics" relative="path" className="font-medium text-ink underline">
              Analytics
            </Link>
            .
          </p>
        </Card>
      )}

      <NewLinkDialog
        event={event}
        open={creating}
        initialCollectionId={forCollection}
        onClose={() => {
          setCreating(false)
          if (forCollection) setParams({}, { replace: true })
        }}
        onCreated={(g) => {
          setCreating(false)
          setCreated(g)
        }}
      />
      <LinkReadyDialog created={created} event={event} onClose={() => setCreated(null)} />
      <Dialog
        open={legacyExplain !== null}
        onClose={() => setLegacyExplain(null)}
        title="Legacy link cannot be reopened"
        size="sm"
        footer={
          <>
            <Button variant="ghost" onClick={() => setLegacyExplain(null)}>
              Close
            </Button>
            <Button
              disabled={event.state !== 'active'}
              onClick={() => {
                if (legacyExplain) {
                  setReplacing(legacyExplain)
                  setLegacyExplain(null)
                }
              }}
            >
              Upgrade with Replace &amp; QR
            </Button>
          </>
        }
      >
        <div className="space-y-2.5 text-sm text-muted">
          <p>
            “{legacyExplain?.label ?? 'Untitled link'}” was created before permanent QR recovery was enabled, so
            only a one-way cryptographic hash was stored.
          </p>
          <p>
            Use <strong>Upgrade with Replace &amp; QR</strong> once to generate a new link whose URL and QR poster
            can always be viewed again anytime — or create a fresh <strong>New link</strong> instead if guests are
            actively scanning printed posters for this link right now.
          </p>
        </div>
      </Dialog>
      <CriticalGrantActionDialog
        grant={replacing}
        action="replace"
        scopeLabel={replacing ? scopeTitle(replacing) : ''}
        busy={replace.isPending}
        error={replace.error?.message}
        onClose={() => {
          setReplacing(null)
          replace.reset()
        }}
        onConfirm={(payload) => replacing && replace.mutate({ id: replacing.id, payload })}
      />
      <CriticalGrantActionDialog
        grant={revoking}
        action="revoke"
        scopeLabel={revoking ? scopeTitle(revoking) : ''}
        busy={revoke.isPending}
        error={revoke.error?.message}
        onClose={() => {
          setRevoking(null)
          revoke.reset()
        }}
        onConfirm={(payload) => revoking && revoke.mutate({ id: revoking.id, payload })}
      />
    </div>
  )
}
