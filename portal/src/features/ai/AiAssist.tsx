import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { aiApi, albums as albumsApi } from '../../api/photographer'
import type { AiAlbums, AiDescription } from '../../api/types'
import { Alert, Badge, Button, CheckField, Dialog, Icon, TextAreaField, TextField } from '../../components/ui'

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
 * "Help me write this" / "Refine or rewrite": asks only when pressed, shows the answer for review and
 * never saves anything itself. `onUse` hands the (editable) text to the form, which the user then saves.
 * When `eventId` is passed, the server caps uses at 3 free rewrites per day for that event.
 */
export function DescriptionAssist({
  eventId,
  eventType,
  place,
  currentText = '',
  onUse,
}: {
  eventId?: string
  eventType: string
  place?: string
  currentText?: string
  onUse: (text: string) => void
}) {
  const qc = useQueryClient()
  const [style, setStyle] = useState('')
  const [keywords, setKeywords] = useState('')
  const [tone, setTone] = useState<'warm' | 'professional' | 'playful'>('warm')
  const [draft, setDraft] = useState<AiDescription | null>(null)
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)

  const statusQ = useQuery({
    queryKey: ['ai-status', eventId ?? 'new'],
    queryFn: () => aiApi.status(eventId),
    enabled: !!eventId,
  })

  const limit = statusQ.data?.event_desc_limit_today ?? 3
  const remaining =
    draft?.remaining_today ?? statusQ.data?.event_desc_remaining_today ?? limit
  const exhausted = !!eventId && remaining <= 0
  const hasDraftNotes = currentText.trim().length > 0

  const ask = useMutation({
    mutationFn: (mode: 'generate' | 'refine') =>
      aiApi.description({
        event_id: eventId,
        event_type: eventType || 'event',
        place: place?.trim() || undefined,
        style: style.trim() || undefined,
        keywords: keywords.trim() || undefined,
        draft_text: mode === 'refine' ? currentText.trim() : undefined,
        tone,
        mode,
      }),
    onSuccess: (d) => {
      setDraft(d)
      setText(d.description)
      setOpen(true)
      if (eventId) void qc.invalidateQueries({ queryKey: ['ai-status', eventId] })
    },
  })

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {hasDraftNotes && (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              loading={ask.isPending && ask.variables === 'refine'}
              disabled={ask.isPending || exhausted}
              onClick={() => ask.mutate('refine')}
              icon={<Icon name="brand" />}
            >
              Refine / Rewrite
            </Button>
          )}
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-dashed border-line-strong bg-surface px-3 text-sm font-medium text-brand-700 transition-colors hover:border-brand-600 hover:bg-brand-50/50"
          >
            <Icon name="brand" className="size-4" />
            <span>Help me write this</span>
          </button>
        </div>
        {eventId && (
          <Badge tone={exhausted ? 'warn' : 'neutral'}>
            {remaining} of {limit} free uses left today
          </Badge>
        )}
      </div>

      {ask.error && <Alert>{ask.error.message}</Alert>}

      {open && (
        <div className="rounded-xl border border-line bg-paper/70 p-4 space-y-3">
          <p className="text-sm text-muted">
            Only the event type, place, tone and your short notes are used. Names, emails, phone numbers and photos are never sent.
            Nothing is saved until you click Save changes.
          </p>
          <div className="grid gap-3 sm:grid-cols-3">
            <TextField
              label="Style or tradition (optional)"
              value={style}
              onChange={(e) => setStyle(e.target.value)}
              maxLength={60}
              placeholder="e.g. Marathon, Haldi"
            />
            <TextField
              label="Things to mention (optional)"
              value={keywords}
              onChange={(e) => setKeywords(e.target.value)}
              maxLength={200}
              placeholder="music, family, outdoor venue"
            />
            <div className="block text-sm">
              <span className="mb-1.5 block font-medium text-ink">Tone</span>
              <div className="inline-flex h-11 w-full rounded-lg border border-line-strong bg-surface p-1">
                {(['warm', 'professional', 'playful'] as const).map((t) => (
                  <button
                    key={t}
                    type="button"
                    aria-pressed={tone === t}
                    onClick={() => setTone(t)}
                    className={`flex-1 rounded-md text-xs font-medium capitalize transition-colors ${
                      tone === t ? 'bg-brand-600 text-white' : 'text-muted hover:text-ink'
                    }`}
                  >
                    {t}
                  </button>
                ))}
              </div>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              loading={ask.isPending && ask.variables === 'generate'}
              disabled={ask.isPending || exhausted}
              onClick={() => ask.mutate('generate')}
              icon={<Icon name="brand" />}
            >
              {draft ? 'Suggest another' : 'Suggest a description'}
            </Button>
            {hasDraftNotes && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                loading={ask.isPending && ask.variables === 'refine'}
                disabled={ask.isPending || exhausted}
                onClick={() => ask.mutate('refine')}
              >
                Rewrite my text
              </Button>
            )}
          </div>
        </div>
      )}

      {draft && (
        <div className="ai-draft">
          <SourceNote source={draft.source} notice={draft.notice} />
          <TextAreaField
            label="Suggested description (you can edit it)"
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={4}
            maxLength={1500}
          />
          <div className="mt-3 flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              disabled={!text.trim()}
              onClick={() => {
                onUse(text.trim())
                setDraft(null)
              }}
            >
              Use this text
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setDraft(null)}>
              Discard
            </Button>
          </div>
        </div>
      )}
    </div>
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
