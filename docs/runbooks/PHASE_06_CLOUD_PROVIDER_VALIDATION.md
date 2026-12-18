# Phase 6 runbook - validating a cloud storage provider (IDrive e2, Backblaze B2)

**Status as of 2026-12-17: Backblaze B2 (`b2`) LIVE-TESTED (11/11 PASS, `docs/phases/evidence/phase06/cert-b2.json`); IDrive e2 NOT RUN - OWNER AUTHORIZATION REQUIRED.**
Backblaze B2 was certified against bucket `photolens` (`us-west-004`) on 2026-12-17 after configuring S3 CORS (`--apply-cors` for `http://localhost:5173`, exposing `ETag`) and updating `phase6_cloud_cert.py` to accept B2's `401` refusal on expired signed GET URLs. IDrive e2 remains `documented` only.

Environment variables being present is not an authorization. The script refuses to call a cloud provider
without the explicit grant described in step 3.

## 1. What the owner has to decide first

| Decision | Why it matters |
|---|---|
| Which provider is **primary** and which is backup/migration target | Phase 6 stores the provider on every object, so you can run both; one is the default for new photos (`AFM_STORAGE_DEFAULT_PROVIDER`). |
| Region / data-residency | Photos of people: choose the region deliberately; it cannot be changed without copying. |
| A **disposable** test bucket (or at least a dedicated prefix) | The cert run writes only below the prefix you grant and deletes it, but a separate bucket is the safer boundary. |
| A **budget** for the run | Default cap: 32 MiB uploaded and 400 requests. Free tiers and minimum-storage/early-deletion rules differ per provider (use the cost worksheet, step 6). |
| Versioning / Object Lock policy | Versioned buckets keep deleted bytes; see "Cautions". |
| Credentials policy | Create a **separate application key per provider**, scoped to one bucket, never the account master key. |

## 2. Provider setup the owner performs in the provider's console (the code cannot do this for you)

For each provider:
1. Create a **private** bucket (no public read, no public listing). Phase 6 never serves from a public bucket.
2. Create an access key limited to that bucket. Needed permissions: list bucket, read/write/delete objects,
   multipart create/list/abort. B2: an application key restricted to the bucket with read+write(+delete) capabilities;
   IDrive e2: a key with access to that bucket only.
3. **CORS on the bucket** so a browser on your portal origin can `PUT` directly. Required:
   - allowed origins: your portal origin(s) only (not `*`);
   - allowed methods: `PUT` (uploads), `GET`/`HEAD` (signed downloads);
   - allowed headers: `Content-Type`, `Content-Length`, `x-amz-*` (everything the signed request carries);
   - **exposed headers: `ETag`** - without it the browser cannot read each multipart part's ETag and large uploads fail;
   - max age: a few minutes is enough.
   B2 documents CORS rules for the S3 API (bucket CORS operations are listed as supported) and IDrive e2 offers CORS
   in the dashboard (none / all origins / specific origins) and via `PutBucketCors`. Whether either one *exposes
   `ETag` on the PUT response* is exactly what the cert script checks (it inspects a real cross-origin PUT, not just
   the preflight).
4. Decide versioning / Object Lock. IDrive e2: versioning needs a bucket retention policy; Object Lock must be enabled
   at bucket creation. B2: every bucket is versioned (a "delete" hides the file; old versions persist until a lifecycle
   rule removes them).
5. Note the S3 endpoint and region the provider shows for the bucket (these are provider-specific host names -
   copy them from the console; do not guess).

## 3. Configure locally (never commit this)

Put these in `.env.local` (git-ignored) or the process environment. Placeholders only:

```
AFM_STORAGE_B2_ENDPOINT=https://<endpoint shown in the B2 console>
AFM_STORAGE_B2_REGION=<region from the console>
AFM_STORAGE_B2_BUCKET=<your disposable bucket>
AFM_STORAGE_B2_ACCESS_KEY_ID=<application key id>
AFM_STORAGE_B2_SECRET_ACCESS_KEY=<application key>

AFM_STORAGE_IDRIVE_E2_ENDPOINT=https://<endpoint shown for your e2 region>
AFM_STORAGE_IDRIVE_E2_REGION=<region>
AFM_STORAGE_IDRIVE_E2_BUCKET=<your disposable bucket>
AFM_STORAGE_IDRIVE_E2_ACCESS_KEY_ID=<key id>
AFM_STORAGE_IDRIVE_E2_SECRET_ACCESS_KEY=<secret>
```

A provider is activated only when all five values are set; cloud endpoints must be `https`. Optional:
`_ADDRESSING=path|virtual` (default path), `_PUBLIC_ENDPOINT` (host the browser calls, if different), `_DISABLE_CAPS=multipart,presigned_put`.

