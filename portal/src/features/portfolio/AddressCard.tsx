import { useMutation } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { portfolioApi } from '../../api/portfolio'
import type { PortfolioState } from '../../api/portfolio'
import { Alert, Badge, Button, Switch, TextField, useToast } from '../../components/ui'
import { slugify } from './model'

type Props = { org: string; state: PortfolioState; canManage: boolean; onState: (s: PortfolioState) => void }

/**
 * The address, search-engine choice, enquiry switch and custom domain. These take effect straight away (they are
 * not part of the draft), exactly like the reply rules on an invitation.
 */
export function AddressCard({ org, state, canManage, onState }: Props) {
  const toast = useToast()
  const origin = typeof window === 'undefined' ? '' : window.location.origin
  const [slug, setSlug] = useState(state.slug)
  const [domain, setDomain] = useState(state.custom_domain?.name ?? '')
  const [result, setCheck] = useState<{ slug: string; available: boolean; problem: string | null } | null>(null)

  const wanted = slugify(slug)
  const check = result && result.slug === wanted ? result : null
  useEffect(() => {
    if (!wanted || wanted === state.slug) return
    const t = window.setTimeout(() => {
      portfolioApi
        .slugCheck(org, wanted)
        .then((r) => setCheck({ slug: wanted, available: r.available, problem: r.problem }))
        .catch(() => setCheck(null))
    }, 350)
    return () => window.clearTimeout(t)
  }, [wanted, state.slug, org])

  const change = useMutation({
    mutationFn: (s: Parameters<typeof portfolioApi.settings>[1]) => portfolioApi.settings(org, s),
    onSuccess: (s) => {
      onState(s)
      toast.show('Saved.', 'success')
    },
  })
  const url = `${origin}/p/${state.slug}`

  return (
    <div className="space-y-5">
      <div>
        <p className="text-sm font-medium">Your address</p>
        <div className="mt-1.5 flex flex-wrap items-end gap-2">
          <div className="min-w-0 flex-1 basis-64">
            <TextField label="Web address" value={slug} maxLength={40} disabled={!canManage} onChange={(e) => setSlug(e.target.value)} hint={`${origin}/p/${wanted || '…'}`} />
          </div>
          <Button variant="secondary" disabled={!canManage || !wanted || wanted === state.slug || check?.available === false} loading={change.isPending && change.variables?.slug !== undefined} onClick={() => change.mutate({ slug: wanted })}>
            Use this address
          </Button>
        </div>
        <p className="mt-1 text-sm" role="status" aria-live="polite">
          {wanted === state.slug ? (
            <span className="text-muted">This is your current address.</span>
          ) : check === null ? null : check.available ? (
            <span className="text-sage-700">“{wanted}” is available.</span>
          ) : (
            <span className="text-rose-700">{check.problem}</span>
          )}
        </p>
        <p className="mt-1 text-xs text-muted">Changing the address stops the old one working straight away: anyone who saved it will see “not available”.</p>
        {state.live && (
          <p className="mt-2 text-sm">
            Live at{' '}
            <a className="font-medium text-brand-700 underline" href={url} target="_blank" rel="noopener noreferrer">
              {url}
            </a>
          </p>
        )}
      </div>

      <div className="rounded-lg border border-line p-4">
        <Switch checked={state.indexable} disabled={!canManage || change.isPending} label="Let search engines list this page" statusText={state.indexable ? 'Listed' : 'Not listed'} onChange={(v) => change.mutate({ indexable: v })} />
        <p className="mt-2 text-sm text-muted">
          Off by default. While it is off the page asks search engines not to list it and it stays out of the sitemap, but anyone with the address can still open it. Turn it on only when you are happy for the page to be found.
        </p>
        <p className="mt-2 text-xs text-muted">
          Search engines and link previews (WhatsApp, Facebook) read the page’s title, description, share picture and “listed or not” choice from HTML the server writes for each page, so they work without running the app. That needs EventLens to be served from its own web address; on a test copy of EventLens they are saved but not read by anyone. If you change the address, the old one keeps sending visitors to the new one.
        </p>
      </div>

      <div className="rounded-lg border border-line p-4">
        <Switch checked={state.enquiry_enabled} disabled={!canManage || change.isPending} label="Show the enquiry form" statusText={state.enquiry_enabled ? 'On' : 'Off'} onChange={(v) => change.mutate({ enquiry_enabled: v })} />
        <p className="mt-2 text-sm text-muted">Visitors ask about prices or a date. Each enquiry becomes a lead in your Studio CRM marked “Portfolio”, with the same consent tick as your own enquiry form.</p>
      </div>

      <div className="rounded-lg border border-line p-4">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-sm font-medium">Your own domain (optional)</p>
          {state.custom_domain && <Badge tone="warn">Waiting for DNS</Badge>}
        </div>
        <div className="mt-2 flex flex-wrap items-end gap-2">
          <div className="min-w-0 flex-1 basis-64">
            <TextField label="Domain name" placeholder="photos.yourstudio.com" value={domain} maxLength={253} disabled={!canManage} onChange={(e) => setDomain(e.target.value)} />
          </div>
          <Button variant="secondary" disabled={!canManage || domain.trim().toLowerCase() === (state.custom_domain?.name ?? '')} loading={change.isPending && change.variables?.custom_domain !== undefined} onClick={() => change.mutate({ custom_domain: domain.trim() })}>
            {domain.trim() ? 'Save domain' : 'Remove domain'}
          </Button>
        </div>
        <div className="mt-3 rounded-lg bg-paper p-3 text-sm">
          <p className="font-medium">Not active yet</p>
          <p className="mt-1 text-muted">
            {state.custom_domain
              ? `${state.custom_domain.note} We have not checked your domain and nothing is served on it.`
              : 'Saving a domain only records it. Your page keeps its EventLens address above, and a domain never starts working until EventLens hosting is set up.'}
          </p>
          <p className="mt-2 text-muted">When hosting is ready, the exact DNS records to add at your domain provider will appear here. Until then, please do not change your DNS for this.</p>
        </div>
      </div>
      {change.error && <Alert>{change.error.message}</Alert>}
    </div>
  )
}
