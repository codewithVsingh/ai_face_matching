import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { QRCodeCanvas } from 'qrcode.react'
import { useRef, useState } from 'react'
import { useOutletContext } from 'react-router'
import { grants as grantsApi } from '../../api/photographer'
import type { DownloadQuality, EventItem, Grant, GrantCreated } from '../../api/types'
import { Alert, Badge, Button, Card, CheckField, ConfirmDialog, Dialog, EmptyState, PageSpinner, SelectField, TextField, useToast } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { useAlbums, useGrants } from './queries'

function statusOf(g: Grant): { label: string; tone: 'good' | 'warn' | 'bad' } {
  if (g.revoked_at) return { label: 'Revoked', tone: 'bad' }
  if (g.expires_at && new Date(g.expires_at) <= new Date()) return { label: 'Expired', tone: 'warn' }
  return { label: 'Active', tone: 'good' }
}

type NewLinkProps = { event: EventItem; open: boolean; onClose: () => void; onCreated: (g: GrantCreated) => void }

function NewLinkDialog({ open, onClose, ...rest }: NewLinkProps) {
  return (
    <Dialog open={open} onClose={onClose} title="Create a share link" size="md">
      <NewLinkForm onClose={onClose} {...rest} />
    </Dialog>
  )
}

// Mounted only while the dialog is open, so every new link starts from the safest defaults
// (downloads off, whole-event invite) instead of inheriting the previous link's choices.
function NewLinkForm({ event, onClose, onCreated }: Omit<NewLinkProps, 'open'>) {
  const qc = useQueryClient()
  const albums = useAlbums(event.id)
  const [kind, setKind] = useState<'invite' | 'password'>('invite')
  const [label, setLabel] = useState('')
  const [albumId, setAlbumId] = useState('')
  const [expires, setExpires] = useState('')
  const [canDownload, setCanDownload] = useState(false)
  const [quality, setQuality] = useState<DownloadQuality>('web')
  const [password, setPassword] = useState('')
  const create = useMutation({
    mutationFn: () =>
      grantsApi.create(event.id, {
        kind,
        label: label.trim() || null,
        album_id: albumId || null,
        can_download: canDownload,
        download_quality: canDownload ? quality : 'web',
        expires_at: expires ? new Date(expires).toISOString() : null,
        password: kind === 'password' ? password : undefined,
      }),
    onSuccess: (g) => {
      qc.invalidateQueries({ queryKey: ['grants', event.id] })
      onCreated(g)
    },
  })
  const pwBad = kind === 'password' && password.length < 8
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        create.mutate()
      }}
      className="space-y-4"
    >
      <fieldset className="space-y-2">
        <legend className="mb-1.5 text-sm font-medium">Who can open it</legend>
        <label className="flex items-start gap-3 rounded-lg border border-line p-3 has-[:checked]:border-brand-600 has-[:checked]:bg-brand-50">
          <input type="radio" name="kind" className="mt-1 accent-brand-600" checked={kind === 'invite'} onChange={() => setKind('invite')} />
          <span>
            <span className="block font-medium">Anyone with the link</span>
            <span className="text-sm text-muted">Simple to share by message or QR code.</span>
          </span>
        </label>
        <label className="flex items-start gap-3 rounded-lg border border-line p-3 has-[:checked]:border-brand-600 has-[:checked]:bg-brand-50">
          <input type="radio" name="kind" className="mt-1 accent-brand-600" checked={kind === 'password'} onChange={() => setKind('password')} />
          <span>
            <span className="block font-medium">Link + password</span>
            <span className="text-sm text-muted">Guests also need a password you give them separately.</span>
          </span>
        </label>
      </fieldset>
      {kind === 'password' && (
        <TextField
          label="Password"
          type="text"
          autoComplete="off"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          hint="At least 8 characters. Share it separately from the link."
          error={password && pwBad ? 'Use at least 8 characters.' : null}
          maxLength={128}
        />
      )}
      <TextField label="Label (only you see it)" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Bride’s family" maxLength={100} />
      <SelectField label="What they can see" value={albumId} onChange={(e) => setAlbumId(e.target.value)}>
        <option value="">Whole event</option>
        {albums.data?.map((a) => (
          <option key={a.id} value={a.id}>
            Album: {a.title}
          </option>
        ))}
      </SelectField>
      <TextField label="Expires (optional)" type="datetime-local" value={expires} onChange={(e) => setExpires(e.target.value)} hint="After this time the link stops working." />
      <CheckField
        label="Allow downloads"
        hint="Guests can save single photos or a ZIP of everything they can see."
        checked={canDownload}
        onChange={(e) => setCanDownload(e.target.checked)}
      />
      {canDownload && (
        <SelectField
          label="What a download contains"
          value={quality}
          onChange={(e) => setQuality(e.target.value as DownloadQuality)}
          hint={
            quality === 'original'
              ? 'The full-resolution file with location, camera and other hidden details removed (the picture itself is untouched). Never watermarked.'
              : 'Web-size copy with your watermark, if you set one in Settings. Location data removed.'
          }
        >
          <option value="web">Web size (with watermark)</option>
          <option value="original">Full-size original (details removed)</option>
        </SelectField>
      )}
      {create.error && <Alert>{create.error.message}</Alert>}
      <div className="flex justify-end gap-2 pt-1">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" loading={create.isPending} disabled={pwBad}>
          Create link
        </Button>
      </div>
    </form>
  )
}

