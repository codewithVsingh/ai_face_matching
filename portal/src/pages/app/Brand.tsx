import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { workspacesApi } from '../../api/photographer'
import type { Workspace } from '../../api/types'
import { Alert, Button, Card, ErrorState, PageHeader, SectionHeading, SkeletonPage, useToast } from '../../components/ui'
import { initials } from '../../lib/account'
import { formatDate } from '../../lib/format'
import { useActiveWorkspace, useWorkspaceProfile } from '../../lib/workspace'
import { BrandFields, BusinessFields, ContactFields, GuestVisibilityFields, InterestFields, SocialFields, draftFrom, patchFrom } from '../../features/workspace/ProfileFields'
import type { ProfileDraft } from '../../features/workspace/ProfileFields'
import { FeatureNotice } from '../../features/billing/FeatureNotice'

function LogoCard({ ws, canEdit }: { ws: Workspace; canEdit: boolean }) {
  const qc = useQueryClient()
  const toast = useToast()
  const input = useRef<HTMLInputElement>(null)
  const done = (w: Workspace, message: string) => {
    qc.setQueryData(['workspace', w.id], w)
    qc.invalidateQueries({ queryKey: ['me'] })
    toast.show(message, 'success')
  }
  const upload = useMutation({
    mutationFn: (file: File) => workspacesApi.uploadLogo(ws.id, file),
    onSuccess: (w) => done(w, 'Logo updated.'),
  })
  const remove = useMutation({
    mutationFn: () => workspacesApi.removeLogo(ws.id),
    onSuccess: (w) => done(w, 'Logo removed.'),
  })
  return (
    <Card>
      <SectionHeading icon="photo" title="Logo">
        Shown in the workspace switcher. PNG, JPEG or WebP, resized to fit 512 px.
      </SectionHeading>
      <div className="flex items-center gap-4">
        {ws.logo_url ? (
          <img src={ws.logo_url} alt={`${ws.name} logo`} className="logo-preview" />
        ) : (
          <span className="logo-preview" aria-hidden="true">
            {initials(ws.name)}
          </span>
        )}
        {canEdit && (
          <div className="flex flex-wrap gap-2">
            <input
              ref={input}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              className="sr-only"
              aria-label="Choose a logo file"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) upload.mutate(f)
                e.target.value = ''
              }}
            />
            <Button variant="secondary" loading={upload.isPending} onClick={() => input.current?.click()}>
              {ws.logo_url ? 'Replace logo' : 'Upload logo'}
            </Button>
            {ws.logo_url && (
              <Button variant="ghost" loading={remove.isPending} onClick={() => remove.mutate()}>
                Remove
              </Button>
            )}
          </div>
        )}
      </div>
      {(upload.error || remove.error) && <Alert className="mt-3">{(upload.error ?? remove.error)?.message}</Alert>}
    </Card>
  )
}

/** 22.7: every earlier name of the workspace. */
function NameHistoryCard({ orgId, name }: { orgId: string; name: string }) {
  const q = useQuery({ queryKey: ['workspace', orgId, 'names'], queryFn: () => workspacesApi.nameHistory(orgId), staleTime: 60_000 })
  if (!q.data || q.data.length === 0) return null
  return (
    <Card>
      <SectionHeading icon="folder" title="Earlier names">
        {name} was called this before. Old names never stay on galleries or invoices already shared.
      </SectionHeading>
      <ul className="mt-3 divide-y divide-line text-sm">
        {q.data.map((h, i) => (
          <li key={i} className="flex flex-wrap justify-between gap-2 py-2">
            <span>
              {h.old_name} <span className="text-muted">→ {h.new_name}</span>
            </span>
            <span className="text-muted">
              {formatDate(h.changed_at)}
              {h.changed_by ? ` · ${h.changed_by}` : ''}
            </span>
          </li>
        ))}
      </ul>
    </Card>
  )
}

export default function Brand() {
  const { active, can } = useActiveWorkspace()
  const profile = useWorkspaceProfile()
  const qc = useQueryClient()
  const toast = useToast()
  const canEdit = can('workspace.manage')
  const [draft, setDraft] = useState<ProfileDraft | null>(null)
  const loadedFor = useRef<string | null>(null)
  useEffect(() => {
    if (profile.data && loadedFor.current !== profile.data.id) {
      loadedFor.current = profile.data.id
      setDraft(draftFrom(profile.data))
    }
  }, [profile.data])
  const save = useMutation({
    mutationFn: () =>
      workspacesApi.update(
        active!.org_id,
        patchFrom(draft!, ['name', 'business_type', 'description', 'contact_email', 'contact_phone', 'website', 'location', 'brand_color', 'timezone', 'social_links', 'guest_hidden', 'interests', 'preferred_modules']),
      ),
    onSuccess: (w) => {
      qc.setQueryData(['workspace', w.id], w)
      qc.invalidateQueries({ queryKey: ['me'] })
      setDraft(draftFrom(w))
      toast.show('Studio profile saved.', 'success')
    },
  })
  if (profile.isPending || !draft) {
    if (profile.error) return <ErrorState message={profile.error.message} onRetry={() => profile.refetch()} />
    return <SkeletonPage label="Loading the studio profile" />
  }
  const ws = profile.data!
  const change = (patch: Partial<ProfileDraft>) => setDraft((d) => (d ? { ...d, ...patch } : d))
  return (
    <>
      <PageHeader
        title="Brand"
        subtitle={
          canEdit
            ? `How ${ws.name} presents itself. Profile completeness: ${ws.completeness}%.`
            : `The studio profile of ${ws.name}. Only owners and admins can change it.`
        }
      />
      <FeatureNotice feature="logo" className="mb-4" />
      <form
        className="space-y-6"
        onSubmit={(e) => {
          e.preventDefault()
          if (canEdit) save.mutate()
        }}
      >
        <LogoCard ws={ws} canEdit={canEdit} />
        <Card>
          <SectionHeading icon="folder" title="Studio" />
          <BusinessFields draft={draft} onChange={change} disabled={!canEdit} />
        </Card>
        <Card>
          <SectionHeading icon="mail" title="Contact">
            Visible to your team. It is not published anywhere yet.
          </SectionHeading>
          <ContactFields draft={draft} onChange={change} disabled={!canEdit} />
        </Card>
        <Card>
          <SectionHeading icon="share" title="Social links" />
          <SocialFields draft={draft} onChange={change} disabled={!canEdit} />
          <h3 className="mb-2 mt-5 text-sm font-semibold">What guests see</h3>
          <GuestVisibilityFields draft={draft} onChange={change} disabled={!canEdit} />
        </Card>
        <Card>
          <SectionHeading icon="brand" title="Brand and defaults" />
          <BrandFields draft={draft} onChange={change} disabled={!canEdit} />
        </Card>
        <Card>
          <SectionHeading icon="settings" title="Interests and preferences" />
          <InterestFields draft={draft} onChange={change} disabled={!canEdit} />
        </Card>
        {canEdit && <NameHistoryCard orgId={ws.id} name={ws.name} />}
        {save.error && <Alert>{save.error.message}</Alert>}
        {canEdit && (
          <div className="flex justify-end">
            <Button type="submit" loading={save.isPending}>
              Save studio profile
            </Button>
          </div>
        )}
      </form>
    </>
  )
}
