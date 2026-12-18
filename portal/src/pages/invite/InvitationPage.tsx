import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useParams, useSearchParams } from 'react-router'
import { inviteApi } from '../../api/invite'
import { ApiError } from '../../api/http'
import { InvitationView } from '../../features/invitation/InvitationView'
import { emptyContent, remembered } from '../../features/invitation/invitationModel'
import { RsvpForm } from '../../features/invitation/RsvpForm'
import { invitationStyle } from '../../features/invitation/templates'
import { APP_NAME } from '../../lib/brand'

const save = (blob: Blob, name: string) => {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}

/** A quiet full-page message in the invitation's own look (used before the real look is known). */
function Notice({ title, children }: { title: string; children?: React.ReactNode }) {
  const { attrs, style } = invitationStyle(emptyContent())
  return (
    <main className="iv-root iv-page iv-centered" {...attrs} style={style}>
      <div className="iv-card iv-narrow">
        <h1 className="iv-h2">{title}</h1>
        {children}
        <p className="iv-note iv-foot-note">{APP_NAME}</p>
      </div>
    </main>
  )
}

function CalendarButton({ token, pass }: { token: string; pass: string | null }) {
  const get = useMutation({ mutationFn: () => inviteApi.blob(inviteApi.calendarPath(token), pass), onSuccess: (b) => save(b, 'invitation.ics') })
  return (
    <>
      <button type="button" className="iv-btn iv-btn-ghost iv-btn-small" onClick={() => get.mutate()} disabled={get.isPending}>
        Add to calendar
      </button>
      {get.error && (
        <p role="alert" className="iv-error">
          Could not make the calendar file. Please try again.
        </p>
      )}
    </>
  )
}

function PasswordGate({ token, onOpen }: { token: string; onOpen: (pass: string) => void }) {
  const [password, setPassword] = useState('')
  const unlock = useMutation({ mutationFn: () => inviteApi.unlock(token, password), onSuccess: (r) => onOpen(r.pass) })
  const { attrs, style } = invitationStyle(emptyContent())
  const wrong = unlock.error instanceof ApiError && unlock.error.status === 403
  const limited = unlock.error instanceof ApiError && unlock.error.status === 429
  return (
    <main className="iv-root iv-page iv-centered" {...attrs} style={style}>
      <form
        className="iv-card iv-narrow iv-form"
        onSubmit={(e) => {
          e.preventDefault()
          if (password) unlock.mutate()
        }}
      >
        <h1 className="iv-h2">This invitation has a password</h1>
        <p className="iv-note">The hosts will have told you the password. It is only used to open this page.</p>
        <div>
          <label htmlFor="iv-pass" className="iv-field-label">
            Password
          </label>
          <input id="iv-pass" type="password" className="iv-input" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        {unlock.error && (
          <p role="alert" className="iv-error">
            {limited ? 'Too many tries. Please wait a while and try again.' : wrong ? 'That password is not right.' : 'That did not work. Please try again.'}
          </p>
        )}
        <button type="submit" className="iv-btn" disabled={!password || unlock.isPending}>
          {unlock.isPending ? 'Opening…' : 'Open the invitation'}
        </button>
      </form>
    </main>
  )
}

/** `/i/<token>`: what a guest sees. No sign-in: the secret in the link is the credential. */
export default function InvitationPage() {
  const { token = '' } = useParams()
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  // The confirmation e-mail's "change your reply" link carries the reply's edit token as `?e=`. Keep it (so the form below
  // finds the reply on this device) and take it out of the address bar so it is not left in the history or a copied link.
  useState(() => {
    const e = params.get('e')
    if (e) remembered.setEdit(token, e)
    return null
  })
  useEffect(() => {
    if (!params.has('e')) return
    const next = new URLSearchParams(params)
    next.delete('e')
    setParams(next, { replace: true })
  }, [params, setParams])
  const guestSig = params.get('g')
  const [pass, setPass] = useState<string | null>(() => remembered.pass(token))
  // keep showing the previous answer while a new pass is tried, so the password box does not flash away and back
  const q = useQuery({ queryKey: ['invite', token, pass, guestSig], queryFn: () => inviteApi.get(token, pass, guestSig), retry: false, refetchOnWindowFocus: false, placeholderData: (prev) => prev })
  const data = q.data

  // a stored pass that no longer works (12 hours, or the password or link changed): forget it and ask again
  useEffect(() => {
    if (data?.locked && pass && !q.isPlaceholderData) {
      remembered.setPass(token, null)
      setPass(null)
    }
  }, [data?.locked, pass, token, q.isPlaceholderData])

  useEffect(() => {
    if (!data?.title) return
    const before = document.title
    document.title = data.title
    return () => {
      document.title = before
    }
  }, [data?.title])

  if (q.isPending) return <Notice title="Opening the invitation…" />
  if (q.error) {
    const limited = q.error instanceof ApiError && q.error.status === 429
    return limited ? (
      <Notice title="Please wait a moment">
        <p className="iv-note">This page has been opened too many times from your connection. Try again in a minute.</p>
      </Notice>
    ) : (
      <Notice title="This invitation is not available">
        <p className="iv-note">The link may have been replaced or switched off. Please ask the hosts for the current link.</p>
      </Notice>
    )
  }
  if (!data || data.locked || !data.content || !data.rsvp) {
    return (
      <PasswordGate
        token={token}
        onOpen={(p) => {
          remembered.setPass(token, p)
          setPass(p)
        }}
      />
    )
  }
  return (
    <main>
      <InvitationView
        content={data.content}
        photoSrc={(id, size) => inviteApi.photoPath(token, id, size)}
        pass={pass}
        calendar={data.content.starts_at ? <CalendarButton token={token} pass={pass} /> : null}
      >
        <RsvpForm token={token} pass={pass} rules={data.rsvp} mailAvailable={data.mail_available} guest={data.guest ?? null} guestSig={data.guest ? guestSig : null} onChanged={() => void qc.invalidateQueries({ queryKey: ['invite', token] })} />
      </InvitationView>
    </main>
  )
}
