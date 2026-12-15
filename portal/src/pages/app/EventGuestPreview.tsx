import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { useOutletContext } from 'react-router'
import { guestPreview } from '../../api/photographer'
import type { DownloadQuality, EventItem, Grant } from '../../api/types'
import { Alert, Button, Card, CheckField, useToast } from '../../components/ui'
import { useAlbums, useGrants } from './queries'

const live = (g: Grant) => !g.revoked_at && (!g.expires_at || new Date(g.expires_at) > new Date())
const selectCls = 'h-10 w-full rounded-lg border border-line-strong bg-surface px-2 text-sm'

/** See the guest portal exactly as a link would show it, without using or revealing any link. */
export default function EventGuestPreview() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const toast = useToast()
  const grants = useGrants(event.id)
  const albums = useAlbums(event.id)
  const links = (grants.data ?? []).filter(live)
  const [source, setSource] = useState<string>('custom') // a link id, or "custom"
  const [album, setAlbum] = useState('')
  const [download, setDownload] = useState(false)
  const [quality, setQuality] = useState<DownloadQuality>('web')
  const active = event.state === 'active'

  const start = useMutation({
    mutationFn: ({ mobile }: { mobile: boolean }) => {
      // open the window now, inside the click, so the browser does not block it
      const w = window.open('', '_blank', mobile ? 'popup=yes,width=420,height=860' : undefined)
      return guestPreview
        .start(event.id, source === 'custom' ? { album_id: album || null, can_download: download, download_quality: quality } : { grant_id: source })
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
              </option>
            ))}
            <option value="custom">Custom settings</option>
          </select>
        </label>
        {source === 'custom' && (
          <div className="mt-4 space-y-3">
            <label className="block text-sm font-medium">
              Album
              <select className={`${selectCls} mt-1`} value={album} onChange={(e) => setAlbum(e.target.value)}>
                <option value="">Whole event</option>
                {(albums.data ?? []).map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.title}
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
      <p className="text-sm text-muted">
        Opening a preview signs this browser out of any guest visit it had. Expired or revoked states can’t be previewed; test those with a real link in a private window.
      </p>
    </div>
  )
}
