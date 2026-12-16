import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useOutletContext, useSearchParams } from 'react-router'
import { grants as grantsApi } from '../../api/photographer'
import type { EventItem, Grant, GrantCreated } from '../../api/types'
import {
  Alert,
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  PageSpinner,
  useToast,
} from '../../components/ui'
import { LinkReadyDialog, NewLinkDialog } from '../../features/sharing/ShareLinkDialogs'
import { formatDateTime } from '../../lib/format'
import { useAlbums, useCollections, useGrants } from './queries'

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
  const albums = useAlbums(event.id)
  const collections = useCollections(event.id)
  const [params, setParams] = useSearchParams()
  const forCollection = params.get('collection') ?? ''
  const activity = useQuery({ queryKey: ['activity', event.id], queryFn: () => grantsApi.activity(event.id) })
  // "Make a link for it" on the Collections tab arrives with ?collection=<id>
  const [creating, setCreating] = useState(!!forCollection)
  const [created, setCreated] = useState<GrantCreated | null>(null)
  const [revoking, setRevoking] = useState<Grant | null>(null)
  const [replacing, setReplacing] = useState<Grant | null>(null)
  const replace = useMutation({
    mutationFn: (g: Grant) => grantsApi.replace(g.id),
    onSuccess: (fresh) => {
      qc.invalidateQueries({ queryKey: ['grants', event.id] })
      qc.invalidateQueries({ queryKey: ['activity', event.id] })
      setReplacing(null)
      setCreated(fresh)
    },
  })
  const revoke = useMutation({
    mutationFn: (id: string) => grantsApi.revoke(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['grants', event.id] })
      qc.invalidateQueries({ queryKey: ['activity', event.id] })
      setRevoking(null)
      toast.show('Link revoked. Guests using it were signed out.', 'success')
    },
  })
  const scopeTitle = (g: Grant) => {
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
        <p className="max-w-xl text-[15px] text-muted">
          Create an event or album link, protect it with a password, then download its QR code. Use a separate
          link for each audience so you can revoke access independently.
        </p>
        <Button disabled={event.state !== 'active'} onClick={() => setCreating(true)}>
          New link
        </Button>
      </div>

      {grants.isPending && <PageSpinner />}
      {grants.error && <Alert>{grants.error.message}</Alert>}
      {grants.data?.length === 0 && (
        <EmptyState
          title="No links yet"
          action={
            <Button disabled={event.state !== 'active'} onClick={() => setCreating(true)}>
              Create your first link
            </Button>
          }
        >
          Until you create one, nobody but you can see these photos.
        </EmptyState>
      )}

      {grants.data && grants.data.length > 0 && (
        <div
          className="relative overflow-x-auto rounded-2xl border border-line bg-surface"
          role="region"
          aria-label="Sharing links table"
          tabIndex={0}
        >
          <table className="w-full min-w-[40rem] text-left text-[15px]">
            <caption className="sr-only">Share links for this event</caption>
            <thead className="border-b border-line text-sm text-muted">
              <tr>
                <th scope="col" className="px-4 py-3 font-medium">
                  Link
                </th>
                <th scope="col" className="px-4 py-3 font-medium">
                  Shows
                </th>
                <th scope="col" className="px-4 py-3 font-medium">
                  Expires
                </th>
                <th scope="col" className="px-4 py-3 font-medium">
                  Status
                </th>
                <th scope="col" className="px-4 py-3 font-medium">
                  In use
                </th>
                <th scope="col" className="px-4 py-3">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {grants.data.map((g) => {
                const st = statusOf(g)
                return (
                  <tr key={g.id}>
                    <td className="px-4 py-3">
                      <span className="font-medium">{g.label ?? 'Untitled link'}</span>
                      {g.proof_client && (
                        <span className="ml-2 align-middle">
                          <Badge tone="accent">Proofing: {g.proofing_title}</Badge>
                        </span>
                      )}
                      <span className="mt-0.5 block text-sm text-muted">
                        {g.kind === 'password' ? 'Link + password' : 'Anyone with the link'}
                        {g.can_download
                          ? g.download_quality === 'original'
                            ? ' · full-size downloads'
                            : ' · web-size downloads'
                          : ''}
                      </span>
                    </td>
                    <td className="px-4 py-3">{scopeTitle(g)}</td>
                    <td className="px-4 py-3 text-sm">
                      {g.expires_at ? formatDateTime(g.expires_at) : 'Never'}
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={st.tone}>{st.label}</Badge>
                    </td>
                    <td className="px-4 py-3 text-sm">
                      {g.active_sessions} guest{g.active_sessions === 1 ? '' : 's'}
                      <span className="mt-0.5 block text-xs text-muted">
                        {g.visits} visit{g.visits === 1 ? '' : 's'} · {g.searches} search{g.searches === 1 ? '' : 'es'}
                        {g.last_visit_at ? ` · last ${formatDateTime(g.last_visit_at)}` : ''}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right">
                      {!g.revoked_at && (
                        <div className="flex justify-end gap-2">
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => setReplacing(g)}
                            disabled={event.state !== 'active'}
                            aria-label={`Replace ${g.label ?? 'link'} and make a QR code`}
                          >
                            Replace &amp; QR
                          </Button>
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => setRevoking(g)}
                            aria-label={`Revoke ${g.label ?? 'link'}`}
                          >
                            Revoke
                          </Button>
                        </div>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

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
          <p className="mt-3 text-sm text-muted">
            Counts only. Submitted selfies are not stored. Consent evidence can reference a temporary guest
            session. Each link’s visits and searches are kept after guest sessions end; for charts, sources (QR or link)
            and downloads see{' '}
            <Link to="../analytics" relative="path" className="underline">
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
      <ConfirmDialog
        open={replacing !== null}
        title="Replace this link?"
        confirmLabel="Replace link"
        busy={replace.isPending}
        error={replace.error?.message}
        onClose={() => setReplacing(null)}
        onConfirm={() => replacing && replace.mutate(replacing)}
      >
        <p>
          A link’s secret is shown only once, so a QR code for “{replacing?.label ?? 'this link'}” can only be made
          from a new link. The new link has the same settings{replacing?.kind === 'password' ? ' and the same password' : ''}. The old
          link stops working now: guests using it are signed out and their saved “my photos” lists are deleted.
        </p>
      </ConfirmDialog>
      <ConfirmDialog
        open={revoking !== null}
        title="Revoke this link?"
        confirmLabel="Revoke link"
        danger
        busy={revoke.isPending}
        error={revoke.error?.message}
        onClose={() => setRevoking(null)}
        onConfirm={() => revoking && revoke.mutate(revoking.id)}
      >
        <p>
          Guests who are using “{revoking?.label ?? 'this link'}” are signed out immediately and their saved
          “my photos” lists are deleted. This can’t be undone - you can create a new link at any time.
        </p>
      </ConfirmDialog>
    </div>
  )
}
