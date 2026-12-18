# Load test and screen-speed measurements (Phase 23)

Tool: `deploy/loadtest/loadtest.py` (plain HTTP, async). It makes one guest link for an event (needs a studio login in `LT_EMAIL` and
`LT_PASSWORD`, never on the command line), then runs guests (60 %: enter, list photos, fetch thumbnails), portfolio visitors (30 %) and
health probes (10 %). It prints requests per second, p50/p95/p99 and errors per request kind.

```
LT_EMAIL=... LT_PASSWORD=... python deploy/loadtest/loadtest.py --base https://app.example.com --event <id> --slug <portfolio> --asset <photo id> --users 30 --seconds 30
```

Run it against a **copy** with the rate limits switched off (`AFM_RATE_LIMIT_ENABLED=false`, `AFM_API_IP_PER_MINUTE=0`), or it mostly
measures the limiter. Never run it against an installation with real guests.

## What was measured (one development PC, 2026-12-18)

Conditions: Docker Desktop on Windows, 16 logical cores **shared with the load generator**, the production images and compose stack,
Caddy in front, one event with **10,001 synthetic photos**, limits off. This is a pessimistic and noisy setup, not a server benchmark.

| Users | State | Throughput | Guest photo list p50 | Guest session p50 | Notes |
|---|---|---|---|---|---|
| 3 | before index | n/a | 114 ms | 78 ms | |
| 30 | before index | ~84 req/s | 555 ms | 593 ms | `/healthz` p50 186 ms, so the box itself was saturated |
| 60 | before index | ~75 req/s | n/a | n/a | throughput fell: saturation at about 80 to 100 req/s; API about 255 % CPU, database about 170 % |
| 3 | after migration 0030 | n/a | 60 ms | 44 ms | |
| 30 | after migration 0030 | ~81 req/s | 387 ms | 562 ms | thumbnail p50 338 ms, portfolio JSON 307 ms |

**What changed because of the test:** migration `0030` added a partial index for the gallery's order (event, capture time, created, id)
for visible photos; the first-page query went from 54 ms to 0.05 ms at 10,000 photos.

**What the test found and did not fix** (recorded in `MASTER_PENDING_ITEMS.md`):

* Every guest photo-list call also runs `count(*)` for the total (about 25 to 50 ms at 10,000 photos) and a `count(distinct album_id)`
  (about 15 to 30 ms) with the private-collection exclusion. Ideas: skip the exclusion when an event has no private collection; cache counts for a few seconds.
* Past roughly 80 to 100 requests per second on this machine everything queues. A real wedding weekend (hundreds of guests browsing at the
  same moment) should stay below that for one event, but **that is an estimate, not a measurement on a server.**

**What it does not tell you:** nothing about the real server's CPU, network or object-storage speed (thumbnails here came from local storage,
not B2), nothing about 10 events at once, nothing about the upload path under load (uploads go straight to the bucket), nothing about the worker's speed
(face processing is CPU bound; one worker handles roughly one photo at a time per process). Repeat the test on the real server and write the numbers in the go-live checklist.

## Screen speed with 10,001 photos (headless Chromium on the same PC)

| View | DOM nodes | Frame time p50 / p95 |
|---|---|---|
| Photo Drive grid (virtualised) | about 650 | 17 / 25 ms |
| Photo Drive list (virtualised) | about 700 | 25 / 42 ms |
| Masonry, 500 photos loaded (before `content-visibility`) | 4,963 | p95 33 ms |
| Masonry, 3,000 photos loaded (before) | 27,458 | 75 / 133 ms |
| Masonry, 2,400 photos loaded (after `content-visibility: auto` on tiles) | not counted | 42 / 83 ms |

Verdict: grid and list stay smooth at 10,000 photos. Masonry is **not** virtualised (about 9 elements per photo, pages load as you scroll)
and becomes janky beyond about 2,000 photos loaded; `content-visibility` roughly halves the cost but does not remove it (P10-2, P16-7).
Proper masonry virtualisation needs measured row heights and is a separate piece of work.
