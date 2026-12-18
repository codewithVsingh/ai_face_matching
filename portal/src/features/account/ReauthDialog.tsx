/** 22.2: ask for the password again before a risky administrator action, then let it run. */
import { useMutation } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { accountApi } from '../../api/account'
import { setReauthHandler } from '../../api/http'
import { Alert, Button, Dialog, TextField } from '../../components/ui'
import { useMe } from '../../lib/session'

export function ReauthDialog() {
  const me = useMe()
  const [open, setOpen] = useState(false)
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const waiting = useRef<((ok: boolean) => void)[]>([])

  const finish = (ok: boolean) => {
    setOpen(false)
    setPassword('')
    setCode('')
    waiting.current.splice(0).forEach((resolve) => resolve(ok))
  }

  useEffect(() => {
    setReauthHandler(
      () =>
        new Promise<boolean>((resolve) => {
          waiting.current.push(resolve)
          setOpen(true)
        }),
    )
    return () => setReauthHandler(null)
  }, [])

  const confirm = useMutation({
    mutationFn: () => accountApi.reauth(password, code.trim()),
    onSuccess: () => finish(true),
  })

  return (
    <Dialog open={open} onClose={() => finish(false)} title="Type your password again" size="sm">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          confirm.mutate()
        }}
      >
        <p className="text-sm text-muted">This action needs you to prove it is still you.</p>
        <TextField label="Password" type="password" autoComplete="current-password" autoFocus required maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
        {me.data?.totp_enabled && (
          <TextField label="One-time code" inputMode="numeric" autoComplete="one-time-code" required maxLength={20} value={code} onChange={(e) => setCode(e.target.value)} />
        )}
        {confirm.error && <Alert>{confirm.error.message}</Alert>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={() => finish(false)}>
            Cancel
          </Button>
          <Button type="submit" loading={confirm.isPending} disabled={!password}>
            Continue
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
