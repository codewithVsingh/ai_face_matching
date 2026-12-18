import { useId, useState } from 'react'
import { cn } from '../../lib/format'
import { Icon } from './Icon'
import { Menu } from './Menu'

type CountryDial = {
  iso: string
  name: string
  dial: string
}

const COUNTRY_CODES: CountryDial[] = [
  { iso: 'IN', name: 'India', dial: '+91' },
  { iso: 'US', name: 'United States', dial: '+1' },
  { iso: 'GB', name: 'United Kingdom', dial: '+44' },
  { iso: 'AE', name: 'United Arab Emirates', dial: '+971' },
  { iso: 'CA', name: 'Canada', dial: '+1' },
  { iso: 'AU', name: 'Australia', dial: '+61' },
  { iso: 'SG', name: 'Singapore', dial: '+65' },
  { iso: 'DE', name: 'Germany', dial: '+49' },
  { iso: 'FR', name: 'France', dial: '+33' },
  { iso: 'SA', name: 'Saudi Arabia', dial: '+966' },
  { iso: 'MY', name: 'Malaysia', dial: '+60' },
  { iso: 'JP', name: 'Japan', dial: '+81' },
  { iso: 'NP', name: 'Nepal', dial: '+977' },
  { iso: 'LK', name: 'Sri Lanka', dial: '+94' },
  { iso: 'BD', name: 'Bangladesh', dial: '+880' },
]

// Match longer dial codes first (e.g. +971 before +91 / +1) when parsing stored phone numbers.
const BY_DIAL_LEN = [...COUNTRY_CODES].sort((a, b) => b.dial.length - a.dial.length)

function CountryFlag({ iso }: { iso: string }) {
  switch (iso) {
    case 'IN':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="24" height="5.33" fill="#FF9933" />
          <rect y="5.33" width="24" height="5.34" fill="#FFFFFF" />
          <rect y="10.67" width="24" height="5.33" fill="#138808" />
          <circle cx="12" cy="8" r="1.7" fill="none" stroke="#000080" strokeWidth="0.9" />
        </svg>
      )
    case 'US':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="24" height="16" fill="#FFFFFF" />
          <rect y="0" width="24" height="2.3" fill="#B22234" />
          <rect y="4.6" width="24" height="2.3" fill="#B22234" />
          <rect y="9.2" width="24" height="2.3" fill="#B22234" />
          <rect y="13.7" width="24" height="2.3" fill="#B22234" />
          <rect width="10.5" height="9.2" fill="#3C3B6E" />
        </svg>
      )
    case 'GB':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="24" height="16" fill="#012169" />
          <path d="M0 0L24 16M24 0L0 16" stroke="#FFFFFF" strokeWidth="3" />
          <path d="M0 0L24 16M24 0L0 16" stroke="#C8102E" strokeWidth="1.4" />
          <path d="M12 0V16M0 8H24" stroke="#FFFFFF" strokeWidth="4.4" />
          <path d="M12 0V16M0 8H24" stroke="#C8102E" strokeWidth="2.4" />
        </svg>
      )
    case 'AE':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect x="6" width="18" height="5.33" fill="#00732F" />
          <rect x="6" y="5.33" width="18" height="5.34" fill="#FFFFFF" />
          <rect x="6" y="10.67" width="18" height="5.33" fill="#000000" />
          <rect width="6" height="16" fill="#FF0000" />
        </svg>
      )
    case 'CA':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="6" height="16" fill="#FF0000" />
          <rect x="6" width="12" height="16" fill="#FFFFFF" />
          <rect x="18" width="6" height="16" fill="#FF0000" />
          <path d="M12 4L13.5 8H15L13 10L13.5 12H10.5L11 10L9 8H10.5Z" fill="#FF0000" />
        </svg>
      )
    case 'AU':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="24" height="16" fill="#012169" />
          <path d="M5 0V8M0 4H10" stroke="#FFFFFF" strokeWidth="2.2" />
          <path d="M5 0V8M0 4H10" stroke="#E4002B" strokeWidth="1.1" />
          <circle cx="17" cy="5" r="1.1" fill="#FFFFFF" />
          <circle cx="19" cy="11" r="1.1" fill="#FFFFFF" />
          <circle cx="15" cy="12" r="1" fill="#FFFFFF" />
        </svg>
      )
    case 'SG':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="24" height="8" fill="#EF3340" />
          <rect y="8" width="24" height="8" fill="#FFFFFF" />
          <circle cx="5.5" cy="4" r="2.2" fill="#FFFFFF" />
          <circle cx="6.5" cy="4" r="1.8" fill="#EF3340" />
        </svg>
      )
    case 'DE':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="24" height="5.33" fill="#000000" />
          <rect y="5.33" width="24" height="5.34" fill="#DD0000" />
          <rect y="10.67" width="24" height="5.33" fill="#FFCE00" />
        </svg>
      )
    case 'FR':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="8" height="16" fill="#002395" />
          <rect x="8" width="8" height="16" fill="#FFFFFF" />
          <rect x="16" width="8" height="16" fill="#ED2939" />
        </svg>
      )
    case 'JP':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="24" height="16" fill="#FFFFFF" />
          <circle cx="12" cy="8" r="4" fill="#BC002D" />
        </svg>
      )
    case 'SA':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="24" height="16" fill="#006C35" />
          <rect x="5" y="10.5" width="14" height="1.5" rx="0.5" fill="#FFFFFF" />
          <rect x="7" y="5.5" width="10" height="2" rx="0.5" fill="#FFFFFF" />
        </svg>
      )
    case 'MY':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="24" height="16" fill="#FFFFFF" />
          <rect y="0" width="24" height="2.6" fill="#CC0001" />
          <rect y="5.3" width="24" height="2.6" fill="#CC0001" />
          <rect y="10.7" width="24" height="2.6" fill="#CC0001" />
          <rect width="11" height="8" fill="#010066" />
          <circle cx="5.5" cy="4" r="2" fill="#FFCC00" />
        </svg>
      )
    case 'NP':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="24" height="16" fill="#FFFFFF" />
          <polygon points="5,1 18,7 9,7 19,15 5,15" fill="#DC143C" stroke="#003893" strokeWidth="1.2" />
        </svg>
      )
    case 'LK':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="24" height="16" fill="#FFBE29" />
          <rect x="1.5" y="1.5" width="4" height="13" fill="#00534E" />
          <rect x="5.5" y="1.5" width="4" height="13" fill="#EB7400" />
          <rect x="10.5" y="2" width="11.5" height="12" fill="#8D153A" />
        </svg>
      )
    case 'BD':
      return (
        <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] ring-1 ring-black/10" aria-hidden="true">
          <rect width="24" height="16" fill="#006A4E" />
          <circle cx="11" cy="8" r="4" fill="#F42A41" />
        </svg>
      )
    default:
      return (
        <span className="inline-flex h-3.5 w-5 shrink-0 items-center justify-center rounded-[2px] bg-paper text-[9px] font-bold text-muted ring-1 ring-black/10">
          {iso}
        </span>
      )
  }
}

