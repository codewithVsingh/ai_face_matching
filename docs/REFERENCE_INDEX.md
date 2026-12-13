# Reference index: where to look when building a feature

Reference repos are shallow clones in `D:\qa_learning\Event_Photo_Platform\reference_repos\` (outside this repo). Pinned commits are in `reference_repos\REFERENCE_PINS.txt`. Re-create with `scripts\clone_reference_repos.ps1`.

## License rule (read before copying anything)

| Repo | License | What you may do |
|---|---|---|
| librephotos, deepface, CompreFace, opencv_zoo, tusd, pgvector | MIT / Apache-2.0 / PostgreSQL | Copy or adapt code **with attribution**; log it in `docs/THIRD_PARTY_NOTICES.md` |
| immich, photoprism, photoview, ente | **AGPL-3.0** | **Read for design and logic only; reimplement in our own words and structure. Never paste code.** |
| insightface | MIT code, weights **non-commercial** | Benchmark/study only; never ship weights |

Model weights have their own licenses; a permissive code license does not cover them (DeepFace, CompreFace).

## Feature → where to read

| Our feature | Repo | Path (relative to the repo) | What to take |
|---|---|---|---|
| YuNet face detector wrapper | opencv_zoo (Apache/MIT) | `models/face_detection_yunet/yunet.py`, `demo.py` | Input size, score/NMS thresholds, landmark layout (copyable) |
| SFace embedder + match threshold | opencv_zoo | `models/face_recognition_sface/sface.py`, `demo.py` | `FaceRecognizerSF` align → feature, cosine/L2 thresholds (copyable) |
| Model files (LFS, **not** in the clone) | opencv_zoo | `models/face_detection_yunet/*.onnx`, `models/face_recognition_sface/*.onnx` | Fetch via `scripts/download_models.py` (Phase 1). Note a newer `face_detection_yunet_2026may.onnx` exists besides `2023mar`; evaluate both |
| Embedding cache + vectorised distance | deepface (MIT) | `deepface/modules/recognition.py` (`find`, `__find_bulk_embeddings`), `representation.py`, `verification.py` | Distance functions, representation storage ideas. Do not expose its directory search to guests |
| Face grouping / clustering, rejected matches | librephotos (MIT) | `apps/backend/api/faces/cluster_manager.py`, `clustering_gate.py`, `photo_faces.py`, `deduplicate_faces.py` | HDBSCAN-style clustering flow, min face size, dedupe (copyable; adapt to event scope) |
| Face scan job + settings | librephotos | `apps/backend/api/management/commands/`, migrations `0196_user_min_face_size.py`, `0164_photo_faces_scanned_at.py` | Scan bookkeeping, min-size thresholds |
| Embedding-service split, API shape | CompreFace (Apache) | `embedding-calculator/src`, `java/` | Separate "calculator" service boundary (weights not cleared) |
| ML worker / model cache / facial recognition service | immich (**AGPL**) | `machine-learning/immich_ml/models/facial_recognition`, `cache.py`, `base.py` | Design only: model lifecycle, lazy load, batching |
| Job queue, library scan, person service | immich (**AGPL**) | `server/src/services/{job,library,person,asset-media}.service.ts` | Design only: job types, retries, concurrency |
| Face search SQL with pgvector | immich (**AGPL**) | `server/src/queries/search.repository.sql`, `person.repository.sql`, `server/src/repositories/search.repository.ts` | Design only: filter + distance query shape, index choice |
| Model provenance, cross-model comparison refusal | photoprism (**AGPL**) | `internal/ai/face/README.md`, `embedder.go`, `cluster_split.go`, `calibrate_test.go` | Design only: store detector/embedder version with every embedding, never compare across models |
| Resumable uploads + auth hooks | tusd (MIT) | `examples/hooks/http`, `docs/_advanced-topics`, `cmd/tusd` | HTTP hook payloads for pre-create / post-finish (copyable) |
| pgvector usage, HNSW/IVFFlat, filtering caveats | pgvector | `README.md`, `sql/`, `test/` | Operators (`<=>` cosine), index params, filtered-search recall warnings |
| Gallery UI, virtualized grid, filesystem scan UX | photoview (**AGPL**) | `ui/src/components`, `ui/src/Pages`, `api` | Design only |
| Web gallery, timeline, timeline virtualization | immich (**AGPL**) | `web/` | Design only |
| Privacy-first key handling, client-side ML | ente (**AGPL**) | `architecture/`, `web/`, `mobile/` | Design only: on-device ML option for later |
| Accuracy benchmark baseline | insightface (**non-commercial weights**) | `recognition/`, `python-package/` | Local comparison only in `scripts/eval_faces.py`; never in the app |

## How to use this during development

1. Before building a feature, find its row, open the listed path, and read the logic.
2. MIT/Apache source: copy or adapt, then add a row to `docs/THIRD_PARTY_NOTICES.md` (our file, source repo, path, commit from `REFERENCE_PINS.txt`, license).
3. AGPL source: write the logic ourselves from the idea. Do not copy code, comments or SQL verbatim.
4. Never trust a reference repo's default thresholds. Re-tune on our own consented evaluation set.
