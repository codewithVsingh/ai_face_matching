import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router'
import { auth } from '../api/photographer'
import { ApiError } from '../api/http'
import { Alert, Button, Card, TextField } from '../components/ui'
import { invitationsApi } from '../api/photographer'
import { useQuery } from '@tanstack/react-query'
import { APP_NAME } from '../lib/brand'
import { ACCOUNT_TYPES } from '../lib/profile'
import { useMe } from '../lib/session'
import { forgetWorkspace, switchWorkspace } from '../lib/workspace'

export function Shell({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string
  subtitle: string
  children: React.ReactNode
  footer: React.ReactNode
}) {
  return (
    <div className="auth-form-shell">
      <p className="auth-form-eyebrow">YOUR EVENTLENS WORKSPACE</p>
      <h1 className="font-display text-3xl font-semibold tracking-tight">{title}</h1>
      <p className="mt-1.5 text-muted">{subtitle}</p>
      <Card className="auth-form-card mt-6">{children}</Card>
      <p className="mt-5 text-center text-[15px] text-muted">{footer}</p>
    </div>
  )
}

export function Login() {
  const me = useMe()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const fromState = (useLocation().state as { from?: string } | null)?.from
  const from = fromState ?? '/app'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [needsCode, setNeedsCode] = useState(false)
  const login = useMutation({
    mutationFn: () => auth.login({ email, password, ...(needsCode ? { code: code.trim() } : {}) }),
    onError: (e) => {
      if (e instanceof ApiError && e.code === 'totp_required') setNeedsCode(true)
    },
    onSuccess: (data) => {
      qc.clear()
      forgetWorkspace()
      qc.setQueryData(['me'], data)
      const dest =
        (!fromState || fromState === '/app') && data.is_platform_admin && data.memberships.length === 0
          ? '/admin'
          : from
      navigate(dest, { replace: true })
    },
  })
  if (me.data) {
    const dest =
      (!fromState || fromState === '/app') && me.data.is_platform_admin && me.data.memberships.length === 0
        ? '/admin'
        : from.startsWith('/')
          ? from
          : '/app'
    return <Navigate to={dest} replace />
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    login.mutate()
  }
  return (
    <Shell
      title="Welcome back"
      subtitle={`Sign in to your ${APP_NAME} account.`}
      footer={
        <>
          New here?{' '}
          <Link to="/register" className="font-medium text-brand-700 underline">
            Create an account
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
        {needsCode && (
          <TextField
            label="One-time code"
            inputMode="numeric"
            autoComplete="one-time-code"
            autoFocus
            value={code}
            onChange={(e) => setCode(e.target.value)}
            required
            maxLength={20}
            hint="The six digits from your authenticator app, or one of your recovery codes."
          />
        )}
        {login.error && !(login.error instanceof ApiError && login.error.code === 'totp_required') && (
          <Alert>
            {login.error instanceof ApiError && login.error.status === 429
              ? 'Too many attempts. Please wait a few minutes.'
              : login.error.message}
          </Alert>
        )}
        <Button type="submit" size="lg" className="w-full" loading={login.isPending}>
          Sign in
        </Button>
        <p className="text-center text-sm">
          <Link to="/forgot-password" className="text-brand-700 underline">
            Forgot your password?
          </Link>
        </p>
      </form>
    </Shell>
  )
}

export function Register() {
  const me = useMe()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const inviteToken = params.get('invite') ?? undefined
  const invite = useQuery({
    queryKey: ['invitation', inviteToken],
    queryFn: () => invitationsApi.preview(inviteToken!),
    enabled: !!inviteToken,
    retry: false,
  })
  const [name, setName] = useState('')
  const [org, setOrg] = useState('')
  const [accountType, setAccountType] = useState<(typeof ACCOUNT_TYPES)[number]['value']>('photographer')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const reg = useMutation({
    mutationFn: () =>
      auth.register({
        email,
        password,
        display_name: name,
        ...(inviteToken
          ? { invite_token: inviteToken }
          : { account_type: accountType, org_name: org.trim() || undefined }),
      }),
    onSuccess: (data) => {
      qc.clear()
      forgetWorkspace()
      qc.setQueryData(['me'], data)
      if (inviteToken && data.memberships[0]) switchWorkspace(data.memberships[0].org_id)
      navigate('/app', { replace: true })
    },
  })
  if (me.data) return <Navigate to="/app" replace />
  const tooShort = password.length > 0 && password.length < 10
  return (
    <Shell
      title="Create your account"
      subtitle={
        inviteToken
          ? 'You were invited to join a workspace.'
          : 'For photographers and organisers. Guests don’t need an account.'
      }
      footer={
        <>
          Already registered?{' '}
          <Link
            to="/login"
            state={inviteToken ? { from: `/invite/${inviteToken}` } : undefined}
            className="font-medium text-brand-700 underline"
          >
            Sign in
          </Link>
        </>
      }
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          reg.mutate()
        }}
        className="space-y-4"
      >
        {inviteToken && invite.data && (
          <Alert tone="neutral">
            Joining <strong>{invite.data.workspace_name}</strong> as {invite.data.role_label}. Register with the
            address the invitation was made for ({invite.data.email_hint}).
          </Alert>
        )}
        {inviteToken && invite.error && <Alert>{invite.error.message}</Alert>}
        {!inviteToken && (
          <fieldset>
            <legend className="mb-1.5 text-sm font-medium">I am registering as</legend>
            <div className="space-y-2">
              {ACCOUNT_TYPES.map((t) => (
                <label key={t.value} className="choice">
                  <input
                    type="radio"
                    name="account_type"
                    className="mt-0.5 accent-brand-600"
                    value={t.value}
                    checked={accountType === t.value}
                    onChange={() => setAccountType(t.value)}
                  />
                  <span>
                    {t.label}
                    <small>{t.hint}</small>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
        )}
        <TextField
          label="Your name"
          autoComplete="name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
          maxLength={100}
        />
        {!inviteToken && (
          <TextField
            label={accountType === 'photographer' ? 'Business name (optional)' : 'Studio or organisation (optional)'}
            value={org}
            onChange={(e) => setOrg(e.target.value)}
            maxLength={100}
          />
        )}
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          minLength={10}
          maxLength={128}
          hint="At least 10 characters. A few random words work well."
          error={tooShort ? 'Use at least 10 characters.' : null}
        />
        {reg.error && <Alert>{reg.error.message}</Alert>}
        <Button type="submit" size="lg" className="w-full" loading={reg.isPending} disabled={tooShort}>
          Create account
        </Button>
      </form>
    </Shell>
  )
}
