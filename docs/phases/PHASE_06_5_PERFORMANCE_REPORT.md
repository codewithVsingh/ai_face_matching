# Phase 6.5 - Performance and storage-optimization report

Date: 2026-12-15. **Verdict: performance is UNDERSTOOD AND ACCEPTABLE LOCALLY; it is NOT a cloud number.** One Windows machine, one disposable PostgreSQL, a loopback S3-compatible substitute (Silo), synthetic photographs. Nothing here says how IDrive e2 or Backblaze B2 will behave.

## 1. How it was measured

* **Opt-in instrumentation** (`backend/app/profiling.py`, off unless `AFM_PROFILE=1`; with it off every hook is one boolean test and the full suite passes). It records, per request or job: stage times, SQL statements and time, every S3 request by operation, bytes sent and received, bytes written to the scratch file.
* **Harness** `backend/scripts/phase65_profile_upload.py`: creates its own database and bucket, starts its own API and worker with a private temp directory, generates (once, cached) synthetic photographs - 12 MP (mean 4.69 MB) and 24 MP (mean 8.37 MB) JPEGs - uploads them through either path, waits for the worker, samples process memory every 100 ms and the scratch directory, reads CPU seconds from the operating system, then removes everything it created. Face search off unless stated.
* **Equivalent guarantees compared:** both paths verify the SHA-256 of the bytes they keep, store one immutable original under a managed key, enforce the quota and create the same rows and job. They differ in *who carries the bytes* (classic: browser to API to store; direct: browser to store, then API reads them back, verifies, writes the canonical copy, deletes staging).
* Raw data: `docs/phases/evidence/phase65/profile_*.json` and the raw per-request logs in `logs/`; table: `summary.md`.

## 2. The most important caveat: the machine is noisy

The same scenario varied by 2-3x between runs (classic, 20 x 12 MP, concurrency 2: 5.9 s, 7.0 s and 16.4 s; one 24 MP run stalled for 348 s, most likely the loopback store or host load, cause **not established**; that run is kept and flagged in `PHASE_06_5_PENDING_ITEMS.md` P65-09, and a clean rerun is used instead). **Wall-clock figures below are therefore indicative; counts, bytes and CPU seconds are stable** and are what the conclusions rest on. Also found and fixed during the work: my own logger added a handler twice when two requests arrived together, so early classic results counted every request twice (means unaffected, totals doubled); the numbers below come from the corrected rerun.

## 3. Results, "quiet" runs (the cleanest sample; same code, back to back)

| Scenario (local S3 substitute) | Files | Upload wall (s) | Files/s | MB/s | API CPU s/photo | Worker CPU s/photo | Peak RSS API / worker (MB) | Peak scratch (MB) |
|---|---|---|---|---|---|---|---|---|
| classic, 12 MP, concurrency 2 | 20 | 7.0 | 2.85 | 13.4 | 0.19 | 0.84 | 141 / 249 | 22.6 |
| direct, 12 MP, concurrency 2 | 20 | 25.4 | 0.79 | 3.7 | 0.21 | 0.82 | 143 / 257 | 13.5 |
| direct, 12 MP, concurrency 4 | 20 | 11.5 | 1.74 | 8.2 | 0.23 | 0.76 | 142 / 259 | 22.4 |
| classic, 24 MP, concurrency 2 | 10 | 3.1 | 3.19 | 26.7 | 0.29 | 1.45 | 138 / 371 | 40.1 |
| direct, 24 MP, concurrency 2 | 10 | 8.9 | 1.12 | 9.4 | 0.25 | 1.13 | 144 / 375 | 24.1 |

Baselines: API 119 MB and worker 121 MB at rest. Classic on the legacy local **disk** (12 MP, concurrency 2): 12.2 files/s, 57 MB/s, API CPU 0.09 s/photo, worker 0.62 s/photo.

**Per request, what the server does (means, quiet runs):**

| | classic (12 MP) | direct "complete" (12 MP) |
|---|---|---|
| receive + scratch write incl. SHA-256 | 20 ms (SHA-256 5 ms) | - |
| read the staged bytes back + scratch write + SHA-256 | - | 258-311 ms (SHA-256 4 ms) |
| header inspection (format, size, EXIF allow-list) | - | 19-23 ms |
| write the immutable original | 404 ms | 335-670 ms |
| database work (all statements) | 47 ms | 52-83 ms |
| staging delete | - | 22-24 ms |
| **S3 requests per photo** | **2** (HEAD, PUT) | **7** (HEAD x4, GET, PUT, DELETE) |
| **times each byte crosses the store boundary** | **1** (API writes it) | **3** (browser writes staging, API reads it back, API writes the canonical copy) |
| client-visible time per photo | 0.57-0.66 s | 1.7-2.5 s (initiate 0.2, transfer 0.75-1.2, complete 0.8-1.1) |

Worker, per photo (not different between paths): original download 0.1-0.5 s, **full decode + inspection 0.2-1.1 s, thumbnail encode 0.08-0.4 s, preview encode 0.3-1.6 s**, stores 0.01-0.15 s. Processing wall time for 20 x 12 MP with one worker: 8-24 s. The worker, not the upload, is the dominant CPU cost (about 0.8 s versus 0.2 s per 12 MP photo).

## 4. Findings

