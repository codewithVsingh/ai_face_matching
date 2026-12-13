# Third-party code and model notices

Every snippet, algorithm port or asset copied from another project is logged here **before it is committed**.

**License rule**
- MIT / Apache-2.0 / BSD sources (LibrePhotos, DeepFace, CompreFace, opencv_zoo, tusd, pgvector): may be copied with attribution.
- AGPL-3.0 sources (Immich, PhotoPrism, Ente, Photoview): read for ideas, **reimplement; do not paste code**.
- InsightFace: code MIT, but downloadable pretrained weights are non-commercial. Benchmark only; never bundled or shipped.

## Copied code / ported logic

| Date | Our file | Source repo | Source path | Commit | License | Notes |
|---|---|---|---|---|---|---|
| _none yet_ | | | | | | |

## Models

| Model | Source | Version / commit | SHA-256 | License | Used for |
|---|---|---|---|---|---|
| YuNet (face detection) | opencv/opencv_zoo `models/face_detection_yunet` | _pin in Phase 1_ | _pin_ | MIT | Face detection |
| SFace (face recognition) | opencv/opencv_zoo `models/face_recognition_sface` | _pin in Phase 1_ | _pin_ | Apache-2.0 | 128-d face embedding |

Training-data provenance of both models has not been audited. This is required before any commercial launch.
