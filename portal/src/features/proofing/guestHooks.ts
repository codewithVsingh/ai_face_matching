import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { QueryClient } from '@tanstack/react-query'
import { guestProofing } from '../../api/guest'
import { ApiError } from '../../api/http'
import type { GuestProofMark, GuestProofMarkInput, GuestProofProgress, GuestProofState, ProofChoice } from '../../api/types'
import { useToast } from '../../components/ui'

const STATE = ['guest', 'proofing'] as const
const MARKS = ['guest', 'proofing', 'marks'] as const

export const useProofState = () => useQuery({ queryKey: STATE, queryFn: guestProofing.state })
export const useProofMarks = () => useQuery({ queryKey: MARKS, queryFn: guestProofing.marks })

/** What a mark looks like after a change (null = nothing is marked on the photo any more). */
export function applyPatch(cur: GuestProofMark | undefined, assetId: string, patch: GuestProofMarkInput): GuestProofMark | null {
  const next: GuestProofMark = {
    asset_id: assetId,
    choice: patch.choice !== undefined ? patch.choice : (cur?.choice ?? null),
    favorite: patch.favorite !== undefined ? patch.favorite : (cur?.favorite ?? false),
    note: patch.note !== undefined ? patch.note.trim() || null : (cur?.note ?? null),
  }
  return next.choice || next.favorite || next.note ? next : null
}

/** Pressing the button of the choice a photo already has clears it. */
export const toggledChoice = (cur: GuestProofMark | undefined, choice: ProofChoice): ProofChoice | null => (cur?.choice === choice ? null : choice)

function setMark(qc: QueryClient, assetId: string, mark: GuestProofMark | null) {
  qc.setQueryData<GuestProofMark[]>(MARKS, (list) => {
    const rest = (list ?? []).filter((m) => m.asset_id !== assetId)
    return mark ? [...rest, mark] : rest
  })
}
const setProgress = (qc: QueryClient, p: GuestProofProgress) => qc.setQueryData<GuestProofState>(STATE, (s) => (s ? { ...s, ...p } : s))

/**
 * One change to one photo. It shows at once and is put back if the server refuses. The server decides
 * the counts (it also enforces the maximum and the deadline), so they always come from its answer.
 * Changes go one after the other, so two quick taps on the same photo arrive in the order they were made.
 */
export function useMarkPhoto() {
  const qc = useQueryClient()
  const toast = useToast()
  return useMutation({
    scope: { id: 'proofing-marks' },
    mutationFn: ({ assetId, patch }: { assetId: string; patch: GuestProofMarkInput }) => guestProofing.mark(assetId, patch),
    onMutate: ({ assetId, patch }) => {
      const before = qc.getQueryData<GuestProofMark[]>(MARKS)
      setMark(qc, assetId, applyPatch(before?.find((m) => m.asset_id === assetId), assetId, patch))
      return { before }
    },
    onSuccess: (res, { assetId }) => {
      setMark(qc, assetId, res.mark)
      setProgress(qc, res.progress)
    },
    onError: (e, _vars, ctx) => {
      if (ctx?.before) qc.setQueryData(MARKS, ctx.before)
      toast.show(e instanceof ApiError ? e.message : 'That did not save. Try again.', 'error')
      // a refusal usually means the state moved on (submitted, deadline, maximum): look again
      qc.invalidateQueries({ queryKey: STATE })
      qc.invalidateQueries({ queryKey: MARKS })
    },
  })
}

export function useSubmitSelection(onDone: () => void) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (note: string) => guestProofing.submit(note),
    onSuccess: (s) => {
      qc.setQueryData(STATE, s)
      qc.invalidateQueries({ queryKey: ['guest', 'session'] })
      onDone()
    },
    onError: () => {
      qc.invalidateQueries({ queryKey: STATE })
      qc.invalidateQueries({ queryKey: MARKS })
    },
  })
}
