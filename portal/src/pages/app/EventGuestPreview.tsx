import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useOutletContext } from 'react-router'
import { designApi, guestPreview } from '../../api/photographer'
import type { DownloadQuality, EventItem, Grant } from '../../api/types'
import { Alert, Button, Card, CheckField, useToast } from '../../components/ui'
import { useAlbums, useCollections, useGrants } from './queries'

const live = (g: Grant) => !g.revoked_at && (!g.expires_at || new Date(g.expires_at) > new Date())
const selectCls = 'select-control h-10 w-full rounded-lg border border-line-strong bg-surface pl-3 pr-9 text-sm'

/** What a guest sees at each of this event's links that is not an ordinary open link. The preview cannot play these screens, so they are told here in words. */
function LinkStates({ grants }: { grants: Grant[] }) {
  const rows = grants
    .map((g) => {
      const name = g.label || (g.kind === 'password' ? 'Password link' : 'Invite link')
      if (g.revoked_at) return { id: g.id, name, state: 'Switched off', says: 'The guest sees “This link isn’t working any more” and is told to ask you for a new link or QR code.' }
      if (g.expires_at && new Date(g.expires_at) <= new Date()) return { id: g.id, name, state: 'Ended', says: 'The guest sees “This link isn’t working any more” and is told it may have expired.' }
      if (g.kind === 'password') return { id: g.id, name, state: 'Asks for a password', says: 'The guest types the password you gave them before anything is shown. Too many wrong tries pause the link for a while.' }
      if (g.require_otp) return { id: g.id, name, state: 'Asks for a one-time code', says: 'The guest receives a code by e-mail or text message and types it before anything is shown.' }
      return null
    })
    .filter((x): x is { id: string; name: string; state: string; says: string } => x !== null)
  if (rows.length === 0) return null
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">What guests see at your other links</h2>
      <ul className="mt-2 divide-y divide-line" role="list">
        {rows.map((r) => (
          <li key={r.id} className="py-2 text-sm">
            <p>
              <strong>{r.name}</strong> <span className="text-muted">· {r.state}</span>
            </p>
            <p className="text-muted">{r.says}</p>
          </li>
        ))}
      </ul>
    </Card>
  )
}

/** See the guest portal exactly as a link would show it, without using or revealing any link. */
export default function EventGuestPreview() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const toast = useToast()
  const grants = useGrants(event.id)
  const albums = useAlbums(event.id)
  const collections = useCollections(event.id)
  // only people who may design can see (or open) a draft; for everyone else this simply never shows
  const design = useQuery({ queryKey: ['design', event.id], queryFn: () => designApi.get(event.id), retry: false })
  const links = (grants.data ?? []).filter(live)
  const [source, setSource] = useState<string>('custom') // a link id, or "custom"
  const [scope, setScope] = useState('') // "", "album:<id>" or "collection:<id>"
  const [draft, setDraft] = useState(false)
  const [download, setDownload] = useState(false)
  const [quality, setQuality] = useState<DownloadQuality>('web')
  const active = event.state === 'active'
  const hasDraft = design.data?.has_draft ?? false

  const start = useMutation({
    mutationFn: ({ mobile }: { mobile: boolean }) => {
      // open the window now, inside the click, so the browser does not block it
      const w = window.open('', '_blank', mobile ? 'popup=yes,width=420,height=860' : undefined)
      // the live design is the default: the field is only sent when the photographer asks for the draft
      const which = draft && hasDraft ? ({ design: 'draft' } as const) : {}
      return guestPreview
        .start(
          event.id,
          source === 'custom'
            ? {
                album_id: scope.startsWith('album:') ? scope.slice(6) : null,
                collection_id: scope.startsWith('collection:') ? scope.slice(11) : null,
                can_download: download,
                download_quality: quality,
                ...which,
              }
            : { grant_id: source, ...which },
        )
        .then((r) => {
          if (w) w.location.href = r.path
          else window.location.assign(r.path)
          return r
        })
        .catch((e) => {
          w?.close()
          throw e
        })
    },
    onSuccess: () => toast.show('Preview opened. It ends in two hours or when you close it.', 'success'),
  })

  return (
    <div className="max-w-2xl space-y-5">
      <p className="text-[15px] text-muted">
        Open the guest portal as a guest would see it, on a phone-sized window or a full tab. It uses a temporary preview session: no link is created or shown, nothing you do counts as guest activity, and face matching is switched off.
      </p>
      {!active && <Alert>This event is {event.state}, so it can’t be previewed.</Alert>}
      <Card>
        <label className="block text-sm font-medium">
          What should the preview match?
          <select className={`${selectCls} mt-1`} value={source} onChange={(e) => setSource(e.target.value)}>
            {links.map((g) => (
              <option key={g.id} value={g.id}>
                Same as the link “{g.label || (g.kind === 'password' ? 'Password link' : 'Invite link')}”
                {g.album_id ? ' (one album)' : ''}
                {g.collection_id ? ' (one collection)' : ''}
              </option>
            ))}
            <option value="custom">Custom settings</option>
          </select>
        </label>
        {source === 'custom' && (
          <div className="mt-4 space-y-3">
            <label className="block text-sm font-medium">
              What the preview shows
              <select className={`${selectCls} mt-1`} value={scope} onChange={(e) => setScope(e.target.value)}>
                <option value="">Whole event</option>
                {(albums.data ?? []).map((a) => (
                  <option key={a.id} value={`album:${a.id}`}>
                    Album: {a.title}
                  </option>
                ))}
                {(collections.data ?? []).map((c) => (
                  <option key={c.id} value={`collection:${c.id}`}>
                    Collection: {c.title}
                    {c.private ? ' (private)' : ''}
                  </option>
                ))}
              </select>
            </label>
            <CheckField label="Allow downloads" checked={download} onChange={(e) => setDownload(e.target.checked)} />
            {download && (
              <label className="block text-sm font-medium">
                Download size
                <select className={`${selectCls} mt-1`} value={quality} onChange={(e) => setQuality(e.target.value as DownloadQuality)}>
                  <option value="web">Web size</option>
                  <option value="original">Full size</option>
                </select>
              </label>
            )}
          </div>
        )}
        {hasDraft && (
          <div className="mt-4">
            <CheckField
              label="Show the unpublished design"
              hint="Opens the gallery with your draft design. Guests keep seeing the published one until you publish."
              checked={draft}
              onChange={(e) => setDraft(e.target.checked)}
            />
          </div>
        )}
        <div className="mt-5 flex flex-wrap gap-2">
          <Button disabled={!active} loading={start.isPending} onClick={() => start.mutate({ mobile: true })}>
            Preview on mobile
          </Button>
          <Button variant="secondary" disabled={!active || start.isPending} onClick={() => start.mutate({ mobile: false })}>
            Preview on desktop
          </Button>
        </div>
        {start.error && <Alert className="mt-3">{start.error.message}</Alert>}
      </Card>
      <LinkStates grants={grants.data ?? []} />
      <p className="text-sm text-muted">
        Opening a preview signs this browser out of any guest visit it had. The preview is always a working gallery; what a guest sees when a link is switched off or has ended is written out above, and you can try a real link in a private window.
      </p>
    </div>
  )
}
