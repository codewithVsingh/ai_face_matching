/** The share kit: message text and the links that open WhatsApp or the mail app. Nothing is sent to us. */

export function defaultMessage(eventName: string, url: string): string {
  return `Your photos from ${eventName} are here. Open this link on your phone: ${url}`
}

export const whatsappLink = (message: string) => `https://wa.me/?text=${encodeURIComponent(message)}`

export function mailtoLink(eventName: string, message: string, subject = `Photos from ${eventName}`): string {
  return `mailto:?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(message)}`
}

/** File names that are safe on every system and do not repeat the secret. */
export function fileStem(eventName: string): string {
  const s = eventName
    .normalize('NFKD')
    .replace(/[^\w\s-]/g, '')
    .trim()
    .replace(/\s+/g, '-')
    .toLowerCase()
  return s.slice(0, 40) || 'event'
}
