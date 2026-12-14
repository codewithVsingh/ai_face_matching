# Feature opportunity matrix — internal only

14 December 2026 · Product research, **not an implementation scope or roadmap commitment**

Current status follows the [audit inventory](WEBSITE_CURRENT_STATE_AUDIT.md): V verified at the explicitly stated layer, T implemented but insufficient live/real-world testing, P partial, L planned in repository, O proposed, N unsupported, C owner confirmation. “N” means absent from inspected product, not impossible. All competitor availability below is public documentation/marketing, not a hands-on test. **U** means unverified, never absent.

Competitor keys link to reviewed evidence: **S** [Samaro](https://www.samaro.ai/), **K** [Kwikpic help](https://www.kwikpic.in/helpdesk/intro/), **PT** [Pic-Time plans](https://www.pic-time.com/pricing/client-delivery-suite), **PX** [Pixieset plans](https://pixieset.com/pricing/), **PD** [PhotoDay features](https://www.photoday.com/features), **CS** [CloudSpot](https://cloudspot.io/), **SM** [SpotMyPhotos plans](https://www.spotmyphotos.com/pricing/), **9P** [9Pic FaceFind](https://9pic.ai/products/facefind/), **W** [Wedibox](https://www.wedibox.com/), **B** [Bynder](https://www.bynder.com/en/digital-asset-management/). Exact plan eligibility is not established unless stated in the competitor report.

Priority: **P0** validate/harden before product launch; **P1** customer-research candidate after readiness; **P2** later; **Hold** not a near-term commitment. Complexity L/M/H is a relative engineering judgement, not an estimate. Differentiation is a hypothesis: low = common expectation, medium = packaging/workflow opportunity, high = potentially distinctive but unvalidated. Public eligibility: **Yes, qualified** only under current evidence/launch review; **No** stays internal.

## Photography operations

| Feature | Competitor evidence | Our status | Customer value | Differentiation | Complexity | Infrastructure | Privacy/security | Priority | Current marketing |
|---|---|---|---|---|---|---|---|---|---|
| Multi-file upload | CS multi-file | V UI/T API | Deliver collections | Low | M | Existing queue/disk | Validate bytes/limits | P0 validate | Yes, progress/retry |
| Resumable upload | U in reviewed material | L D5 | Recover broken connections | Medium | H | Chunk state, cleanup, auth; possibly tus service | Bind chunks to owner; abandoned data | P1 after D5 | No |
| Watched-folder uploader | S desktop uploader; watched-folder detail U | O | Reduce repeated import work | Medium | H | Signed desktop distribution, update channel | Local folder permissions | P2 | No |
| Multiple event photographers | SM user/device allowances | P roles; no invites/UI | Coordinate shoots | Low | H | Membership UI/audit/limits | Tenant invites, least privilege | P1 interviews | No |
| Exact byte duplicates | U | T | Avoid repeat storage | Low | L existing | Per-event hashes | No cross-tenant oracle | P0 validate | Yes, exact only |
| EXIF extraction/catalogue | U | P metadata stripping only | Organise by capture | Medium | M | Parser/search fields | GPS/serials sensitive | P2 | No catalogue claim |
| Thumbnail/preview generation | Gallery presentations observed; implementation U | T | Browse lighter images | Low | M | Existing worker/derivatives | Metadata removal, access check | P0 | Yes, qualified |
| Albums/folders/filtering | K albums; PT galleries | T | Separate functions/audiences | Low | M | Existing DB/UI | Album boundary checks | P0 | Yes, current controls |
| RAW / HEIC handling | PX RAW on eligible tiers | N | Fewer format conversions | Low | H | Decoders, CPU, storage budget | Parser attack surface | P2 | No; JPEG/PNG/WebP only |
| High-resolution delivery | PX full-resolution tiers | T for accepted formats | Keep image detail | Low | M | Existing original delivery | Strip metadata, link permissions | P0 | Yes, link-dependent |
| Processing progress | U | T API/V freshness UI | Set expectations | Low | M | Queue/status polling in portal only | No guest system details | P0 | Yes, no time SLA |
| Automatic categorisation | B AI asset management; exact taxonomy U | O | Reduce sorting effort | Medium | H | Classifier, indexing/review UI | Sensitive inferred categories | Hold | No |

## AI and discovery

| Feature | Competitor evidence | Our status | Customer value | Differentiation | Complexity | Infrastructure | Privacy/security | Priority | Current marketing |
|---|---|---|---|---|---|---|---|---|---|
| Selfie search | S, PD, 9P | T engine/V UI; D1 | Find likely photos | Low | H validation | Existing event vectors/API | Consent, impersonation/false match | P0 D1 | Yes, limitations adjacent |
| Event-specific comparison | 9P documented event index | T | Bound searches | Low | M | Existing event filter | Authorisation remains separate | P0 | Yes; no unique claim |
| Face grouping | PD clustering | T/D1 | Photographer review | Low | H evaluation | Existing transient groups | Wrong group can remove wrong data | P0 | Qualified photographer tool |
| Multi-face detection | 9P group detection claim | T | Group-photo discovery | Low | H evaluation | Existing detector | Bystanders; small faces missed | P0 D1 | No guaranteed group coverage |
| Photo quality assessment | S culling | P face quality gate only | Reduce poor selections | Medium | H | Whole-photo model/scoring | Human override required | P2 | No culling claim |
| Blurred-photo detection | S focus scoring | P face sharpness gate | Reduce manual review | Low | M/H | New full-image model | Never silently delete | P2 | No |
| Smart photo selection | S culling | O | Shortlist frames | Low | H | Review pipeline | Bias/mis-selection | P2 | No |
| AI album organisation | U | O | Build event story | Medium | H | Inference plus editable metadata | Sensitive inferred relationships | Hold | No |
| Natural-language image search | PT keyword search; free-form language U | O | Discover non-face content | Medium | H | Semantic models/index | Unwanted sensitive queries | Hold | No |
| Near-duplicate detection | S duplicate culling claim | O | Collapse bursts | Low | H | Similarity index/review | Avoid deleting intended variants | P2 | No |
| Confidence/abstention | PD matching-issue guide in research | T; untuned threshold | Avoid weak results | Medium if evaluated | H | Evaluation corpus, threshold versioning | False positives/false negatives | P0 D1 | Say may miss/mismatch |
| False-positive reporting | U | O; no dedicated UI | Resolve mistakes | Medium | M | Moderation/report retention | Do not expose vectors/identities | P1 | No report-button claim |
| Race BIB search | 9P adjacent product | O | Discover helmet/action photos | Medium | H | OCR/index/review | Identifiers can be personal | P2 | No |

## Guest experience

| Feature | Competitor evidence | Our status | Customer value | Differentiation | Complexity | Infrastructure | Privacy/security | Priority | Current marketing |
|---|---|---|---|---|---|---|---|---|---|
| QR access | W, SM | T generation | Reach event gallery | Low | L existing | Existing portal QR | Token is a secret link | P0 | Yes |
| Browser/no installation | 9P browser claim | V entry UI/T live | Lower friction | Low | M | Existing portal | Password/link checks | P0 | Yes; device limits |
| Mobile selfie capture | 9P | T D6 | Convenient search | Low | M | Existing camera/canvas | HTTPS, permission, stream cleanup | P0 D6 | No universal support claim |
| Personalised match list | 9P | V UI/T API | See likely matches | Low | M | Existing session match IDs | Not exclusive identity access | P0 | Yes, within permitted photos |
| Favourites | CS | V UI/T API | Keep shortlist | Low | M | Session records | Expire with visit | P0 | Yes, session-scoped |
| Persistent collections | U | O | Return later | Medium | H | Account/retention redesign | Identity and longevity | P2 | No |
| Individual downloads | CS | T | Save selected photo | Low | M | Existing delivery | Link allowance, metadata | P0 | Yes, if allowed |
| Bulk ZIP download | U in reviewed competitor text | V UI/T worker | Collect permitted set | Low | M | Existing queue/archive storage | Recheck scope, TTL, quotas | P0 | Yes, background preparation |
| Share photographs | CS gallery sharing; per-photo mechanism U | P manual links/downloads only | Pass photos on | Low | M | Product share UI proposed | Warn about link onward sharing | P2 | No native photo-share claim |
| Download quality | CS size controls | V link UI/T media | Choose delivery policy | Low | M | Existing web/original paths | Original metadata stripping | P0 | Yes, photographer per-link choice |
| Multilingual guests | U in reviewed product docs | N | Broader comprehension | Medium | M/H | Translation review and locale UI | Consent translations reviewed | P1 interviews | No |
| Guest notifications | S WhatsApp; PD text | N | Know photos are ready | Low | H | Messaging vendor, delivery/opt-out | New identifiers/consent/cost | P2/approval | No |
| Consent controls | PD biometric privacy info | T/V guest UI | Informed optional search | Low | H legal/UX | Existing notice/version/withdrawal | D3 and bystander limits | P0 | Yes, qualified |
| Non-face gallery alternative | 9P BIB alternative differs | T | Participate without selfie | Medium clarity | M | Existing gallery | Event-photo indexing may still occur | P0 | Yes; explain distinction |

## Business and professional features

| Feature | Competitor evidence | Our status | Customer value | Differentiation | Complexity | Infrastructure | Privacy/security | Priority | Current marketing |
|---|---|---|---|---|---|---|---|---|---|
| Branded gallery covers/logo/colours | PT, PX, CS | N | Studio continuity | Low | M | Theme storage/asset pipeline | Rights to uploaded logos | P1 | No |
| Photographer text watermark | CS/PX watermarks | V UI/T rendering | Credit work | Low | M | Existing rendering/cache | Not anti-copy protection | P0 | Yes, text/derivative limits |
| Logo/custom-position watermark | CS logo/watermark | N | Brand consistency | Low | M | Safe image ingest/render | Rights/content validation | P2 | No |
| White label | PX remove branding tier | N | Own client experience | Low | H | Branding/support policy | No obscured processor identity | P2 | No |
| Custom domains | PX | N | Studio-owned address | Low | H | DNS/TLS/routing | Tenant takeover prevention | P2 | No |
| Photographer profile page | PT portfolio page | N | Present business | Low | M | Public profile/moderation | Public personal data | P2 | No |
| Teams/invites | SM team allowances | P model only | Delegate workflow | Low | H | Membership lifecycle | Revocation/audit/role control | P1 | No |
| Organiser role/dashboard | U | N dedicated product role | Separate client oversight | Medium | H | Role/scoped views | Least privilege | P1 interviews | No |
| Client proofing/approval | PX, PT, ShootProof | N | Agree final selects | Low | H | Versioned selections/approval | Guest favourites insufficient | P2 | No |
| Album selection/design | PT/S album tools | N | Complete delivery workflow | Low | H | Designer/export state | Rights and design retention | P2 | No |
| Photo sales/print store | PX/PT/PD | N | Earn revenue | Low | H | Payments, tax, fulfilment | Financial/customer records | Hold | No |
| Paid digital downloads | PT/PD | N; permitted downloads exist | Monetise files | Low | H | Payments/entitlements | Payment security/refunds | Hold | No |
| Lead collection | SM lead capture | N; contact env only | Enquiry pipeline | Low | M/H | Approved form/CRM later | Consent/data minimisation | P1 discovery | Email only once configured |
| Engagement analytics | SM/PD | P anonymous operational visits | Understand usage | Medium clarity | M/H | Product counts vs new analytics | No covert identity tracking | P1 research | Limited counts only |
| Storage/bandwidth analytics | U | N | Plan costs | Medium | M | Metering/aggregation | Tenant isolation | P1 internal | No |
| Subscription/event packages | K subscriptions, Waldo event model | C | Predict cost | Medium packaging | H commercial | Billing/quotas/support | Terms/payment data | Owner decision | Pricing undecided |
| NAS/Drive/cloud adapters | U in this matrix | L Phase 6 | Storage choice | Potential medium | H | Connectors, availability/cache | Provider policy, source access | P2 after readiness | No |

## Privacy and trust opportunities

| Feature | Competitor evidence | Our status | Customer value | Differentiation | Complexity | Infrastructure | Privacy/security | Priority | Current marketing |
|---|---|---|---|---|---|---|---|---|---|
| Consent before guest selfie | PD optional facial features; mechanics differ | T/V UI | Understand use | Low | H review | Existing versioned notice | D3; not bystander consent | P0 | Scope precisely |
| Event/album access control | PD gallery types; CS controls | T | Limit sharing | Low | H assurance | Existing grants/filter | Audit every delivery path | P0 | Yes, controls not guarantee |
| Protected photo delivery | CS controlled downloads | T | Respect photographer choices | Low | H assurance | Existing access gateway | Independent security testing open | P0 | No “perfectly secure” |
| Guest identity verification | U | N; link/password only | Reduce impersonation | Medium | H | Verification/recovery service | More personal data; matching not identity proof | Hold | No |
| Biometric lifecycle explanation | 9P event-index explanation | T implementation | Trust through clarity | Medium clarity | H | Existing event vectors/cleanup | Legal roles, bystander processing | P0 | Accurate lifecycle only |
| Retention/deletion schedule | U | P manual archive/delete | Predict availability | Medium | H policy | Worker retries; schedule missing | Backups/logs/worker delay | P0 policy | Manual controls, no auto-delete |
| Selfie consent withdrawal | U in reviewed competitor pages | T/V UI | Stop optional search | Low | M | Existing match-list removal | Does not erase photo vectors | P0 | Explain exact scope |
| Protection against unauthorised searches | U independent evidence | P event filter/budgets | Reduce misuse | Medium if audited | H | Rate limits currently in-memory | Link sharing; no liveness | P0 | No prevention guarantee |
| Photographer-mediated face requests | U | T D2 | Remove selected face data | Medium | H evaluation | People groups/suppression | Untuned grouping; re-upload limits | P0 D1/D2 | Qualified process |
| Verified self-service face opt-out | U | O/D2 unresolved | Direct guest control | Medium | H | Identity verification/case tooling | Cannot let arbitrary link holders erase others | Hold | No |

## Event and business opportunity screen

These are potential contexts, not specialised product features or proven market demand.

| Context | Existing mechanics that may fit | Missing evidence / safeguards | Priority and public treatment |
|---|---|---|---|
| Weddings / private adult celebrations | Function albums, shared links, matching, downloads | Permissions, photo rights, low-light accuracy | First discovery segment; one home example, P1 page later |
| Corporate conferences / exhibitions | Album links and optional search | Procurement, attendee rights, branded delivery, scale | P1 discovery; no enterprise/SLA claims |
| Marathons | Gallery and downloads | Faces small/obscured; no BIB/OCR or sales; load tests | P2; no specialist sports landing at first release |
| Sports tournaments | Albums by occasion | Helmet/action performance, minors, commerce | P2; qualified research only |
| Concerts / festivals | Share event gallery | Crowds, low light, bystanders, volume, music/video expectations | Hold standalone page pending evidence |
| College adult events | Event sharing | Confirm adult participation and organiser authority | P2 discovery; no broad education launch |
| Schools / minors | Ordinary gallery technically exists | Age/guardian consent, legal eligibility, specialised controls absent | Hold; do not market face matching to children |
| Hotels / resorts | Separate event links | Ongoing guest identity/consent, tenancy and sales | P2 research |
| Tourism photography | Photo delivery | Multi-location operations, purchase workflow, public capture | P2 research |
| Photography agencies | Multiple events and folders | Team onboarding, roles UI, branding, storage metrics | P2 page after role workflow exists |
| Event-management companies | QR/link instructions | Client organiser access, multi-team coordination | P1 interviews; current workflow explained honestly |

D1 accuracy, D3 legal wording, D5 resume and D6 phone camera remain open. None of the proposed product work above is authorised by approval of a marketing-site design. A separate product scope and approval would be needed.
