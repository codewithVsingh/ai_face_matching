import { useQuery } from '@tanstack/react-query'
import { account } from '../api/photographer'

export function useAccountUsage() {
  return useQuery({
    queryKey: ['account-usage'],
    queryFn: account.usage,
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
