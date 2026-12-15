import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router'
import { auth } from '../api/photographer'
import { ApiError } from '../api/http'
import { Alert, Button, Card, TextField } from '../components/ui'
import { APP_NAME } from '../lib/brand'
import { useMe } from '../lib/session'

function Shell({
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
  const from = (useLocation().state as { from?: string } | null)?.from ?? '/app'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const login = useMutation({
    mutationFn: () => auth.login({ email, password }),
    onSuccess: (data) => {
      qc.clear()
      qc.setQueryData(['me'], data)
      navigate(from, { replace: true })
    },
  })
  if (me.data) return <Navigate to="/app" replace />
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
        {login.error && (
          <Alert>
            {login.error instanceof ApiError && login.error.status === 429
              ? 'Too many attempts. Please wait a few minutes.'
              : login.error.message}
          </Alert>
        )}
        <Button type="submit" size="lg" className="w-full" loading={login.isPending}>
          Sign in
        </Button>
      </form>
    </Shell>
  )
}

export function Register() {
  const me = useMe()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [org, setOrg] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const reg = useMutation({
    mutationFn: () =>
      auth.register({ email, password, display_name: name, org_name: org.trim() || undefined }),
    onSuccess: (data) => {
      qc.clear()
      qc.setQueryData(['me'], data)
      navigate('/app', { replace: true })
    },
  })
  if (me.data) return <Navigate to="/app" replace />
  const tooShort = password.length > 0 && password.length < 10
  return (
    <Shell
      title="Create your account"
      subtitle="For photographers and organisers. Guests don’t need an account."
      footer={
        <>
          Already registered?{' '}
          <Link to="/login" className="font-medium text-brand-700 underline">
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
        <TextField
          label="Your name"
          autoComplete="name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
          maxLength={100}
        />
        <TextField
          label="Studio or organisation (optional)"
          value={org}
          onChange={(e) => setOrg(e.target.value)}
          maxLength={100}
        />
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
