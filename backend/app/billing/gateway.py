"""Payment gateways. The platform never sees a card: checkout is the gateway's own window, and only ids
and amounts come back, signed.

* `none`      online payment is not switched on; checkout answers 503 and the portal says so.
* `fake`      a SIMULATED gateway for development and tests. No money moves. Refused unless
              AFM_ENV is dev or test, and labelled "SIMULATED" everywhere it is shown.
* `razorpay`  written to Razorpay's documented Orders, Plans, Subscriptions and Refunds APIs, checkout
              signatures and webhooks. NOT yet verified against Razorpay itself: that needs test keys.

The same classes serve the platform (keys from the environment) and each studio's own account (keys
stored encrypted, for its clients' invoices).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.config import get_settings

SIMULATED_ENVS = ("dev", "test")


class GatewayError(Exception):
    """A call to the gateway did not succeed. `code` is stable; the message is safe to show.
    `gateway_unavailable` means the outcome is unknown (no answer); `gateway_refused` means no."""

    def __init__(self, code: str, message: str, status: int = 502) -> None:
        super().__init__(code)
        self.code, self.message, self.status = code, message, status


def _unavailable() -> GatewayError:
    return GatewayError("gateway_unavailable", "The payment service did not answer. Try again shortly.")


@dataclass(frozen=True)
class Order:
    ref: str  # the gateway's id for this order or subscription
    checkout: dict  # what the portal needs to continue (kind + a few public values)


@dataclass(frozen=True)
class PaymentInfo:
    status: str  # "captured" means the money is taken
    amount_paise: int
    order_ref: str | None


@dataclass(frozen=True)
class Refund:
    ref: str
    state: str  # pending | processed | failed


@dataclass(frozen=True)
class WebhookEvent:
    event_id: str
    kind: str  # "payment.captured", "subscription.charged", "refund.processed", ... (others ignored)
    order_ref: str | None
    payment_ref: str | None
    amount_paise: int | None
    subscription_ref: str | None = None
    refund_ref: str | None = None


class Gateway(Protocol):
    name: str
    key_id: str

    def create_order(self, *, amount_paise: int, receipt: str, currency: str = "INR") -> Order: ...

    def create_plan(self, *, period: str, every: int, amount_paise: int, name: str) -> str: ...

    def create_subscription(
        self, *, plan_ref: str, total_count: int, start_at: datetime | None = None, notes: dict | None = None
    ) -> Order: ...

    def cancel_subscription(self, ref: str) -> None: ...

    def fetch_payment(self, ref: str) -> PaymentInfo: ...

    def refund(self, *, payment_ref: str, amount_paise: int, key: str) -> Refund: ...

    def verify_checkout(
        self, *, payment_ref: str, signature: str, order_ref: str | None = None,
        subscription_ref: str | None = None,
    ) -> bool: ...

    def verify_webhook(self, body: bytes, signature: str | None) -> bool: ...

    def parse_webhook(self, body: bytes, headers: dict[str, str]) -> WebhookEvent | None: ...


def _sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _checkout_text(payment_ref: str, order_ref: str | None, subscription_ref: str | None) -> bytes:
    # the order's id comes first for an order, the payment's first for a subscription (Razorpay's rule)
    text = f"{order_ref}|{payment_ref}" if order_ref else f"{payment_ref}|{subscription_ref}"
    return text.encode()


class FakeGateway:
    """Simulated. Its 'webhooks' are signed with a development secret by `simulate_body`."""

    name = "fake"

    def __init__(self, secret: str, key_id: str = "sim_key") -> None:
        self.secret, self.key_id = secret, key_id

    def create_order(self, *, amount_paise: int, receipt: str, currency: str = "INR") -> Order:
        ref = "sim_order_" + secrets.token_hex(8)
        return Order(ref=ref, checkout={"kind": "simulated", "order_ref": ref})

    def create_plan(self, *, period: str, every: int, amount_paise: int, name: str) -> str:
        return "sim_plan_" + secrets.token_hex(8)

    def create_subscription(
        self, *, plan_ref: str, total_count: int, start_at: datetime | None = None, notes: dict | None = None
    ) -> Order:
        ref = "sim_sub_" + secrets.token_hex(8)
        return Order(ref=ref, checkout={"kind": "simulated", "subscription_ref": ref})

    def cancel_subscription(self, ref: str) -> None:
        return None

    def fetch_payment(self, ref: str) -> PaymentInfo:  # the simulation reports through webhooks only
        raise _unavailable()

    def refund(self, *, payment_ref: str, amount_paise: int, key: str) -> Refund:
        return Refund(ref="sim_rfnd_" + key, state="processed")

    def verify_checkout(
        self, *, payment_ref: str, signature: str, order_ref: str | None = None,
        subscription_ref: str | None = None,
    ) -> bool:
        return hmac.compare_digest(
            _sign(self.secret, _checkout_text(payment_ref, order_ref, subscription_ref)), signature or ""
        )

    def verify_webhook(self, body: bytes, signature: str | None) -> bool:
        return bool(signature) and hmac.compare_digest(_sign(self.secret, body), signature or "")

    def parse_webhook(self, body: bytes, headers: dict[str, str]) -> WebhookEvent | None:
        try:
            d = json.loads(body)
            return WebhookEvent(
                event_id=str(d["id"]),
                kind=str(d["kind"]),
                order_ref=d.get("order_ref"),
                payment_ref=d.get("payment_ref"),
                amount_paise=int(d["amount_paise"]) if d.get("amount_paise") is not None else None,
                subscription_ref=d.get("subscription_ref"),
                refund_ref=d.get("refund_ref"),
            )
        except (ValueError, KeyError, TypeError):
            return None

    def simulate_body(
        self, kind: str, order_ref: str | None, amount_paise: int, *, subscription_ref: str | None = None,
        payment_ref: str | None = None, refund_ref: str | None = None,
    ) -> tuple[bytes, str]:
        """A signed webhook body for the simulated checkout page (same path as a real one)."""
        body = json.dumps(
            {
                "id": "sim_evt_" + secrets.token_hex(8),
                "kind": kind,
                "order_ref": order_ref,
                "payment_ref": payment_ref or "sim_pay_" + secrets.token_hex(8),
                "amount_paise": amount_paise,
                "subscription_ref": subscription_ref,
                "refund_ref": refund_ref,
            }
        ).encode()
        return body, _sign(self.secret, body)


class RazorpayGateway:
    """Razorpay: HMAC-SHA256 signatures, header `X-Razorpay-Signature`; the webhook event id is the
    `X-Razorpay-Event-Id` header."""

    name = "razorpay"
    API = "https://api.razorpay.com/v1"

    def __init__(self, key_id: str, key_secret: str, webhook_secret: str) -> None:
        self.key_id, self.key_secret, self.webhook_secret = key_id, key_secret, webhook_secret

    def _call(self, method: str, path: str, *, json_body: dict | None = None, headers: dict | None = None) -> dict:
        import httpx  # imported here so nothing touches the network module unless used

        try:
            with httpx.Client(timeout=15) as client:
                r = client.request(
                    method, self.API + path, auth=(self.key_id, self.key_secret), json=json_body, headers=headers
                )
        except httpx.HTTPError:
            raise _unavailable() from None
        if r.status_code in (401, 403):
            raise GatewayError("gateway_keys", "The payment service did not accept the account keys.")
        if r.status_code == 429 or r.status_code >= 500:
            raise _unavailable()
        if r.status_code >= 400:
            raise GatewayError("gateway_refused", "The payment service refused this request.", 409)
        try:
            return r.json()
        except ValueError:
            raise _unavailable() from None

    def _id(self, data: dict) -> str:
        ref = data.get("id")
        if not isinstance(ref, str) or not ref:
            raise _unavailable()
        return ref

    def create_order(self, *, amount_paise: int, receipt: str, currency: str = "INR") -> Order:
        ref = self._id(self._call(
            "POST", "/orders", json_body={"amount": amount_paise, "currency": currency, "receipt": receipt[:40]}
        ))
        return Order(ref=ref, checkout={"kind": "razorpay", "order_ref": ref, "key_id": self.key_id})

    def create_plan(self, *, period: str, every: int, amount_paise: int, name: str) -> str:
        return self._id(self._call(
            "POST", "/plans",
            json_body={"period": period, "interval": every,
                       "item": {"name": name[:80], "amount": amount_paise, "currency": "INR"}},
        ))

    def create_subscription(
        self, *, plan_ref: str, total_count: int, start_at: datetime | None = None, notes: dict | None = None
    ) -> Order:
        body: dict = {"plan_id": plan_ref, "total_count": total_count, "quantity": 1}
        if start_at is not None:
            body["start_at"] = int(start_at.timestamp())
        if notes:
            body["notes"] = notes
        ref = self._id(self._call("POST", "/subscriptions", json_body=body))
        return Order(ref=ref, checkout={"kind": "razorpay", "subscription_ref": ref, "key_id": self.key_id})

    def cancel_subscription(self, ref: str) -> None:
        self._call("POST", f"/subscriptions/{ref}/cancel", json_body={"cancel_at_cycle_end": False})

    def fetch_payment(self, ref: str) -> PaymentInfo:
        if not ref.replace("_", "").isalnum():  # it goes into the address
            raise GatewayError("gateway_refused", "That payment is not known.", 409)
        d = self._call("GET", f"/payments/{ref}")
        try:
            return PaymentInfo(status=str(d["status"]), amount_paise=int(d["amount"]), order_ref=d.get("order_id"))
        except (KeyError, ValueError, TypeError):
            raise _unavailable() from None

    def refund(self, *, payment_ref: str, amount_paise: int, key: str) -> Refund:
        d = self._call(
            "POST", f"/payments/{payment_ref}/refund", json_body={"amount": amount_paise, "speed": "normal"},
            headers={"X-Refund-Idempotency": key},
        )
        state = str(d.get("status") or "pending")
        return Refund(ref=self._id(d), state=state if state in ("pending", "processed", "failed") else "pending")

    def verify_checkout(
        self, *, payment_ref: str, signature: str, order_ref: str | None = None,
        subscription_ref: str | None = None,
    ) -> bool:
        if not self.key_secret or not signature:
            return False
        expected = _sign(self.key_secret, _checkout_text(payment_ref, order_ref, subscription_ref))
        return hmac.compare_digest(expected, signature)

    def verify_webhook(self, body: bytes, signature: str | None) -> bool:
        if not self.webhook_secret or not signature:
            return False
        return hmac.compare_digest(_sign(self.webhook_secret, body), signature)

    def parse_webhook(self, body: bytes, headers: dict[str, str]) -> WebhookEvent | None:
        try:
            d = json.loads(body)
            kind = str(d["event"])
            payload = d.get("payload") or {}
            pay = (payload.get("payment") or {}).get("entity") or {}
            sub = (payload.get("subscription") or {}).get("entity") or {}
            ref = (payload.get("refund") or {}).get("entity") or {}
            event_id = headers.get("x-razorpay-event-id") or ""
            if not event_id:
                return None
            source = ref if kind.startswith("refund.") else pay
            return WebhookEvent(
                event_id=event_id,
                kind=kind,
                order_ref=pay.get("order_id"),
                payment_ref=ref.get("payment_id") or pay.get("id"),
                amount_paise=int(source["amount"]) if source.get("amount") is not None else None,
                subscription_ref=sub.get("id"),
                refund_ref=ref.get("id"),
            )
        except (ValueError, KeyError, TypeError, AttributeError):
            return None


def provider_name() -> str:
    return get_settings().billing_provider


def get_gateway(name: str | None = None) -> Gateway | None:
    """The configured platform gateway, or None when online payment is not switched on. `fake` is
    refused in a production environment, and a half-configured `razorpay` counts as not configured."""
    s = get_settings()
    name = name or s.billing_provider
    if name == "fake":
        if s.env not in SIMULATED_ENVS:
            return None
        return FakeGateway(s.fake_gateway_secret)
    if name == "razorpay":
        if not (s.razorpay_key_id and s.razorpay_key_secret and s.razorpay_webhook_secret):
            return None
        return RazorpayGateway(s.razorpay_key_id, s.razorpay_key_secret, s.razorpay_webhook_secret)
    return None
