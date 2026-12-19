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


def email_change_confirm(name: str, url: str, hours: int):
    return (
        "Confirm your new e-mail address",
        f"Hello {name},\n\nOpen this link to use this address for your EventLens account (it works once "
        f"and expires in {hours} hours):\n{url}\n\nYou will be signed out everywhere and sign in with "
        "this address. If you did not ask for this, ignore this e-mail." + SIGNATURE,
    )


def email_change_notice(name: str, new_masked: str, cancel_url: str):
    return (
        "Your EventLens e-mail address is about to change",
        f"Hello {name},\n\nSomeone signed in to your account asked to change its address to "
        f"{new_masked}.\n\nIf that was you, there is nothing to do here. If it was NOT you, open this "
        f"link to stop it and sign out everywhere, then change your password:\n{cancel_url}" + SIGNATURE,
    )


def email_changed(name: str, new_masked: str, undo_url: str, days: int):
    return (
        "Your EventLens e-mail address was changed",
        f"Hello {name},\n\nYour account now uses {new_masked}.\n\nIf you did not do this, open this link "
        f"within {days} days to get your old address back. It also switches off the current password, "
        f"so you set a new one with 'Forgot password':\n{undo_url}" + SIGNATURE,
    )


def account_deletion(name: str, day: str, login_url: str):
    return (
        "Your EventLens account will be deleted",
        f"Hello {name},\n\nYour account is due to be deleted on {day}. To keep it, sign in before then "
        f"and choose 'Keep my account':\n{login_url}\n\nIf you did not ask for this, sign in and change "
        "your password." + SIGNATURE,
    )


def account_deletion_held(name: str):
    return (
        "Your EventLens account was not deleted",
        f"Hello {name},\n\nYour account was due to be deleted, but you are now the only owner of a "
        "workspace. Hand it to someone else or delete the workspace first, then ask again." + SIGNATURE,
    )


def workspace_deletion(workspace: str, actor: str, day: str, url: str):
    return (
        f"{workspace} will be deleted on {day}",
        f"{actor} asked for the workspace {workspace} to be deleted on {day}. Its photo links are "
        "closed to guests from now on. After that day all photos, events and client records are "
        f"removed for good.\n\nAny owner can stop it before then:\n{url}" + SIGNATURE,
    )


def workspace_deleted(workspace: str):
    return (
        f"{workspace} was deleted",
        f"The workspace {workspace} and its photos, events and client records have been deleted. "
        "Invoices we issued to it are kept, as the law requires." + SIGNATURE,
    )


def account_changed_by_admin(name: str, what: str):
    return (
        "Your EventLens account was changed",
        f"Hello {name},\n\nThe platform's support team {what}. If you have questions, reply to this "
        "e-mail." + SIGNATURE,
    )


def privacy_confirm(event: str, studio: str, confirm_url: str):
    return (
        f"Confirm your request to {studio}",
        f"Someone asked {studio} about their data in the photos of {event}, using this address.\n\n"
        f"Open this link to send the request to the studio:\n{confirm_url}\n\nIf this was not you, "
        "ignore this e-mail and nothing is sent." + SIGNATURE,
    )


def privacy_answer(event: str, studio: str, done: bool, note: str | None):
    outcome = "has carried out your request" if done else "has not carried out your request"
    body = f"{studio} {outcome} about the photos of {event}."
    if note:
        body += f"\n\nTheir note:\n{note}"
    return f"{studio} answered your request", body + SIGNATURE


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


def favourites_list(event: str, studio: str, count: int, link: str, shared: bool):
    """The e-mailed list of a guest's favourites. Opening the link only shows the photos; a share with
    the studio does nothing until the address owner presses the button on that page."""
    subject = f"Your favourite photos from {event}"
    body = (
        f"Someone (hopefully you) asked at the {event} photo gallery to be e-mailed {count} favourite "
        f"{'photo' if count == 1 else 'photos'}, from {studio}.\n\n"
        f"See your picks here (the link works for about 30 days):\n{link}\n\n"
    )
    if shared:
        body += (
            f"You also asked to share your picks with {studio}. Nothing is shared until you say yes "
            "on that page, and you can say no or delete your address there too.\n\n"
        )
    body += "If this was not you, ignore this e-mail: nothing else is done with your address." + SIGNATURE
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


