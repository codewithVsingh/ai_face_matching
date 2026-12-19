import { useMutation, useQueryClient } from '@tanstack/react-query'
import { QRCodeCanvas } from 'qrcode.react'
import { useRef, useState } from 'react'
import { grants as grantsApi } from '../../api/photographer'
import type {
  CriticalGrantActionPayload,
  DownloadQuality,
  EventItem,
  Grant,
  GrantCreated,
  StaffActionOtp,
} from '../../api/types'
import { Alert, Badge, Button, CheckField, Dialog, SelectField, TextField, useToast } from '../../components/ui'
import { QrStudioDialog } from '../qr/QrStudioDialog'
import { can } from '../../lib/events'
import { useAlbums, useCollections } from '../../pages/app/queries'

type NewLinkProps = {
  event: EventItem
  open: boolean
  onClose: () => void
  onCreated: (g: GrantCreated) => void
  initialAlbumId?: string
  /** open with a collection already chosen (from the Collections tab) */
  initialCollectionId?: string
}

export function NewLinkDialog({ open, onClose, ...rest }: NewLinkProps) {
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={rest.initialAlbumId ? 'Share this album' : rest.initialCollectionId ? 'Share this collection' : 'Create a share link'}
      size="md"
    >
      <NewLinkForm onClose={onClose} {...rest} />
    </Dialog>
  )
}

