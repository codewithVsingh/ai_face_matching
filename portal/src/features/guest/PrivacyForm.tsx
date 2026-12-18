/** 22.2: ask the studio about your own data. Confirmed from the inbox before the studio sees it. */
import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { KIND_LABELS, privacyApi } from '../../api/account'
import type { PrivacyKind } from '../../api/account'
import { Alert, Button, SelectField, TextAreaField, TextField } from '../../components/ui'

export function PrivacyForm() {
  const contact = useQuery({ queryKey: ['guest', 'privacy'], queryFn: privacyApi.contact })
  const [kind, setKind] = useState<PrivacyKind>('remove_face')
  const [email, setEmail] = useState('')
  const [message, setMessage] = useState('')
  const send = useMutation({ mutationFn: () => privacyApi.ask({ kind, email: email.trim(), message: message.trim() || null }) })
  const c = contact.data
  if (!c) return null
  if (!c.available) {
    return (
      <p>
        To ask what is kept about you, or to have it removed, contact {c.studio_name}
        {c.contact_email ? <> at <a href={`mailto:${c.contact_email}`} className="underline">{c.contact_email}</a></> : null}.
      </p>
    )
  }
  if (send.isSuccess) return <Alert tone="good">Check your inbox and open the link we sent. {c.studio_name} sees your request only after that.</Alert>
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        send.mutate()
      }}
    >
      <p>For “remove my face”, search with your selfie first so the studio knows which photos you mean. Your selfie is still never stored.</p>
      <SelectField label="What do you want?" value={kind} onChange={(e) => setKind(e.target.value as PrivacyKind)}>
        {(Object.keys(KIND_LABELS) as PrivacyKind[]).map((k) => (
          <option key={k} value={k}>
            {KIND_LABELS[k]}
          </option>
        ))}
      </SelectField>
      <TextField label="Your e-mail address" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
      <TextAreaField label="Anything else (optional)" value={message} maxLength={1000} onChange={(e) => setMessage(e.target.value)} />
      {send.error && <Alert>{send.error.message}</Alert>}
      <Button type="submit" loading={send.isPending} disabled={!email.trim()}>
        Send
      </Button>
    </form>
  )
}
