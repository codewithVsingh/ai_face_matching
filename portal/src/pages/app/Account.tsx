import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, NavLink, Outlet } from 'react-router'
import { accountSettings, auth, emailApi } from '../../api/photographer'
import { WorkspaceMark, CreateWorkspaceDialog } from '../../components/layout/WorkspaceSwitcher'
import {
  Alert,
  Badge,
  Button,
  Card,
  ErrorState,
  Icon,
  PageHeader,
  SectionHeading,
  Skeleton,
  TextField,
  useToast,
} from '../../components/ui'
import { EmailStatus } from '../../features/account/EmailConfirmation'
import { MessagingCard, WorkspaceMessages } from '../../features/account/MessagingCards'
import { DeleteAccountCard, EmailChangeCard, TotpCard } from '../../features/account/SecurityCards'
import { WorkspaceSafety } from '../../features/account/WorkspaceSafety'
import { initials } from '../../lib/account'
import { formatDateTime } from '../../lib/format'
import { useMe } from '../../lib/session'
import { useActiveWorkspace } from '../../lib/workspace'

export function SettingsLayout() {
  return (
    <>
      <PageHeader title="Settings" subtitle="Your profile, sign-in, notifications and workspaces." />
      <nav className="section-tabs" aria-label="Settings sections">
        <NavLink to="/app/settings" end>
          Profile
        </NavLink>
        <NavLink to="/app/settings/security">Security</NavLink>
        <NavLink to="/app/settings/notifications">Notifications</NavLink>
        <NavLink to="/app/settings/workspaces">Workspaces</NavLink>
        <NavLink to="/app/settings/computers">Computers</NavLink>
        <NavLink to="/app/settings/privacy">Privacy</NavLink>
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
      <Card>
        <SectionHeading icon="user" title="Personal information">
          This name appears in your workspace and activity records.
        </SectionHeading>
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
            hint="Your sign-in address. You can change it below."
          />
          <EmailStatus />
          {save.error && <Alert>{save.error.message}</Alert>}
          <Button type="submit" loading={save.isPending} disabled={!name.trim() || name.trim() === me.data?.display_name}>
            Save profile
          </Button>
        </form>
      </Card>
      <EmailChangeCard />
      <aside className="settings-note">
        <Icon name="settings" />
        <h2>
          One account.
          <br />
          Your own workspaces.
        </h2>
        <p>
          Studio details live under <Link to="/app/brand">Brand</Link>. Event-specific controls, including watermarks,
          face matching and archiving, live in each event’s Settings tab.
        </p>
      </aside>
    </div>
  )
}

