import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router'
import { invitationsApi } from '../api/photographer'
import { ApiError } from '../api/http'
import { Alert, Button, Card, PageSpinner } from '../components/ui'
import { formatDate } from '../lib/format'
import { useMe } from '../lib/session'
import { switchWorkspace } from '../lib/workspace'

/** Where an invitation link lands. Previewing is public; accepting needs the invited person to be signed in. */
export default function InviteAccept() {
  const { token = '' } = useParams()
  const me = useMe()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const preview = useQuery({
    queryKey: ['invitation', token],
    queryFn: () => invitationsApi.preview(token),
    retry: false,
  })
  const accept = useMutation({
    mutationFn: () => invitationsApi.accept(token),
    onSuccess: async (ws) => {
      await qc.invalidateQueries({ queryKey: ['me'] })
      switchWorkspace(ws.id)
      navigate('/app', { replace: true })
    },
  })
  const from = { from: `/invite/${token}` }
  let body
  if (preview.isPending || me.isPending) body = <PageSpinner label="Checking the invitation" />
  else if (preview.error) {
    const gone = preview.error instanceof ApiError && preview.error.status === 410
    body = (
      <Alert>
        {gone
          ? 'This invitation has already been used, was cancelled, or has expired. Ask the workspace owner for a new one.'
          : 'This invitation link is not valid. Check that you copied the whole link.'}
      </Alert>
    )
  } else {
    const inv = preview.data
    body = (
      <div className="space-y-4">
        <p className="text-[15px]">
          You have been invited to join <strong>{inv.workspace_name}</strong> as <strong>{inv.role_label}</strong>.
        </p>
        <p className="text-sm text-muted">
          The invitation is for {inv.email_hint} and is valid until {formatDate(inv.expires_at)}.
        </p>
        {me.data ? (
          <>
            <p className="text-sm">
              You are signed in as <strong>{me.data.email}</strong>. The invitation only works for the address it was made for.
            </p>
            {accept.error && <Alert>{accept.error.message}</Alert>}
            <Button size="lg" className="w-full" loading={accept.isPending} onClick={() => accept.mutate()}>
              Accept and join {inv.workspace_name}
            </Button>
          </>
        ) : (
          <div className="flex flex-col gap-2">
            <Link to="/login" state={from} className="ui-button inline-flex h-12 items-center justify-center rounded-lg bg-brand-600 px-6 font-medium text-white">
              {inv.account_exists ? 'Sign in to accept' : 'I already have an account'}
            </Link>
            <Link to={`/register?invite=${encodeURIComponent(token)}`} className="ui-button inline-flex h-12 items-center justify-center rounded-lg border border-line-strong bg-surface px-6 font-medium">
              Create an account
            </Link>
          </div>
        )}
      </div>
    )
  }
  return (
    <div className="auth-form-shell">
      <p className="auth-form-eyebrow">WORKSPACE INVITATION</p>
      <h1 className="font-display text-3xl font-semibold tracking-tight">Join a workspace</h1>
      <Card className="auth-form-card mt-6">{body}</Card>
    </div>
  )
}
