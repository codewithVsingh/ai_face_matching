import { useQuery } from '@tanstack/react-query'
import { account } from '../api/photographer'
import type { UsageFilter } from '../api/photographer'

export function useAccountUsage(filter: UsageFilter = {}) {
  const hasFilter = Object.values(filter).some(Boolean)
  return useQuery({
    queryKey: hasFilter ? ['account-usage', filter] : ['account-usage'],
    queryFn: () => account.usage(filter),
    staleTime: 15_000,
    refetchInterval: 30_000,
  })
}

export function initials(name: string) {
  return (
    name
      .trim()
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((p) => p[0])
      .join('')
      .toUpperCase() || 'EL'
  )
}
