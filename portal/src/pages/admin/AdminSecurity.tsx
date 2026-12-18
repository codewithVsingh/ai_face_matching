import { TotpCard } from '../../features/account/SecurityCards'
import { PageHeader } from '../../components/ui'

/** 22.2: a platform administrator may have no studio, so one-time codes can be set up from here too. */
export function AdminSecurity() {
  return (
    <>
      <PageHeader title="My sign-in" subtitle="One-time codes for your administrator account." />
      <div className="max-w-xl">
        <TotpCard />
      </div>
    </>
  )
}