function parsePhone(raw: string): { country: CountryDial; digits: string } {
  const trimmed = raw.trim()
  if (trimmed.startsWith('+')) {
    const match = BY_DIAL_LEN.find((c) => trimmed.startsWith(c.dial))
    if (match) {
      return {
        country: match,
        digits: trimmed.slice(match.dial.length).replace(/\D+/g, '').slice(0, 15),
      }
    }
  }
  return {
    country: COUNTRY_CODES[0], // India (+91) by default
    digits: trimmed.replace(/\D+/g, '').slice(0, 15),
  }
}

function formatPhoneValue(country: CountryDial, digits: string): string {
  const clean = digits.replace(/\D+/g, '').slice(0, 15)
  return clean ? `${country.dial} ${clean}` : ''
}

export function PhoneField({
  label,
  value,
  onChange,
  disabled,
  className,
  hint,
  error,
  placeholder = '9876543210',
}: {
  label: string
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  className?: string
  hint?: string
  error?: string | null
  placeholder?: string
}) {
  const id = useId()
  const parsed = parsePhone(value)
  const [selectedIso, setSelectedIso] = useState(parsed.country.iso)
  const country = value.trim().startsWith('+')
    ? parsed.country
    : COUNTRY_CODES.find((c) => c.iso === selectedIso) ?? COUNTRY_CODES[0]

  const pickCountry = (c: CountryDial) => {
    setSelectedIso(c.iso)
    if (parsed.digits) onChange(formatPhoneValue(c, parsed.digits))
  }

  return (
    <div className={cn('block text-sm', className)}>
      <label htmlFor={id} className="mb-1.5 block font-medium text-ink">
        {label}
      </label>
      <div
        className={cn(
          'flex h-11 items-center rounded-lg border bg-surface transition-colors focus-within:border-brand-600 focus-within:ring-2 focus-within:ring-brand-600/20',
          error ? 'border-rose-700' : 'border-line-strong',
          disabled && 'bg-paper opacity-65',
        )}
      >
        <Menu
          label={`Country code ${country.dial}`}
          disabled={disabled}
          className="h-full shrink-0"
          triggerClassName="inline-flex h-full items-center gap-1.5 rounded-l-lg border-r border-line px-2.5 text-sm font-medium text-ink hover:bg-paper disabled:cursor-not-allowed"
          panelClassName="min-w-60"
          trigger={
            <>
              <CountryFlag iso={country.iso} />
              <span className="tabular-nums">{country.dial}</span>
              <Icon name="chevron" className="size-3.5 text-muted" />
            </>
          }
        >
          {({ close }) => (
            <div className="max-h-60 overflow-y-auto py-1">
              {COUNTRY_CODES.map((c) => (
                <button
                  key={c.iso}
                  type="button"
                  onClick={() => {
                    pickCountry(c)
                    close()
                  }}
                  className={cn(
                    'flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm transition-colors hover:bg-paper',
                    c.iso === country.iso && 'bg-brand-50 font-medium text-brand-700',
                  )}
                >
                  <CountryFlag iso={c.iso} />
                  <span className="flex-1 truncate">{c.name}</span>
                  <span className="ml-2 text-xs tabular-nums text-muted">{c.dial}</span>
                </button>
              ))}
            </div>
          )}
        </Menu>
        <input
          id={id}
          type="tel"
          inputMode="numeric"
          autoComplete="tel-national"
          disabled={disabled}
          value={parsed.digits}
          maxLength={15}
          placeholder={placeholder}
          onChange={(e) => {
            const digitsOnly = e.target.value.replace(/\D+/g, '').slice(0, 15)
            onChange(formatPhoneValue(country, digitsOnly))
          }}
          className="h-full min-w-0 flex-1 rounded-r-lg bg-transparent px-3 text-[15px] tabular-nums text-ink outline-none placeholder:text-muted/70 disabled:cursor-not-allowed"
        />
      </div>
      {error && <span className="mt-1 block text-xs text-rose-700">{error}</span>}
      {hint && !error && <span className="mt-1 block text-xs text-muted">{hint}</span>}
    </div>
  )
}
