/** 22.2: something is waiting to be deleted, and there is still time to stop it. */
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { accountApi } from '../../api/account'
import { Alert, Button } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { useMe } from '../../lib/session'
import { useActiveWorkspace } from '../../lib/workspace'

export function DeletionBanner() {
  const me = useMe()
  const qc = useQueryClient()
  const { active } = useActiveWorkspace()
  const keep = useMutation({ mutationFn: accountApi.keepAccount, onSuccess: () => qc.invalidateQueries() })
  return (
    <>
      {me.data?.deletion_due_at && (
        <Alert tone="warn" className="mb-4 flex flex-wrap items-center gap-3">
          <span className="flex-1">Your account will be deleted on {formatDateTime(me.data.deletion_due_at)}.</span>
          <Button size="sm" loading={keep.isPending} onClick={() => keep.mutate()}>
            Keep my account
          </Button>
          {keep.error && <span className="text-rose-700">{keep.error.message}</span>}
        </Alert>
      )}
      {active?.deletion_due_at && (
        <Alert tone="warn" className="mb-4">
          {active.org_name} will be deleted on {formatDateTime(active.deletion_due_at)}. Guests can no longer open its
          links. {active.role === 'owner' ? <Link to="/app/settings/workspaces" className="font-medium underline">Keep this workspace</Link> : 'An owner can still stop it.'}
        </Alert>
      )}
    </>
  )
}
