"""Emails sent by the accounts app."""

import logging

from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse

logger = logging.getLogger(__name__)


def send_invitation_email(request, invitation):
    """
    Email the join link to the invited person.

    Returns True if sent, False if it failed. A mail problem never crashes the
    page: the manager can still copy the link from the team page.
    """
    # Full link with domain, e.g. http://127.0.0.1:8000/join/<token>/
    link = request.build_absolute_uri(reverse("accounts:join", args=[invitation.token]))

    inviter = invitation.invited_by
    context = {
        "invitation": invitation,
        "company": invitation.company,
        "inviter_name": (inviter.get_full_name() or inviter.email) if inviter else "",
        "role": invitation.get_role_display(),
        "link": link,
    }

    try:
        send_mail(
            subject=f"دعوة للانضمام إلى {invitation.company.name} في devHive",
            message=render_to_string("emails/invitation.txt", context),
            from_email=None,  # uses settings.DEFAULT_FROM_EMAIL
            recipient_list=[invitation.email],
            html_message=render_to_string("emails/invitation.html", context),
            fail_silently=False,
        )
        return True
    except Exception:
        # Log the real error for us; the user only sees a friendly message
        logger.exception("Could not send invitation email to %s", invitation.email)
        return False
