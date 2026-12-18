/** 22.2: guests who asked about their data. The studio does the work and answers. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { KIND_LABELS, privacyApi } from '../../api/account'
import type { PrivacyRequest } from '../../api/account'
import { Alert, Badge, Button, Card, CheckField, PageSpinner, TextAreaField, useToast } from '../../components/ui'
import { formatDateTime } from '../../lib/format'

function RequestCard({ eventId, item, canRemoveFaces }: { eventId: string; item: PrivacyRequest; canRemoveFaces: boolean }) {
  const qc = useQueryClient()
  const toast = useToast()
  const hasFaces = item.photos > 0 && canRemoveFaces
  const [faces, setFaces] = useState(hasFaces && item.kind === 'remove_face')
  const [note, setNote] = useState('')
  const answer = useMutation({
    mutationFn: (action: 'done' | 'declined') =>
      privacyApi.resolve(eventId, item.id, { action, note: note.trim() || null, remove_faces: action === 'done' && faces }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['privacy-requests', eventId] })
      toast.show('Answered. The guest gets an e-mail.', 'success')
    },
  })
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-medium">{KIND_LABELS[item.kind]}</h3>
        <Badge tone={item.state === 'open' ? 'warn' : 'neutral'}>{item.state === 'open' ? 'Waiting for you' : item.state === 'done' ? 'Done' : 'Declined'}</Badge>
      </div>
      <p className="mt-1 text-sm text-muted">
        {item.email ?? 'Address already removed'} · asked {formatDateTime(item.created_at)}
      </p>
      {item.message && <p className="mt-2 text-[15px]">{item.message}</p>}
      {item.photos > 0 && (
        <>
          <p className="mt-3 text-sm text-muted">Their selfie search matched {item.photos} photo{item.photos === 1 ? '' : 's'}.</p>
          <ul className="mt-2 flex flex-wrap gap-2" aria-label="Matched photos">
            {item.thumb_urls.map((u, i) => (
              <li key={u}>
                <img src={u} alt={`Matched photo ${i + 1}`} className="size-16 rounded-lg object-cover" loading="lazy" />
              </li>
            ))}
          </ul>
        </>
      )}
      {item.resolution && <p className="mt-2 text-sm">Your answer: {item.resolution}</p>}
      {item.state === 'open' && (
        <div className="mt-4 space-y-3">
          {hasFaces && (
            <CheckField
              label="Remove their face data from these photos (face search will no longer find them; the photos stay)"
              checked={faces}
              onChange={(e) => setFaces(e.target.checked)}
            />
          )}
          <TextAreaField label="Note to the guest (optional)" value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} />
          {answer.error && <Alert>{answer.error.message}</Alert>}
          <div className="flex flex-wrap gap-2">
            <Button loading={answer.isPending && answer.variables === 'done'} disabled={answer.isPending} onClick={() => answer.mutate('done')}>
              Mark as done
            </Button>
            <Button variant="secondary" disabled={answer.isPending} onClick={() => answer.mutate('declined')}>
              Decline
            </Button>
          </div>
        </div>
      )}
    </Card>
  )
}

export function PrivacyInbox({ eventId, view }: { eventId: string; view: 'open' | 'resolved' }) {
  const q = useQuery({ queryKey: ['privacy-requests', eventId, view], queryFn: () => privacyApi.list(eventId, view) })
  return (
    <section aria-labelledby="privacy-requests-h" className="space-y-3 border-t border-line pt-5">
      <h2 id="privacy-requests-h" className="font-display text-xl font-semibold">Requests about personal data</h2>
      <p className="max-w-2xl text-[15px] text-muted">Each one was confirmed from the guest’s inbox. “Delete what you keep about me” also removes their alert, lead and reply addresses for this event when you mark it done.</p>
      {q.isPending && <PageSpinner />}
      {q.error && <Alert>{q.error.message}</Alert>}
      {q.data?.items.length === 0 && <p className="text-sm text-muted">{view === 'open' ? 'None waiting.' : 'None answered yet.'}</p>}
      {q.data?.items.map((item) => (
        <RequestCard key={item.id} eventId={eventId} item={item} canRemoveFaces={q.data.can_remove_faces} />
      ))}
    </section>
  )
}
