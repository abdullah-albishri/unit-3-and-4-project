from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import employee_required

from .models import Notification


def safe_path(url):
    """Only follow links inside this site."""
    return url if url.startswith("/") and not url.startswith("//") else "/"


@employee_required
def notification_list(request):
    items = request.user.notifications.select_related("actor")
    only_unread = request.GET.get("filter") == "unread"
    if only_unread:
        items = items.filter(is_read=False)
    return render(request, "notifications/list.html", {
        "notifications": items[:100],
        "only_unread": only_unread,
    })


@employee_required
def open_notification(request, pk):
    """Mark it read, then go to the thing it is about."""
    item = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if not item.is_read:
        item.is_read = True
        item.save(update_fields=["is_read"])
    return redirect(safe_path(item.url) if item.url else "notifications:list")


@employee_required
@require_POST
def mark_all_read(request):
    count = request.user.notifications.filter(is_read=False).update(is_read=True)
    if count:
        messages.success(request, "علّمنا كل التنبيهات كمقروءة.")
    return redirect("notifications:list")


@employee_required
def unread_count(request):
    """Polled by app.js to keep the bell and menu badges fresh without reloading."""
    from chat.models import unread_conversations_count
    from workflow.views import incoming_count

    return JsonResponse({
        "notifications": request.user.notifications.filter(is_read=False).count(),
        "chat": unread_conversations_count(request.user),
        "incoming": incoming_count(request.user),
    })
