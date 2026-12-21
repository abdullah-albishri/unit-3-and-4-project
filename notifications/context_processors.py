"""Badge counts for the top bar and the side menu, in every page."""


def badges(request):
    user = request.user
    if not user.is_authenticated or getattr(user, "employee", None) is None:
        return {}

    from announcements.models import unread_announcements_count
    from chat.models import unread_conversations_count
    from projects.models import Task
    from workflow.views import incoming_count

    return {
        "unread_notifications": user.notifications.filter(is_read=False).count(),
        "unread_chats": unread_conversations_count(user),
        "incoming_requests": incoming_count(user),
        "unread_announcements": unread_announcements_count(user),
        "open_tasks_count": Task.objects.filter(assignee=user).exclude(status=Task.Status.DONE).count(),
    }
