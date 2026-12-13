"""The consent notice shown to guests before a selfie search.

A consent record stores the *version* of this text, so the evidence says exactly what the guest was
shown. Change the text => change NOTICE_VERSION (old consents stay valid evidence of the old text,
and guests are asked again).

DRAFT: this wording is a starting point for a learning/portfolio build. Before any commercial
launch it needs legal review for the jurisdictions served (India DPDP Act, GDPR, ...).
"""

from __future__ import annotations

PURPOSE_SELFIE_SEARCH = "selfie_search"
NOTICE_VERSION = "2026-12-v1"

NOTICE_TEXT = (
    "Find my photos uses face matching. If you continue, your selfie is turned into a numeric "
    "face template in memory and compared with the faces found in THIS event's photos only. "
    "Your selfie and its template are discarded as soon as the search finishes; we do not store "
    "them. We keep only the list of photos that matched, so you can come back to them, until "
    "your session ends or you withdraw consent. You can withdraw consent at any time; this "
    "deletes that list and stops further face searches for you. Matching only sorts photos "
    "you are already allowed to see; it never unlocks other photos. If you prefer, you can "
    "browse the whole gallery without face matching."
)


def notice() -> dict[str, str]:
    return {"version": NOTICE_VERSION, "purpose": PURPOSE_SELFIE_SEARCH, "text": NOTICE_TEXT}
