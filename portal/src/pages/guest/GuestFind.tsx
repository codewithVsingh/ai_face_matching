import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { guest } from '../../api/guest'
import { ApiError } from '../../api/http'
import { Alert, Button, Card, CheckField, ConfirmDialog, EmptyState, PageSpinner, useToast } from '../../components/ui'
import { GuestDownloads } from '../../features/exports/GuestDownloads'
import { SelfieCamera } from '../../features/selfie/SelfieCamera'
import { selfieAdvice, toSelfieJpeg } from '../../features/selfie/imageUtils'
import { useGuestSession } from '../../lib/session'
import { GuestPhotos } from './GuestPhotos'
import { useGuestMatches } from './hooks'

type View = 'auto' | 'search' | 'results'

function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 429) return e.message.includes('session') ? 'You’ve used all of your face searches for this visit.' : 'Too many searches right now. Please wait a little and try again.'
    if (e.code === 'face_search_disabled') return 'Face matching has been switched off for this event. You can still browse every photo.'
    if (e.code === 'notice_changed') return 'The consent notice was updated. Please read it and agree again.'
    if (e.code === 'selfie_rejected') return selfieAdvice(e.reason, e.message)
    if (e.code === 'preview_only') return 'Face matching is switched off in preview, so nothing is recorded as a guest.'
    if (e.status === 503) return 'Face matching is temporarily unavailable. Please try again in a few minutes, or browse the albums.'
    if (e.status === 413) return 'That photo is too large. Try a smaller one.'
    return e.message
  }
  return 'We couldn’t process that photo. Try another one.'
}

/** More photos are still being added or scanned, so a search now can miss some. */
function FreshnessNote({ count }: { count: number }) {
  return (
    <Alert tone="neutral" className="mb-4">
      {count} photo{count === 1 ? ' is' : 's are'} still being prepared, so this search may not include {count === 1 ? 'it' : 'them'} yet. Search again in a little while to catch up.
    </Alert>
  )
}

