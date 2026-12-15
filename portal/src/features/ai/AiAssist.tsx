import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { aiApi, albums as albumsApi } from '../../api/photographer'
import type { AiAlbums, AiDescription } from '../../api/types'
import { Alert, Button, CheckField, Dialog, Icon, TextAreaField, TextField } from '../../components/ui'

/** Where a suggestion came from, always said plainly. */
export function SourceNote({ source, notice }: { source: 'ai' | 'template'; notice: string | null }) {
  return (
    <p className="ai-source" role="status">
      <Icon name={source === 'ai' ? 'check' : 'help'} />
      {source === 'ai'
        ? 'Written by the AI assistant from the general details you gave. Please read and edit it before you use it.'
        : (notice ?? 'A ready-made template is shown.')}
    </p>
  )
}

/**
 * "Suggest a description": asks only when the button is pressed, shows the answer for review and never
 * saves anything itself. `onUse` hands the (editable) text to the form, which the photographer then saves.
 */
export function DescriptionAssist({
  eventType,
  place,
  onUse,
}: {
  eventType: string
  place?: string
  onUse: (text: string) => void
}) {
  const [style, setStyle] = useState('')
  const [keywords, setKeywords] = useState('')
  const [draft, setDraft] = useState<AiDescription | null>(null)
  const [text, setText] = useState('')
  const ask = useMutation({
    mutationFn: () =>
      aiApi.description({
        event_type: eventType || 'event',
        place: place?.trim() || undefined,
        style: style.trim() || undefined,
        keywords: keywords.trim() || undefined,
      }),
    onSuccess: (d) => {
      setDraft(d)
      setText(d.description)
    },
  })
  return (
    <details className="ai-assist">
      <summary>
        <Icon name="brand" /> Help me write this
      </summary>
      <div className="ai-assist-body">
        <p className="text-sm text-muted">
          Only the event type, place and the words below are used. Names, client details and photos are never sent.
          Nothing is saved until you choose to use the text.
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField label="Style or tradition (optional)" value={style} onChange={(e) => setStyle(e.target.value)} maxLength={60} />
          <TextField
            label="Things to mention (optional)"
            value={keywords}
            onChange={(e) => setKeywords(e.target.value)}
            maxLength={200}
            placeholder="music, family, outdoor venue"
          />
        </div>
        <div className="mt-3">
          <Button variant="secondary" size="sm" loading={ask.isPending} onClick={() => ask.mutate()} icon={<Icon name="brand" />}>
            {draft ? 'Suggest another' : 'Suggest a description'}
          </Button>
        </div>
        {ask.error && <Alert className="mt-3">{ask.error.message}</Alert>}
        {draft && (
          <div className="ai-draft">
            <SourceNote source={draft.source} notice={draft.notice} />
            <TextAreaField label="Suggested description (you can edit it)" value={text} onChange={(e) => setText(e.target.value)} rows={4} maxLength={1500} />
            <div className="mt-3 flex flex-wrap gap-2">
              <Button
                size="sm"
                disabled={!text.trim()}
                onClick={() => {
                  onUse(text.trim())
                  setDraft(null)
                }}
              >
                Use this text
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setDraft(null)}>
                Discard
              </Button>
            </div>
          </div>
        )}
      </div>
    </details>
  )
}

/** Suggest albums for an event; the photographer ticks, renames and creates the ones they want. */
export function AlbumSuggestDialog({
  open,
  onClose,
  eventId,
  eventType,
  existing,
  onCreated,
}: {
  open: boolean
  onClose: () => void
  eventId: string
  eventType: string
  existing: string[]
  onCreated?: (count: number) => void
}) {
  const qc = useQueryClient()
  const [style, setStyle] = useState('')
  const [result, setResult] = useState<AiAlbums | null>(null)
  const [rows, setRows] = useState<{ title: string; on: boolean }[]>([])
  const have = new Set(existing.map((t) => t.toLocaleLowerCase()))
  const ask = useMutation({
    mutationFn: () => aiApi.albums({ event_type: eventType || 'event', style: style.trim() || undefined }),
    onSuccess: (r) => {
      setResult(r)
      setRows(r.albums.map((title) => ({ title, on: !have.has(title.toLocaleLowerCase()) })))
    },
  })
  const create = useMutation({
    mutationFn: async () => {
      const chosen = rows.filter((r) => r.on && r.title.trim())
      for (const r of chosen) await albumsApi.create(eventId, r.title.trim())
      return chosen.length
    },
    onSuccess: (n) => {
      qc.invalidateQueries({ queryKey: ['albums', eventId] })
      qc.invalidateQueries({ queryKey: ['event', eventId] })
      qc.invalidateQueries({ queryKey: ['events'] })
      onCreated?.(n)
      setResult(null)
      onClose()
    },
  })
  const count = rows.filter((r) => r.on && r.title.trim()).length
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Suggest albums"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={create.isPending} disabled={!result || count === 0} onClick={() => create.mutate()}>
            Create {count || ''} album{count === 1 ? '' : 's'}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <p className="text-sm text-muted">
          Albums are suggested from the event type only. Nothing is created until you press Create, and you can rename
          or untick any suggestion first.
        </p>
        <TextField label="Style or tradition (optional)" value={style} onChange={(e) => setStyle(e.target.value)} maxLength={60} placeholder="e.g. Indian" />
        <Button variant="secondary" size="sm" loading={ask.isPending} onClick={() => ask.mutate()} icon={<Icon name="brand" />}>
          {result ? 'Suggest again' : 'Suggest albums'}
        </Button>
        {ask.error && <Alert>{ask.error.message}</Alert>}
        {result && (
          <div>
            <SourceNote source={result.source} notice={result.notice} />
            <ul className="ai-album-list">
              {rows.map((r, i) => (
                <li key={i}>
                  <CheckField
                    label={<span className="sr-only">Create “{r.title}”</span>}
                    checked={r.on}
                    onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, on: e.target.checked } : x)))}
                  />
                  <TextField
                    label={`Album ${i + 1} name`}
                    className="ai-album-name"
                    value={r.title}
                    maxLength={100}
                    onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))}
                  />
                  {have.has(r.title.toLocaleLowerCase()) && <span className="text-xs text-muted">already exists</span>}
                </li>
              ))}
            </ul>
          </div>
        )}
        {create.error && <Alert>{create.error.message}</Alert>}
      </div>
    </Dialog>
  )
}
