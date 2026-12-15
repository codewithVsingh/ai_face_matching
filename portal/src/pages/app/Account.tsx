import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { NavLink, Outlet } from 'react-router'
import { auth } from '../../api/photographer'
import { Alert, Button, Card, Icon, PageHeader, TextField, useToast } from '../../components/ui'
import { initials } from '../../lib/account'
import { useMe } from '../../lib/session'

export function AccountLayout() {
  return (
    <>
      <PageHeader
        title="Your account"
        subtitle="A little more you. Manage your profile, sign-in and workspace details."
      />
      <nav className="section-tabs" aria-label="Account settings">
        <NavLink to="/app/account" end>
          Profile
        </NavLink>
        <NavLink to="/app/account/security">Security</NavLink>
      </nav>
      <Outlet />
    </>
  )
}

export function Profile() {
  const me = useMe()
  const qc = useQueryClient()
  const toast = useToast()
  const [draft, setDraft] = useState<string | null>(null)
  const name = draft ?? me.data?.display_name ?? ''
  const save = useMutation({
    mutationFn: () => auth.updateProfile(name.trim()),
    onSuccess: (data) => {
      qc.setQueryData(['me'], data)
      setDraft(null)
      toast.show('Profile updated.', 'success')
    },
  })
  return (
    <div className="settings-grid">
      <div className="space-y-6">
        <Card>
          <div className="settings-section-heading">
            <Icon name="user" />
            <div>
              <h2>Personal information</h2>
              <p>This name appears in your workspace and activity records.</p>
            </div>
          </div>
          <div className="profile-identity">
            <span className="profile-avatar large">{initials(me.data?.display_name ?? '')}</span>
            <div>
              <strong>{me.data?.display_name}</strong>
              <span>{me.data?.email}</span>
            </div>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              save.mutate()
            }}
            className="space-y-5"
          >
            <TextField
              label="Display name"
              autoComplete="name"
              value={name}
              required
              maxLength={100}
              onChange={(e) => setDraft(e.target.value)}
            />
            <TextField
              label="Sign-in email"
              type="email"
              value={me.data?.email ?? ''}
              readOnly
              hint="Your sign-in address. Email changes aren’t available in this version."
            />
            {save.error && <Alert>{save.error.message}</Alert>}
            <Button
              type="submit"
              loading={save.isPending}
              disabled={!name.trim() || name.trim() === me.data?.display_name}
            >
              Save profile
            </Button>
          </form>
        </Card>
        <Card>
          <div className="settings-section-heading">
            <Icon name="folder" />
            <div>
              <h2>Your workspaces</h2>
              <p>Your current studio memberships and access.</p>
            </div>
          </div>
          <ul className="membership-list">
            {me.data?.memberships.map((m) => (
              <li key={m.org_id}>
                <span className="workspace-avatar">{initials(m.org_name)}</span>
                <strong>{m.org_name}</strong>
                <span className="role-label">{m.role}</span>
              </li>
            ))}
          </ul>
        </Card>
      </div>
      <aside className="settings-note">
        <Icon name="settings" />
        <h2>
          One account.
          <br />
          Your own workspace.
        </h2>
        <p>
          Event-specific controls, including watermarks, face matching and archiving, live in each event’s
          Settings tab.
        </p>
        <p>Guest access is managed separately through share links.</p>
      </aside>
    </div>
  )
}

export function Security() {
  const toast = useToast()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const change = useMutation({
    mutationFn: () => auth.changePassword(current, next),
    onSuccess: () => {
      setCurrent('')
      setNext('')
      setConfirm('')
      toast.show('Password changed. Other sessions have been signed out.', 'success')
    },
  })
  return (
    <div className="settings-grid">
      <Card>
        <div className="settings-section-heading">
          <Icon name="lock" />
          <div>
            <h2>Change password</h2>
            <p>Choose a strong password you don’t use elsewhere.</p>
          </div>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            change.mutate()
          }}
          className="space-y-5"
        >
          <TextField
            label="Current password"
            type="password"
            autoComplete="current-password"
            required
            maxLength={128}
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
          <TextField
            label="New password"
            type="password"
            autoComplete="new-password"
            required
            minLength={10}
            maxLength={128}
            value={next}
            onChange={(e) => setNext(e.target.value)}
            hint="At least 10 characters. A few random words work well."
          />
          <TextField
            label="Confirm new password"
            type="password"
            autoComplete="new-password"
            required
            maxLength={128}
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            error={confirm && confirm !== next ? 'The passwords don’t match.' : null}
          />
          {change.error && <Alert>{change.error.message}</Alert>}
          <p className="security-hint">
            <Icon name="lock" />
            Changing your password signs out your other photographer sessions. This visit stays signed in.
          </p>
          <Button
            type="submit"
            loading={change.isPending}
            disabled={!current || next.length < 10 || next !== confirm || next === current}
          >
            Update password
          </Button>
        </form>
      </Card>
      <aside className="settings-note">
        <Icon name="check" />
        <h2>
          A fresh start
          <br />
          for your sign-in.
        </h2>
        <p>Your existing event links and guest permissions aren’t changed by a password update.</p>
      </aside>
    </div>
  )
}
