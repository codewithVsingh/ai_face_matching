"""The wording of every e-mail the platform sends (Phase 14). Fixed templates: the only text that
comes from a person is a name that they chose (workspace, event, display name), and it only ever
appears inside the plain text body, never in a header."""

from __future__ import annotations

from app.mailer import absolute_url

SIGNATURE = "\n\n-- EventLens"


def invitation(workspace: str, inviter: str, role_label: str, accept_path: str, days: int):
    subject = f"{inviter} invited you to {workspace}"
    body = (
        f"{inviter} invited you to join {workspace} as {role_label}.\n\n"
        f"Open this link to accept (it works once and expires in {days} days):\n"
        f"{absolute_url(accept_path)}\n\n"
        "If you were not expecting this, you can ignore this e-mail - nothing happens "
        "unless you open the link and sign in." + SIGNATURE
    )
    return subject, body


def notification(title: str, body: str | None, link: str | None):
    lines = [title]
    if body:
        lines.append(body)
    if link:
        lines.append(f"Open it here: {absolute_url(link)}")
    lines.append(
        "You get this e-mail because of your notification settings "
        f"(Settings > Notifications): {absolute_url('/app/settings/notifications')}"
    )
    return title, "\n\n".join(lines) + SIGNATURE


def verify_email(name: str, url: str, hours: int):
    return (
        "Confirm your e-mail address",
        f"Hello {name},\n\nOpen this link to confirm this e-mail address for your EventLens account "
        f"(it works once and expires in {hours} hours):\n{url}\n\n"
        "If you did not create an EventLens account, you can ignore this e-mail." + SIGNATURE,
    )


def password_reset(url: str, minutes: int):
    return (
        "Reset your EventLens password",
        f"Someone (hopefully you) asked to reset the password of this EventLens account.\n\n"
        f"Open this link to choose a new password (it works once and expires in {minutes} "
        f"minutes):\n{url}\n\n"
        "If this was not you, ignore this e-mail: your password stays as it is." + SIGNATURE,
    )


def storage_alert(provider: str, percent: float, url: str):
    where = "local storage" if provider == "local" else provider
    return (
        f"EventLens storage is {percent:.0f}% full",
        f"The platform's {where} is {percent:.0f}% full (the storage cap or the server disk, whichever "
        f"is closer). Uploads are not blocked.\n\nSee the breakdown:\n{url}\n\n"
        "You get this because you administer the platform. At most one a day is sent." + SIGNATURE,
    )


def test_message(workspace: str):
    return (
        "Test e-mail from EventLens",
        f"This is a test message for {workspace}. If you can read it, e-mail delivery works."
        + SIGNATURE,
    )


def guest_confirm(event: str, studio: str, confirm_url: str):
    subject = f"Confirm: photo alerts for {event}"
    body = (
        f"Someone (hopefully you) asked to be told when more photos are added to {event} "
        f"by {studio}.\n\n"
        f"To turn the alerts on, open this link:\n{confirm_url}\n\n"
        "If this was not you, ignore this e-mail - nothing is sent and your address is "
        "deleted automatically within two days." + SIGNATURE
    )
    return subject, body


def guest_alert(event: str, studio: str, new_photos: int, return_url: str, unsubscribe_url: str):
    plural = "photo was" if new_photos == 1 else "photos were"
    subject = f"{new_photos} new {'photo' if new_photos == 1 else 'photos'} in {event}"
    body = (
        f"{new_photos} new {plural} added to {event} by {studio}.\n\n"
        f"Open the gallery:\n{return_url}\n\n"
        "Looking for photos of yourself? Open the gallery and search again with a selfie - "
        "your selfie is never stored, so new photos are only found when you search.\n\n"
        f"Stop these e-mails at any time (your address is then deleted):\n{unsubscribe_url}"
        + SIGNATURE
    )
    return subject, body


def rsvp_confirm(
    title: str, when: str, answer: str, guests: int, invitation_url: str, confirm_url: str,
    unsubscribe_url: str,
):
    """Sent to the address a guest typed with their RSVP. It changes nothing until they press the
    link, so a stranger who typed someone else's address only causes this one mail."""
    subject = f"Confirm your reply: {title}"
    who = "" if guests <= 0 else f" for {guests} {'person' if guests == 1 else 'people'}"
    body = (
        f"Someone (hopefully you) replied \"{answer}\"{who} to the invitation to {title} "
        f"({when}).\n\n"
        "To get a confirmation and one reminder before the event at this address, open:\n"
        f"{confirm_url}\n\n"
        f"You can see or change your reply here:\n{invitation_url}\n\n"
        "If this was not you, ignore this e-mail - nothing is sent and the address is "
        "deleted automatically within two days.\n\n"
        f"Stop e-mails and delete your address: {unsubscribe_url}" + SIGNATURE
    )
    return subject, body


def lead_confirm(
    event: str, recipient: str, sponsor: str | None, notice: str, confirm_url: str, withdraw_url: str
):
    """Sent to the address a guest typed into the 'stay in touch' card. Nothing is switched on until
    they press the link, so a stranger who typed someone else's address only causes this one mail."""
    who = f"{recipient} and {sponsor}" if sponsor else recipient
    subject = f"Confirm: stay in touch with {recipient}"
    body = (
        f"Someone (hopefully you) asked at the {event} photo gallery to be contacted by {who}.\n\n"
        f"What was agreed: {notice}\n\n"
        f"To confirm, open this link:\n{confirm_url}\n\n"
        "If this was not you, ignore this e-mail - nothing is sent and the address is deleted "
        "automatically within two days.\n\n"
        f"Withdraw and delete your details at any time: {withdraw_url}" + SIGNATURE
    )
    return subject, body


def rsvp_reminder(title: str, when: str, where: str, invitation_url: str, unsubscribe_url: str):
    subject = f"Reminder: {title}"
    lines = [f"A reminder about {title}.", f"When: {when}"]
    if where:
        lines.append(f"Where: {where}")
    body = (
        "\n".join(lines)
        + f"\n\nSee the invitation, change your reply or add it to your calendar:\n{invitation_url}"
        + f"\n\nStop these e-mails and delete your address:\n{unsubscribe_url}"
        + SIGNATURE
    )
    return subject, body
