import { NavLink, Outlet } from 'react-router'
import { PermissionDenied } from '../../components/ui'
import { cn } from '../../lib/format'
import { useCrm } from '../../features/crm/bits'
import { FeatureNotice } from '../../features/billing/FeatureNotice'

type Tab = { to: string; label: string; end?: boolean; needs?: 'finance' | 'manage' }
const TABS: Tab[] = [
  { to: '/app/crm', label: 'Dashboard', end: true },
  { to: '/app/crm/leads', label: 'Leads' },
  { to: '/app/crm/contacts', label: 'Contacts' },
  { to: '/app/crm/jobs', label: 'Jobs' },
  { to: '/app/crm/calendar', label: 'Calendar' },
  { to: '/app/crm/quotes', label: 'Quotations' },
  { to: '/app/crm/contracts', label: 'Contracts' },
  { to: '/app/crm/invoices', label: 'Invoices', needs: 'finance' },
  { to: '/app/crm/payments', label: 'Payments', needs: 'finance' },
  { to: '/app/crm/expenses', label: 'Expenses', needs: 'finance' },
  { to: '/app/crm/assets', label: 'Assets' },
  { to: '/app/crm/templates', label: 'Templates' },
  { to: '/app/crm/reports', label: 'Reports' },
  { to: '/app/crm/settings', label: 'Settings' },
]

/** The Studio CRM shell: one tab bar for the whole business side of the workspace. Money tabs appear only with finance access. */
export default function CrmLayout() {
  const { canView, financeView } = useCrm()
  if (!canView) {
    return (
      <PermissionDenied title="The Studio CRM is not part of your role">
        Ask the studio owner to give you CRM access. Client and money details are kept to the people who need them.
      </PermissionDenied>
    )
  }
  const tabs = TABS.filter((t) => t.needs !== 'finance' || financeView)
  return (
    <div className="crm-shell space-y-5">
      <nav aria-label="Studio CRM" className="-mx-1 overflow-x-auto">
        <ul role="list" className="flex min-w-max gap-1 border-b border-line px-1">
          {tabs.map((t) => (
            <li key={t.to}>
              <NavLink
                to={t.to}
                end={t.end}
                className={({ isActive }) =>
                  cn('block whitespace-nowrap border-b-2 px-3 py-2.5 text-[15px] font-medium', isActive ? 'border-brand-600 text-brand-700' : 'border-transparent text-muted hover:text-ink')
                }
              >
                {t.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <FeatureNotice feature="crm" />
      <Outlet />
    </div>
  )
}
