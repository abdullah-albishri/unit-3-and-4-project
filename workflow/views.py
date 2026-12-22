from datetime import timedelta
from pathlib import Path

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Case, IntegerField, Q, When
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import employee_required
from accounts.models import Employee
from accounts.utils import company_of, employee_of
from .forms import ActionForm, CertificateForm, CommentForm, ITRequestForm, LeaveForm, MonthlyReviewForm, ResignationForm, TrainingForm, apply_filters
from . import notify as notify_about
from .models import Comment, LeaveDetails, Request


def company_requests(request):
    return Request.objects.filter(company=company_of(request)).select_related("created_by", "current_assignee")


def get_visible_request(request, pk):
    req = get_object_or_404(company_requests(request), pk=pk)
    if not req.can_view(request.user):
        raise Http404
    return req


def queue_for(user, queryset):
    queryset = queryset.exclude(created_by=user).filter(status__in=Request.OPEN_STATUSES)
    queue = Q(current_assignee=user)
    if user.has_perm("workflow.finalize_leave"):
        queue |= Q(type__in=[Request.Type.LEAVE, Request.Type.REVIEW, Request.Type.RESIGNATION, Request.Type.TRAINING], status=Request.Status.PENDING_HR)
    if user.has_perm("workflow.issue_certificate"):
        queue |= Q(type=Request.Type.CERTIFICATE, status=Request.Status.PENDING_HR)
    if user.has_perm("workflow.handle_it"):
        queue |= Q(type=Request.Type.IT, status=Request.Status.NEW)
    return queryset.filter(queue)


def incoming_count(user):
    """Requests waiting for this user, for the side menu badge."""
    if user.employee.role == Employee.Role.STAFF:
        return 0
    return queue_for(user, Request.objects.filter(company=user.employee.company)).count()


def _ordered_queue(user, queryset):
    if user.has_perm("workflow.handle_it"):
        return queryset.annotate(priority_order=Case(
            When(priority=Request.Priority.HIGH, then=0),
            When(priority=Request.Priority.NORMAL, then=1),
            When(priority=Request.Priority.LOW, then=2), default=3,
            output_field=IntegerField(),
        )).order_by("priority_order", "created_at", "pk")
    return queryset.order_by("created_at", "pk")


@employee_required
def dashboard(request):
    company = company_of(request)
    employee = employee_of(request)
    base = company_requests(request)
    mine = base.filter(created_by=request.user)
    my_open = mine.filter(status__in=Request.OPEN_STATUSES).select_related("leave")[:6]
    waiting_reply = mine.filter(status=Request.Status.WAITING_EMPLOYEE).count()
    pending_leaves = LeaveDetails.objects.filter(
        request__in=mine,
        request__status__in=[Request.Status.PENDING_MANAGER, Request.Status.PENDING_HR],
        leave_type=LeaveDetails.LeaveType.ANNUAL,
    )
    reserved_days = sum(item.days() for item in pending_leaves)
    context = {"my_open_requests": my_open, "waiting_reply_count": waiting_reply,
               "reserved_days": reserved_days, "queue": None, "queue_count": 0,
               "team_on_leave": None, "employee": employee}
    if employee.role != Employee.Role.STAFF:
        queue = _ordered_queue(request.user, queue_for(request.user, base))
        context["queue_count"] = queue.count()
        context["queue"] = queue[:5]
    if employee.role == Employee.Role.MANAGER:
        today = timezone.localdate()
        context["team_on_leave"] = LeaveDetails.objects.filter(
            request__company=company, request__status=Request.Status.APPROVED,
            start_date__lte=today + timedelta(days=6), end_date__gte=today,
        ).select_related("request__created_by", "request__created_by__employee")
    # Work and news, for everyone
    from announcements.models import Announcement, AnnouncementRead
    from projects.models import Project, Task

    my_tasks = Task.objects.filter(assignee=request.user, project__company=company).open().select_related("project")
    context["my_tasks"] = sorted(my_tasks, key=lambda t: (not t.is_overdue(), t.due_date is None, t.due_date))[:5]
    context["my_tasks_count"] = my_tasks.count()
    context["my_overdue_count"] = my_tasks.overdue().count()
    read = AnnouncementRead.objects.filter(user=request.user).values("announcement_id")
    context["announcements"] = (
        Announcement.objects.visible_to(request.user).select_related("author")[:3]
    )
    context["read_announcements"] = set(read.values_list("announcement_id", flat=True))
    if request.user.has_perm("projects.manage_projects"):
        projects = list(Project.objects.filter(company=company, status=Project.Status.ACTIVE)[:4])
        for project in projects:
            project.counts = project.task_counts()
        context["active_projects"] = projects
        context["review_tasks"] = (
            Task.objects.filter(project__company=company, status=Task.Status.REVIEW)
            .select_related("assignee", "project")[:5]
        )
    return render(request, "workflow/dashboard.html", context)


@employee_required
def my_requests(request):
    queryset, form = apply_filters(request, company_requests(request).filter(created_by=request.user))
    return render(request, "workflow/my_requests.html", {"requests": queryset, "filter_form": form})


