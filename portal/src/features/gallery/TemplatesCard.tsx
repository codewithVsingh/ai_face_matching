import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { designApi, designTemplatesApi } from '../../api/photographer'
import type { DesignConfig, DesignState, DesignTemplate } from '../../api/types'
import { Alert, Button, Card, ConfirmDialog, PromptDialog, useToast } from '../../components/ui'
import { themeById } from './themes'

const selectCls = 'select-control h-10 w-full rounded-lg border border-line-strong bg-surface pl-3 pr-9 text-sm'

type Props = {
  eventId: string
  orgId: string
  /** the editor's current choices (saved as a template when asked) */
  form: DesignConfig
  /** the editor has changes that are not saved yet: applying a template would replace them */
  dirty: boolean
  /** called with the new design state after a template was applied to the draft */
  onApplied: (state: DesignState) => void
}

/** Reuse a look: apply a workspace template to this event's draft, or keep the current look as a template. */
export function TemplatesCard({ eventId, orgId, form, dirty, onApplied }: Props) {
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['design-templates', orgId], queryFn: () => designTemplatesApi.list(orgId) })
  const [chosen, setChosen] = useState('')
  const [saving, setSaving] = useState(false)
  const [confirmApply, setConfirmApply] = useState(false)
  const [renaming, setRenaming] = useState<DesignTemplate | null>(null)
  const [deleting, setDeleting] = useState<DesignTemplate | null>(null)
  const refresh = () => qc.invalidateQueries({ queryKey: ['design-templates', orgId] })

  const apply = useMutation({
    mutationFn: () => designApi.applyTemplate(eventId, chosen),
    onSuccess: (s) => {
      setConfirmApply(false)
      onApplied(s)
    },
    onError: () => setConfirmApply(false),
  })
  const create = useMutation({
    mutationFn: (name: string) => designTemplatesApi.create(orgId, name, form),
    onSuccess: (t) => {
      setSaving(false)
      setChosen(t.id)
      void refresh()
      toast.show(`Saved “${t.name}” as a template.`, 'success')
    },
  })
  const rename = useMutation({
    mutationFn: (name: string) => designTemplatesApi.rename(orgId, renaming!.id, name),
    onSuccess: () => {
      setRenaming(null)
      void refresh()
      toast.show('Template renamed.', 'success')
    },
  })
  const remove = useMutation({
    mutationFn: () => designTemplatesApi.remove(orgId, deleting!.id),
    onSuccess: () => {
      if (chosen === deleting?.id) setChosen('')
      setDeleting(null)
      void refresh()
      toast.show('Template deleted. Galleries that used it keep their look.', 'success')
    },
    onError: () => setDeleting(null),
  })

  const list = q.data ?? []
  const error = apply.error ?? remove.error
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Templates</h2>
      <p className="mt-1 text-sm text-muted">
        Reuse a look across your galleries. A template carries the theme, fonts, colours and layout, not this event’s cover photo, headline, description or featured sets.
      </p>
      {error && <Alert className="mt-3">{error.message}</Alert>}
      <div className="mt-3 space-y-3">
        <label className="block text-sm font-medium">
          Apply a template to the draft
          <select className={`${selectCls} mt-1`} value={chosen} onChange={(e) => setChosen(e.target.value)} disabled={q.isPending || list.length === 0}>
            <option value="">{q.isPending ? 'Loading…' : list.length === 0 ? 'No templates yet' : 'Choose a template…'}</option>
            {list.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} ({themeById(t.config.theme).label})
              </option>
            ))}
          </select>
        </label>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" disabled={!chosen || apply.isPending} loading={apply.isPending} onClick={() => (dirty ? setConfirmApply(true) : apply.mutate())}>
            Apply to draft
          </Button>
          <Button size="sm" variant="secondary" onClick={() => setSaving(true)}>
            Save current look as template…
          </Button>
        </div>
        <p className="text-xs text-muted">Applying changes the draft only. Guests see no change until you publish.</p>
        {list.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer font-medium">Manage templates ({list.length})</summary>
            <ul className="mt-2 divide-y divide-line">
              {list.map((t) => (
                <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span className="min-w-0 truncate">{t.name}</span>
                  <span className="flex gap-1">
                    <Button size="sm" variant="ghost" onClick={() => setRenaming(t)} aria-label={`Rename ${t.name}`}>
                      Rename
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setDeleting(t)} aria-label={`Delete ${t.name}`}>
                      Delete
                    </Button>
                  </span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>

      <PromptDialog open={saving} title="Save as template" label="Template name" confirmLabel="Save template" busy={create.isPending} error={create.error?.message} onSubmit={(n) => create.mutate(n)} onClose={() => setSaving(false)} />
      <PromptDialog open={renaming !== null} title="Rename template" label="Template name" initial={renaming?.name ?? ''} confirmLabel="Rename" busy={rename.isPending} error={rename.error?.message} onSubmit={(n) => rename.mutate(n)} onClose={() => setRenaming(null)} />
      <ConfirmDialog open={deleting !== null} title="Delete this template?" confirmLabel="Delete template" danger busy={remove.isPending} onConfirm={() => remove.mutate()} onClose={() => setDeleting(null)}>
        <p>“{deleting?.name}” will be removed from your workspace. Galleries that already used it keep their look.</p>
      </ConfirmDialog>
      <ConfirmDialog open={confirmApply} title="Replace your unsaved changes?" confirmLabel="Apply template" busy={apply.isPending} onConfirm={() => apply.mutate()} onClose={() => setConfirmApply(false)}>
        <p>You have changes in the editor that are not saved. Applying the template puts its look in your draft and those changes are lost.</p>
      </ConfirmDialog>
    </Card>
  )
}