def guest_invitation(name: str, title: str, when: str, where: str, link: str, *, reminder: bool) -> tuple[str, str]:
    """22.7: the host's message to one person on the guest list, with their personal link."""
    lines = [f"Hello {name},", ""]
    lines.append(f"A reminder about {title}." if reminder else f"You are invited: {title}.")
    if when:
        lines.append(f"When: {when}")
    if where:
        lines.append(f"Where: {where}")
    body = (
        "\n".join(lines)
        + f"\n\nOpen your invitation and reply here:\n{link}\n\nThis link is yours: please do not forward it."
        + SIGNATURE
    )
    return (f"Reminder: {title}" if reminder else f"You are invited: {title}"), body


def guest_invitation_short(title: str, when: str, link: str, *, reminder: bool) -> str:
    lead = "Reminder" if reminder else "You are invited"
    return f"{lead}: {title[:50]}{' (' + when[:40] + ')' if when else ''} Reply here: {link}"


# ---- 22.3 messaging ------------------------------------------------------------------------------
def one_time_code(who: str, code: str, minutes: int) -> tuple[str, str]:
    return (
        f"{code} is your code",
        (
            f"Your code for {who} is {code}.\n\nIt works once and for {minutes} minutes. If you did not "
            "ask for it, you can ignore this message."
        ),
    )


def one_time_code_short(who: str, code: str, minutes: int) -> str:
    return f"{code} is your code for {who[:40]}. It works once, for {minutes} minutes."


def proofing_invite(name: str, studio: str, title: str, link: str) -> tuple[str, str]:
    return (
        f"Choose your photos: {title}",
        (
            f"Hello {name},\n\n{studio} has a selection of photos ready for you to choose from: {title}.\n\n"
            f"Your private link:\n{link}\n\nAnyone with this link can see these photos, so keep it to yourself."
        ),
    )


def proofing_reminder(name: str, studio: str, title: str, link: str, deadline: str | None) -> tuple[str, str]:
    by = f" Please finish by {deadline}." if deadline else ""
    return (
        f"Reminder: choose your photos for {title}",
        f"Hello {name},\n\n{studio} is waiting for your photo selection: {title}.{by}\n\n{link}",
    )


def proofing_short(studio: str, title: str, link: str, *, reminder: bool) -> str:
    lead = "Reminder: choose" if reminder else "Choose"
    return f"{studio[:40]}: {lead} your photos ({title[:40]}) {link}"


def client_document(name: str, studio: str, label: str, link: str) -> tuple[str, str]:
    return (
        f"{label} from {studio}",
        f"Hello {name},\n\n{studio} has sent you this {label.lower()}:\n{link}\n\nThe link is private to you.",
    )


def client_document_short(studio: str, label: str, link: str) -> str:
    return f"{studio[:40]} sent you a {label.lower()}: {link}"


def event_report(event: str, studio: str, first: str, last: str, visits: int, unique: int, searches: int, downloads: int, zips: int, link: str | None) -> tuple[str, str]:
    """22.7: the scheduled summary of an event's guest activity, to chosen members of the team."""
    lines = [
        f"Guest activity for {event} ({studio}), {first} to {last}:",
        "",
        f"  Visits: {visits} ({unique} new visitors)",
        f"  Face searches: {searches}",
        f"  Photos downloaded one by one: {downloads}",
        f"  Download-all requests: {zips}",
    ]
    if link:
        lines += ["", f"The full report (read-only, without any names):\n{link}"]
    lines += ["", "You get this because the event's host chose you to receive it. They can stop it from the event's Analytics page."]
    return f"Guest activity: {event}", "\n".join(lines) + SIGNATURE


def stop_line(link: str) -> str:
    return f"\n\nTo stop messages like this: {link}"
