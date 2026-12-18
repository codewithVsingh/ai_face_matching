import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { guest, guestExtras } from '../../api/guest'
import type { GuestOtpChallenge } from '../../api/guest'
import { ApiError, isPaused } from '../../api/http'
import { Alert, Button, Card, Logo, PageSpinner, TextField } from '../../components/ui'
import { APP_NAME } from '../../lib/brand'
import { PausedNotice } from './PausedNotice'

type View = 'entering' | 'password' | 'pin' | 'otp' | 'invalid' | 'throttled' | 'error' | 'paused' | 'expired'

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
  const [pin, setPin] = useState('')
  const [wrongPin, setWrongPin] = useState(false)
  const [contact, setContact] = useState('')
  const [byPhone, setByPhone] = useState(false)
  const [challenge, setChallenge] = useState<GuestOtpChallenge | null>(null)
  const [otpCode, setOtpCode] = useState('')
  const [wrongOtp, setWrongOtp] = useState(false)
  const started = useRef(false)

  const sendOtp = useMutation({
    mutationFn: () => guest.requestOtp(token, contact.trim()),
    onSuccess: (res) => {
      setChallenge(res)
      setOtpCode('')
      setWrongOtp(false)
    },
  })

  const enter = useMutation({
    mutationFn: (vars?: { pw?: string; otp?: { contact: string; otp_code: string; challenge_token: string } }) =>
      mode === 'return'
        ? guestExtras.returnToGallery(token, vars?.pw, pin || undefined)
        : guest.enter(token, vars?.pw, fromQr ? 'qr' : undefined, vars?.otp, pin || undefined),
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
      } else if (e instanceof ApiError && e.status === 401 && e.code === 'pin_required') setView('pin')
      else if (e instanceof ApiError && e.status === 401 && e.code === 'wrong_view_pin') {
        setView('pin')
        setWrongPin(true)
      } else if (e instanceof ApiError && e.status === 410 && e.code === 'gallery_expired') setView('expired')
      else if (e instanceof ApiError && e.status === 401 && e.code === 'otp_required') {
        setByPhone((e.detail as { by_phone?: boolean } | null)?.by_phone === true)
        setView('otp')
      } else if (e instanceof ApiError && e.status === 401 && e.code === 'wrong_otp') {
        setView('otp')
        setWrongOtp(true)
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
          enter.mutate({ pw: password || undefined })
        }}
      />
    )

  return (
    <div className="mx-auto max-w-md px-4 py-16">
      <p className="flex items-center justify-center gap-2 font-display text-lg font-semibold">
        <Logo className="size-6" />
        <span>{APP_NAME}</span>
      </p>
      {view === 'password' && (
        <Card className="mt-6">
          <h1 className="font-display text-2xl font-semibold">This gallery is password protected</h1>
          <p className="mt-1 text-[15px] text-muted">Ask the person who shared the link for the password.</p>
          <form
            className="mt-5 space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              setWrong(false)
              enter.mutate({ pw: password })
            }}
          >
            <TextField label="Password" type="password" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} autoFocus required error={wrong ? 'That password isn’t right.' : null} />
            <Button type="submit" size="lg" className="w-full" loading={enter.isPending}>
              Open gallery
            </Button>
          </form>
        </Card>
      )}
      {view === 'pin' && (
        <Card className="mt-6">
          <h1 className="font-display text-2xl font-semibold">Enter the gallery PIN</h1>
          <p className="mt-1 text-[15px] text-muted">The photographer gave this gallery a PIN. Ask them or check the message that came with the link.</p>
          <form
            className="mt-5 space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              setWrongPin(false)
              enter.mutate({ pw: password || undefined })
            }}
          >
            <TextField
              label="PIN"
              type="text"
              inputMode="numeric"
              autoComplete="off"
              maxLength={8}
              value={pin}
              onChange={(e) => setPin(e.target.value.replace(/\D+/g, '').slice(0, 8))}
              autoFocus
              required
              error={wrongPin ? 'That PIN isn’t right.' : null}
            />
            <Button type="submit" size="lg" className="w-full" loading={enter.isPending} disabled={pin.length < 4}>
              Open gallery
            </Button>
          </form>
        </Card>
      )}
      {view === 'expired' && (
        <Card className="mt-6">
          <h1 className="font-display text-2xl font-semibold">This gallery has expired</h1>
          <p className="mt-2 text-[15px] text-muted">The photographer set a closing date and it has passed. Ask them to open it again, or for a new link.</p>
        </Card>
      )}
      {view === 'otp' && (
        <Card className="mt-6">
          <h1 className="font-display text-2xl font-semibold">Verify to view this gallery</h1>
          <p className="mt-1 text-[15px] text-muted">
            Enter your e-mail address{byPhone ? ' or mobile number' : ''} to get a one-time code.
          </p>
          <form
            className="mt-5 space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              if (!challenge) {
                sendOtp.mutate()
                return
              }
              setWrongOtp(false)
              enter.mutate({
                pw: password || undefined,
                otp: {
                  contact: challenge.contact,
                  otp_code: otpCode.trim(),
                  challenge_token: challenge.challenge_token,
                },
              })
            }}
          >
            <TextField
              label={byPhone ? 'E-mail or mobile number' : 'E-mail address'}
              type={byPhone ? 'text' : 'email'}
              autoComplete="email"
              value={contact}
              placeholder={byPhone ? 'name@example.com or 98765 43210' : 'name@example.com'}
              onChange={(e) => {
                setContact(e.target.value)
                if (challenge) setChallenge(null)
              }}
              autoFocus
              required
            />
            {!challenge && (
              <>
                {sendOtp.error && <Alert>{sendOtp.error.message}</Alert>}
                <Button type="submit" size="lg" className="w-full" loading={sendOtp.isPending}>
                  Get code
                </Button>
              </>
            )}
            {challenge && (
              <>
                {challenge.channel !== 'screen' && !challenge.test_otp && (
                  <p className="text-sm text-muted">
                    We sent a code to {challenge.contact} by {challenge.channel === 'email' ? 'e-mail' : challenge.channel === 'sms' ? 'SMS' : 'WhatsApp'}.
                  </p>
                )}
                {challenge.test_otp && (
                  <div className="flex items-center justify-between gap-3 rounded-xl border border-brand-200 bg-brand-50 px-3.5 py-2.5 text-sm text-brand-900">
                    <div>
                      <span className="block text-[11px] font-semibold uppercase tracking-wider text-brand-700">
                        Test code
                      </span>
                      <strong className="font-mono text-base tracking-widest tabular-nums">{challenge.test_otp}</strong>
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={() => setOtpCode(challenge.test_otp ?? '')}
                    >
                      Use code
                    </Button>
                  </div>
                )}
                <TextField
                  label="6-digit code"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value.replace(/\D+/g, '').slice(0, 6))}
                  placeholder="Enter 6-digit code"
                  error={wrongOtp ? 'That code is wrong or has expired. Please try again.' : null}
                  required
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => sendOtp.mutate()}
                    disabled={sendOtp.isPending}
                    className="text-xs font-medium text-brand-700 underline hover:text-brand-800"
                  >
                    Get a new code
                  </button>
                </div>
                {sendOtp.error && <Alert>{sendOtp.error.message}</Alert>}
                <Button type="submit" size="lg" className="w-full" loading={enter.isPending} disabled={otpCode.length < 6}>
                  Open gallery
                </Button>
              </>
            )}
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
              enter.mutate({ pw: password || undefined })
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
