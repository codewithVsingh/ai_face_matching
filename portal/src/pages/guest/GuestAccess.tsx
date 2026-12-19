import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { guest } from '../../api/guest'
import { Button, Card } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { useGuestSession } from '../../lib/session'

/** What this visit is allowed to do, and how to end it. Never shows the link or the password. */
export default function GuestAccess() {
  const s = useGuestSession().data
  const qc = useQueryClient()
  const navigate = useNavigate()
  const leave = useMutation({
    mutationFn: guest.exit,
    onSettled: () => {
      qc.removeQueries({ queryKey: ['guest'] })
      navigate('/guest/ended', { replace: true, state: { left: true } })
    },
  })
  if (!s) return null
  return (
    <div className="guest-page max-w-2xl">
      <h1 className="guest-serif text-3xl">Private access</h1>
      <Card className="mt-4">
        <dl className="space-y-3 text-[15px]">
          <div>
            <dt className="font-semibold">How you got in</dt>
            <dd className="text-muted">{s.access.kind === 'password' ? 'A private link protected by a password.' : 'A private link from the photographer.'}</dd>
          </div>
          <div>
            <dt className="font-semibold">What you can see</dt>
            <dd className="text-muted">{s.access.photo_scoped
                ? 'Only the one photo this link was made for.'
                : s.access.collection_scoped
                ? `Only the collection this link was made for${s.access.collection_title ? `: “${s.access.collection_title}”` : ''}.`
                : s.access.album_scoped
                  ? 'Only the album this link was made for.'
                  : 'The photos the photographer published to this link.'}</dd>
          </div>
          <div>
            <dt className="font-semibold">Downloads</dt>
            <dd className="text-muted">{s.can_download ? (s.download_quality === 'original' ? 'Allowed, full size.' : 'Allowed, web size.') : 'Not enabled on this link.'}</dd>
          </div>
          <div>
            <dt className="font-semibold">This visit ends</dt>
            <dd className="text-muted">{formatDateTime(s.expires_at)}, or sooner if the photographer turns the link off. Then you will need the link again.</dd>
          </div>
        </dl>
      </Card>
      <p className="mt-4 text-sm text-muted">Anyone with the link can see these photos, so share it only with people you trust. The photographer can switch it off at any time.</p>
      <Button className="mt-5" variant="secondary" loading={leave.isPending} onClick={() => leave.mutate()}>
        Leave this event
      </Button>
    </div>
  )
}
