import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { guest, guestExtras } from '../../api/guest'
import { ApiError, isPaused } from '../../api/http'
import { Alert, Button, Card, PageSpinner, TextField } from '../../components/ui'
import { APP_NAME } from '../../lib/brand'
import { PausedNotice } from './PausedNotice'

type View = 'entering' | 'password' | 'invalid' | 'throttled' | 'error' | 'paused'

/**
 * `/g/:token` - what a QR code or shared link opens. `mode="return"` is `/g/r/:token`, the link in an
 * e-mail alert: it opens the same gallery under the same rules (it is as private as the link itself).
 */
export default function GuestEnter({ mode = 'link' }: { mode?: 'link' | 'return' }) {
  const { token = '' } = useParams()
  // a QR code made in QR Studio adds ?s=qr to the address it encodes; the only thing it changes is the visit count's source
  const fromQr = useSearchParams()[0].get('s') === 'qr'
  const [pausedNote, setPausedNote] = useState<string | null>(null)
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [view, setView] = useState<View>('entering')
  const [password, setPassword] = useState('')
  const [wrong, setWrong] = useState(false)
  const started = useRef(false)

  const enter = useMutation({
    mutationFn: (pw?: string) => (mode === 'return' ? guestExtras.returnToGallery(token, pw) : guest.enter(token, pw, fromQr ? 'qr' : undefined)),
    onSuccess: (session) => {
      qc.removeQueries({ queryKey: ['guest'] })
      qc.setQueryData(['guest', 'session'], session)
      navigate('/guest', { replace: true }) // the secret token leaves the address bar / history
    },
    onError: (e) => {
      if (isPaused(e)) {
        setPausedNote((e as ApiError).message)
        setView('paused')
      } else if (e instanceof ApiError && e.status === 401 && e.code === 'password_required') setView('password')
      else if (e instanceof ApiError && e.status === 401 && e.code === 'wrong_password') {
        setView('password')
        setWrong(true)
      }
      else if (e instanceof ApiError && e.status === 404) setView('invalid')
      else if (e instanceof ApiError && e.status === 429) setView('throttled')
      else setView('error')
    },
  })

  useEffect(() => {
    if (started.current) return // React StrictMode runs effects twice in development
    started.current = true
    enter.mutate(undefined)
  }, [enter])

  if (view === 'entering') return <PageSpinner label="Opening your gallery" />
  if (view === 'paused')
    return (
      <PausedNotice
        note={pausedNote}
        onRetry={() => {
          setView('entering')
          enter.mutate(password || undefined)
        }}
      />
    )

  return (
    <div className="mx-auto max-w-md px-4 py-16">
      <p className="text-center font-display text-lg font-semibold">{APP_NAME}</p>
      {view === 'password' && (
        <Card className="mt-6">
          <h1 className="font-display text-2xl font-semibold">This gallery is password protected</h1>
          <p className="mt-1 text-[15px] text-muted">Ask the person who shared the link for the password.</p>
          <form
            className="mt-5 space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              setWrong(false)
              enter.mutate(password)
            }}
          >
            <TextField label="Password" type="password" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} autoFocus required error={wrong ? 'That password isn’t right.' : null} />
            <Button type="submit" size="lg" className="w-full" loading={enter.isPending}>
              Open gallery
            </Button>
          </form>
        </Card>
      )}
      {view === 'invalid' && (
        <Card className="mt-6">
          <h1 className="font-display text-2xl font-semibold">This link isn’t working</h1>
          <p className="mt-2 text-[15px] text-muted">
            {mode === 'return'
              ? 'It may have expired, the photographer may have switched the gallery link off, or you may have unsubscribed. Ask the photographer for a new link or QR code.'
              : 'It may have expired, been switched off by the photographer, or been copied incompletely. Ask them for a new link or QR code.'}
          </p>
        </Card>
      )}
      {view === 'throttled' && <Alert className="mt-6">Too many attempts. Please wait a few minutes and try again.</Alert>}
      {view === 'error' && (
        <Card className="mt-6">
          <h1 className="font-display text-2xl font-semibold">Something went wrong</h1>
          <p className="mt-2 text-[15px] text-muted">We couldn’t reach the gallery. Check your connection and try again.</p>
          <Button
            className="mt-4"
            onClick={() => {
              setView('entering')
              enter.mutate(password || undefined)
            }}
          >
            Try again
          </Button>
        </Card>
      )}
      <p className="mt-8 text-center text-sm text-muted">
        Photographer? <Link to="/login" className="underline">Sign in</Link>
      </p>
    </div>
  )
}

export function GuestEnded() {
  return (
    <div className="mx-auto max-w-md px-4 py-20 text-center">
      <h1 className="font-display text-3xl font-semibold">Your visit has ended</h1>
      <p className="mt-3 text-muted">
        For your privacy, the gallery closes after a while or when you leave, and anything saved for you (matches, favourites) is cleared. Open your link or scan the QR code again to come back.
      </p>
    </div>
  )
}
