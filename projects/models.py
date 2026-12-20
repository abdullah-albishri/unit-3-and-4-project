"""
Projects and tasks: the manager plans the work and hands it out.

- A Project belongs to one company (and optionally one department) and has members.
- A Task belongs to one project and is assigned to one member.
- Managers (projects.manage_projects) create projects and tasks and assign them.
- The assignee moves their own task forward (todo -> in progress -> review);
  the manager closes it (done) or sends it back.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from accounts.attachments import Attachment
from accounts.models import Company, Department, Employee

MANAGE_PERM = "projects.manage_projects"


class Project(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", _("نشط")
        ON_HOLD = "on_hold", _("متوقف مؤقتاً")
        COMPLETED = "completed", _("مكتمل")

    company = models.ForeignKey(Company, models.CASCADE, related_name="projects", verbose_name="الشركة")
    name = models.CharField("اسم المشروع", max_length=150)
    description = models.TextField("وصف المشروع", blank=True)
    department = models.ForeignKey(
        Department, models.SET_NULL, null=True, blank=True, related_name="projects", verbose_name="القسم"
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.SET_NULL, null=True, blank=True,
        related_name="owned_projects", verbose_name="مسؤول المشروع",
    )
    members = models.ManyToManyField(
        settings.AUTH_USER_MODEL, related_name="projects", blank=True, verbose_name="أعضاء الفريق"
    )
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.ACTIVE)
    start_date = models.DateField("تاريخ البداية", null=True, blank=True)
    due_date = models.DateField("الموعد النهائي", null=True, blank=True)
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)

    class Meta:
        ordering = ["status", "due_date", "-created_at"]
        verbose_name = "مشروع"
        verbose_name_plural = "المشاريع"
        permissions = [("manage_projects", "يقدر ينشئ المشاريع ويوزع المهام")]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("projects:detail", args=[self.pk])

    # --- Access ---------------------------------------------------------------

    def can_view(self, user):
        employee = getattr(user, "employee", None)
        if employee is None or employee.company_id != self.company_id:
            return False
        return (
            user.has_perm(MANAGE_PERM)
            or self.owner_id == user.pk
            or self.members.filter(pk=user.pk).exists()
        )

    def can_manage(self, user):
        employee = getattr(user, "employee", None)
        if employee is None or employee.company_id != self.company_id:
            return False
        return user.has_perm(MANAGE_PERM) or self.owner_id == user.pk

    # --- Progress -------------------------------------------------------------

    def task_counts(self):
        """{"todo": 3, "in_progress": 1, ..., "total": 6, "done": 2, "percent": 33}"""
        counts = {status: 0 for status in Task.Status.values}
        for row in self.tasks.values("status").annotate(n=models.Count("pk")):
            counts[row["status"]] = row["n"]
        total = sum(counts.values())
        counts["total"] = total
        counts["percent"] = round(counts[Task.Status.DONE] * 100 / total) if total else 0
        counts["overdue"] = self.tasks.overdue().count()
        return counts

    def is_overdue(self):
        return (
            self.due_date is not None
            and self.status != self.Status.COMPLETED
            and self.due_date < timezone.localdate()
        )


class TaskQuerySet(models.QuerySet):
    def open(self):
        return self.exclude(status=Task.Status.DONE)

    def overdue(self):
        return self.open().filter(due_date__lt=timezone.localdate())


class Task(models.Model):
    class Status(models.TextChoices):
        TODO = "todo", _("للتنفيذ")
        IN_PROGRESS = "in_progress", _("قيد العمل")
        REVIEW = "review", _("بانتظار المراجعة")
        DONE = "done", _("مكتملة")

    class Priority(models.TextChoices):
        LOW = "low", _("منخفضة")
        NORMAL = "normal", _("عادية")
        HIGH = "high", _("عالية")
        URGENT = "urgent", _("عاجلة")

    # Statuses the assignee may choose; only the manager may mark a task done
    ASSIGNEE_STATUSES = (Status.TODO, Status.IN_PROGRESS, Status.REVIEW)

    project = models.ForeignKey(Project, models.CASCADE, related_name="tasks", verbose_name="المشروع")
    title = models.CharField("عنوان المهمة", max_length=200)
    description = models.TextField("التفاصيل", blank=True)
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.SET_NULL, null=True, blank=True,
        related_name="tasks", verbose_name="المكلّف",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.SET_NULL, null=True, related_name="created_tasks", verbose_name="أنشأها"
    )
    status = models.CharField("الحالة", max_length=12, choices=Status.choices, default=Status.TODO)
    priority = models.CharField("الأولوية", max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    due_date = models.DateField("تاريخ التسليم", null=True, blank=True)
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)
    updated_at = models.DateTimeField("آخر تحديث", auto_now=True)
    completed_at = models.DateTimeField("تاريخ الإنجاز", null=True, blank=True)

    objects = TaskQuerySet.as_manager()

    class Meta:
        ordering = ["due_date", "-pk"]
        verbose_name = "مهمة"
        verbose_name_plural = "المهام"

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("projects:task_detail", args=[self.pk])

    def clean(self):
        super().clean()
        if self.assignee_id and self.project_id and not Employee.objects.filter(
            user_id=self.assignee_id, company_id=self.project.company_id
        ).exists():
            raise ValidationError("المكلّف لازم يكون موظف في نفس الشركة.")

    def save(self, *args, **kwargs):
        # Remember when it was finished, and forget it if it is reopened
        if self.status == self.Status.DONE and self.completed_at is None:
            self.completed_at = timezone.now()
        elif self.status != self.Status.DONE:
            self.completed_at = None
        super().save(*args, **kwargs)
        # The assignee must be able to open the project
        if self.assignee_id:
            self.project.members.add(self.assignee_id)

    def is_overdue(self):
        return self.due_date is not None and self.status != self.Status.DONE and self.due_date < timezone.localdate()

    def is_due_soon(self):
        if self.due_date is None or self.status == self.Status.DONE:
            return False
        days = (self.due_date - timezone.localdate()).days
        return 0 <= days <= 2

    def priority_tone(self):
        return {"urgent": "high", "high": "warning", "normal": "info", "low": "muted"}[self.priority]

    def can_view(self, user):
        return self.assignee_id == user.pk or self.project.can_view(user)

    def can_manage(self, user):
        return self.project.can_manage(user)

    def allowed_statuses(self, user):
        """The statuses this user may move the task to."""
        if self.can_manage(user):
            return list(self.Status.choices)
        if self.assignee_id == user.pk and self.status != self.Status.DONE:
            return [(value, label) for value, label in self.Status.choices if value in self.ASSIGNEE_STATUSES]
        return []


class TaskComment(models.Model):
    task = models.ForeignKey(Task, models.CASCADE, related_name="comments", verbose_name="المهمة")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, verbose_name="الكاتب")
    # Empty only when the comment has files
    text = models.TextField("النص", blank=True)
    created_at = models.DateTimeField("الوقت", auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        verbose_name = "تعليق على مهمة"
        verbose_name_plural = "تعليقات المهام"

    def __str__(self):
        return self.text[:80]


class TaskFile(Attachment):
    """A file on the task itself (comment is empty) or on one of its comments."""

    task = models.ForeignKey(Task, models.CASCADE, related_name="files", verbose_name="المهمة")
    comment = models.ForeignKey(
        TaskComment, models.CASCADE, null=True, blank=True, related_name="files", verbose_name="التعليق"
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.SET_NULL, null=True, related_name="+", verbose_name="رفعه"
    )

    class Meta(Attachment.Meta):
        verbose_name = "مرفق مهمة"
        verbose_name_plural = "مرفقات المهام"

    @property
    def url(self):
        return reverse("projects:task_file", args=[self.task_id, self.pk])

    @property
    def delete_url(self):
        return reverse("projects:task_file_delete", args=[self.task_id, self.pk])
