# Media delivery audit and modern dropdowns

14 December 2026 · Local implementation · No new dependency/service or public deployment

The portal now uses custom, styled option menus throughout its shared SelectField, rather than the operating system's opened select menu. The upload action reads **Upload photos** because selecting files starts the upload immediately. Image delivery has a lighter progressive-JPEG policy; format expansion and antivirus scanning remain separate, unimplemented capabilities.

## Actual format support

The accepted content is **JPEG/JPG, PNG and WebP**, regardless of which device produced it. Both the client precheck and server magic-byte allowlist enforce this. The server does not simply trust a filename or the browser's Content-Type.

| File format | Current status |
|---|---|
| JPEG/JPG, PNG, WebP from any phone/camera/editor | Accepted, subject to size/decode validation |
| HEIC/HEIF | Not accepted; no HEIF decoder is installed |
| Apple ProRAW / DNG, Samsung RAW / DNG | Not accepted; no RAW developing pipeline is installed |
| Other camera RAW such as CR2/CR3, NEF and ARW | Not accepted |
| TIFF, BMP, GIF, AVIF, JPEG XL, video | Not in the current upload allowlist |

Apple documents HEIF capture and JPEG export/Most Compatible options in [HEIF/HEVC support](https://support.apple.com/en-us/116944); [Apple ProRAW](https://support.apple.com/en-us/119916) uses DNG. [Samsung's Expert RAW documentation](https://www.samsung.com/levant/support/mobile-devices/professional-photography-with-galaxy-expert-raw-app/) also describes RAW/DNG. A device name alone therefore does not establish that a file is supported. Existing HEIC/RAW files need an actual export/conversion to a supported image; renaming the extension is insufficient. Browser/picker conversion must not be assumed without physical-device testing.

The upload panel has a compact expandable explanation for these formats. No fake “all camera formats” claim or `image/*` acceptance was added.

## Virus and file-safety answer

**There is no integrated antivirus or malware scanner. Files are not certified virus-free.** Neither ClamAV executables nor HEIF/RAW decoder packages are installed in the inspected environment. No file was submitted to a third-party scanning service.

Current protections are narrower: authenticated event access, generated storage keys, signature allowlisting, a configured upload byte cap (default 100 MiB), full image decoding, orientation handling, a 120-million-pixel application limit, and quarantine of files the worker cannot safely decode. Guest browsing uses generated pixel-based derivatives; originals are preserved, with metadata removal for permitted guest original-quality downloads. These are not substitutes for malware scanning. Colour profiles are retained for colour accuracy, and re-encoding must not be advertised as complete sanitisation.

[OWASP's upload guidance](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html) recommends layered validation and antivirus/sandbox scanning where available. The next security implementation should use a private scanner, record pending/clean/rejected/error status, gate processing/sharing/download paths appropriately, fail closed on scan errors or unavailable scanning, and test real scanner integration. Updating signature databases, resource limits, original-download policy and operational monitoring also need design. A boolean “virus checked” flag without a running scanner would be misleading.

## New browsing-copy policy

| Copy | Maximum side | Initial JPEG quality | Quality floor | Soft byte target |
|---|---:|---:|---:|---:|
| Gallery thumbnail | 480px | 76 | 70 | 60 KiB |
| Large preview | 1920px | 82 | 72 | 400 KiB |
| Uploaded original | Original dimensions | Untouched | Not applicable | Existing upload limit |

Copies are progressive JPEGs, encoded from decoded pixels without EXIF/GPS. The colour profile is retained. Encoding lowers quality in a bounded number of steps toward the target, preserving the minimum quality and dimensions rather than promising an arbitrary tiny byte size. High-detail pictures or unusually large colour profiles can exceed the target. Existing watermark rendering uses the same policy; original-quality files stay unwatermarked.

New settings are documented in the root `.env.example`: `AFM_THUMB_QUALITY`, `AFM_PREVIEW_QUALITY`, `AFM_THUMB_TARGET_BYTES`, `AFM_PREVIEW_TARGET_BYTES`, alongside the existing pixel limits. There is no storage-model/migration change. Face processing still receives the decoded original, not the low-resolution browsing copy; this change does not validate recognition accuracy or change D1.

Processing is **automatic and asynchronous**, not synchronous inside the upload request. The worker must be running, and photographs become available after processing completes. No instant-processing SLA is asserted. Already prepared files are not silently mass-rewritten; the new policy applies when a derivative is generated again. Original file bytes are never rewritten by this optimisation.

### Measurements

[All offline measurements](evidence/compression-comparison.json) compare the previous quality-80/85 JPEG encoder with the new policy on three approved synthetic photographs. This is not a real-customer, device/network or field-performance benchmark. Encoding timings are illustrative local measurements under development load, not throughput guarantees.

| Synthetic sample | Old thumb | New thumb | Old preview | New preview |
|---|---:|---:|---:|---:|
| Celebration | 37,004 B | 32,468 B | 242,868 B | 212,708 B |
| Conference | 34,882 B | 30,821 B | 238,690 B | 210,725 B |
| Photographer | 23,450 B | 20,910 B | 186,612 B | 161,423 B |

Savings over the previous derivatives are **10.8–13.5%**. Watermarked outputs in these samples are 33,992–42,877 B for thumbnails and 251,440–284,272 B for previews, also below the soft targets. No universal percentage or fixed photo size is claimed. The existing virtual gallery, lazy image loading and preview-based viewer continue to avoid sending originals for ordinary browsing.

## Dropdown implementation

`portal/src/components/ui/SelectField.tsx` provides the visible combobox/listbox with checkmarks, hover/active states, disabled options, grouped options, scrolling and viewport-aware above/below placement. Native Popover's top layer prevents clipping inside modal dialogs. A fallback handles environments without Popover support. The underlying native select is hidden and retained only for real form/change semantics; it is not the visible menu.

Keyboard support includes arrows, Home/End, PageUp/PageDown, type-ahead, Enter/Space selection, Escape cancellation and Tab dismissal. Escape closes an open menu before affecting a parent dialog. Outside pointer interaction dismisses the menu. No UI library was installed. All consumers use the same component: upload destination/folder, gallery filter, event status, activity filter, People filter, move-photo album/folder, download quality and sharing audience/download quality.

A related queue correctness fix snapshots the album/folder destination for each file. Changing the dropdown while earlier uploads wait can no longer move those queued files into a later batch's destination. A regression test covers this scenario.

## QA and evidence

- Portal production build passes. Frontend checks include select interaction/form/disabled-state tests and the queue-destination regression. Existing download-quality tests now exercise the custom options rather than native selectOptions. See the final validation summary below.
- Backend media regression: **75/75** worker/upload/metadata-strip tests, plus **74/74** delivery/watermark/download tests. One existing Starlette/httpx deprecation warning remains. No recognition evaluation or real-photo test was run.
- [Open dropdown checks](evidence/dropdowns-qa.json): **44 menus** (11 locations × 320/390/768/1440px), visible inside the viewport and in the browser top layer, with zero axe violations. Modal menus are included.
- [Page checks](evidence/browser-qa.json): 12 routes × five widths = **60 checks**, plus 24 closed-page axe scans. No page errors, overflow or failed interaction checks. All browser fixtures are synthetic and intercept API mutations.
- Build/typecheck and backend Ruff pass; portal lint has the seven existing Fast Refresh/virtual-grid warnings.
- Initial browser harness attempts used a checkbox locator for the existing photo-selection button and an unscoped Folder locator while a modal was open. Those harness mistakes were corrected; no product defect was inferred from them. Initial unit failures exposed missing Popover fallback visibility in jsdom; the component now has the same fallback for unsupported browsers.

Actual menu captures include [upload album at 320px](evidence/dropdown-upload-album-320.png), [upload album desktop](evidence/dropdown-upload-album-1440.png), [sharing audience](evidence/dropdown-share-audience-1440.png) and [download quality inside its dialog](evidence/dropdown-download-quality-390.png). Physical Safari/Android/iPhone and native assistive-technology verification remain outstanding; an automated zero is not WCAG certification.

Reproduce with existing Playwright/axe locations through `QA_PLAYWRIGHT_MODULE` and `QA_AXE_PATH`, and `QA_OUTPUT_DIR=../docs/portal-media-and-dropdowns/evidence`. Run `portal/scripts/portal-ui-qa.mjs --dropdowns-only` against the built loopback preview on port 5175. The no-argument pass checks pages; `backend/scripts/benchmark_delivery.py` measures only synthetic assets without DB or model access.

The idle local worker and local API were restarted after verification to activate the encoding policy for future processing and watermarked delivery. There were no active processing or export jobs at the worker restart. No existing gallery was mass-reprocessed.

Final validation: **102/102 frontend tests**, **149/149 selected backend media tests**, **44 opened-dropdown checks**, **60 page/width checks**, and **zero axe violations** across 44 open-menu and 24 closed-page scans. The [validation summary](evidence/validation-summary.json) also records scope and runtime observations. HEIC/RAW and antivirus support remain explicitly unimplemented.

## Follow-on media support

Prioritise HEIC/HEIF decoding and conversion, then a separately tested RAW development pipeline. Each addition must cover actual decoder support, resource limits, orientation/colour handling, metadata-safe original delivery, file signatures, client guidance, licences and regression fixtures. The current original-download stripper supports only the current three formats; simply adding an extension would leave the rest of the pipeline inconsistent. Do not represent HEIC/RAW or antivirus scanning as implemented by this UI/compression change.
