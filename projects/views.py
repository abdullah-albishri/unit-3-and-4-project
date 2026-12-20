"""Projects board, task assignment and the "my tasks" page."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.attachments import AttachmentsForm, first_error, save_attachments, serve_attachment
from accounts.decorators import employee_required, permission_required_or_message
from accounts.utils import company_of
from notifications.models import Notification
from notifications.services import notify

from .forms import ProjectForm, TaskCommentForm, TaskForm, TaskStatusForm
from .models import MANAGE_PERM, Project, Task, TaskComment, TaskFile


def name_of(user):
    return user.get_full_name() or user.email


# =============================================================================
# Lookups that respect the company and the user's access
# =============================================================================

def visible_projects(request):
    projects = Project.objects.filter(company=company_of(request))
    if request.user.has_perm(MANAGE_PERM):
        return projects
    return projects.filter(Q(members=request.user) | Q(owner=request.user)).distinct()


def get_project(request, pk, manage=False):
    project = get_object_or_404(Project.objects.select_related("department", "owner"), pk=pk, company=company_of(request))
    allowed = project.can_manage(request.user) if manage else project.can_view(request.user)
    if not allowed:
        raise Http404
    return project


def get_task(request, pk):
    task = get_object_or_404(
        Task.objects.select_related("project", "project__owner", "assignee", "created_by"),
        pk=pk, project__company=company_of(request),
    )
    if not task.can_view(request.user):
        raise Http404
    return task


# =============================================================================
# Projects
# =============================================================================

@employee_required
def project_list(request):
    projects = list(
        visible_projects(request)
        .select_related("department", "owner")
        .annotate(
            total=Count("tasks", distinct=True),
            done=Count("tasks", filter=Q(tasks__status=Task.Status.DONE), distinct=True),
        )
    )
    for project in projects:
        project.percent = round(project.done * 100 / project.total) if project.total else 0

    status = request.GET.get("status", "")
    if status in Project.Status.values:
        projects = [p for p in projects if p.status == status]

    context = {"projects": projects, "status": status, "status_choices": Project.Status.choices,
               "can_create": request.user.has_perm(MANAGE_PERM)}

    if request.user.has_perm(MANAGE_PERM):
        # Workload: how busy each employee is, so the manager can balance the work
        today = timezone.localdate()
        company_tasks = Q(tasks__project__company=company_of(request))
        open_tasks = company_tasks & ~Q(tasks__status=Task.Status.DONE)
        context["workload"] = (
            get_user_model().objects.filter(employee__company=company_of(request), is_active=True)
            .select_related("employee", "employee__department")
            .annotate(
                open_count=Count("tasks", filter=open_tasks, distinct=True),
                review_count=Count("tasks", filter=company_tasks & Q(tasks__status=Task.Status.REVIEW), distinct=True),
                overdue_count=Count("tasks", filter=open_tasks & Q(tasks__due_date__lt=today), distinct=True),
                done_count=Count("tasks", filter=company_tasks & Q(tasks__status=Task.Status.DONE), distinct=True),
            )
            .order_by("-open_count", "first_name")
        )
    return render(request, "projects/project_list.html", context)


@employee_required
@permission_required_or_message(MANAGE_PERM, redirect_to="projects:list")
def project_create(request):
    company = company_of(request)
    form = ProjectForm(request.POST or None, company=company)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            project = form.save(commit=False)
            project.company = company
            project.owner = project.owner or request.user
            project.save()
            form.save_m2m()
            project.members.add(project.owner)
        notify(
            project.members.all(), company=company, actor=request.user, kind=Notification.Kind.PROJECT,
            title=f"انضممت لمشروع «{project.name}»", body=project.description[:300],
            url=project.get_absolute_url(), email=False,
        )
        messages.success(request, f"أنشأنا مشروع «{project.name}». الحين وزّع المهام على الفريق.")
        return redirect(project)
    return render(request, "projects/project_form.html", {"form": form, "project": None})


@employee_required
def project_edit(request, pk):
    project = get_project(request, pk, manage=True)
    before = set(project.members.values_list("pk", flat=True))
    form = ProjectForm(request.POST or None, instance=project, company=project.company)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            project = form.save()
            if project.owner_id:
                project.members.add(project.owner_id)
            # Keep everyone who still has a task in the project as a member
            assignees = project.tasks.exclude(assignee=None).values_list("assignee", flat=True)
            project.members.add(*assignees)
        added = project.members.exclude(pk__in=before)
        notify(
            added, company=project.company, actor=request.user, kind=Notification.Kind.PROJECT,
            title=f"انضممت لمشروع «{project.name}»", url=project.get_absolute_url(), email=False,
        )
        messages.success(request, "حفظنا التعديلات.")
        return redirect(project)
    return render(request, "projects/project_form.html", {"form": form, "project": project})


@employee_required
def project_delete(request, pk):
    project = get_project(request, pk, manage=True)
    if request.method == "POST":
        project.delete()
        messages.success(request, f"حذفنا مشروع «{project.name}» ومهامه.")
        return redirect("projects:list")
    return render(request, "confirm_delete.html", {
        "title": f"حذف مشروع {project.name}",
        "message": f"بتنحذف كل مهام المشروع ({project.tasks.count()}) وتعليقاتها. ما ينفع التراجع.",
        "cancel_url": project.get_absolute_url(),
    })


@employee_required
def project_detail(request, pk):
    project = get_project(request, pk)
    tasks = project.tasks.select_related("assignee", "assignee__employee")

    assignee = request.GET.get("assignee", "")
    if assignee == "me":
        tasks = tasks.filter(assignee=request.user)
    elif assignee == "none":
        tasks = tasks.filter(assignee=None)
    elif assignee.isdigit():
        tasks = tasks.filter(assignee_id=int(assignee))

    columns = []
    for value, label in Task.Status.choices:
        column_tasks = [task for task in tasks if task.status == value]
        columns.append({"status": value, "label": label, "tasks": column_tasks})

    can_manage = project.can_manage(request.user)
    my_open = project.tasks.filter(assignee=request.user).exclude(status=Task.Status.DONE).count()
    return render(request, "projects/project_detail.html", {
        "my_open": my_open,
        "has_tasks": project.tasks.exists(),
        "project": project,
        "columns": columns,
        "counts": project.task_counts(),
        "members": project.members.select_related("employee").order_by("first_name"),
        "can_manage": can_manage,
        "assignee": assignee,
        # Drag & drop is offered only to people who can move every card
        "draggable": can_manage,
    })


# =============================================================================
# Tasks
# =============================================================================

def announce_assignment(request, task):
    if not task.assignee_id:
        return
    due = f"\nالتسليم: {task.due_date:%Y-%m-%d}" if task.due_date else ""
    notify(
        [task.assignee], company=task.project.company, actor=request.user, kind=Notification.Kind.TASK,
        title=f"مهمة جديدة لك: {task.title}",
        body=f"المشروع: {task.project.name} · الأولوية: {task.get_priority_display()}{due}\n{task.description[:300]}".strip(),
        url=task.get_absolute_url(),
    )


@employee_required
def task_create(request, project_pk):
    project = get_project(request, project_pk, manage=True)
    initial = {}
    if request.GET.get("assignee", "").isdigit():
        initial["assignee"] = request.GET["assignee"]
    form = TaskForm(request.POST or None, request.FILES or None, project=project, initial=initial)
    if request.method == "POST" and form.is_valid():
        task = form.save(commit=False)
        task.project = project
        task.created_by = request.user
        task.full_clean()
        with transaction.atomic():
            task.save()
            save_attachments(TaskFile, form.cleaned_data["files"], task=task, uploaded_by=request.user)
        announce_assignment(request, task)
        messages.success(request, f"أضفنا المهمة{' وأرسلنا تنبيه لـ ' + name_of(task.assignee) if task.assignee else ''}.")
        if "another" in request.POST:
            return redirect("projects:task_create", project_pk=project.pk)
        return redirect(project)
    return render(request, "projects/task_form.html", {"form": form, "project": project, "task": None})


@employee_required
def task_edit(request, pk):
    task = get_task(request, pk)
    if not task.can_manage(request.user):
        raise Http404
    old_assignee = task.assignee_id
    form = TaskForm(request.POST or None, request.FILES or None, instance=task, project=task.project)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            task = form.save()
            save_attachments(TaskFile, form.cleaned_data["files"], task=task, uploaded_by=request.user)
        if task.assignee_id and task.assignee_id != old_assignee:
            announce_assignment(request, task)
        messages.success(request, "حفظنا المهمة.")
        return redirect(task)
    return render(request, "projects/task_form.html", {"form": form, "project": task.project, "task": task})


@employee_required
def task_delete(request, pk):
    task = get_task(request, pk)
    if not task.can_manage(request.user):
        raise Http404
    if request.method == "POST":
        project = task.project
        task.delete()
        messages.success(request, "حذفنا المهمة.")
        return redirect(project)
    return render(request, "confirm_delete.html", {
        "title": "حذف المهمة",
        "message": f"متأكد تبي تحذف «{task.title}»؟",
        "cancel_url": task.get_absolute_url(),
    })


@employee_required
def task_detail(request, pk):
    task = get_task(request, pk)
    choices = task.allowed_statuses(request.user)
    return render(request, "projects/task_detail.html", {
        "task": task,
        "task_files": task.files.filter(comment=None),
        "comments": task.comments.select_related("author").prefetch_related("files"),
        "comment_form": TaskCommentForm(),
        # Its own id: the comment form on the same page also has a files field
        "note_files": AttachmentsForm(auto_id="note_%s"),
        "status_form": TaskStatusForm(choices=choices, initial={"status": task.status}) if choices else None,
        "can_manage": task.can_manage(request.user),
    })


@employee_required
@require_POST
def task_status(request, pk):
    """Change the status. Called by the form on the task page or by the board's drag & drop."""
    task = get_task(request, pk)
    wants_json = request.headers.get("x-requested-with") == "fetch"
    form = TaskStatusForm(request.POST, choices=task.allowed_statuses(request.user))

    if not form.is_valid():
        if wants_json:
            return JsonResponse({"ok": False, "error": "ما تقدر تنقل المهمة لهذي الحالة."}, status=400)
        messages.error(request, "ما تقدر تنقل المهمة لهذي الحالة.")
        return redirect(task)

    old = task.status
    new = form.cleaned_data["status"]
    # Optional note: what was done, a link to the file, or why it is sent back
    note = request.POST.get("note", "").strip()[:2000]
    if new == Task.Status.IN_PROGRESS and old in (Task.Status.REVIEW, Task.Status.DONE) and not note and not wants_json:
        messages.error(request, "اكتب سبب الإرجاع عشان يعرف الموظف وش المطلوب.")
        return redirect(task)
    attachments = AttachmentsForm(request.POST, request.FILES)
    if not attachments.is_valid():
        if wants_json:
            return JsonResponse({"ok": False, "error": first_error(attachments)}, status=400)
        messages.error(request, first_error(attachments))
        return redirect(task)
    if note or attachments.cleaned_data["files"]:
        add_comment(request, task, note, attachments.cleaned_data["files"])
    if new != old:
        task.status = new
        task.save()
        notify_status_change(request, task, old, note)

    if wants_json:
        return JsonResponse({"ok": True, "status": task.status, "label": task.get_status_display()})
    messages.success(request, STATUS_MESSAGES.get((request.user.pk == task.assignee_id, task.status),
                                                  f"صارت المهمة: {task.get_status_display()}."))
    next_url = str(request.POST.get("next", ""))
    if next_url.startswith("/") and not next_url.startswith("//"):
        return redirect(next_url)
    return redirect(task)


