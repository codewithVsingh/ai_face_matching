import type { Workspace } from '../../api/types'
import { PhoneField, SelectField, TextAreaField, TextField } from '../../components/ui'
import { BUSINESS_TYPES, INTERESTS, MODULES, SOCIALS } from '../../lib/profile'

/** The editable studio profile. Shared by the Brand page and the onboarding steps. */
export type ProfileDraft = {
  name: string
  business_type: string
  description: string
  contact_email: string
  contact_phone: string
  website: string
  location: string
  brand_color: string
  timezone: string
  social_links: Record<string, string>
  guest_hidden: string[]
  interests: string[]
  preferred_modules: string[]
}

export function draftFrom(w: Workspace): ProfileDraft {
  return {
    name: w.name,
    business_type: w.business_type ?? '',
    description: w.description ?? '',
    contact_email: w.contact_email ?? '',
    contact_phone: w.contact_phone ?? '',
    website: w.website ?? '',
    location: w.location ?? '',
    brand_color: w.brand_color ?? '',
    timezone: w.timezone ?? '',
    social_links: { ...w.social_links },
    guest_hidden: [...(w.guest_hidden ?? [])],
    interests: [...w.interests],
    preferred_modules: [...w.preferred_modules],
  }
}

type Props = { draft: ProfileDraft; onChange: (patch: Partial<ProfileDraft>) => void; disabled?: boolean }

export function BusinessFields({ draft, onChange, disabled }: Props) {
  return (
    <div className="space-y-4">
      <TextField label="Studio or business name" value={draft.name} maxLength={100} required disabled={disabled} onChange={(e) => onChange({ name: e.target.value })} />
      <SelectField label="Business type" value={draft.business_type} disabled={disabled} onChange={(e) => onChange({ business_type: e.target.value })}>
        <option value="">Not specified</option>
        {BUSINESS_TYPES.map((t) => (
          <option key={t.value} value={t.value}>
            {t.label}
          </option>
        ))}
      </SelectField>
      <TextAreaField label="About your studio" value={draft.description} maxLength={600} disabled={disabled} hint="A sentence or two. Up to 600 characters." onChange={(e) => onChange({ description: e.target.value })} />
    </div>
  )
}

export function ContactFields({ draft, onChange, disabled }: Props) {
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField label="Contact e-mail" type="email" value={draft.contact_email} disabled={disabled} onChange={(e) => onChange({ contact_email: e.target.value })} />
        <PhoneField label="Contact phone" value={draft.contact_phone} disabled={disabled} onChange={(contact_phone) => onChange({ contact_phone })} />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField label="Website" value={draft.website} placeholder="www.example.com" disabled={disabled} onChange={(e) => onChange({ website: e.target.value })} />
        <TextField label="Location" value={draft.location} maxLength={120} placeholder="City, country" disabled={disabled} onChange={(e) => onChange({ location: e.target.value })} />
      </div>
    </div>
  )
}

export function SocialFields({ draft, onChange, disabled }: Props) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {SOCIALS.map((s) => (
        <TextField
          key={s.key}
          label={s.label}
          value={draft.social_links[s.key] ?? ''}
          placeholder="Profile address"
          disabled={disabled}
          onChange={(e) => onChange({ social_links: { ...draft.social_links, [s.key]: e.target.value } })}
        />
      ))}
    </div>
  )
}

/** 22.7: which studio details guests see on the gallery. */
export function GuestVisibilityFields({ draft, onChange, disabled }: Props) {
  const shown = (key: string) => !draft.guest_hidden.includes(key)
  const flip = (key: string, on: boolean) =>
    onChange({ guest_hidden: on ? draft.guest_hidden.filter((k) => k !== key) : [...draft.guest_hidden.filter((k) => k !== key), key] })
  const socials = SOCIALS.filter((s) => (draft.social_links[s.key] ?? '').trim())
  return (
    <fieldset className="space-y-2" disabled={disabled}>
      <legend className="sr-only">What guests see about your studio</legend>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={shown('website')} onChange={(e) => flip('website', e.target.checked)} />
        Show my website on guest pages
      </label>
      {socials.map((s) => (
        <label key={s.key} className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={shown(`social:${s.key}`)} onChange={(e) => flip(`social:${s.key}`, e.target.checked)} />
          Show my {s.label} link on guest pages
        </label>
      ))}
      <p className="text-xs text-muted">Your contact e-mail and phone are never shown to guests.</p>
    </fieldset>
  )
}