The explicit **grant** (this is the owner's authorization, per run; it names provider, bucket and prefix):

```
AFM_CLOUD_CERT_AUTHORIZED=b2:<same bucket as above>:cert-2026-12/
```

## 4. Run the certification (opt-in; default does nothing)

```
cd backend
.venv\Scripts\python.exe scripts\phase6_cloud_cert.py --provider b2                       # dry plan, no network
.venv\Scripts\python.exe scripts\phase6_cloud_cert.py --provider b2 --origin https://<portal origin> --run --report cert-b2.json
.venv\Scripts\python.exe scripts\phase6_cloud_cert.py --provider idrive_e2 --origin https://<portal origin> --run --report cert-idrive.json
```

Without a configured provider or without the grant the script prints `NOT RUN - OWNER AUTHORIZATION REQUIRED` and exits 3
without any network call (verified for both providers on 2026-12-15). With `--run` it executes, below
`<prefix>cert-<random>/` only, within `--max-bytes` / `--max-requests`:

1. bucket probe; 2. upload + read back + SHA-256; 3. overwrite refused (immutability); 4. signed PUT bound to exact length and
type (wrong length / wrong type are refused); 5. signed GET works, filename neutralised, expires; anonymous GET and listing denied;
6. multipart 5 MiB + 1 MiB with `list_parts`, assemble, and abort; 7. CORS preflight and `ETag` exposed on a real cross-origin PUT;
8. delete **all versions**, then list the prefix to prove it is empty (and no open multipart uploads remain).

No signed URL, query signature or credential is printed or written to the report. A FAIL line states which assumption broke so that
the provider's capability flags in `backend/app/storage/providers.py` can be narrowed (configuration may only remove capabilities).

After the run: delete the application key (or rotate it), empty and remove the disposable bucket, and unset
`AFM_CLOUD_CERT_AUTHORIZED`. Record the report in `docs/phases/evidence/phase06/` only after checking that it contains no secrets.

## 5. Capability table - tested vs documented

Legend: **T** = exercised against the local substitute by the contract/cert suite; **D** = provider documentation only (2026-12-15); **?** = not established.
"Live-tested" is empty for every provider: no live call was authorized.

| Capability | Local substitute | IDrive e2 | Backblaze B2 (S3 API) |
|---|---|---|---|
| SigV4 presigned GET | T | D (presigned URLs guide) | **T** (expired URL refused with `401`) |
| SigV4 presigned PUT bound to length/type | T | ? (presigned URLs documented; header binding not stated) | **T** (wrong length/type refused) |
| Browser POST-policy upload | not used | ? | **D: not supported** (the design does not use it) |
| Multipart (create/list parts/complete/abort) | T | D (min part size 5 MB) | **T** (5 + 1 MiB + abort) |
| Per-bucket CORS via S3 API | n/a (server-wide env setting) | D (get/put/delete CORS + dashboard) | **T** (via S3 `PutBucketCors`) |
| `ETag` exposed to the browser | T | ? | **T** (`ExposeHeaders: ["ETag"]` verified on PUT) |
| Overwrite refusal | T (adapter does an exists check before writing; it is not an atomic conditional write, which is why every canonical key contains a fresh random token and is never reused) | ? | **T** |
| Versioning | T (enabled on a test bucket) | D (needs retention policy) | **T** (always on; `delete_all_versions` verified) |
| Object Lock | not used | D (set at bucket creation) | D (feature exists; not used) |
| Lifecycle rules | not used | ? | D (via S3 API) - **not relied on** |
| Server-side copy | T | D | D (no checksums on copies) |
| SSE-KMS | not used | ? | **D: not supported** |
| Additional checksums (SHA-256 on upload) | T | ? (not relied on) | ? (not relied on) |
| Path vs virtual-host addressing | T (path) | ? | ? |
| HTTPS only | n/a | ? | D |

The adapter never *relies* on an unverified row: integrity is established by the server reading the bytes back and hashing them (SHA-256),
not by provider checksums, and overwrite/immutability is enforced by never reusing keys.

## 6. Cost and retention worksheet

`backend/scripts/phase6_cost_worksheet.py` computes monthly cost from **owner-supplied prices** (copy `docs/architecture/provider_pricing_inputs.template.json`
to a git-ignored file and fill it from the provider's current price page). It contains no built-in prices and refuses blank inputs. It reports
storage + egress + API operations + minimum-retention/early-deletion exposure for a stated photo volume. Inputs that need the owner: expected GB per
month, retention months, egress ratio, free-tier allowances, minimum storage duration, and deletion/early-deletion policy of each provider.

## 7. Cautions that apply to both providers

- **Deleting is not erasing on a versioned bucket.** "Delete forever" in the portal lists every version and delete marker of the key at delete time
  and removes them all (`delete_all_versions`), but a retention policy or Object Lock you configure on the provider can refuse or delay that,
  and anything the provider keeps outside the S3 view (its own backups) is outside this code's reach. Decide this before storing real guest photos
  (privacy and takedown promises depend on it).
- **Signed GET links cannot be revoked** before they expire (default 120 s). Treat that as the exposure window for a leaked link.
- **Egress and API calls cost money** on some providers; cleanup and migration read every object. Use dry runs first.
- **IDrive e2 documentation has internal inconsistencies** (the API reference and FAQ disagree in places); trust the live run, not the page.
- Never put real endpoints, keys or bucket names in tracked files.

## 8. Sources (read 2026-12-15; re-read before relying on them)

- Backblaze B2 S3-compatible API: https://www.backblaze.com/docs/cloud-storage-s3-compatible-api and https://www.backblaze.com/apidocs/introduction-to-the-s3-compatible-api
- Backblaze lifecycle rules through the S3 API: https://www.backblaze.com/blog/lifecycle-rules-now-supported-through-s3-compatible-apis/
- IDrive e2 S3-compatible API: https://www.idrive.com/s3-storage-e2/s3-compatible-api
- IDrive e2 presigned URLs: https://www.idrive.com/s3-storage-e2/guides/pre_signed_url
- IDrive e2 bucket FAQ (versioning, Object Lock): https://www.idrive.com/s3-storage-e2/faq-buckets

Prices, free tiers and quotas on those sites change; this runbook intentionally records none of them.