def add_comment(request, task, text, files):
    with transaction.atomic():
        comment = TaskComment.objects.create(task=task, author=request.user, text=text)
        save_attachments(TaskFile, files, task=task, comment=comment, uploaded_by=request.user)
    return comment


# (is the assignee, new status) -> message shown after the change
STATUS_MESSAGES = {
    (True, Task.Status.IN_PROGRESS): "بالتوفيق! المهمة صارت «قيد العمل».",
    (True, Task.Status.REVIEW): "سلّمت المهمة ✓ وصل تنبيه للمسؤول عشان يراجعها ويعتمدها.",
    (False, Task.Status.DONE): "اعتمدت المهمة ✓ ووصل تنبيه للموظف.",
    (False, Task.Status.IN_PROGRESS): "رجّعت المهمة للموظف مع ملاحظتك.",
}


def notify_status_change(request, task, old_status, note=""):
    company = task.project.company
    label = task.get_status_display()
    if request.user.pk == task.assignee_id:
        # The assignee moved it: tell whoever manages the work
        if task.status == Task.Status.REVIEW:
            title = f"{name_of(request.user)} سلّم «{task.title}» للمراجعة"
        else:
            title = f"«{task.title}» صارت {label}"
        notify(
            [task.project.owner, task.created_by], company=company, actor=request.user,
            kind=Notification.Kind.TASK, title=title, body=note, url=task.get_absolute_url(),
            email=task.status == Task.Status.REVIEW,
        )
    else:
        # A manager moved it: tell the assignee
        if task.status == Task.Status.DONE:
            title = f"اعتمدنا مهمتك «{task.title}» ✓"
        elif old_status in (Task.Status.REVIEW, Task.Status.DONE):
            title = f"رجّعنا لك «{task.title}» ({label})"
        else:
            title = f"«{task.title}» صارت {label}"
        notify(
            [task.assignee], company=company, actor=request.user, kind=Notification.Kind.TASK,
            title=title, body=note, url=task.get_absolute_url(),
        )


