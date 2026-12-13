/** Fit (w, h) inside a max-side box, never upscaling. Pure, so it is unit-tested. */
export function fitWithin(w: number, h: number, maxSide: number): { width: number; height: number } {
  const scale = Math.min(1, maxSide / Math.max(w, h))
  return { width: Math.max(1, Math.round(w * scale)), height: Math.max(1, Math.round(h * scale)) }
}

/**
 * Re-encode a picked or captured image as a JPEG of at most `maxSide` pixels.
 * Why: smaller upload, EXIF orientation baked in, and all metadata (GPS, device) is dropped,
 * because the canvas only carries pixels.
 */
export async function toSelfieJpeg(source: Blob, maxSide = 1280, quality = 0.9): Promise<Blob> {
  const bitmap = await createImageBitmap(source, { imageOrientation: 'from-image' })
  try {
    const { width, height } = fitWithin(bitmap.width, bitmap.height, maxSide)
    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('canvas unavailable')
    ctx.drawImage(bitmap, 0, 0, width, height)
    return await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('encode failed'))), 'image/jpeg', quality),
    )
  } finally {
    bitmap.close()
  }
}

/** What to tell the guest for each reason the server can give for refusing a selfie. */
export function selfieAdvice(reason: string | undefined, fallback: string): string {
  switch (reason) {
    case 'no_face':
      return 'We couldn’t find a face. Face the light, take off sunglasses or a mask, and fill the frame with your face.'
    case 'multiple_faces':
      return 'There is more than one face in the photo. Please use a photo of just you.'
    case 'low_quality':
      return `${fallback} Try a sharper, well-lit photo where you look at the camera.`
    case 'bad_image':
      return 'That file could not be read as a photo. Try a JPEG or PNG.'
    default:
      return fallback
  }
}