function Sessions() {
  const qc = useQueryClient()
  const toast = useToast()
  const list = useQuery({ queryKey: ['account', 'sessions'], queryFn: accountSettings.sessions })
  const refresh = () => qc.invalidateQueries({ queryKey: ['account', 'sessions'] })
  const revoke = useMutation({
    mutationFn: (id: string) => accountSettings.revokeSession(id),
    onSuccess: () => {
      refresh()
      toast.show('That session was signed out.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const others = useMutation({
    mutationFn: accountSettings.revokeOthers,
    onSuccess: () => {
      refresh()
      toast.show('All other sessions were signed out.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const many = (list.data?.length ?? 0) > 1
  return (
    <Card>
      <SectionHeading icon="activity" title="Where you are signed in">
        Browsers that currently hold a session for your account. If you do not recognise one, sign it out and change
        your password.
      </SectionHeading>
      {list.isPending && <Skeleton lines={2} />}
      {list.error && <ErrorState message={list.error.message} onRetry={() => list.refetch()} />}
      <ul className="divide-y divide-line">
        {list.data?.map((s) => (
          <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
            <div>
              <strong className="text-[15px]">{s.label}</strong> {s.current && <Badge tone="good">This browser</Badge>}
              <p className="text-sm text-muted">Signed in {formatDateTime(s.created_at)}</p>
            </div>
            {!s.current && (
              <Button variant="secondary" size="sm" onClick={() => revoke.mutate(s.id)} disabled={revoke.isPending}>
                Sign out<span className="sr-only"> {s.label}</span>
              </Button>
            )}
          </li>
        ))}
      </ul>
      {many && (
        <div className="mt-4">
          <Button variant="secondary" loading={others.isPending} onClick={() => others.mutate()}>
            Sign out all other sessions
          </Button>
        </div>
      )}
    </Card>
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
    <div className="space-y-6">
      <div className="settings-grid">
        <Card>
          <SectionHeading icon="lock" title="Change password">
            Choose a strong password you don’t use elsewhere.
          </SectionHeading>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              change.mutate()
            }}
            className="space-y-5"
          >
            <TextField label="Current password" type="password" autoComplete="current-password" required maxLength={128} value={current} onChange={(e) => setCurrent(e.target.value)} />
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
            <Button type="submit" loading={change.isPending} disabled={!current || next.length < 10 || next !== confirm || next === current}>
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
      <Sessions />
      <TotpCard />
      <DeleteAccountCard />
    </div>
  )
}

const CATEGORY_LABELS: Record<string, { title: string; hint: string }> = {
  team: { title: 'Team', hint: 'Invitations accepted, members joining or leaving, role changes.' },
  uploads: { title: 'Uploads', hint: 'Photos that were quarantined or could not be processed.' },
  system: { title: 'System', hint: 'Notices about your workspace or the service.' },
  guests: { title: 'Guest requests', hint: 'A guest asks for a photo to be removed.' },
  billing: { title: 'Plan and billing', hint: 'Payments, renewals and plan changes. E-mail goes only to a confirmed address.' },
}

const FAILURE_WORDS: Record<string, string> = {
  smtp_auth: 'the mail server refused the user name or password',
  smtp_connect: 'the mail server could not be reached',
  smtp_timeout: 'the mail server did not answer in time',
  smtp_tls: 'a secure connection to the mail server could not be made',
  recipient_refused: 'the mail server refused the recipient address',
  sender_refused: 'the mail server refused the sender address',
  smtp_rejected: 'the mail server rejected the message',
  smtp_temporary: 'the mail server asked to try again later',
  not_configured: 'no mail server is configured',
  expired: 'it waited too long',
}

/** Owners and admins: is e-mail really set up, and a real test through the same queue everything uses. */
function EmailDelivery({ orgId }: { orgId: string }) {
  const qc = useQueryClient()
  const toast = useToast()
  const status = useQuery({
    queryKey: ['email-status', orgId],
    queryFn: () => emailApi.status(orgId),
    refetchInterval: (q) => (q.state.data?.waiting ? 4000 : false),
  })
  const test = useMutation({
    mutationFn: () => emailApi.test(orgId),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['email-status', orgId] })
      if (r.result === 'queued') toast.show('Test e-mail queued. It is sent to your own address within a few seconds.', 'success')
      else if (r.result === 'too_soon') toast.show('A test e-mail was just sent. Wait a few seconds and try again.', 'info')
      else toast.show('No e-mail can be sent: e-mail is not set up on this installation.', 'error')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const s = status.data
  const last = s?.last_test
  return (
    <Card>
      <SectionHeading icon="mail" title="E-mail delivery">
        Invitations, notification copies and guest alerts are sent through one mail server that the installation is set up with.
      </SectionHeading>
      {status.isPending && <Skeleton lines={3} />}
      {status.error && <ErrorState message={status.error.message} onRetry={() => status.refetch()} />}
      {s && !s.configured && (
        <Alert tone="warn">
          E-mail is <strong>not set up</strong> on this installation, so nothing is sent: {s.problem} Whoever runs the installation sets
          <code> AFM_SMTP_HOST</code>, <code>AFM_SMTP_PORT</code>, <code>AFM_SMTP_USERNAME</code>, <code>AFM_SMTP_PASSWORD</code>,
          <code> AFM_SMTP_SECURITY</code> and <code>AFM_MAIL_FROM_ADDRESS</code> and restarts it. Until then invitation links are copied by hand and guests
          are not offered e-mail alerts.
        </Alert>
      )}
      {s?.configured && (
        <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
          <div className="col-span-2 sm:col-span-4">
            <dt className="text-muted">Sends from</dt>
            <dd className="break-all font-medium">{s.from_address}</dd>
          </div>
          <div>
            <dt className="text-muted">Waiting</dt>
            <dd className="font-medium">{s.waiting}</dd>
          </div>
          <div>
            <dt className="text-muted">Sent, last 24 h</dt>
            <dd className="font-medium">{s.sent_24h}</dd>
          </div>
          <div>
            <dt className="text-muted">Failed, last 24 h</dt>
            <dd className="font-medium">{s.failed_24h}</dd>
          </div>
        </dl>
      )}
      {s && (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <Button variant="secondary" icon={<Icon name="mail" />} loading={test.isPending} disabled={!s.configured} onClick={() => test.mutate()}>
            Send a test e-mail to me
          </Button>
          {last && (
            <span className="text-sm text-muted" role="status">
              Last test: {last.state === 'sent' ? `delivered to the mail server ${formatDateTime(last.finished_at ?? last.created_at)}` : last.state === 'failed' ? `failed - ${FAILURE_WORDS[last.failure_code ?? ''] ?? 'an unknown problem'}` : last.failure_code ? `waiting to retry - ${FAILURE_WORDS[last.failure_code] ?? 'an unknown problem'}` : 'waiting to be sent'}
            </span>
          )}
        </div>
      )}
      {s?.configured && !s.support_address_set && (
        <p className="mt-3 text-sm text-muted">
          Tip: set <code>AFM_SUPPORT_EMAIL</code> so replies to these e-mails reach a real person.
        </p>
      )}
      {s?.configured && (
        <p className="mt-3 text-sm text-muted">
          “Delivered to the mail server” means the server accepted the message. Whether it reaches an inbox also depends on the
          sending domain being set up for e-mail (SPF, DKIM) with the mail provider.
        </p>
      )}
    </Card>
  )
}

export function NotificationSettings() {
  const qc = useQueryClient()
  const toast = useToast()
  const prefs = useQuery({ queryKey: ['account', 'preferences'], queryFn: accountSettings.preferences })
  const [tz, setTz] = useState<string | null>(null)
  const update = useMutation({
    mutationFn: (b: { notifications?: Record<string, boolean>; email?: Record<string, boolean>; timezone?: string }) => accountSettings.updatePreferences(b),
    onSuccess: (data) => {
      qc.setQueryData(['account', 'preferences'], data)
      qc.invalidateQueries({ queryKey: ['notifications'] })
      toast.show('Preferences saved.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const zone = tz ?? prefs.data?.timezone ?? ''
  const categories = prefs.data?.categories ?? {}
  const notifications = prefs.data?.notifications ?? {}
  const emailCopies = prefs.data?.email ?? {}
  const { active, can } = useActiveWorkspace()
  return (
    <div className="settings-grid">
      <Card>
        <SectionHeading icon="settings" title="Notifications">
          Choose which kinds of notification appear in the bell, and which of them you also want as an e-mail. Browser and mobile
          delivery is set up below.
        </SectionHeading>
        {prefs.data && !prefs.data.email_configured && (
          <Alert tone="warn" className="mb-3">
            E-mail is not set up on this installation yet, so e-mail copies are not sent even where they are ticked.
          </Alert>
        )}
        {prefs.isPending && <Skeleton lines={3} />}
        {prefs.error && <ErrorState message={prefs.error.message} onRetry={() => prefs.refetch()} />}
        <ul className="divide-y divide-line">
          {Object.keys(categories).map((c) => {
            const info = CATEGORY_LABELS[c] ?? { title: categories[c] ?? c, hint: '' }
            return (
              <li key={c} className="py-3">
                <div>
                  <strong className="text-[15px]">{info.title}</strong>
                  <span className="block text-sm text-muted">{info.hint}</span>
                  <span className="mt-2 flex flex-wrap gap-x-5 gap-y-2 text-sm">
                    <label className="flex cursor-pointer items-center gap-2">
                      <input
                        type="checkbox"
                        className="size-5 accent-brand-600"
                        aria-label={`${info.title}: in the app`}
                        checked={notifications[c] ?? true}
                        disabled={update.isPending}
                        onChange={(e) => update.mutate({ notifications: { [c]: e.target.checked } })}
                      />
                      In the app
                    </label>
                    <label className="flex cursor-pointer items-center gap-2">
                      <input
                        type="checkbox"
                        className="size-5 accent-brand-600"
                        aria-label={`${info.title}: by e-mail`}
                        checked={(notifications[c] ?? true) && (emailCopies[c] ?? false)}
                        disabled={update.isPending || !(notifications[c] ?? true)}
                        onChange={(e) => update.mutate({ email: { [c]: e.target.checked } })}
                      />
                      By e-mail
                    </label>
                  </span>
                </div>
              </li>
            )
          })}
        </ul>
      </Card>
      <MessagingCard />
      {active && can('workspace.manage') && <EmailDelivery orgId={active.org_id} />}
      {active && can('workspace.manage') && <WorkspaceMessages orgId={active.org_id} />}
      <Card>
        <SectionHeading icon="clock" title="Time zone">
          Used when dates and times are shown to you.
        </SectionHeading>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            update.mutate({ timezone: zone.trim() })
          }}
        >
          <TextField label="Time zone" value={zone} placeholder="Asia/Kolkata" onChange={(e) => setTz(e.target.value)} hint="An IANA name such as Europe/London. Leave empty to use your browser’s." />
          <Button type="submit" loading={update.isPending} disabled={zone === (prefs.data?.timezone ?? '')}>
            Save time zone
          </Button>
        </form>
      </Card>
    </div>
  )
}

export function WorkspacesTab() {
  const me = useMe()
  const { memberships, active, switchTo } = useActiveWorkspace()
  const [creating, setCreating] = useState(false)
  return (
    <>
    <Card>
      <SectionHeading icon="folder" title="Your workspaces">
        Each workspace has its own events, team, storage and brand.
      </SectionHeading>
      <ul className="membership-list">
        {memberships.map((m) => (
          <li key={m.org_id}>
            <WorkspaceMark m={m} />
            <strong>{m.org_name}</strong>
            <span className="role-label">{m.role_label ?? m.role}</span>
            {m.org_id === active?.org_id ? (
              <Badge tone="good">Current</Badge>
            ) : (
              <Button variant="secondary" size="sm" onClick={() => switchTo(m.org_id)}>
                Switch<span className="sr-only"> to {m.org_name}</span>
              </Button>
            )}
          </li>
        ))}
      </ul>
      <div className="mt-5 flex flex-wrap gap-2">
        <Button icon={<Icon name="plus" />} onClick={() => setCreating(true)}>
          Create workspace
        </Button>
      </div>
      <p className="mt-3 text-sm text-muted">
        To leave a workspace, open its <Link to="/app/team" className="text-brand-700 underline">Team</Link> page. The last
        owner cannot leave.
      </p>
      <CreateWorkspaceDialog open={creating} onClose={() => setCreating(false)} />
    </Card>
    <WorkspaceSafety myId={me.data?.id ?? ''} />
    </>
  )
}

export function PrivacySettings() {
  return (
    <div className="settings-grid">
      <Card>
        <SectionHeading icon="lock" title="Privacy and data">
          Where to manage the personal data in this product.
        </SectionHeading>
        <ul className="check-list">
          <li>
            <strong>Face matching</strong> is off for each new event. Turn it on or off in the event’s Settings; turning
            it off deletes that event’s face data.
          </li>
          <li>
            <strong>Guest selfies</strong> are used for one search and are never stored.
          </li>
          <li>
            <strong>Deleting photos or events</strong> is permanent after the trash period and is limited to workspace
            owners. See the <Link to="/app/activity" className="text-brand-700 underline">Activity</Link> page for deletion
            progress.
          </li>
          <li>
            <strong>Sessions</strong>: review and sign out browsers on the{' '}
            <Link to="/app/settings/security" className="text-brand-700 underline">Security</Link> tab.
          </li>
        </ul>
        <p className="mt-4 text-sm text-muted">
          Guests can ask about their data from inside a gallery. Each request is confirmed by e-mail and appears on the
          event’s Requests page. How long records are kept is set under{' '}
          <Link to="/app/settings/workspaces" className="text-brand-700 underline">Workspaces</Link>.
        </p>
      </Card>
    </div>
  )
}