export default function GuestFind() {
  const qc = useQueryClient()
  const toast = useToast()
  const session = useGuestSession().data
  const matches = useGuestMatches()
  const notice = useQuery({ queryKey: ['guest', 'notice'], queryFn: guest.notice, staleTime: Infinity })
  const fileInput = useRef<HTMLInputElement>(null)

  const [view, setView] = useState<View>('auto')
  const [camera, setCamera] = useState(false)
  const [selfie, setSelfie] = useState<Blob | null>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const [agree, setAgree] = useState(false)
  const [confirmWithdraw, setConfirmWithdraw] = useState(false)

  // The preview URL is created when a selfie is chosen and revoked when it is replaced, dropped or the page closes.
  const previewRef = useRef<string | null>(null)
  const chooseSelfie = (blob: Blob | null) => {
    if (previewRef.current) URL.revokeObjectURL(previewRef.current)
    previewRef.current = blob ? URL.createObjectURL(blob) : null
    setSelfie(blob)
    setPreview(previewRef.current)
    if (blob) search.reset() // a new photo starts clean; the last photo's error no longer applies
  }
  useEffect(
    () => () => {
      if (previewRef.current) URL.revokeObjectURL(previewRef.current)
    },
    [],
  )

  const consented = session?.face_search.consent_given ?? false
  const pending = session?.face_search.photos_pending ?? 0
  const remaining = session?.face_search.searches_remaining ?? 0

  const search = useMutation({
    mutationFn: async () => {
      if (!selfie || !notice.data) throw new Error('missing')
      const jpeg = await toSelfieJpeg(selfie) // resized + metadata-free, entirely in the browser
      return guest.search(jpeg, agree || consented, notice.data.version)
    },
    onSuccess: (result) => {
      qc.setQueryData(['guest', 'matches'], result)
      qc.invalidateQueries({ queryKey: ['guest', 'session'] })
      chooseSelfie(null) // the photo is gone from this page as soon as the search is done
      setView('results')
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === 'notice_changed') {
        setAgree(false)
        qc.invalidateQueries({ queryKey: ['guest', 'notice'] })
      }
      qc.invalidateQueries({ queryKey: ['guest', 'session'] })
    },
  })

  const withdraw = useMutation({
    mutationFn: guest.withdraw,
    onSuccess: () => {
      qc.setQueryData(['guest', 'matches'], { count: 0, matches: [] })
      qc.invalidateQueries({ queryKey: ['guest', 'session'] })
      setAgree(false)
      setConfirmWithdraw(false)
      chooseSelfie(null) // consent is withdrawn, so the face must not linger on this page either
      search.reset()
      setView('search')
      toast.show('Consent withdrawn. Your matches were deleted.', 'success')
    },
  })

  if (!session) return null
  if (!session.face_search.available || session.access.preview)
    return (
      <EmptyState title="Face matching isn’t available for this event" action={<Link to="/guest/albums" className="text-brand-700 underline">Browse albums</Link>}>
        The photographer hasn’t turned it on. You can still look through every photo in the albums.
      </EmptyState>
    )
  if (matches.isPending || notice.isPending) return <PageSpinner />

  const count = matches.data?.count ?? 0
  const effective: View = view === 'auto' ? (count > 0 ? 'results' : 'search') : view

  if (effective === 'results') {
    const list = matches.data?.matches ?? []
    return (
      <div className="guest-page">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-display text-2xl font-semibold">{count > 0 ? `We found ${count} photo${count === 1 ? '' : 's'} of you` : 'No matches this time'}</h2>
            <p className="mt-1 text-sm text-muted">Matching can miss photos (side views, sunglasses, far away) and is not perfect - browse the albums too.</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => setView('search')} disabled={remaining === 0}>
              Try another selfie
            </Button>
            <Button variant="ghost" onClick={() => setConfirmWithdraw(true)}>
              Delete results &amp; withdraw consent
            </Button>
          </div>
        </div>
        {pending > 0 && <FreshnessNote count={pending} />}
        {count > 0 && <GuestDownloads scope="matches" count={count} label={`Download my ${count} photo${count === 1 ? '' : 's'} as ZIP`} />}
        {count === 0 ? (
          <EmptyState title="We didn’t find you yet">
            You may not be in this event’s photos, or the photographer is still adding more. Try a different selfie, or browse the albums.
          </EmptyState>
        ) : (
          <GuestPhotos items={list} label="Photos of you" />
        )}
        <ConfirmDialog
          open={confirmWithdraw}
          title="Withdraw consent?"
          confirmLabel="Withdraw and delete"
          danger
          busy={withdraw.isPending}
          error={withdraw.error?.message}
          onClose={() => setConfirmWithdraw(false)}
          onConfirm={() => withdraw.mutate()}
        >
          <p>Your list of matched photos is deleted and face matching stops for you. You can still browse the albums, and you can agree again later.</p>
        </ConfirmDialog>
      </div>
    )
  }

  // ---- search view ----
  const needsConsent = !consented
  const canSearch = !!selfie && (consented || agree) && remaining > 0 && !search.isPending
  return (
    <div className="guest-page mx-auto max-w-2xl space-y-5">
      <div>
        <h2 className="font-display text-2xl font-semibold">Find my photos</h2>
        <p className="mt-1 text-[15px] text-muted">Take a selfie and we’ll show the photos from this event that match your face. Nothing leaves this event.</p>
      </div>

      {pending > 0 && <FreshnessNote count={pending} />}

      {needsConsent && (
        <Card>
          <h3 className="font-semibold">Before we start</h3>
          <p className="mt-2 text-[15px] leading-relaxed text-muted">{notice.data?.text}</p>
          <CheckField className="mt-4" label="I understand and agree to face matching for this event." checked={agree} onChange={(e) => setAgree(e.target.checked)} />
          <p className="mt-2 text-xs text-muted">Notice version {notice.data?.version}.</p>
        </Card>
      )}

      <Card>
        <h3 className="font-semibold">Your selfie</h3>
        {camera ? (
          <div className="mt-3">
            <SelfieCamera
              onCancel={() => setCamera(false)}
              onCapture={(b) => {
                chooseSelfie(b)
                setCamera(false)
              }}
            />
          </div>
        ) : preview ? (
          <div className="mt-3 flex flex-col items-center gap-3">
            <img src={preview} alt="Your selfie, shown only on this page" className="size-56 rounded-2xl object-cover" />
            <Button variant="ghost" size="sm" onClick={() => chooseSelfie(null)}>
              Use a different photo
            </Button>
          </div>
        ) : (
          <div className="mt-3 flex flex-wrap gap-2">
            <Button onClick={() => setCamera(true)}>Use camera</Button>
            <Button variant="secondary" onClick={() => fileInput.current?.click()}>
              Upload a photo
            </Button>
            <input
              ref={fileInput}
              type="file"
              accept="image/*"
              capture="user"
              className="sr-only"
              aria-label="Choose a selfie from your device"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) chooseSelfie(f)
                e.target.value = ''
              }}
            />
          </div>
        )}
        <p className="mt-3 text-xs text-muted">Only you in the picture, face the light, no sunglasses. The photo is used for this search and then discarded.</p>
      </Card>

      {search.error && <Alert>{errorText(search.error)}</Alert>}
      <div className="flex flex-wrap items-center gap-3">
        <Button size="lg" onClick={() => search.mutate()} disabled={!canSearch} loading={search.isPending}>
          {search.isPending ? 'Searching…' : 'Find my photos'}
        </Button>
        {count > 0 && (
          <Button variant="ghost" onClick={() => setView('results')}>
            Back to my results
          </Button>
        )}
        <span className="text-sm text-muted">{remaining} search{remaining === 1 ? '' : 'es'} left this visit</span>
      </div>
    </div>
  )
}
