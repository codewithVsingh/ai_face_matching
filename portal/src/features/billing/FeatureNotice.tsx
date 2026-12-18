import { Link } from 'react-router'
import { Alert } from '../../components/ui'
import { FEATURE_LABELS, type FeatureKey } from '../../lib/plan'
import { useActiveWorkspace } from '../../lib/workspace'

/** 22.5: whether the workspace's plan includes a feature. A server that does not say counts as yes;
 *  the server refuses either way. */
export function useFeature(feature: FeatureKey): boolean {
  const { active } = useActiveWorkspace()
  return !active?.features || active.features.includes(feature)
}

/** Shown on a screen whose feature the plan lacks. What is there stays readable. */
export function FeatureNotice({ feature, className }: { feature: FeatureKey; className?: string }) {
  if (useFeature(feature)) return null
  return (
    <Alert tone="warn" className={className}>
      <p className="font-medium">{FEATURE_LABELS[feature]}: not in your plan</p>
      <p className="mt-1 text-sm">
        You can still see and remove what is already here. To add or change it,{' '}
        <Link to="/app/subscription" className="font-medium text-brand-700 underline">
          choose a plan that includes it
        </Link>
        .
      </p>
    </Alert>
  )
}