@employee_required
@require_POST
def task_comment(request, pk):
    task = get_task(request, pk)
    form = TaskCommentForm(request.POST, request.FILES)
    if form.is_valid():
        add_comment(request, task, form.cleaned_data["text"], form.cleaned_data["files"])
        notify(
            [task.assignee, task.created_by, task.project.owner], company=task.project.company,
            actor=request.user, kind=Notification.Kind.TASK,
            title=f"{name_of(request.user)} علّق على «{task.title}»",
            body=form.cleaned_data["text"][:300] or "📎 أرفق ملفات", url=task.get_absolute_url() + "#comments", email=False,
        )
        messages.success(request, "أضفنا تعليقك.")
    else:
        messages.error(request, first_error(form))
    return redirect(reverse("projects:task_detail", args=[task.pk]) + "#comments")


@employee_required
def task_file(request, pk, file_pk):
    """Whoever can see the task can open its files."""
    return serve_attachment(get_object_or_404(TaskFile, pk=file_pk, task=get_task(request, pk)))


@employee_required
def task_file_delete(request, pk, file_pk):
    """The person who uploaded the file, or whoever manages the task."""
    task = get_task(request, pk)
    attachment = get_object_or_404(TaskFile, pk=file_pk, task=task)
    if attachment.uploaded_by_id != request.user.pk and not task.can_manage(request.user):
        raise Http404
    if request.method == "POST":
        comment = attachment.comment
        attachment.delete()
        # A comment that was only this file has nothing left to show
        if comment and not comment.text and not comment.files.exists():
            comment.delete()
        messages.success(request, "حذفنا المرفق.")
        return redirect(task)
    return render(request, "confirm_delete.html", {
        "title": "حذف المرفق",
        "message": f"متأكد تبي تحذف «{attachment.name}»؟",
        "cancel_url": task.get_absolute_url(),
    })


@employee_required
def my_tasks(request):
    tasks = (
        Task.objects.filter(assignee=request.user, project__company=company_of(request))
        .select_related("project")
    )
    show = request.GET.get("show", "open")
    if show == "done":
        tasks = tasks.filter(status=Task.Status.DONE).order_by("-completed_at")
    else:
        show = "open"
        tasks = tasks.open()

    groups = []
    if show == "open":
        tasks = list(tasks)
        groups = [
            ("متأخرة", "danger", [t for t in tasks if t.is_overdue()]),
            ("قيد العمل", "info", [t for t in tasks if t.status == Task.Status.IN_PROGRESS and not t.is_overdue()]),
            ("للتنفيذ", "", [t for t in tasks if t.status == Task.Status.TODO and not t.is_overdue()]),
            ("بانتظار المراجعة", "warning", [t for t in tasks if t.status == Task.Status.REVIEW and not t.is_overdue()]),
        ]
        groups = [g for g in groups if g[2]]
    return render(request, "projects/my_tasks.html", {"tasks": tasks, "groups": groups, "show": show})
