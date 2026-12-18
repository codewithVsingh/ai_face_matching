/** The Razorpay payment window (22.4). Card and bank details are typed into Razorpay's own window;
 * the portal only gets back ids and a signature, which the server checks. */

export type WindowResult = { payment_ref: string; signature: string }

type Options = {
  key: string
  order_id?: string
  subscription_id?: string
  name: string
  description?: string
  prefill?: { name?: string; email?: string; contact?: string }
  handler: (r: { razorpay_payment_id: string; razorpay_signature: string }) => void
  modal?: { ondismiss?: () => void }
}
type RazorpayWindow = Window & { Razorpay?: new (o: Options) => { open: () => void } }

const SCRIPT = 'https://checkout.razorpay.com/v1/checkout.js'

function load(): Promise<void> {
  if ((window as RazorpayWindow).Razorpay) return Promise.resolve()
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = SCRIPT
    script.onload = () => resolve()
    script.onerror = () => {
      script.remove()
      reject(new Error('The payment window could not be loaded. Check your connection and try again.'))
    }
    document.head.appendChild(script)
  })
}

/** Resolves with what to check, or null when the person closed the window without paying. */
export async function openRazorpay(options: Omit<Options, 'handler' | 'modal'>): Promise<WindowResult | null> {
  await load()
  const Razorpay = (window as RazorpayWindow).Razorpay
  if (!Razorpay) throw new Error('The payment window could not be loaded.')
  return new Promise((resolve) => {
    new Razorpay({
      ...options,
      handler: (r) => resolve({ payment_ref: r.razorpay_payment_id, signature: r.razorpay_signature }),
      modal: { ondismiss: () => resolve(null) },
    }).open()
  })
}
