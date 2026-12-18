import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router'
import { accountApi, privacyApi } from '../api/account'
import { accountMailApi } from '../api/billing'
import { messagingApi } from '../api/messaging'
import { ApiError } from '../api/http'
import { Alert, Button, PageSpinner, TextField } from '../components/ui'
import { Shell } from './Auth'

/** The address after `#token=` (never sent to the server in the URL, and not kept in the history once used). */
function fragmentToken(): string {
  const m = /[#&]token=([^&]+)/.exec(window.location.hash)
  return m ? decodeURIComponent(m[1]!) : ''
}

/** Phase 22 (P14-2): ask for a password-reset link. The answer is the same for every address. */
export function ForgotPassword() {
  const [email, setEmail] = useState('')
  const ask = useMutation({ mutationFn: () => accountMailApi.forgot(email.trim()) })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    ask.mutate()
  }
  return (
    <Shell
      title="Reset your password"
      subtitle="Enter your account e-mail and we will send a link to choose a new password."
      footer={<Link to="/login" className="font-medium text-brand-700 underline">Back to sign in</Link>}
    >
      {ask.data ? (
        ask.data.mail_configured ? (
          <Alert tone="good">
            If an account uses <strong>{email.trim()}</strong>, a link is on its way. It works once and for one hour. Nothing tells you whether the address has an account, on purpose.
          </Alert>
        ) : (
          <Alert tone="warn">
            This server is not set up to send e-mail yet, so no message can be sent. Ask the platform administrator to reset the password.
          </Alert>
        )
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <TextField label="Email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          {ask.error && <Alert>{ask.error instanceof ApiError && ask.error.status === 429 ? 'Too many requests. Please wait a few minutes.' : ask.error.message}</Alert>}
          <Button type="submit" size="lg" className="w-full" loading={ask.isPending}>Send the link</Button>
        </form>
      )}
    </Shell>
  )
}

/** Choose a new password from the link in the e-mail. Everything signed in is signed out afterwards. */
export function ResetPassword() {
  const [token] = useState(fragmentToken)
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const qc = useQueryClient()
  const save = useMutation({
    mutationFn: () => accountMailApi.reset(token, pw),
    onSuccess: () => {
      qc.clear()
      window.history.replaceState(null, '', window.location.pathname)
    },
  })
  const mismatch = pw2.length > 0 && pw !== pw2
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!mismatch) save.mutate()
  }
  return (
    <Shell
      title="Choose a new password"
      subtitle="Use at least 10 characters. You will be signed out everywhere and can sign in with the new password."
      footer={<Link to="/login" className="font-medium text-brand-700 underline">Back to sign in</Link>}
    >
      {!token ? (
        <Alert>This link is incomplete. Open the link from the e-mail again, or <Link to="/forgot-password" className="underline">ask for a new one</Link>.</Alert>
      ) : save.isSuccess ? (
        <Alert tone="good">Your password was changed and every session was signed out. <Link to="/login" className="font-medium underline">Sign in</Link></Alert>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <TextField label="New password" type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} required minLength={10} maxLength={128} />
          <TextField label="Type it again" type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} required error={mismatch ? 'The two passwords differ.' : null} />
          {save.error && (
            <Alert>
              {save.error.message}{' '}
              {save.error instanceof ApiError && save.error.status === 400 && <Link to="/forgot-password" className="underline">Ask for a new link</Link>}
            </Alert>
          )}
          <Button type="submit" size="lg" className="w-full" loading={save.isPending} disabled={pw.length < 10 || mismatch}>Change password</Button>
        </form>
      )}
    </Shell>
  )
}

/** The link in the confirmation e-mail. Opening it confirms the address; nothing else happens. */
export function VerifyEmail() {
  const [token] = useState(fragmentToken)
  const qc = useQueryClient()
  const sent = useRef(false)
  const check = useMutation({
    mutationFn: () => accountMailApi.verify(token),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['me'] })
      window.history.replaceState(null, '', window.location.pathname)
    },
  })
  useEffect(() => {
    if (token && !sent.current) {
      sent.current = true
      check.mutate()
    }
  }, [token, check])
  return (
    <Shell title="Confirm your e-mail" subtitle={check.isSuccess ? 'Done.' : check.error ? 'We could not confirm it.' : 'One moment.'} footer={<Link to="/app" className="font-medium text-brand-700 underline">Go to your workspace</Link>}>
      {!token && <Alert>This link is incomplete. Open the link from the e-mail again.</Alert>}
      {token && check.isPending && <PageSpinner label="Confirming" />}
      {check.isSuccess && <Alert tone="good">Thank you. Your e-mail address is confirmed.</Alert>}
      {check.error && <Alert>{check.error.message} You can ask for a new link under Settings, once you are signed in.</Alert>}
    </Shell>
  )
}