// Mounted only while the dialog is open, so every new link starts from the safest defaults
// (downloads off, whole-event invite) instead of inheriting the previous link's choices.
function NewLinkForm({ event, onClose, onCreated, initialAlbumId = '', initialCollectionId = '' }: Omit<NewLinkProps, 'open'>) {
  const qc = useQueryClient()
  const albums = useAlbums(event.id)
  const collections = useCollections(event.id)
  const [kind, setKind] = useState<'invite' | 'password'>('invite')
  const [label, setLabel] = useState('')
  // what the link opens: nothing chosen = the whole event, else "album:<id>" or "collection:<id>"
  const [scope, setScope] = useState(initialAlbumId ? `album:${initialAlbumId}` : initialCollectionId ? `collection:${initialCollectionId}` : '')
  const albumId = scope.startsWith('album:') ? scope.slice(6) : ''
  const collectionId = scope.startsWith('collection:') ? scope.slice(11) : ''
  const chosenSet = collections.data?.find((c) => c.id === collectionId)
  const [expires, setExpires] = useState('')
  const [canDownload, setCanDownload] = useState(false)
  const [canUpload, setCanUpload] = useState(false)
  const [quality, setQuality] = useState<DownloadQuality>('web')
  const [requireOtp, setRequireOtp] = useState(false)
  const [password, setPassword] = useState('')
  const canDownloadPerm = can(event, 'links.download_toggle')
  const canOtpPerm = can(event, 'links.otp_toggle')
  const create = useMutation({
    mutationFn: () =>
      grantsApi.create(event.id, {
        kind,
        label: label.trim() || null,
        album_id: albumId || null,
        collection_id: collectionId || null,
        can_download: canDownload,
        can_upload: canUpload && !collectionId,
        download_quality: canDownload ? quality : 'web',
        require_otp: requireOtp,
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
          <input
            type="radio"
            name="kind"
            className="mt-1 accent-brand-600"
            checked={kind === 'invite'}
            onChange={() => setKind('invite')}
          />
          <span>
            <span className="block font-medium">Anyone with the link</span>
            <span className="text-sm text-muted">Simple to share by message or QR code.</span>
          </span>
        </label>
        <label className="flex items-start gap-3 rounded-lg border border-line p-3 has-[:checked]:border-brand-600 has-[:checked]:bg-brand-50">
          <input
            type="radio"
            name="kind"
            className="mt-1 accent-brand-600"
            checked={kind === 'password'}
            onChange={() => setKind('password')}
          />
          <span>
            <span className="block font-medium">Link + password</span>
            <span className="text-sm text-muted">Guests also need a password you give them separately.</span>
          </span>
        </label>
      </fieldset>
      {kind === 'password' && (
        <TextField
          label="Password"
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          hint="At least 8 characters. Share it separately from the link."
          error={password && pwBad ? 'Use at least 8 characters.' : null}
          maxLength={128}
        />
      )}
      <TextField
        label="Label (only you see it)"
        value={label}
        onChange={(e) => setLabel(e.target.value)}
        placeholder="Bride’s family"
        maxLength={100}
      />
      <SelectField
        label="What they can see"
        value={scope}
        onChange={(e) => setScope(e.target.value)}
        hint={
          chosenSet
            ? chosenSet.private
              ? 'A private collection: only this link shows these photos. Event and album links never do.'
              : 'Photos that are also in a private collection stay hidden, even here.'
            : undefined
        }
      >
        <option value="">Whole event</option>
        {albums.data?.map((a) => (
          <option key={a.id} value={`album:${a.id}`}>
            Album: {a.title}
          </option>
        ))}
        {collections.data?.map((c) => (
          <option key={c.id} value={`collection:${c.id}`}>
            Collection: {c.title}
            {c.private ? ' (private)' : ''}
          </option>
        ))}
      </SelectField>
      <TextField
        label="Expires (optional)"
        type="datetime-local"
        value={expires}
        onChange={(e) => setExpires(e.target.value)}
        hint="After this time the link stops working."
      />
      {canDownloadPerm && (
        <CheckField
          label="Allow downloads"
          hint="Guests can save single photos or a ZIP of everything they can see."
          checked={canDownload}
          onChange={(e) => setCanDownload(e.target.checked)}
        />
      )}
      {canDownloadPerm && canDownload && (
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
      {!collectionId && (
        <CheckField
          label="Let guests add their own photos"
          hint="Guests see an “Add photos” page. Nothing they add is shown to anyone until you approve it under Needs approval."
          checked={canUpload}
          onChange={(e) => setCanUpload(e.target.checked)}
        />
      )}
      {canOtpPerm && (
        <CheckField
          label="Require an e-mail code (test mode)"
          hint="Guests enter an e-mail address and a 6-digit code before viewing. Sending e-mail is not built yet: the code is shown on screen, so it does not prove who they are. Not available on a live server."
          checked={requireOtp}
          onChange={(e) => setRequireOtp(e.target.checked)}
        />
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

export function LinkReadyDialog({ created, event, onClose }: { created: GrantCreated | null; event: EventItem; onClose: () => void }) {
  const toast = useToast()
  const [studio, setStudio] = useState(false)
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
      a.download = created?.album_id ? 'album-qr.png' : 'event-qr.png'
      a.click()
      URL.revokeObjectURL(a.href)
    })
  }
  const close = () => {
    setStudio(false)
    onClose()
  }
  return (
    <>
    <QrStudioDialog created={studio ? created : null} event={event} onClose={() => setStudio(false)} />
    <Dialog
      open={created !== null && !studio}
      onClose={() => {
        if (!studio) close() // opening the poster window closes this one on purpose: keep the link
      }}
      title="Your link is ready"
      size="md"
      footer={<Button onClick={close}>Done</Button>}
    >
      {created && (
        <div className="space-y-4">
          {created.can_reopen ? (
            <Alert tone="good">
              You can open this link, download its QR code, or design a poster again anytime from{' '}
              <strong>View link &amp; QR</strong> without breaking already-printed venue QR codes.
            </Alert>
          ) : (
            <Alert tone="warn">
              Copy it now. For security the link is shown <strong>only once</strong> - we keep just a
              fingerprint of it. If you lose it, create a new link and revoke this one.
            </Alert>
          )}
          <div className="flex gap-2">
            <input
              readOnly
              value={url}
              aria-label="Share link"
              onFocus={(e) => e.currentTarget.select()}
              className="h-11 min-w-0 flex-1 rounded-lg border border-line-strong bg-paper px-3 text-sm"
            />
            <Button variant="secondary" onClick={copy}>
              Copy
            </Button>
          </div>
          {created.kind === 'password' && (
            <p className="text-sm text-muted">Guests will also be asked for the password you chose.</p>
          )}
          <div className="flex flex-col items-center gap-3 rounded-xl bg-paper p-4">
            <QRCodeCanvas
              ref={canvas}
              value={url}
              size={216}
              marginSize={2}
              level="M"
              title="QR code for the share link"
            />
            <div className="flex flex-wrap justify-center gap-2">
              <Button size="sm" onClick={() => setStudio(true)}>
                Design poster &amp; share
              </Button>
              <Button size="sm" variant="secondary" onClick={downloadQr}>
                Download QR code
              </Button>
            </div>
          </div>
        </div>
      )}
    </Dialog>
    </>
  )
}

type CriticalProps = {
  grant: Grant | null
  action: 'revoke' | 'replace'
  scopeLabel: string
  busy?: boolean
  error?: string | null
  onClose: () => void
  onConfirm: (payload: CriticalGrantActionPayload) => void
}

export function CriticalGrantActionDialog({
  grant,
  action,
  scopeLabel,
  busy,
  error,
  onClose,
  onConfirm,
}: CriticalProps) {
  return (
    <Dialog
      open={grant !== null}
      onClose={onClose}
      title={action === 'revoke' ? 'Revoke this share link?' : 'Replace this share link & QR code?'}
      size="md"
    >
      {grant && (
        <CriticalGrantActionForm
          key={`${action}:${grant.id}`}
          grant={grant}
          action={action}
          scopeLabel={scopeLabel}
          busy={busy}
          error={error}
          onClose={onClose}
          onConfirm={onConfirm}
        />
      )}
    </Dialog>
  )
}

function CriticalGrantActionForm({
  grant,
  action,
  scopeLabel,
  busy,
  error,
  onClose,
  onConfirm,
}: Omit<CriticalProps, 'grant'> & { grant: Grant }) {
  const expectedWord = action === 'revoke' ? 'REVOKE' : 'REPLACE'
  const [mode, setMode] = useState<'text' | 'otp'>('text')
  const [acknowledged, setAcknowledged] = useState(false)
  const [confirmText, setConfirmText] = useState('')
  const [reason, setReason] = useState('')
  const [challenge, setChallenge] = useState<StaffActionOtp | null>(null)
  const [otpCode, setOtpCode] = useState('')

  const sendOtp = useMutation({
    mutationFn: () => grantsApi.requestActionOtp(grant.id, action),
    onSuccess: (res) => {
      setChallenge(res)
      setOtpCode('')
    },
  })

  const typedMatch = confirmText.trim().toUpperCase() === expectedWord
  const otpMatch = challenge !== null && otpCode.trim().length === 6
  const canSubmit = acknowledged && (mode === 'text' ? typedMatch : otpMatch)

  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        if (!canSubmit) return
        onConfirm({
          reason: reason.trim() || null,
          ...(mode === 'text'
            ? { confirm_text: confirmText.trim().toUpperCase() }
            : { otp_code: otpCode.trim(), challenge_token: challenge?.challenge_token }),
        })
      }}
    >
      <Alert tone="bad">
        <p className="font-semibold">Critical action — affects live guests and printed QR codes</p>
        <p className="mt-1">
          {action === 'revoke'
            ? `Revoking “${grant.label ?? 'Untitled link'}” immediately disconnects all guests using it and deletes their saved match lists and ZIPs. This cannot be undone.`
            : `Replacing “${grant.label ?? 'Untitled link'}” permanently invalidates the current link and QR code, disconnects active guests, and deletes their saved match lists.${grant.kind === 'password' ? ' The new link keeps the same password.' : ''}`}
        </p>
        <p className="mt-1.5 font-medium">
          If you or organisers printed this QR code on banners, table cards, or signage at the event venue,
          every printed scan will stop working immediately.
          {action === 'replace' && ' Use “View link & QR” instead if you only want to view or re-download the current QR code.'}
        </p>
      </Alert>

      <div className="rounded-xl border border-line bg-paper p-3 text-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-medium text-ink">{grant.label ?? 'Untitled link'}</span>
          <Badge tone={grant.active_sessions > 0 ? 'bad' : 'neutral'}>
            {grant.active_sessions} active guest{grant.active_sessions === 1 ? '' : 's'} right now
          </Badge>
        </div>
        <p className="mt-1 text-xs text-muted">
          Scope: {scopeLabel} · {grant.visits} visit{grant.visits === 1 ? '' : 's'} · {grant.searches} selfie search{grant.searches === 1 ? '' : 'es'}
        </p>
      </div>

      <TextField
        label="Reason (optional, saved for audit & safety review)"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder={action === 'revoke' ? 'e.g. Link shared outside guest list' : 'e.g. Reissuing new venue standee QR'}
        maxLength={250}
      />

      <CheckField
        label="I understand that all previously printed QR codes and shared links will stop working immediately"
        checked={acknowledged}
        onChange={(e) => setAcknowledged(e.target.checked)}
      />

      <div className="space-y-3 rounded-xl border border-line p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wide text-muted">
            Verification required
          </span>
          <button
            type="button"
            className="text-xs font-medium text-brand-600 underline-offset-2 hover:underline"
            onClick={() => {
              setMode((m) => (m === 'text' ? 'otp' : 'text'))
              setConfirmText('')
              setOtpCode('')
            }}
          >
            {mode === 'text' ? 'Use a one-time code instead (test mode)' : `Type ${expectedWord} instead`}
          </button>
        </div>

        {mode === 'text' ? (
          <TextField
            label={`Type ${expectedWord} to confirm`}
            value={confirmText}
            onChange={(e) => setConfirmText(e.target.value)}
            placeholder={expectedWord}
            autoComplete="off"
          />
        ) : (
          <div className="space-y-3">
            {!challenge ? (
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs text-muted">
                  Sending e-mail is not built yet, so the code is shown on screen.
                </p>
                <Button type="button" size="sm" variant="secondary" loading={sendOtp.isPending} onClick={() => sendOtp.mutate()}>
                  Show a test code
                </Button>
              </div>
            ) : (
              <>
                <p className="text-xs text-muted">
                  Test code for <strong className="text-ink">{challenge.contact}</strong>. Nothing was e-mailed.
                </p>
                {challenge.test_otp && (
                  <div className="flex items-center justify-between gap-3 rounded-xl border border-brand-200 bg-brand-50 px-3 py-2 text-sm text-brand-900">
                    <div>
                      <span className="block text-[10px] font-semibold uppercase tracking-wider text-brand-700">
                        Test OTP
                      </span>
                      <strong className="font-mono text-base tracking-widest tabular-nums">{challenge.test_otp}</strong>
                    </div>
                    <Button type="button" size="sm" variant="secondary" onClick={() => setOtpCode(challenge.test_otp ?? '')}>
                      Use code
                    </Button>
                  </div>
                )}
                <TextField
                  label="6-digit verification OTP"
                  inputMode="numeric"
                  maxLength={6}
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value.replace(/\D+/g, '').slice(0, 6))}
                  placeholder="Enter 6-digit OTP"
                />
              </>
            )}
            {sendOtp.error && <Alert>{sendOtp.error.message}</Alert>}
          </div>
        )}
      </div>

      {error && <Alert>{error}</Alert>}

      <div className="flex justify-end gap-2 pt-1">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" variant={action === 'revoke' ? 'danger' : 'primary'} loading={busy} disabled={!canSubmit}>
          {action === 'revoke' ? 'Revoke link' : 'Replace link'}
        </Button>
      </div>
    </form>
  )
}
