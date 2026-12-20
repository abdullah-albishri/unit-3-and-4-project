from django.contrib import messages
from django.db.models import Count, Exists, OuterRef, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import employee_required, permission_required_or_message
from accounts.utils import company_of
from notifications.models import Notification
from notifications.services import notify

from .forms import AnnouncementForm
from .models import Announcement, AnnouncementRead

ADD_PERM = "announcements.add_announcement"


@employee_required
def announcement_list(request):
    items = (
        Announcement.objects.visible_to(request.user)
        .select_related("author", "department")
        .annotate(
            is_read=Exists(AnnouncementRead.objects.filter(announcement=OuterRef("pk"), user=request.user)),
            read_count=Count("reads", distinct=True),
        )
    )
    query = request.GET.get("q", "").strip()
    if query:
        items = items.filter(Q(title__icontains=query) | Q(body__icontains=query))
    return render(request, "announcements/list.html", {
        "announcements": items,
        "query": query,
        "can_add": request.user.has_perm(ADD_PERM),
    })


@employee_required
def announcement_detail(request, pk):
    item = get_object_or_404(
        Announcement.objects.visible_to(request.user).select_related("author", "department"), pk=pk
    )
    AnnouncementRead.objects.get_or_create(announcement=item, user=request.user)
    context = {"a": item, "can_edit": item.can_edit(request.user), "can_delete": item.can_delete(request.user)}
    if context["can_edit"]:
        audience = item.audience()
        read_ids = set(item.reads.values_list("user_id", flat=True))
        context["readers"] = [u for u in audience if u.pk in read_ids]
        context["not_read"] = [u for u in audience if u.pk not in read_ids and u.pk != item.author_id]
    return render(request, "announcements/detail.html", context)


@employee_required
@permission_required_or_message(ADD_PERM, redirect_to="announcements:list")
def announcement_create(request):
    company = company_of(request)
    form = AnnouncementForm(request.POST or None, company=company)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.company = company
        item.author = request.user
        item.save()
        AnnouncementRead.objects.get_or_create(announcement=item, user=request.user)
        sent = notify(
            item.audience(), company=company, actor=request.user, kind=Notification.Kind.ANNOUNCEMENT,
            title=f"إعلان جديد: {item.title}", body=item.body[:500], url=item.get_absolute_url(),
            email=form.cleaned_data.get("notify_email", False),
        )
        messages.success(request, f"نشرنا الإعلان ووصل تنبيه لـ {sent} شخص.")
        return redirect(item)
    return render(request, "announcements/form.html", {"form": form, "a": None})


@employee_required
def announcement_edit(request, pk):
    item = get_object_or_404(Announcement, pk=pk, company=company_of(request))
    if not item.can_edit(request.user):
        raise Http404
    form = AnnouncementForm(request.POST or None, instance=item, company=item.company)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "حفظنا التعديل.")
        return redirect(item)
    return render(request, "announcements/form.html", {"form": form, "a": item})


@employee_required
def announcement_delete(request, pk):
    item = get_object_or_404(Announcement, pk=pk, company=company_of(request))
    if not item.can_delete(request.user):
        raise Http404
    if request.method == "POST":
        item.delete()
        messages.success(request, "حذفنا الإعلان.")
        return redirect("announcements:list")
    return render(request, "confirm_delete.html", {
        "title": "حذف الإعلان",
        "message": f"متأكد تبي تحذف «{item.title}»؟",
        "cancel_url": item.get_absolute_url(),
    })