const EMAIL_LINKS = {
  confirm: { title: 'Use this address', subtitle: 'Confirm your new sign-in address.', button: 'Change my address', done: 'Your address was changed. Sign in with the new one.' },
  cancel: { title: 'Stop the change', subtitle: 'Keep your current address.', button: 'Stop the change', done: 'The change was stopped and every session signed out. Change your password now.' },
  undo: { title: 'Get your address back', subtitle: 'Undo a change you did not make.', button: 'Restore my old address', done: 'Your old address is back. Use “Forgot your password?” to choose a new password.' },
} as const

/** 22.2: the links in the e-mails about an address change. A button, never automatic: mail scanners open links. */
export function EmailChangeLink({ action }: { action: keyof typeof EMAIL_LINKS }) {
  const [token] = useState(fragmentToken)
  const qc = useQueryClient()
  const text = EMAIL_LINKS[action]
  const run = useMutation({
    mutationFn: () => accountApi.emailLink(action, token),
    onSuccess: () => {
      qc.clear()
      window.history.replaceState(null, '', window.location.pathname)
    },
  })
  return (
    <Shell title={text.title} subtitle={text.subtitle} footer={<Link to="/login" className="font-medium text-brand-700 underline">Go to sign in</Link>}>
      {!token ? (
        <Alert>This link is incomplete. Open the link from the e-mail again.</Alert>
      ) : run.isSuccess ? (
        <Alert tone="good">{text.done}</Alert>
      ) : (
        <div className="space-y-4">
          {run.error && <Alert>{run.error.message}</Alert>}
          <Button size="lg" className="w-full" loading={run.isPending} onClick={() => run.mutate()}>
            {text.button}
          </Button>
        </div>
      )}
    </Shell>
  )
}

/** 22.3: a studio's client asks not to be messaged again. */
export function StopMessages() {
  const [token] = useState(fragmentToken)
  const run = useMutation({ mutationFn: () => messagingApi.stop(token) })
  return (
    <main className="mx-auto max-w-md px-4 py-16">
      <h1 className="font-display text-2xl font-semibold">Stop these messages</h1>
      <div className="mt-4 space-y-4">
        {!token ? (
          <Alert>This link is incomplete. Open the link from the message again.</Alert>
        ) : run.isSuccess ? (
          <Alert tone="good">Done. You will not get messages like this again. Your photo link keeps working.</Alert>
        ) : (
          <>
            <p className="text-muted">Press the button to stop messages from the studio that sent you this.</p>
            {run.error && <Alert>{run.error.message}</Alert>}
            <Button size="lg" loading={run.isPending} onClick={() => run.mutate()}>
              Stop the messages
            </Button>
          </>
        )}
      </div>
    </main>
  )
}

/** 22.2: a guest confirms that they asked a studio about their data. */
export function PrivacyConfirm() {
  const [token] = useState(fragmentToken)
  const run = useMutation({
    mutationFn: () => privacyApi.confirm(token),
    onSuccess: () => window.history.replaceState(null, '', window.location.pathname),
  })
  return (
    <main className="mx-auto max-w-md px-4 py-16">
      <h1 className="font-display text-2xl font-semibold">Send your request</h1>
      <div className="mt-4 space-y-4">
        {!token ? (
          <Alert>This link is incomplete. Open the link from the e-mail again.</Alert>
        ) : run.data ? (
          <Alert tone="good">{run.data.studio_name} has your request. They will answer by e-mail.</Alert>
        ) : (
          <>
            <p className="text-muted">Press the button to send your request to the studio that took the photos.</p>
            {run.error && <Alert>{run.error.message}</Alert>}
            <Button size="lg" loading={run.isPending} onClick={() => run.mutate()}>
              Send my request
            </Button>
          </>
        )}
      </div>
    </main>
  )
}