@employee_required
def inbox(request):
    if employee_of(request).role == Employee.Role.STAFF:
        messages.info(request, "ما عندك طلبات واردة حالياً.")
        return redirect("workflow:dashboard")
    queryset = _ordered_queue(request.user, queue_for(request.user, company_requests(request)))
    queryset, form = apply_filters(request, queryset)
    return render(request, "workflow/inbox.html", {"requests": queryset, "filter_form": form})


@employee_required
def new_request(request):
    return render(request, "workflow/new_request.html")


@employee_required
def coming_soon(request):
    return render(request, "coming_soon.html")


def create_request(user, type_, title, description="", priority="normal", attachment=None):
    employee = Employee.objects.select_related("department").get(user=user)
    status = Request.initial_status(type_, employee)
    assignee = None
    if status == Request.Status.PENDING_MANAGER:
        assignee = Request.approving_manager_for(employee)
        if assignee is None:
            status = Request.Status.PENDING_HR
    return Request.objects.create(company=employee.company, created_by=user, type=type_, title=title,
                                  description=description, priority=priority, attachment=attachment,
                                  status=status, current_assignee=assignee)


@employee_required
def new_leave(request):
    employee = employee_of(request)
    initial = {"description": request.session.pop("smart_text", "")}
    form = LeaveForm(request.POST or None, user=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        days = (data["end_date"] - data["start_date"]).days + 1
        title = f"إجازة {dict(LeaveDetails.LeaveType.choices)[data['leave_type']]} · {days} أيام ({data['start_date']:%d/%m} – {data['end_date']:%d/%m})"
        with transaction.atomic():
            req = create_request(request.user, Request.Type.LEAVE, title, data["description"])
            LeaveDetails.objects.create(request=req, start_date=data["start_date"], end_date=data["end_date"], leave_type=data["leave_type"])
            notify_about.request_created(req, request.user)
        messages.success(request, f"أُرسل طلب الإجازة. حالته الحين: {req.get_status_display()}")
        return redirect(req.get_absolute_url())
    return render(request, "workflow/leave_form.html", {"form": form, "employee": employee})


@employee_required
def new_it(request):
    # The form also runs Request.clean(), which needs to know who the request belongs to
    owner = Request(company=company_of(request), created_by=request.user, type=Request.Type.IT)
    form = ITRequestForm(request.POST or None, request.FILES or None, instance=owner)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        req = create_request(request.user, Request.Type.IT, data["title"], data["description"], data["priority"], data.get("attachment"))
        notify_about.request_created(req, request.user)
        messages.success(request, "أُرسل البلاغ لفريق تقنية المعلومات.")
        return redirect(req.get_absolute_url())
    return render(request, "workflow/it_form.html", {"form": form})


@employee_required
def new_certificate(request):
    form = CertificateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        req = create_request(request.user, Request.Type.CERTIFICATE, form.title(), form.cleaned_data["description"])
        notify_about.request_created(req, request.user)
        messages.success(request, "أُرسل طلب الشهادة للموارد البشرية.")
        return redirect(req.get_absolute_url())
    return render(request, "workflow/certificate_form.html", {"form": form})


def _submit_staff_request(request, form_class, type_, title_builder, description_builder, success):
    form = form_class(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        req = create_request(request.user, type_, title_builder(data), description_builder(data))
        notify_about.request_created(req, request.user)
        messages.success(request, success)
        return redirect(req.get_absolute_url())
    return render(request, "workflow/staff_request_form.html", {"form": form, "request_title": dict(Request.Type.choices)[type_]})


@employee_required
def new_review(request):
    def description(data):
        return f"الشهر: {data['month']:%Y-%m}\n\nالإنجازات:\n{data['achievements']}\n\nالتحديات والدعم المطلوب:\n{data['challenges'] or 'لا يوجد'}\n\nأهداف الشهر القادم:\n{data['goals']}"
    return _submit_staff_request(request, MonthlyReviewForm, Request.Type.REVIEW,
        lambda d: f"تقييم الأداء الشهري · {d['month']:%Y-%m}", description, "أُرسل طلب التقييم الشهري لمديرك.")


@employee_required
def new_resignation(request):
    def description(data):
        return f"آخر يوم عمل مقترح: {data['last_day']:%d/%m/%Y}\n\nالسبب:\n{data['reason']}\n\nتسليم المهام:\n{data['handover'] or 'سيتم التنسيق لاحقاً.'}"
    return _submit_staff_request(request, ResignationForm, Request.Type.RESIGNATION,
        lambda d: f"طلب استقالة · آخر يوم مقترح {d['last_day']:%d/%m/%Y}", description,
        "أُرسل طلب الاستقالة للمراجعة. لن يتغير حسابك أو وضعك الوظيفي تلقائياً.")


@employee_required
def new_training(request):
    def description(data):
        return f"الدورة أو المهارة: {data['course']}\nالجهة المقدمة: {data['provider'] or 'غير محددة'}\nالتاريخ المقترح: {data['preferred_date'] or 'مرن'}\n\nالفائدة المتوقعة:\n{data['goal']}"
    return _submit_staff_request(request, TrainingForm, Request.Type.TRAINING,
        lambda d: f"طلب تدريب وتطوير · {d['course']}", description, "أُرسل طلب التدريب والتطوير لمديرك.")


@employee_required
def request_detail(request, pk):
    req = get_visible_request(request, pk)
    overlaps = req.leave.team_overlaps() if req.type == Request.Type.LEAVE and req.status == Request.Status.PENDING_MANAGER else None
    # The owner already has "delete" next to "edit", so a second "cancel" button is not shown
    actions = [item for item in req.available_actions(request.user) if item[0] != "cancel"]
    return render(request, "workflow/request_detail.html", {
        "req": req, "comments": req.comments.select_related("author").all(), "history": req.history.select_related("changed_by").all(),
        "actions": actions, "comment_form": CommentForm(), "can_edit": req.can_edit(request.user),
        "team_overlaps": overlaps, "action_form": ActionForm(),
    })


@employee_required
@require_POST
def add_comment(request, pk):
    req = get_visible_request(request, pk)
    if not req.is_open():
        messages.error(request, "الطلب منتهي، ما ينفع تعليقات جديدة.")
    else:
        form = CommentForm(request.POST)
        if form.is_valid():
            Comment.objects.create(request=req, author=request.user, text=form.cleaned_data["text"])
            req.employee_replied(request.user)
            notify_about.request_commented(req, request.user, form.cleaned_data["text"])
            messages.success(request, "أُضيف تعليقك.")
        else:
            messages.error(request, "التعليق فاضي.")
    return redirect("workflow:request_detail", pk=pk)


@employee_required
@require_POST
def perform_action(request, pk):
    req = get_visible_request(request, pk)
    form = ActionForm(request.POST, request.FILES)
    if form.is_valid():
        action = form.cleaned_data["action"]
        try:
            req.perform(action, request.user, form.cleaned_data["note"], form.cleaned_data.get("file"))
            notify_about.request_moved(req, request.user, form.cleaned_data["note"])
            messages.success(request, f"تم: {req._action_label(action)}. الحالة الحين: {req.get_status_display()}")
        except ValidationError as error:
            for message in error.messages:
                messages.error(request, message)
    else:
        messages.error(request, "تحقق من البيانات المرسلة.")
    return redirect("workflow:request_detail", pk=pk)


def get_editable_request(request, pk):
    req = get_visible_request(request, pk)
    if not req.can_edit(request.user):
        messages.error(request, "ما تقدر تعدّل الطلب بعد ما بدأ أحد يشتغل عليه.")
        return None
    return req


@employee_required
def edit_request(request, pk):
    req = get_editable_request(request, pk)
    if req is None:
        return redirect("workflow:request_detail", pk=pk)
    if req.type == Request.Type.LEAVE:
        leave = req.leave
        initial = {"leave_type": leave.leave_type, "start_date": leave.start_date, "end_date": leave.end_date, "description": req.description}
        form = LeaveForm(request.POST or None, user=request.user, exclude_request_id=req.pk, initial=initial)
    elif req.type == Request.Type.IT:
        form = ITRequestForm(request.POST or None, request.FILES or None, instance=req)
    else:
        kind, _, addressed = req.title.partition(" — ")
        form = CertificateForm(request.POST or None, initial={"kind": kind, "addressed_to": addressed or "إلى من يهمه الأمر", "description": req.description})
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            if req.type == Request.Type.LEAVE:
                data = form.cleaned_data
                leave = req.leave
                leave.start_date, leave.end_date, leave.leave_type = data["start_date"], data["end_date"], data["leave_type"]
                leave.save()
                req.description = data["description"]
                req.title = f"إجازة {leave.get_leave_type_display()} · {leave.days()} أيام ({leave.start_date:%d/%m} – {leave.end_date:%d/%m})"
                req.save()
            elif req.type == Request.Type.IT:
                updated = form.save(commit=False)
                req.title, req.description, req.priority = updated.title, updated.description, updated.priority
                if updated.attachment:
                    req.attachment = updated.attachment
                req.save()
            else:
                req.title, req.description = form.title(), form.cleaned_data["description"]
                req.save()
        messages.success(request, "حُفظ التعديل.")
        return redirect(req.get_absolute_url())
    return render(request, "workflow/request_edit.html", {"form": form, "req": req})


@employee_required
def delete_request(request, pk):
    req = get_editable_request(request, pk)
    if req is None:
        return redirect("workflow:request_detail", pk=pk)
    if request.method == "POST":
        req.delete()
        messages.success(request, "حُذف الطلب.")
        return redirect("workflow:my_requests")
    return render(request, "confirm_delete.html", {"title": "حذف الطلب", "message": f"هل أنت متأكد من حذف «{req.title}»؟", "cancel_url": req.get_absolute_url()})


@employee_required
def download_file(request, pk):
    req = get_visible_request(request, pk)
    if not req.attachment:
        raise Http404
    try:
        req.attachment.open("rb")
    except (FileNotFoundError, OSError, ValueError):
        raise Http404
    return FileResponse(req.attachment, as_attachment=True, filename=Path(req.attachment.name).name)
