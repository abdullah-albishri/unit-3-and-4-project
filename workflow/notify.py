"""Who to tell when a request is created, moves, or gets a comment."""

from notifications.models import Notification
from notifications.services import notify, users_with_perm

from .models import Request


def handlers_for(req):
    """The people who must act on the request in its current status."""
    status = str(req.status)
    if status == Request.Status.PENDING_MANAGER:
        return [req.current_assignee]
    if status == Request.Status.PENDING_HR:
        perm = "workflow.issue_certificate" if req.type == Request.Type.CERTIFICATE else "workflow.finalize_leave"
        return list(users_with_perm(req.company, perm))
    if status == Request.Status.NEW:
        return list(users_with_perm(req.company, "workflow.handle_it"))
    if status == Request.Status.IN_PROGRESS and req.current_assignee_id:
        return [req.current_assignee]
    return []


def owner_name(req):
    return req.created_by.get_full_name() or req.created_by.email


def request_created(req, actor):
    notify(
        handlers_for(req), company=req.company, actor=actor, kind=Notification.Kind.REQUEST,
        title=f"طلب جديد بانتظارك: {req.title}",
        body=f"{req.get_type_display()} من {owner_name(req)}\n{req.description[:300]}".strip(),
        url=req.get_absolute_url(),
    )


def request_moved(req, actor, note=""):
    # Tell the owner what happened to their request
    notify(
        [req.created_by], company=req.company, actor=actor, kind=Notification.Kind.REQUEST,
        title=f"تحديث على طلبك «{req.title}»: {req.get_status_display()}",
        body=note, url=req.get_absolute_url(),
    )
    # And tell whoever has to act next (e.g. HR after the manager approves)
    if req.created_by_id != actor.pk or req.status == Request.Status.IN_PROGRESS:
        notify(
            [u for u in handlers_for(req) if u.pk != req.created_by_id], company=req.company, actor=actor,
            kind=Notification.Kind.REQUEST, title=f"طلب بانتظارك: {req.title}",
            body=f"{req.get_type_display()} من {owner_name(req)}", url=req.get_absolute_url(),
        )


def request_commented(req, actor, text):
    notify(
        [req.created_by, req.current_assignee], company=req.company, actor=actor, kind=Notification.Kind.REQUEST,
        title=f"تعليق جديد على «{req.title}»", body=text[:300],
        url=req.get_absolute_url(), email=False,
    )
