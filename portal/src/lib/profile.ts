/** Choices shared by the onboarding steps and the brand page. Values match what the server accepts. */
export const BUSINESS_TYPES = [
  { value: 'individual', label: 'Individual photographer' },
  { value: 'studio', label: 'Photography studio' },
  { value: 'event_organizer', label: 'Event organiser' },
  { value: 'agency', label: 'Agency' },
  { value: 'other', label: 'Other' },
]

export const INTERESTS = [
  { value: 'weddings', label: 'Weddings' },
  { value: 'portraits', label: 'Portraits' },
  { value: 'events', label: 'Events' },
  { value: 'corporate', label: 'Corporate' },
  { value: 'family', label: 'Family' },
  { value: 'newborn', label: 'Newborn' },
  { value: 'sports', label: 'Sports' },
  { value: 'fashion', label: 'Fashion' },
  { value: 'travel', label: 'Travel' },
  { value: 'product', label: 'Product' },
]

/** Tools the person cares about. Only a preference: it does not switch anything on or off. */
export const MODULES = [
  { value: 'photo_drive', label: 'Photo storage and sharing' },
  { value: 'ai_delivery', label: 'Delivery by face matching' },
  { value: 'qr_studio', label: 'QR codes' },
  { value: 'galleries', label: 'Client galleries' },
  { value: 'proofing', label: 'Proofing and selection' },
  { value: 'invitations', label: 'Digital invitations' },
  { value: 'analytics', label: 'Analytics' },
  { value: 'crm', label: 'Client management' },
  { value: 'portfolio', label: 'Portfolio website' },
]

export const SOCIALS = [
  { key: 'instagram', label: 'Instagram' },
  { key: 'facebook', label: 'Facebook' },
  { key: 'youtube', label: 'YouTube' },
  { key: 'x', label: 'X' },
  { key: 'linkedin', label: 'LinkedIn' },
  { key: 'tiktok', label: 'TikTok' },
  { key: 'pinterest', label: 'Pinterest' },
]

export const ACCOUNT_TYPES = [
  { value: 'photographer', label: 'Individual photographer', hint: 'You shoot and deliver your own work.' },
  { value: 'studio', label: 'Photography studio', hint: 'A business with a team of photographers.' },
  { value: 'organizer', label: 'Event organiser', hint: 'You organise events and work with photographers.' },
] as const
