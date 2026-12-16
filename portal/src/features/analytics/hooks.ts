import { useQuery } from '@tanstack/react-query'
import { analyticsApi } from '../../api/photographer'
import type { AnalyticsQuery } from '../../api/types'
import { queryKey } from './model'

export const useEventAnalytics = (eventId: string, q: AnalyticsQuery, enabled = true) =>
  useQuery({ queryKey: ['analytics', eventId, ...queryKey(q)], queryFn: () => analyticsApi.get(eventId, q), enabled: enabled && !!eventId, staleTime: 30_000 })

/** The operations panel refreshes by itself every 10 s, but only while the tab is visible. */
export const useOperations = (eventId: string, enabled = true) =>
  useQuery({
    queryKey: ['operations', eventId],
    queryFn: () => analyticsApi.operations(eventId),
    enabled: enabled && !!eventId,
    refetchInterval: 10_000,
    refetchIntervalInBackground: false,
  })

export const useReportLink = (eventId: string, enabled = true) =>
  useQuery({ queryKey: ['report-link', eventId], queryFn: () => analyticsApi.reportLink(eventId), enabled: enabled && !!eventId })

export const useWorkspaceAnalytics = (orgId: string, q: AnalyticsQuery, enabled = true) =>
  useQuery({ queryKey: ['analytics-workspace', orgId, ...queryKey(q)], queryFn: () => analyticsApi.workspace(orgId, q), enabled: enabled && !!orgId })
