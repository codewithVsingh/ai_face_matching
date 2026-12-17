import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Navigate, useNavigate } from 'react-router'
import { workspacesApi } from '../api/photographer'
import { Alert, Button, Logo, PageSpinner, useToast } from '../components/ui'
import {
  BrandFields,
  BusinessFields,
  ContactFields,
  InterestFields,
  draftFrom,
  patchFrom,
} from '../features/workspace/ProfileFields'
import type { ProfileDraft } from '../features/workspace/ProfileFields'
import { APP_NAME } from '../lib/brand'
import { useActiveWorkspace, useWorkspaceProfile } from '../lib/workspace'

const STEPS = [
  { title: 'About your business', hint: 'Tell us who you are. You can change all of this later under Brand.' },
  { title: 'Contact details', hint: 'How clients and teammates can reach you. All optional.' },
  { title: 'What you photograph', hint: 'This only tailors suggestions; it does not switch anything on or off.' },
  { title: 'Your look', hint: 'A brand colour and time zone. You can add a logo later under Brand.' },
] as const

const KEYS: (keyof ProfileDraft)[][] = [
  ['name', 'business_type', 'description'],
  ['contact_email', 'contact_phone', 'website', 'location'],
  ['interests', 'preferred_modules'],
  ['brand_color', 'timezone'],
]

/** Short, skippable set-up. Finishing or skipping it ends it for good: the server remembers the status. */
export default function Onboarding() {
  const { active, can } = useActiveWorkspace()
  const profile = useWorkspaceProfile()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const toast = useToast()
  const [step, setStep] = useState(0)
  const [draft, setDraft] = useState<ProfileDraft | null>(null)
  const loaded = useRef(false)
  useEffect(() => {
    if (profile.data && !loaded.current) {
      loaded.current = true
      setDraft(draftFrom(profile.data))
    }
  }, [profile.data])

  const finish = async () => {
    await qc.invalidateQueries({ queryKey: ['me'] })
    navigate('/app', { replace: true })
  }
  const save = useMutation({
    mutationFn: async (done: boolean) => {
      const id = active!.org_id
      await workspacesApi.update(id, patchFrom(draft!, KEYS[step]))
      if (done) await workspacesApi.onboarding(id, 'completed')
    },
    onSuccess: async (_d, done) => {
      toast.show(done ? 'Workspace setup saved.' : 'Step saved.', 'success')
      return done ? finish() : setStep((s) => s + 1)
    },
  })
  const skip = useMutation({
    mutationFn: () => workspacesApi.onboarding(active!.org_id, 'skipped'),
    onSuccess: finish,
  })

  if (!active) return <PageSpinner label="Loading" />
  // already done or skipped, or not allowed to set up the studio: never show it again
  if (active.onboarding_status !== 'pending' || !can('workspace.manage')) return <Navigate to="/app" replace />
  if (!draft) return <PageSpinner label="Loading your workspace" />
  const change = (patch: Partial<ProfileDraft>) => setDraft((d) => (d ? { ...d, ...patch } : d))
  const last = step === STEPS.length - 1
  const err = save.error ?? skip.error
  return (
    <main className="onboarding" id="main">
      <div className="mb-6 flex items-center gap-2 text-xl font-bold">
        <Logo /> {APP_NAME}
      </div>
      <div className="onboarding-card">
        <div className="step-dots" aria-hidden="true">
          {STEPS.map((_, i) => (
            <span key={i} className={i <= step ? 'is-done' : ''} />
          ))}
        </div>
        <p className="text-sm text-muted">
          Step {step + 1} of {STEPS.length}
        </p>
        <h1 className="mt-1 font-display text-2xl font-semibold">{STEPS[step].title}</h1>
        <p className="mb-5 mt-1 text-[15px] text-muted">{STEPS[step].hint}</p>
        <form
          className="space-y-5"
          onSubmit={(e) => {
            e.preventDefault()
            save.mutate(last)
          }}
        >
          {step === 0 && <BusinessFields draft={draft} onChange={change} />}
          {step === 1 && <ContactFields draft={draft} onChange={change} />}
          {step === 2 && <InterestFields draft={draft} onChange={change} />}
          {step === 3 && <BrandFields draft={draft} onChange={change} />}
          {err && <Alert>{err.message}</Alert>}
          <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
            <Button variant="ghost" loading={skip.isPending} onClick={() => skip.mutate()}>
              Skip for now
            </Button>
            <div className="flex gap-2">
              {step > 0 && (
                <Button variant="secondary" onClick={() => setStep(step - 1)}>
                  Back
                </Button>
              )}
              <Button type="submit" loading={save.isPending} disabled={!draft.name.trim()}>
                {last ? 'Finish' : 'Continue'}
              </Button>
            </div>
          </div>
        </form>
      </div>
    </main>
  )
}
