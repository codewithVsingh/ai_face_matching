# Third-party code and model notices

Every snippet, algorithm port or asset copied from another project is logged here **before it is committed**.

**License rule**
- MIT / Apache-2.0 / BSD sources (LibrePhotos, DeepFace, CompreFace, opencv_zoo, tusd, pgvector): may be copied with attribution.
- AGPL-3.0 sources (Immich, PhotoPrism, Ente, Photoview): read for ideas, **reimplement; do not paste code**.
- InsightFace: code MIT, but downloadable pretrained weights are non-commercial. Benchmark only; never bundled or shipped.

## Copied code / ported logic

| Date | Our file | Source repo | Source path | Commit | License | Notes |
|---|---|---|---|---|---|---|
| 2026-12-13 | `backend/app/faces/detector.py` | opencv/opencv_zoo | `models/face_detection_yunet/yunet.py` | 48b10fa | MIT (YuNet dir) | `FaceDetectorYN.create(...)` parameters adapted; multi-scale pyramid, NMS merge and coordinate mapping are our own |
| 2026-12-13 | `backend/app/faces/embedder.py` | opencv/opencv_zoo | `models/face_recognition_sface/sface.py` | 48b10fa | Apache-2.0 (SFace dir) | `alignCrop` + `feature` flow adapted; L2 normalisation is our own. Cosine threshold 0.363 is the zoo's documented default (must be re-tuned) |

## Website design assets

| Date | What | Origin | Notes |
|---|---|---|---|
| 2026-12-14 | `website/` pages, `src/styles/eventlens.css`, `src/scripts/site.js`, inline SVG icons, `public/favicon.svg` | EventLens V4 design folder supplied by the project owner | Original HTML/CSS/JS/SVG per its README (no competitor code, images or logos); the brand and blue are provisional. No third-party code copied. |
| 2026-12-14 | `website/public/media/*.webp` | Crops of our three synthetic scenes in `website/assets/source/` | Register: `docs/website-research/WEBSITE_ASSET_AND_LICENCE_REGISTER.md`. Rebuilt by `website/scripts/prepare-media.mjs`. |
| 2026-12-14 | `@fontsource-variable/inter` 5.3.2 (npm), used by `website/` and `portal/` | Fontsource packaging of Inter, https://github.com/rsms/inter | SIL Open Font License 1.1 (licence text: `node_modules/@fontsource-variable/inter/LICENSE`). Unmodified `.woff2` files, served from our own origin (no Google Fonts or CDN request). Only the `latin` file (~48 KB) is downloaded for English pages; the other subsets load only if a page uses those characters. |

## Phase 6 dependencies and tools (no code copied from any reference repo)

