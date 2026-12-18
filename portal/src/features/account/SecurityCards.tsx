/** 22.2: change the sign-in address, one-time codes and account deletion. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { QRCodeSVG } from 'qrcode.react'
import { useState } from 'react'
import { accountApi } from '../../api/account'
import { ApiError } from '../../api/http'
import { Alert, Button, Card, ErrorState, SectionHeading, Skeleton, TextField, useToast } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { useMe } from '../../lib/session'

export function useSecurity() {
  return useQuery({ queryKey: ['account', 'security'], queryFn: accountApi.security })
}

function useRefresh() {
  const qc = useQueryClient()
  return () => {
    void qc.invalidateQueries({ queryKey: ['account', 'security'] })
    void qc.invalidateQueries({ queryKey: ['me'] })
  }
}

export function EmailChangeCard() {
  const me = useMe()
  const state = useSecurity()
  const refresh = useRefresh()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const change = useMutation({
    mutationFn: () => accountApi.changeEmail(password, email.trim()),
    onSuccess: () => {
      setEmail('')
      setPassword('')
      refresh()
    },
  })
  const drop = useMutation({ mutationFn: accountApi.dropEmailChange, onSuccess: refresh })
  const s = state.data
  return (
    <Card>
      <SectionHeading icon="mail" title="Change your e-mail address">
        You sign in with <strong>{me.data?.email}</strong>. The new address has to be opened and confirmed, and the old
        one is told.
      </SectionHeading>
      {state.isPending && <Skeleton lines={2} />}
      {state.error && <ErrorState message={state.error.message} onRetry={() => state.refetch()} />}
      {s && !s.mail_configured && (
        <Alert tone="warn">E-mail is not set up on this installation, so the address cannot be changed here.</Alert>
      )}
      {s?.pending_email && (
        <div className="space-y-3">
          <Alert tone="good">
            We sent a link to <strong>{s.pending_email}</strong>. Your address changes when it is opened (it works for 24
            hours).
          </Alert>
          <Button variant="secondary" loading={drop.isPending} onClick={() => drop.mutate()}>
            Cancel this change
          </Button>
        </div>
      )}
      {s?.mail_configured && !s.pending_email && (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            change.mutate()
          }}
        >
          <TextField label="New e-mail address" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          <TextField label="Your password" type="password" autoComplete="current-password" required maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
          {change.error && <Alert>{change.error.message}</Alert>}
          <Button type="submit" loading={change.isPending} disabled={!email.trim() || !password}>
            Send the confirmation link
          </Button>
        </form>
      )}
    </Card>
  )
}

export function TotpCard() {
  const state = useSecurity()
  const refresh = useRefresh()
  const toast = useToast()
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null)
  const [recovery, setRecovery] = useState<string[] | null>(null)
  const start = useMutation({
    mutationFn: () => accountApi.totpSetup(password),
    onSuccess: (d) => {
      setSetup(d)
      setPassword('')
    },
  })
  const enable = useMutation({
    mutationFn: () => accountApi.totpEnable(code.trim()),
    onSuccess: (d) => {
      setRecovery(d.recovery_codes)
      setSetup(null)
      setCode('')
      refresh()
    },
  })
  const disable = useMutation({
    mutationFn: () => accountApi.totpDisable(password, code.trim()),
    onSuccess: () => {
      setPassword('')
      setCode('')
      setRecovery(null)
      refresh()
      toast.show('One-time codes are off.', 'success')
    },
  })
  const s = state.data
  return (
    <Card>
      <SectionHeading icon="lock" title="One-time codes">
        A six-digit code from an authenticator app, asked for after your password. Required for platform administrators.
      </SectionHeading>
      {state.isPending && <Skeleton lines={2} />}
      {recovery && (
        <Alert tone="warn" className="mb-4">
          <p className="font-medium">Save these recovery codes now. They are not shown again.</p>
          <p>Each one works once if you lose your phone.</p>
          <ul className="mt-2 grid grid-cols-2 gap-1 font-mono text-sm" aria-label="Recovery codes">
            {recovery.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        </Alert>
      )}
      {s && !s.totp_enabled && !setup && (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            start.mutate()
          }}
        >
          <TextField label="Your password" type="password" autoComplete="current-password" required maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
          {start.error && <Alert>{start.error.message}</Alert>}
          <Button type="submit" loading={start.isPending} disabled={!password}>
            Turn on one-time codes
          </Button>
        </form>
      )}
      {setup && (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            enable.mutate()
          }}
        >
          <p className="text-sm text-muted">Scan this with your authenticator app, or type the key in by hand.</p>
          <div className="w-fit rounded-lg bg-white p-3">
            <QRCodeSVG value={setup.otpauth_uri} size={168} title="Set-up code for your authenticator app" />
          </div>
          <p className="font-mono text-sm break-all">{setup.secret}</p>
          <TextField label="Code from the app" inputMode="numeric" autoComplete="one-time-code" required maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} />
          {enable.error && <Alert>{enable.error.message}</Alert>}
          <Button type="submit" loading={enable.isPending} disabled={code.trim().length < 6}>
            Confirm
          </Button>
        </form>
      )}
      {s?.totp_enabled && (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            disable.mutate()
          }}
        >
          <Alert tone="good">One-time codes are on. {s.recovery_codes_left} recovery codes left.</Alert>
          <TextField label="Your password" type="password" autoComplete="current-password" required maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
          <TextField label="A current code" autoComplete="one-time-code" required maxLength={20} value={code} onChange={(e) => setCode(e.target.value)} />
          {disable.error && <Alert>{disable.error.message}</Alert>}
          <Button type="submit" variant="secondary" loading={disable.isPending} disabled={!password || code.trim().length < 6}>
            Turn off
          </Button>
        </form>
      )}
    </Card>
  )
}

export function DeleteAccountCard() {
  const me = useMe()
  const refresh = useRefresh()
  const [password, setPassword] = useState('')
  const [sure, setSure] = useState('')
  const remove = useMutation({
    mutationFn: () => accountApi.deleteAccount(password),
    onSuccess: () => {
      setPassword('')
      setSure('')
      refresh()
    },
  })
  const keep = useMutation({ mutationFn: accountApi.keepAccount, onSuccess: refresh })
  const due = me.data?.deletion_due_at
  const owned =
    remove.error instanceof ApiError && remove.error.code === 'owns_workspaces'
      ? (remove.error.detail as { workspaces: { org_id: string; name: string }[] }).workspaces
      : null
  return (
    <Card>
      <SectionHeading icon="trash" title="Delete your account">
        You have 14 days to change your mind. After that your name, address and sign-in are removed for good.
      </SectionHeading>
      {due ? (
        <div className="space-y-3">
          <Alert tone="warn">Your account will be deleted on {formatDateTime(due)}.</Alert>
          <Button loading={keep.isPending} onClick={() => keep.mutate()}>
            Keep my account
          </Button>
        </div>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            remove.mutate()
          }}
        >
          <TextField label="Your password" type="password" autoComplete="current-password" required maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
          <TextField label="Type DELETE to confirm" autoComplete="off" required value={sure} onChange={(e) => setSure(e.target.value)} />
          {remove.error && (
            <Alert>
              {remove.error.message}
              {owned && <span className="mt-1 block font-medium">{owned.map((w) => w.name).join(', ')}</span>}
            </Alert>
          )}
          <Button type="submit" variant="danger" loading={remove.isPending} disabled={!password || sure !== 'DELETE'}>
            Delete my account
          </Button>
        </form>
      )}
    </Card>
  )
}
