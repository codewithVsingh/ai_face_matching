import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useParams } from 'react-router'
import { analyticsApi } from '../../api/photographer'
import { ApiError } from '../../api/http'
import { Alert, Button, PageSpinner, TextField } from '../../components/ui'
import { Engagement } from '../../features/analytics/Engagement'
import { rangeText } from '../../features/analytics/model'
import { APP_NAME } from '../../lib/brand'
import { formatDate } from '../../lib/format'

const passKey = (token: string) => `afm.reportpass.${token}`
const readPass = (token: string): string | null => {
  try {
    return sessionStorage.getItem(passKey(token))
  } catch {
    return null
  }
}

function PasswordGate({ token, onOpen }: { token: string; onOpen: (pass: string) => void }) {
  const [password, setPassword] = useState('')
  const unlock = useMutation({ mutationFn: () => analyticsApi.unlockReport(token, password), onSuccess: (r) => onOpen(r.pass) })
  const wrong = unlock.error instanceof ApiError && unlock.error.status === 403
  const limited = unlock.error instanceof ApiError && unlock.error.status === 429
  return (
    <main className="mx-auto max-w-md px-4 py-16">
      <form
        className="space-y-3 rounded-lg border border-line p-5"
        onSubmit={(e) => {
          e.preventDefault()
          if (password) unlock.mutate()
        }}
      >
        <h1 className="font-display text-xl font-semibold">This report has a password</h1>
        <p className="text-sm text-muted">The person who sent you the link will have told you the password.</p>
        <TextField label="Password" type="password" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} />
        {unlock.error && <Alert>{limited ? 'Too many tries. Please wait a while and try again.' : wrong ? 'That password is not right.' : 'That did not work. Please try again.'}</Alert>}
        <Button type="submit" loading={unlock.isPending} disabled={!password}>
          Open the report
        </Button>
      </form>
    </main>
  )
}

/** `/r/:token` - the read-only report a host shared. No sign-in; engagement totals only; not indexed by search engines. */
export default function ReportPage() {
  const { token = '' } = useParams()
  const qc = useQueryClient()
  const [pass, setPass] = useState<string | null>(() => readPass(token))
  const q = useQuery({ queryKey: ['report', token, pass], queryFn: () => analyticsApi.report(token, {}, pass), retry: false })
  useEffect(() => {
    const meta = document.createElement('meta')
    meta.name = 'robots'
    meta.content = 'noindex, nofollow'
    document.head.appendChild(meta)
    return () => {
      document.head.removeChild(meta)
    }
  }, [])
  if (q.isPending) return <PageSpinner label="Opening the report" />
  if (q.error instanceof ApiError && q.error.status === 401 && q.error.code === 'password_required') {
    return (
      <PasswordGate
        token={token}
        onOpen={(p) => {
          try {
            sessionStorage.setItem(passKey(token), p)
          } catch {
            /* private mode: asked again next time */
          }
          setPass(p)
          void qc.invalidateQueries({ queryKey: ['report', token] })
        }}
      />
    )
  }
  if (q.error || !q.data) {
    const gone = q.error instanceof ApiError && q.error.status === 404
    return (
      <main className="mx-auto max-w-md px-4 py-20 text-center">
        <h1 className="font-display text-2xl font-semibold">{gone ? 'This report link is not working' : 'The report could not be opened'}</h1>
        <p className="mt-2 text-muted">{gone ? 'It may have been replaced or switched off. Ask the sender for the current link.' : 'Check your connection and try again.'}</p>
      </main>
    )
  }
  const r = q.data
  return (
    <main className="analytics-report mx-auto max-w-5xl space-y-5 px-4 py-8">
      <div className="no-print flex items-center justify-between">
        <p className="font-display text-lg font-semibold">{APP_NAME}</p>
        <Button variant="secondary" onClick={() => window.print()}>
          Print or save as PDF
        </Button>
      </div>
      <header>
        <p className="section-eyebrow">ENGAGEMENT REPORT</p>
        <h1 className="font-display text-3xl font-semibold">{r.event_name}</h1>
        {r.event_date && <p className="text-muted">{formatDate(r.event_date)}</p>}
        <p className="text-sm text-muted">
          {rangeText(r.first, r.last)} · {r.tz} time · read-only
        </p>
      </header>
      <Engagement a={r} />
      <p className="text-sm text-muted">Totals only. No guest is named, listed or followed.</p>
    </main>
  )
}
