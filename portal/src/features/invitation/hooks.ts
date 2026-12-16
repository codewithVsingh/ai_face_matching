import { useQuery } from '@tanstack/react-query'
import { invitationApi } from '../../api/photographer'
import type { RsvpAnswer } from '../../api/types'

/** The studio's view of one event's invitation: content, rules, link, counts. */
export const useStudioInvitation = (eventId: string, enabled = true) =>
  useQuery({ queryKey: ['invitation', eventId], queryFn: () => invitationApi.get(eventId), enabled: enabled && !!eventId })

export const useReplies = (eventId: string, attending: RsvpAnswer | '', q: string) =>
  useQuery({
    queryKey: ['invitation-replies', eventId, attending, q],
    queryFn: () => invitationApi.replies(eventId, { attending, q, limit: 200 }),
    enabled: !!eventId,
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
  })