function LinkReadyDialog({ created, onClose }: { created: GrantCreated | null; onClose: () => void }) {
  const toast = useToast()
  const canvas = useRef<HTMLCanvasElement>(null)
  const url = created ? `${window.location.origin}${created.path}` : ''
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url)
      toast.show('Link copied.', 'success')
    } catch {
      toast.show('Copy failed - select the link and copy it manually.', 'error')
    }
  }
  const downloadQr = () => {
    canvas.current?.toBlob((blob) => {
      if (!blob) return
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = 'event-qr.png'
      a.click()
      URL.revokeObjectURL(a.href)
    })
  }
  return (
    <Dialog open={created !== null} onClose={onClose} title="Your link is ready" size="md" footer={<Button onClick={onClose}>Done</Button>}>
      {created && (
        <div className="space-y-4">
          <Alert tone="warn">
            Copy it now. For security the link is shown <strong>only once</strong> - we keep just a fingerprint of it. If you lose it, create a new link and revoke this one.
          </Alert>
          <div className="flex gap-2">
            <input readOnly value={url} aria-label="Share link" onFocus={(e) => e.currentTarget.select()} className="h-11 min-w-0 flex-1 rounded-lg border border-line-strong bg-paper px-3 text-sm" />
            <Button variant="secondary" onClick={copy}>
              Copy
            </Button>
          </div>
          {created.kind === 'password' && <p className="text-sm text-muted">Guests will also be asked for the password you chose.</p>}
          <div className="flex flex-col items-center gap-3 rounded-xl bg-paper p-4">
            <QRCodeCanvas ref={canvas} value={url} size={216} marginSize={2} level="M" title="QR code for the share link" />
            <Button size="sm" variant="secondary" onClick={downloadQr}>
              Download QR code
            </Button>
          </div>
        </div>
      )}
    </Dialog>
  )
}

export default function EventSharing() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const grants = useGrants(event.id)
  const albums = useAlbums(event.id)
  const activity = useQuery({ queryKey: ['activity', event.id], queryFn: () => grantsApi.activity(event.id) })
  const [creating, setCreating] = useState(false)
  const [created, setCreated] = useState<GrantCreated | null>(null)
  const [revoking, setRevoking] = useState<Grant | null>(null)
  const revoke = useMutation({
    mutationFn: (id: string) => grantsApi.revoke(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['grants', event.id] })
      qc.invalidateQueries({ queryKey: ['activity', event.id] })
      setRevoking(null)
      toast.show('Link revoked. Guests using it were signed out.', 'success')
    },
  })
  const albumTitle = (id: string | null) => (id ? (albums.data?.find((a) => a.id === id)?.title ?? 'Album') : 'Whole event')
  const a = activity.data

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-xl text-[15px] text-muted">
          Guests need a link (or its QR code) to see anything. Make one per audience - families, vendors, the wedding party - so you can revoke them separately.
        </p>
        <Button disabled={event.state !== 'active'} onClick={() => setCreating(true)}>
          New link
        </Button>
      </div>

      {grants.isPending && <PageSpinner />}
      {grants.error && <Alert>{grants.error.message}</Alert>}
      {grants.data?.length === 0 && (
        <EmptyState title="No links yet" action={<Button onClick={() => setCreating(true)}>Create your first link</Button>}>
          Until you create one, nobody but you can see these photos.
        </EmptyState>
      )}

      {grants.data && grants.data.length > 0 && (
        <div className="relative overflow-x-auto rounded-2xl border border-line bg-surface">
          <table className="w-full min-w-[40rem] text-left text-[15px]">
            <caption className="sr-only">Share links for this event</caption>
            <thead className="border-b border-line text-sm text-muted">
              <tr>
                <th scope="col" className="px-4 py-3 font-medium">Link</th>
                <th scope="col" className="px-4 py-3 font-medium">Shows</th>
                <th scope="col" className="px-4 py-3 font-medium">Expires</th>
                <th scope="col" className="px-4 py-3 font-medium">Status</th>
                <th scope="col" className="px-4 py-3 font-medium">In use</th>
                <th scope="col" className="px-4 py-3"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {grants.data.map((g) => {
                const st = statusOf(g)
                return (
                  <tr key={g.id}>
                    <td className="px-4 py-3">
                      <span className="font-medium">{g.label ?? 'Untitled link'}</span>
                      <span className="mt-0.5 block text-sm text-muted">
                        {g.kind === 'password' ? 'Link + password' : 'Anyone with the link'}
                        {g.can_download ? (g.download_quality === 'original' ? ' · full-size downloads' : ' · web-size downloads') : ''}
                      </span>
                    </td>
                    <td className="px-4 py-3">{albumTitle(g.album_id)}</td>
                    <td className="px-4 py-3 text-sm">{g.expires_at ? formatDateTime(g.expires_at) : 'Never'}</td>
                    <td className="px-4 py-3">
                      <Badge tone={st.tone}>{st.label}</Badge>
                    </td>
                    <td className="px-4 py-3 text-sm">{g.active_sessions} guest{g.active_sessions === 1 ? '' : 's'}</td>
                    <td className="px-4 py-3 text-right">
                      {!g.revoked_at && (
                        <Button size="sm" variant="secondary" onClick={() => setRevoking(g)} aria-label={`Revoke ${g.label ?? 'link'}`}>
                          Revoke
                        </Button>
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
          <p className="mt-3 text-sm text-muted">Counts only. Guests are anonymous and no selfies are kept.</p>
        </Card>
      )}

      <NewLinkDialog
        event={event}
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={(g) => {
          setCreating(false)
          setCreated(g)
        }}
      />
      <LinkReadyDialog created={created} onClose={() => setCreated(null)} />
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
          Guests who are using “{revoking?.label ?? 'this link'}” are signed out immediately and their saved “my photos” lists are deleted. This can’t be undone - you can create a new link at any time.
        </p>
      </ConfirmDialog>
    </div>
  )
}
