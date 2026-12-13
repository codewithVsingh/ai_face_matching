# models/

Model binaries are not committed (`*.onnx` is gitignored). `scripts/download_models.py` (Phase 1) downloads them and verifies pinned SHA-256 values listed in `docs/THIRD_PARTY_NOTICES.md`.

Expected files:
- `face_detection_yunet_*.onnx` — YuNet detector (MIT)
- `face_recognition_sface_*.onnx` — SFace embedder, 128-d (Apache-2.0)
