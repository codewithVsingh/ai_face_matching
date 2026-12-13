# models/

Model binaries are not committed (`*.onnx` is gitignored). Fetch and verify them with:

```powershell
cd backend
.\.venv\Scripts\afm models download      # YuNet 2026may + SFace 2021dec (add --all for YuNet 2023mar)
.\.venv\Scripts\afm models verify
```

Downloads come from a pinned opencv_zoo commit and are rejected unless the SHA-256 matches the value in `backend/app/faces/registry.py` (also listed in `docs/THIRD_PARTY_NOTICES.md`).

Files:
- `face_detection_yunet_2026may.onnx` — YuNet detector (MIT), default
- `face_detection_yunet_2023mar.onnx` — older YuNet, optional
- `face_recognition_sface_2021dec.onnx` — SFace embedder, 128-d (Apache-2.0)