function toggle(list: string[], value: string) {
  return list.includes(value) ? list.filter((x) => x !== value) : [...list, value]
}

export function InterestFields({ draft, onChange, disabled }: Props) {
  return (
    <div className="space-y-6">
      <fieldset>
        <legend className="mb-2 text-sm font-medium">What do you photograph?</legend>
        <div className="choice-grid">
          {INTERESTS.map((i) => (
            <label key={i.value} className="choice">
              <input type="checkbox" className="mt-0.5 accent-brand-600" disabled={disabled} checked={draft.interests.includes(i.value)} onChange={() => onChange({ interests: toggle(draft.interests, i.value) })} />
              {i.label}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend className="mb-1 text-sm font-medium">Which tools matter most to you?</legend>
        <p className="mb-2 text-sm text-muted">This only records your preference. It does not switch anything on or off.</p>
        <div className="choice-grid">
          {MODULES.map((m) => (
            <label key={m.value} className="choice">
              <input type="checkbox" className="mt-0.5 accent-brand-600" disabled={disabled} checked={draft.preferred_modules.includes(m.value)} onChange={() => onChange({ preferred_modules: toggle(draft.preferred_modules, m.value) })} />
              {m.label}
            </label>
          ))}
        </div>
      </fieldset>
    </div>
  )
}

export function BrandFields({ draft, onChange, disabled }: Props) {
  const valid = /^#[0-9a-fA-F]{6}$/.test(draft.brand_color)
  const zones = typeof Intl.supportedValuesOf === 'function' ? Intl.supportedValuesOf('timeZone') : []
  return (
    <div className="space-y-4">
      <div className="flex items-end gap-3">
        <TextField
          label="Brand colour"
          className="flex-1"
          value={draft.brand_color}
          placeholder="#263ee8"
          maxLength={7}
          disabled={disabled}
          hint="A hex colour such as #263ee8."
          error={draft.brand_color && !valid ? 'Use a six-digit hex colour like #263ee8.' : null}
          onChange={(e) => onChange({ brand_color: e.target.value })}
        />
        <input
          type="color"
          aria-label="Pick a brand colour"
          className="mb-8 h-11 w-14 cursor-pointer rounded-lg border border-line-strong bg-surface p-1"
          value={valid ? draft.brand_color : '#263ee8'}
          disabled={disabled}
          onChange={(e) => onChange({ brand_color: e.target.value })}
        />
      </div>
      <div>
        <TextField
          label="Time zone"
          list="tz-list"
          value={draft.timezone}
          placeholder="Asia/Kolkata"
          disabled={disabled}
          hint="Used for default dates and times in this workspace."
          onChange={(e) => onChange({ timezone: e.target.value })}
        />
        <datalist id="tz-list">
          {zones.map((z) => (
            <option key={z} value={z} />
          ))}
        </datalist>
      </div>
    </div>
  )
}

/** The request body for a draft; empty strings clear a field on the server. */
export function patchFrom(d: ProfileDraft, keys: (keyof ProfileDraft)[]) {
  const out: Record<string, unknown> = {}
  for (const k of keys) {
    if (k === 'business_type') out[k] = d[k] || null
    else if (k === 'guest_hidden') out[k] = [...d.guest_hidden]
    else if (k === 'social_links') out[k] = Object.fromEntries(Object.entries(d.social_links).filter(([, v]) => v.trim()))
    else out[k] = d[k]
  }
  return out
}
