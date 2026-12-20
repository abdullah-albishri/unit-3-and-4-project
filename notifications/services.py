"""
One place to tell people that something happened.

    notify(users, actor=request.user, kind="task", title="...", url=task.get_absolute_url())

Each recipient gets an in-app notification (the bell) and, if email=True and
they have an email address, an email. The actor never notifies themselves.
"""

import logging
import threading

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string

from .models import Notification

logger = logging.getLogger(__name__)


def users_with_perm(company, perm):
    """Active users in the company who have "app_label.codename" through their role group."""
    app_label, codename = perm.split(".")
    has_perm = Q(
        groups__permissions__codename=codename,
        groups__permissions__content_type__app_label=app_label,
    ) | Q(
        user_permissions__codename=codename,
        user_permissions__content_type__app_label=app_label,
    )
    return get_user_model().objects.filter(has_perm, employee__company=company, is_active=True).distinct()


def notify(users, *, company, kind, title, body="", url="", actor=None, email=True):
    """Create notifications for every user except the actor. Returns how many were created."""
    # Remove duplicates and the actor, keep only users of this company
    seen = set()
    recipients = []
    for user in users:
        if user is None or user.pk in seen or (actor is not None and user.pk == actor.pk):
            continue
        if not hasattr(user, "employee") or user.employee.company_id != company.pk:
            continue
        seen.add(user.pk)
        recipients.append(user)

    if not recipients:
        return 0

    Notification.objects.bulk_create([
        Notification(company=company, recipient=user, actor=actor, kind=kind, title=title, body=body, url=url)
        for user in recipients
    ])

    if email:
        actor_name = (actor.get_full_name() or actor.email) if actor else ""
        emails = [user.email for user in recipients if user.email]
        if emails:
            # Send only after the database change is saved, so a rollback sends nothing
            transaction.on_commit(lambda: _send_emails(emails, company.name, title, body, url, actor_name))
    return len(recipients)


def _send_emails(addresses, company_name, title, body, url, actor_name):
    link = settings.SITE_URL.rstrip("/") + url if url else settings.SITE_URL
    context = {"title": title, "body": body, "link": link, "company": company_name, "actor": actor_name}
    text = render_to_string("emails/notification.txt", context)
    html = render_to_string("emails/notification.html", context)
    subject = f"{title} · {company_name}"

    def send():
        try:
            # One SMTP connection for all recipients; each gets their own email
            with get_connection() as connection:
                for address in addresses:
                    message = EmailMultiAlternatives(subject, text, None, [address], connection=connection)
                    message.attach_alternative(html, "text/html")
                    message.send()
        except Exception:
            # Email is a bonus: the in-app notification is already saved
            logger.exception("Could not send notification email: %s", title)

    if settings.EMAIL_ASYNC:
        # Gmail can take a few seconds; don't make the user wait for it
        threading.Thread(target=send, daemon=True).start()
    else:
        send()