1. **Checksum and header verification are cheap**: SHA-256 4-10 ms per photo (12-24 MP), header inspection about 20 ms. Together under 5 % of the direct "complete" call.
2. **The direct path is slower on one machine because it moves every byte three times and makes 3.5x the store requests** (browser to staging, API reads staging, API writes canonical, then a delete). Against a real network store each of those is a round trip with latency and, for egress, possibly cost. Direct upload's advantage is elsewhere: the API never carries the browser's upload bytes, so a slow or large upload does not occupy an API worker, and the browser can resume multipart uploads.
3. **Direct upload is the right default for large galleries only if the API is the constraint; classic is faster on loopback.** I did not change the default (owner decision O6.5-04).
4. **Would asynchronous verification help?** I looked at it carefully and did not build it. What the API does at "complete" is ~90 % storage I/O (read back, rewrite, delete) and ~5 % verification CPU. Moving the same work to the worker does not remove it; on one machine it only moves the wait from the browser's request to the queue and changes what "uploaded" means to the user. What *would* help, once proven on real providers: (a) promote the staged object with a server-side copy (no bytes through the API; removes the GET and re-PUT), and (b) verify the SHA-256 in the worker, which already downloads the original to make derivatives. Together they remove two of the three byte movements while keeping the same guarantee (a mismatch quarantines the photo). Both need provider behaviour I may not assume (conditional copy, checksum support on IDrive/B2), so they are recorded as P65-03/04 for the live certification, not implemented.
5. **A real defect was found and fixed (P65-02): the classic upload held the workspace row lock across the storage write**, so all classic uploads of one workspace queued behind the slowest write. With concurrency 4 the mean wait for the lock was **593 ms** with the lock held across the write versus **14 ms** after the fix (same machine, same session; the earlier 1.6 s mean came from a noisier run). The fix: an early, lock-free quota check; the write; then the authoritative check and the commit under the lock, in one transaction; a file that no longer fits at that point is removed again and nothing is charged. Quota semantics are unchanged (the authoritative check is the same one as before, at the only point where bytes become committed) and are covered by three new tests that were mutation-checked (race for the last bytes, lock free during the write, loser leaves no object). **Throughput on loopback did not change measurably (7.1 s versus 7.7 s for 20 files, within noise)**: the benefit is expected, not measured, for a network store.
6. **Memory and scratch space are small and bounded**: API 140-147 MB, worker 250-375 MB (rises with megapixels because a full decode is in memory), scratch at most about 2 x concurrency x file size. No temp file is left behind (checked by the harness).
7. **Face search** (direct, 12 MP, concurrency 2): worker CPU 2.6 s/photo and worker RSS 510 MB, about 3x the CPU without it; the YuNet and SFace models are the cost.

## 5. Not measured (do not read these into the numbers)

Real network latency and egress; provider request charges; a run above 100 files in this phase (Phase 6 had 1,000); browser memory and CPU; concurrent processing by more than one worker; HEIC and RAW; real photographs (the synthetic JPEGs have photographic file sizes but not photographic content).

## 6. Storage optimization assessment: JPEG derivatives versus WebP and AVIF

`backend/scripts/phase65_format_benchmark.py`, evidence `format_benchmark.json`. The production recipe is unchanged (thumbnail 480 px, quality 76 floor-stepped, soft target 60 KB; preview 1920 px, quality 82, soft target 400 KB). Same resized pixels for every format; six synthetic natural-like 12 MP images; quality is SSIM (single-scale, luma) against the unencoded pixels; "matched" means the smallest WebP/AVIF whose SSIM is at least the JPEG's.

| At matched SSIM | Bytes versus JPEG | Encode time versus JPEG | Decode time (Pillow) |
|---|---|---|---|
| thumbnail, WebP | 0.99 | 0.8x | 2.3x |
| thumbnail, AVIF | **0.76** | 2.5x | 2.9x |
| preview, WebP | **1.31 (larger)** | 2.7x | 2.8x |
| preview, AVIF | **0.83** | 1.8x | 1.6x |

Browser support: all three decode in current Chromium (**verified**: Chrome 158 decoded WebP and AVIF probes). Firefox and Safari support is **documented knowledge, not tested here** (WebP everywhere current; AVIF in current Firefox and in Safari 16.4 and later). JPEG works everywhere.

Interpretation: on this content WebP offers no advantage at equal quality and AVIF saves roughly 17-24 % at 1.8-2.5x the encode time. **Derivatives are about 6 % of stored bytes** (previews 6.0 MB + thumbnails 0.2 MB against originals 93.9 MB for 20 x 12 MP), so an AVIF saving would shrink total storage by about 1 %. **Not adopted**; the recipe is unchanged. Limits: synthetic images (grain-heavy content penalises WebP), single-scale luma SSIM, no visual-quality judgement by a person, decode time is Pillow's, not a browser's. Revisit only on consented real photographs if previews ever dominate the bill.

## 7. Physical usage versus the quota

`afm usage physical [--org ID]` (new, `usage.physical`) lists what the application stores: originals, previews and thumbnails split into **live and trashed** photos, temporary download ZIPs, and the declared size of unfinished uploads (the staged bytes). The quota (`usage.summary.charged_bytes`) still counts originals plus in-flight reservations only, a trashed photo's original included until it is purged. A test proves the two agree where they should and differ where they should. It reads the application's own records; it does not see orphan objects (use `afm storage cleanup`) and is not a provider invoice.

Example, 20 x 12 MP photographs processed (from the benchmark store): originals 93.9 MB, previews 6.0 MB, thumbnails 0.22 MB, no exports, no staging left, nothing trashed.
