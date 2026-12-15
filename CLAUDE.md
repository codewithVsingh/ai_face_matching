# Project instructions

This is the EventLens / AI face-matching event photo platform. **Start by reading `docs/SESSION_HANDOFF.md`** (current state, binding owner rules, how to run, what to do next), then `docs/roadmap/MASTER_PENDING_ITEMS.md`.

Short version of the binding rules (details in the handoff):
- Phases 08+: focused tests only; full regression after Phases 10, 14, 18, 22 and in 23. No default-off feature flags. One completion report per phase plus the central backlog. End each phase with "STOP AFTER PHASE NN" and wait.
- Commit locally when a phase is finished; **push only when the owner says so**. Never rewrite history. No destructive DB operations or deployment without authorisation; back up `afm` first.
- Privacy: selfies never stored; embeddings event-local; YuNet + SFace only. Never print secrets or read `.env.local` unredacted. Synthetic data and `@example.com` addresses only.
- The public `website/` is frozen until Phase 24 (hash in the handoff).
- Never present mocked or unfinished features as working.