| Date | What | Origin | Notes |
|---|---|---|---|
| 2026-12-15 | `boto3` 1.44.23 (Python package, `backend/pyproject.toml`) | https://github.com/boto/boto3 | Apache-2.0. Used as an ordinary dependency by `backend/app/storage/s3.py`. |
| 2026-12-15 | Docker image `pgsty/silo:RELEASE.2026-09-03T13-18-01Z`, service `afm_s3` in `docker-compose.yml` (profile `s3`) | Community fork of MinIO (upstream MinIO's community repository is archived) | **AGPL-3.0.** Used only as a separate, disposable **local test container** reached over the S3 network protocol; none of its code is copied into or linked with this project, and it is not shipped. Treat results against it as "local S3-compatible substitute", **not** a MinIO or cloud-provider verification. Re-read the licence before anyone redistributes or hosts it. |
| 2026-12-18 | `cryptography` 51.0.1 (Python package, `backend/pyproject.toml`) | https://github.com/pyca/cryptography | Apache-2.0 OR BSD-3-Clause. Ordinary dependency used by `backend/app/secretbox.py` (Fernet). Not copied. |
| 2026-12-15 | Competitor screenshots (owner-supplied folder) | Owner | Read for upload/storage UX requirements only; no code, copy, images or branding were taken. Mapping: `docs/references/COMPETITOR_REFERENCE_MAPPING.md`. |
| 2026-12-15 | Storage-provider documentation (IDrive e2, Backblaze B2) | Public vendor pages listed in `docs/runbooks/PHASE_06_CLOUD_PROVIDER_VALIDATION.md` | Facts only (capabilities), cited with the date read. Nothing copied. |

No code from the AGPL reference repos (Immich, PhotoPrism, Ente, Photoview) was copied for Phase 6: the upload/storage design (staging key, verify-then-promote, duplicate check by digest, lease fencing) was written from the Phase 6 requirements.

## Models

Downloaded by `afm models download` from opencv_zoo commit `48b10fa505aeb51fbd127fc60a5c660040e823b7`, verified against these SHA-256 values (also in `backend/app/faces/registry.py`). Model files are not committed.

| Model | Source path | SHA-256 | License | Used for |
|---|---|---|---|---|
| YuNet `2026may` (default) | `models/face_detection_yunet/face_detection_yunet_2026may.onnx` | `ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0` | MIT | Face detection (dynamic input shape, needed for OpenCV 5.x) |
| YuNet `2023mar` | `models/face_detection_yunet/face_detection_yunet_2023mar.onnx` | `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4` | MIT | Alternative detector for comparison (fixed input shape) |
| SFace `2021dec` | `models/face_recognition_sface/face_recognition_sface_2021dec.onnx` | `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79` | Apache-2.0 | 128-d face embedding |

Training-data provenance of both models has not been audited. This is required before any commercial launch.

## Test data

Local tests and smoke checks use the labelled sample photos from the CompreFace reference repo (`embedding-calculator/sample_images`). They are read in place from `../reference_repos/` and are **not** copied into this repository. They are not a substitute for a consented evaluation set.

## Phase 6.5 measurement tools (not shipped, not runtime dependencies)

| Tool | Licence | Use |
|---|---|---|
| `psutil` (optional `perf` extra of the backend) | BSD-3-Clause | process memory and CPU sampling in `scripts/phase65_profile_upload.py` |
| `axe-core` 4.14.1 | MPL-2.0 | automated accessibility checks injected into a test browser; the file was not copied into the repository and is not distributed |
| Playwright / Chromium (test harness) | Apache-2.0 / BSD-style | browser checks of the portal on a disposable stack |

The local S3-compatible store used for tests is still the Silo container described above (AGPL-3.0, container only, no code copied).

## Phase 7 (security) additions

| Item | Licence | Use |
|---|---|---|
| **ClamAV** (`clamd`) | GPL-2.0 | optional malware scanner, run as a **separate daemon/container**; the app only speaks the public INSTREAM protocol over a socket (own ~100-line client, no ClamAV code or library included). Not installed or distributed by this repository. |
| `pip-audit` (throwaway virtualenv, not a dependency) | Apache-2.0 | dependency vulnerability scan of the backend environment |
| `pnpm audit` | MIT (pnpm) | dependency vulnerability scan of the portal |

No new runtime dependency was added in Phase 7 (HMAC, hashing, sockets and PostgreSQL features are from the standard library, SQLAlchemy and the existing stack).

## Phase 13 dependencies (no code copied)

| Date | Package | Licence | Use |
|---|---|---|---|
| 2026-12-15 | `qrcode` 1.5.4 (portal runtime) | MIT | reads the QR module matrix so the poster draws whole-pixel modules (`portal/src/features/qr/drawPoster.ts`) |
| 2026-12-15 | `jsqr` 1.4.0 (portal dev only) | Apache-2.0 | decodes the rendered poster in tests and the browser walkthrough; not shipped |

## Phase 14 dependencies (no code copied)

| Date | Package | Licence | Use |
|---|---|---|---|
| 2026-12-15 | Python `smtplib`, `email.message` (standard library) | PSF | sending and building the e-mails; **no new Python or portal dependency was added** |
| 2026-12-15 | Mailpit v1.22 (the Supabase CLI's local image, `public.ecr.aws/supabase/mailpit`, already on this PC) | MIT | **development only**: a throw-away container that catches e-mail on loopback ports for the browser walkthrough; removed afterwards; not installed, bundled or distributed with the product |

## Phase 15 dependencies (no code copied)

| Date | Package | Licence | Use |
|---|---|---|---|
| 2026-12-16 | `@fontsource-variable/playfair-display` 5.3.1 (portal runtime) | SIL OFL 1.1 (font) / package metadata `OFL-1.1` | self-hosted variable font; heading font of the Wedding Editorial theme and a choice for any gallery heading; loaded lazily, only when a gallery uses it |
| 2026-12-16 | `@fontsource-variable/cormorant-garamond` 5.3.1 (portal runtime) | SIL OFL 1.1 | self-hosted variable font; heading font of the Fine Art theme |
| 2026-12-16 | `@fontsource-variable/oswald` 5.3.1 (portal runtime) | SIL OFL 1.1 | self-hosted variable font; heading font of the Cinematic theme |
| 2026-12-16 | `@fontsource-variable/source-serif-4` 5.3.2 (portal runtime) | SIL OFL 1.1 | self-hosted variable font; optional heading or body font choice in the design editor |
| 2026-12-19 | `@fontsource-variable/lora` 5.3.1 (portal runtime) | SIL OFL 1.1 (package metadata `OFL-1.1`) | self-hosted variable font; heading or body font in the design editor; heading of the Linen theme; loaded lazily, only when a gallery uses it (Phase 26) |
| 2026-12-19 | `@fontsource-variable/libre-baskerville` 5.3.1 (portal runtime) | SIL OFL 1.1 (package metadata `OFL-1.1`) | self-hosted variable font; heading font; heading of the Botanical theme; loaded lazily, only when a gallery uses it (Phase 26) |
| 2026-12-19 | `@fontsource-variable/montserrat` 5.3.1 (portal runtime) | SIL OFL 1.1 (package metadata `OFL-1.1`) | self-hosted variable font; heading font; heading of the Harbour theme; loaded lazily, only when a gallery uses it (Phase 26) |
| 2026-12-19 | `@fontsource-variable/bodoni-moda` 5.3.1 (portal runtime) | SIL OFL 1.1 (package metadata `OFL-1.1`) | self-hosted variable font; heading font; heading of the Noir theme; loaded lazily, only when a gallery uses it (Phase 26) |
| 2026-12-19 | `@fontsource-variable/josefin-sans` 5.3.1 (portal runtime) | SIL OFL 1.1 (package metadata `OFL-1.1`) | self-hosted variable font; heading font; heading of the Terracotta theme; loaded lazily, only when a gallery uses it (Phase 26) |
| 2026-12-19 | `@fontsource-variable/work-sans` 5.3.1 (portal runtime) | SIL OFL 1.1 (package metadata `OFL-1.1`) | self-hosted variable font; body font choice in the design editor; loaded lazily, only when a gallery uses it (Phase 26) |
| 2026-12-19 | `@fontsource-variable/manrope` 5.3.2 (portal runtime) | SIL OFL 1.1 (package metadata `OFL-1.1`) | self-hosted variable font; body font choice in the design editor; loaded lazily, only when a gallery uses it (Phase 26) |
| 2026-12-14 | `@fontsource-variable/inter` (already listed above, D7) | SIL OFL 1.1 | default sans-serif for every gallery; heading font of the Modern Corporate theme |

The OFL allows bundling and redistribution with software; the fonts are not sold on their own and keep their names. The packages ship the Latin, Latin Extended, Cyrillic and Vietnamese (Greek too for Source Serif) subsets (see D12 for other scripts). No new Python dependency was added in Phase 15.

## Phase 22.6 desktop packaging (2026-12-18; `desktop/winbuild/requirements-build.txt`)

| What | Licence | Use and conditions |
|---|---|---|
| `PyInstaller` 6.22 (build tool) | GPL-2.0-or-later **with** the PyInstaller exception for bundled programs | builds `EventLens.exe`; not shipped itself |
| `rawpy` 0.28 (wrapper) and **LibRaw** (`raw_r.dll`) | MIT; LibRaw LGPL-2.1 (the GPL2/GPL3 demosaic packs are **not** included in the wheel) | full RAW development. The DLL stays a separate file in the one-folder build so it can be replaced; keep `LICENSE.LibRaw` with each release and offer LibRaw's source |
| `pystray` 0.19 | LGPL-3.0 | notification-area icon, separate files in the one-folder build; ship the licence text |
| `keyring` 25, `pywin32-ctypes`, `jaraco.*`, `six`, `altgraph`, `pefile` | MIT / BSD-3-Clause | Windows Credential Manager access and build support |
| Inno Setup 6.7.3 (installer builder, installed 2026-12-18 with the owner's go-ahead) | Inno Setup licence (free for commercial use) | would compile `installer.iss`; confirm before installing |

No code was copied from any of them. `pillow-heif` is still not used (GPL wheel).

## Phase 22.7 (2026-12-18): PDFs, Devanagari text, fonts

| What | Licence | Use and conditions |
|---|---|---|
| `reportlab` 4.2.5 (backend runtime) | BSD-3-Clause | builds a quotation, contract or invoice as a PDF (`app/crm/pdf.py`); embeds Noto Sans |
| `chardet` 7.7.0 (reportlab's own dependency) | 0BSD (the older 5.x line was LGPL-2.1; `pyproject.toml` requires `chardet>=7`) | installed with reportlab; not imported by EventLens code |
| `uharfbuzz` 0.57 (backend runtime) | Apache-2.0 (its wheel bundles HarfBuzz, MIT) | shapes Devanagari so conjuncts and vowel signs are joined correctly (`app/typeset.py`) in watermarks and PDFs |
| `fonttools` 4.69 (backend runtime) | MIT | reads glyph outlines to draw shaped text as a picture |
| **Noto Sans** and **Noto Sans Devanagari** (Regular, Bold; `backend/app/fonts/`, from the Noto project) | SIL OFL 1.1 (`backend/app/fonts/OFL.txt`) | the PDF text font (Latin and ₹) and the Devanagari face. Bundling and redistribution are allowed; the fonts are not sold on their own |
| `@fontsource-variable/noto-sans-devanagari` (portal runtime) | SIL OFL 1.1 | self-hosted Devanagari face for the guest galleries and the portal (D12) |

No code was copied from any of them. Pillow 13 has no complex-text shaping (no `raqm`), which is why `uharfbuzz` is used.


## Phase 23 production readiness (2026-12-18): audit and new components

| What | Licence | Use and conditions |
|---|---|---|
| **psycopg** and **psycopg-binary** 3.x (backend runtime, already used since Phase 1) | **LGPL-3.0** | the only LGPL package in the backend's runtime dependencies. Used **unmodified**, as an installed dependency (replaceable by `pip install`), never copied into the code. Ship the licence text with the images. Not previously listed here |
| `caddy:2-alpine` image (web server) | Apache-2.0 | the web container; not modified |
| `pgvector/pgvector:pg17` image | PostgreSQL licence (pgvector) | database and backup containers |
| `clamav/clamav` image | GPL-2.0 | a **separate container** we talk to over the network (INSTREAM); no ClamAV code is linked or copied |
| `python:3.12-slim`, `node` images, `tini`, `boto3` (backup image) | PSF / MIT / Apache-2.0 | base images and the off-site upload tool |
| axe-core 4.14 (developer tool, run in a browser during the accessibility pass; not shipped) | MPL-2.0 | scratch tool only |

Audit results on 2026-12-18: `pnpm audit --prod` (portal) found no known vulnerabilities; `pip-audit` (backend) found no known vulnerabilities. Portal production
dependencies: MIT (35), ISC (8), OFL-1.1 (6, fonts). Backend: MIT, BSD, Apache-2.0, MPL, PSF and the single LGPL-3.0 package above. Repeat both audits on the day of a real release.
