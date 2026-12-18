"""Addresses and numbers that must not be written to again: they bounced, complained or said stop."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.messaging import addresses
from app.models import MessageSuppression

# these mean the message cannot arrive, so even account and billing messages stop
UNDELIVERABLE = ("bounced", "invalid")


def reason_for(db: Session, channel: str, address: str) -> str | None:
    return db.scalar(
        select(MessageSuppression.reason).where(
            MessageSuppression.channel == channel,
            MessageSuppression.address_hash == addresses.digest(channel, address),
        )
    )


def blocks(db: Session, channel: str, address: str, kind: str) -> bool:
    reason = reason_for(db, channel, address)
    if reason is None:
        return False
    # a complaint or "stop" never cuts a person off from their own account
    return reason in UNDELIVERABLE or not kind.startswith(("account.", "billing."))


def add(db: Session, channel: str, address: str, reason: str) -> None:
    """Remember it. The caller commits."""
    digest = addresses.digest(channel, address)
    row = db.scalar(
        select(MessageSuppression).where(
            MessageSuppression.channel == channel, MessageSuppression.address_hash == digest
        )
    )
    if row is None:
        db.add(
            MessageSuppression(
                channel=channel, address_hash=digest,
                hint=addresses.mask(channel, address), reason=reason,
            )
        )
        db.flush()
    elif row.reason not in UNDELIVERABLE:
        row.reason = reason


def remove(db: Session, channel: str, address: str) -> int:
    return db.execute(
        delete(MessageSuppression).where(
            MessageSuppression.channel == channel,
            MessageSuppression.address_hash == addresses.digest(channel, address),
        )
    ).rowcount
