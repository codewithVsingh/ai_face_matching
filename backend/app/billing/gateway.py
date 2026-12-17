"""Payment gateways. The platform never sees a card: checkout is hosted by the gateway, and only ids and
amounts come back in a signed webhook.

* `none`      online payment is not switched on; checkout answers 503 and the portal says so.
* `fake`      a SIMULATED gateway for development and tests. No money moves. Refused unless
              AFM_ENV is dev or test, and labelled "SIMULATED" everywhere it is shown.
* `razorpay`  written to Razorpay's documented Orders API and webhook signature scheme. It has NEVER
              been called: live payment is NOT RUN until the owner authorises a test setup.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from typing import Protocol

from app.config import get_settings

SIMULATED_ENVS = ("dev", "test")


class GatewayError(Exception):
    """A checkout could not be started. `code` is stable; the message is safe to show."""

    def __init__(self, code: str, message: str, status: int = 502) -> None:
        super().__init__(code)
        self.code, self.message, self.status = code, message, status


@dataclass(frozen=True)
class Order:
    ref: str  # the gateway's id for this order
    checkout: dict  # what the portal needs to continue (kind + a few public values)


@dataclass(frozen=True)
class WebhookEvent:
    event_id: str
    kind: str  # "payment.captured" | "payment.failed" | other (ignored)
    order_ref: str | None
    payment_ref: str | None
    amount_paise: int | None


class Gateway(Protocol):
    name: str

    def create_order(self, *, amount_paise: int, receipt: str, currency: str = "INR") -> Order: ...

    def verify_webhook(self, body: bytes, signature: str | None) -> bool: ...

    def parse_webhook(self, body: bytes, headers: dict[str, str]) -> WebhookEvent | None: ...


def _sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class FakeGateway:
    """Simulated. Its 'webhooks' are signed with a development secret by `simulate_body`."""

    name = "fake"

    def __init__(self, secret: str) -> None:
        self.secret = secret

    def create_order(self, *, amount_paise: int, receipt: str, currency: str = "INR") -> Order:
        ref = "sim_order_" + secrets.token_hex(8)
        return Order(ref=ref, checkout={"kind": "simulated", "order_ref": ref})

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
            )
        except (ValueError, KeyError, TypeError):
            return None

    def simulate_body(self, kind: str, order_ref: str, amount_paise: int) -> tuple[bytes, str]:
        """A signed webhook body for the simulated checkout page (same path as a real one)."""
        body = json.dumps(
            {
                "id": "sim_evt_" + secrets.token_hex(8),
                "kind": kind,
                "order_ref": order_ref,
                "payment_ref": "sim_pay_" + secrets.token_hex(8),
                "amount_paise": amount_paise,
            }
        ).encode()
        return body, _sign(self.secret, body)


class RazorpayGateway:
    """Razorpay Orders API + webhook signature (HMAC-SHA256 of the raw body with the webhook secret,
    header `X-Razorpay-Signature`; the event id is the `X-Razorpay-Event-Id` header). Never called in
    tests. The live checkout widget is NOT integrated in this version: the portal shows that."""

    name = "razorpay"
    API = "https://api.razorpay.com/v1/orders"

    def __init__(self, key_id: str, key_secret: str, webhook_secret: str) -> None:
        self.key_id, self.key_secret, self.webhook_secret = key_id, key_secret, webhook_secret

    def create_order(self, *, amount_paise: int, receipt: str, currency: str = "INR") -> Order:
        import httpx  # imported here so nothing touches the network module unless used

        try:
            with httpx.Client(timeout=15) as client:
                r = client.post(
                    self.API,
                    auth=(self.key_id, self.key_secret),
                    json={"amount": amount_paise, "currency": currency, "receipt": receipt[:40]},
                )
            r.raise_for_status()
            ref = r.json()["id"]
        except (httpx.HTTPError, KeyError, ValueError):
            raise GatewayError(
                "gateway_unavailable", "The payment service did not answer. Try again shortly."
            ) from None
        return Order(ref=ref, checkout={"kind": "razorpay", "order_ref": ref, "key_id": self.key_id})

    def verify_webhook(self, body: bytes, signature: str | None) -> bool:
        if not self.webhook_secret or not signature:
            return False
        return hmac.compare_digest(_sign(self.webhook_secret, body), signature)

    def parse_webhook(self, body: bytes, headers: dict[str, str]) -> WebhookEvent | None:
        try:
            d = json.loads(body)
            ev = str(d["event"])
            pay = d.get("payload", {}).get("payment", {}).get("entity", {})
            event_id = headers.get("x-razorpay-event-id") or ""
            if not event_id:
                return None
            kind = {"payment.captured": "payment.captured", "payment.failed": "payment.failed"}.get(
                ev, ev
            )
            return WebhookEvent(
                event_id=event_id,
                kind=kind,
                order_ref=pay.get("order_id"),
                payment_ref=pay.get("id"),
                amount_paise=int(pay["amount"]) if pay.get("amount") is not None else None,
            )
        except (ValueError, KeyError, TypeError, AttributeError):
            return None


def provider_name() -> str:
    return get_settings().billing_provider


def get_gateway(name: str | None = None) -> Gateway | None:
    """The configured gateway, or None when online payment is not switched on. `fake` is refused in
    a production environment, and a half-configured `razorpay` counts as not configured."""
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
