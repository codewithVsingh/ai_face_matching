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
