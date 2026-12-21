"""Request workflows. Call perform() for actions instead of assigning status."""

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from accounts.models import Company, Employee


class Request(models.Model):
    class Type(models.TextChoices):
        LEAVE = "leave", _("إجازة")
        IT = "it", _("بلاغ تقني")
        CERTIFICATE = "certificate", _("شهادة")
        REVIEW = "review", _("تقييم شهري")
        RESIGNATION = "resignation", _("استقالة")
        TRAINING = "training", _("تدريب وتطوير")

    class Status(models.TextChoices):
        PENDING_MANAGER = "pending_manager", _("بانتظار المدير")
        PENDING_HR = "pending_hr", _("بانتظار HR")
        APPROVED = "approved", _("معتمدة")
        CANCELLED = "cancelled", _("ملغاة")
        NEW = "new", _("جديد")
        IN_PROGRESS = "in_progress", _("قيد العمل")
        WAITING_EMPLOYEE = "waiting_employee", _("بانتظار رد الموظف")
        RESOLVED = "resolved", _("تم الحل")
        CLOSED = "closed", _("مغلق")
        READY = "ready", _("جاهزة للتحميل")
        REJECTED = "rejected", _("مرفوض")

    class Priority(models.TextChoices):
        LOW = "low", _("منخفضة")
        NORMAL = "normal", _("عادية")
        HIGH = "high", _("عالية")

    company = models.ForeignKey(Company, models.CASCADE, related_name="requests", verbose_name="الشركة")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="requests", verbose_name="صاحب الطلب")
    type = models.CharField("نوع الطلب", max_length=20, choices=Type.choices)
    title = models.CharField("العنوان", max_length=150)
    description = models.TextField("الوصف", blank=True)
    # save() chooses the initial status when creating a request.
    status = models.CharField("الحالة", max_length=20, choices=Status.choices, blank=True)
    current_assignee = models.ForeignKey(settings.AUTH_USER_MODEL, models.SET_NULL, null=True, blank=True, related_name="assigned_requests", verbose_name="المسؤول الحالي")
    priority = models.CharField("الأولوية", max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    # Never expose this file through a public media URL; downloads need can_view().
    attachment = models.FileField("المرفق الخاص", upload_to="attachments/%Y/%m/", blank=True)
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)
    updated_at = models.DateTimeField("آخر تحديث", auto_now=True)

    OPEN_STATUSES = ("pending_manager", "pending_hr", "new", "in_progress", "waiting_employee", "resolved")

    # Plain string keys mirror the database values. Normalize lookups with str().
    # TextChoices are string enums; they do NOT hash by member name.
    TRANSITIONS = {
        ("leave", "pending_manager", "approve"): ("pending_hr", "manager", False),
        ("leave", "pending_manager", "reject"): ("rejected", "manager", True),
        ("leave", "pending_manager", "cancel"): ("cancelled", "owner", False),
        ("leave", "pending_hr", "hr_approve"): ("approved", "hr", False),
        ("leave", "pending_hr", "hr_reject"): ("rejected", "hr", True),
        **{(kind, "pending_manager", action): result for kind in ("review", "resignation", "training") for action, result in {
            "approve": ("pending_hr", "manager", False),
            "reject": ("rejected", "manager", True),
        }.items()},
        **{(kind, "pending_hr", action): result for kind in ("review", "resignation", "training") for action, result in {
            "hr_approve": ("approved", "hr", False),
            "hr_reject": ("rejected", "hr", True),
        }.items()},
        ("it", "new", "take"): ("in_progress", "it", False),
        ("it", "in_progress", "ask"): ("waiting_employee", "assignee", True),
        ("it", "in_progress", "resolve"): ("resolved", "assignee", False),
        ("it", "resolved", "confirm"): ("closed", "owner", False),
        ("it", "resolved", "reopen"): ("in_progress", "owner", True),
        ("certificate", "pending_hr", "issue"): ("ready", "hr", False),
        ("certificate", "pending_hr", "hr_reject"): ("rejected", "hr", True),
    }
    ACTION_LABELS = {
        "approve": "موافقة وتحويل لـ HR", "reject": "رفض", "cancel": "إلغاء الطلب",
        "hr_approve": "اعتماد الإجازة", "hr_reject": "رفض", "take": "استلام البلاغ",
        "ask": "سؤال الموظف", "resolve": "تم الحل", "confirm": "تم، أغلق البلاغ",
        "reopen": "المشكلة باقية", "issue": "إصدار الشهادة",
    }

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "طلب"
        verbose_name_plural = "الطلبات"
        permissions = [
            ("approve_leave", "يقدر يوافق على إجازات فريقه"),
            ("finalize_leave", "يقدر يعتمد الإجازات (HR)"),
            ("handle_it", "يقدر يعالج البلاغات التقنية"),
            ("issue_certificate", "يقدر يصدر الشهادات"),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("workflow:request_detail", args=[self.pk])

    @classmethod
    def initial_status(cls, type_, creator_employee):
        if type_ == cls.Type.LEAVE:
            return cls.Status.PENDING_HR if creator_employee.role == Employee.Role.MANAGER else cls.Status.PENDING_MANAGER
        if type_ == cls.Type.IT:
            return cls.Status.NEW
        if type_ == cls.Type.CERTIFICATE:
            return cls.Status.PENDING_HR
        if type_ in (cls.Type.REVIEW, cls.Type.RESIGNATION, cls.Type.TRAINING):
            return cls.Status.PENDING_HR if creator_employee.role == Employee.Role.MANAGER else cls.Status.PENDING_MANAGER
        raise ValidationError("نوع الطلب غير صحيح.")

    @staticmethod
    def approving_manager_for(employee):
        managers = Employee.objects.filter(company_id=employee.company_id, role=Employee.Role.MANAGER).exclude(user_id=employee.user_id)
        if employee.department_id and employee.department.manager_id:
            manager = managers.filter(user_id=employee.department.manager_id).first()
            if manager:
                return manager.user
        manager = managers.select_related("user").order_by("pk").first()
        return manager.user if manager else None

    @staticmethod
    def _employee_for(user):
        if not user or not user.is_authenticated or not user.is_active:
            return None
        # Query afresh: cached user.employee may refer to an old company or role.
        return Employee.objects.filter(user_id=user.pk).select_related("department").first()

    def _is_actor(self, user, who):
        employee = self._employee_for(user)
        if not employee or employee.company_id != self.company_id:
            return False
        owner = user.pk == self.created_by_id
        if who == "owner":
            return owner
        if who == "assignee":
            return user.pk == self.current_assignee_id
        if who == "manager":
            return not owner and user.pk == self.current_assignee_id and user.has_perm("workflow.approve_leave")
        if who == "hr":
            permission = "workflow.issue_certificate" if self.type == self.Type.CERTIFICATE else "workflow.finalize_leave"
            return not owner and user.has_perm(permission)
        return who == "it" and user.has_perm("workflow.handle_it")

    def available_actions(self, user):
        return [
            (action, self._action_label(action), needs_note)
            for (type_, status, action), (_, who, needs_note) in self.TRANSITIONS.items()
            if (type_, status) == (str(self.type), str(self.status)) and self._is_actor(user, who)
        ]

    def _action_label(self, action):
        if action == "hr_approve" and self.type != self.Type.LEAVE:
            return "اعتماد الطلب"
        if action == "approve" and self.type != self.Type.LEAVE:
            return "موافقة وتحويل للموارد البشرية"
        return self.ACTION_LABELS[action]

    def clean(self):
        super().clean()
        owner = Employee.objects.filter(user_id=self.created_by_id, company_id=self.company_id).first()
        if not owner:
            raise ValidationError("صاحب الطلب يجب أن يكون موظفاً في نفس الشركة.")
        if self.current_assignee_id and not Employee.objects.filter(user_id=self.current_assignee_id, company_id=self.company_id).exists():
            raise ValidationError("المسؤول يجب أن يكون موظفاً في نفس الشركة.")

    def save(self, *args, **kwargs):
        # Record creation too: a request with two approvals has three history rows.
        creating = self._state.adding
        with transaction.atomic():
            if creating:
                employee = Employee.objects.get(user_id=self.created_by_id)
                initial = self.initial_status(self.type, employee)
                no_manager_fallback = (
                    initial == self.Status.PENDING_MANAGER
                    and self.status == self.Status.PENDING_HR
                    and self.approving_manager_for(employee) is None
                )
                if self.status and self.status != initial and not no_manager_fallback:
                    raise ValidationError("يجب إنشاء الطلب في حالته الأولية.")
                self.status = self.Status.PENDING_HR if no_manager_fallback else initial
                if initial == self.Status.PENDING_MANAGER:
                    self.current_assignee = self.approving_manager_for(employee)
            else:
                original = type(self).objects.select_for_update().get(pk=self.pk)
                if any(getattr(self, field) != getattr(original, field) for field in ("company_id", "created_by_id", "type", "status")):
                    raise ValidationError("لا يمكن تغيير هوية الطلب أو حالته مباشرة؛ استخدم perform().")
            self.full_clean()
            super().save(*args, **kwargs)
            if creating:
                StatusChange.objects.create(request=self, from_status="", to_status=self.status, changed_by=self.created_by)

    def perform(self, action, user, note="", file=None):
        note = note.strip()
        with transaction.atomic():
            current = type(self).objects.select_for_update().get(pk=self.pk)
            if current.status != self.status:
                raise ValidationError("تغيرت حالة الطلب؛ حدّث الصفحة وحاول مجدداً.")
            transition = self.TRANSITIONS.get((str(current.type), str(current.status), action))
            if transition is None:
                raise ValidationError("هذا الإجراء غير متاح في الحالة الحالية.")
            to_status, who, needs_note = transition
            if not current._is_actor(user, who):
                raise ValidationError("ليس لديك صلاحية لتنفيذ هذا الإجراء.")
            if needs_note and not note:
                raise ValidationError("يجب كتابة سبب أو ملاحظة لهذا الإجراء.")
            if action == "issue" and not file:
                raise ValidationError("يجب إرفاق ملف الشهادة.")
            # Reviews, resignations and training have no leave details or balance.
            if action == "hr_approve" and current.type == self.Type.LEAVE:
                # Serialize approvals for the same employee, including different requests.
                employee = Employee.objects.select_for_update().get(user_id=current.created_by_id)
                try:
                    leave = current.leave
                except ObjectDoesNotExist:
                    raise ValidationError("تفاصيل الإجازة غير موجودة.")
                leave.full_clean()
                if leave.deducts_balance():
                    if leave.days() > employee.leave_balance:
                        raise ValidationError("رصيد الإجازات غير كافٍ.")
                    # update() avoids unrelated role/group synchronization in Employee.save().
                    Employee.objects.filter(pk=employee.pk).update(leave_balance=employee.leave_balance - leave.days())
            from_status = current.status
            current.status = to_status
            if action == "take":
                current.current_assignee = user
            elif action in {"approve", "reject", "hr_reject", "hr_approve", "cancel", "confirm", "issue"}:
                current.current_assignee = None
            if action == "issue":
                current.attachment = file
            # Bypass our direct-status guard only here, after checking the transition.
            models.Model.save(current, update_fields=["status", "current_assignee", "attachment", "updated_at"])
            StatusChange.objects.create(request=current, from_status=from_status, to_status=to_status, changed_by=user, note=note)
            if note:
                Comment.objects.create(request=current, author=user, text=note)
        self.refresh_from_db()
        return self.status

    def employee_replied(self, user):
        with transaction.atomic():
            current = type(self).objects.select_for_update().get(pk=self.pk)
            if current.type != self.Type.IT or current.status != self.Status.WAITING_EMPLOYEE or not current._is_actor(user, "owner"):
                return False
            current.status = self.Status.IN_PROGRESS
            models.Model.save(current, update_fields=["status", "updated_at"])
            StatusChange.objects.create(request=current, from_status=self.Status.WAITING_EMPLOYEE, to_status=current.status, changed_by=user)
        self.refresh_from_db()
        return True

    def can_view(self, user):
        employee = self._employee_for(user)
        if not employee or employee.company_id != self.company_id:
            return False
        if user.pk in (self.created_by_id, self.current_assignee_id):
            return True
        if self.type == self.Type.LEAVE:
            if user.has_perm("workflow.finalize_leave"):
                return True
            owner = Employee.objects.select_related("department").get(user_id=self.created_by_id)
            manager = self.approving_manager_for(owner)
            return user.has_perm("workflow.approve_leave") and (
                (manager is not None and manager.pk == user.pk)
                or self.history.filter(changed_by=user).exclude(from_status="").exists()
            )
        if self.type == self.Type.IT:
            return user.has_perm("workflow.handle_it")
        if self.type == self.Type.CERTIFICATE:
            return user.has_perm("workflow.issue_certificate")
        return user.has_perm("workflow.approve_leave") or user.has_perm("workflow.finalize_leave")

    def can_edit(self, user):
        if self.type in (self.Type.REVIEW, self.Type.RESIGNATION, self.Type.TRAINING):
            return False
        initial = self.status in (self.Status.PENDING_MANAGER, self.Status.NEW) or (self.type == self.Type.CERTIFICATE and self.status == self.Status.PENDING_HR)
        return self._is_actor(user, "owner") and initial and not self.history.exclude(from_status="").exists()

    def is_open(self):
        return self.status in self.OPEN_STATUSES

    def status_tone(self):
        if self.status in (self.Status.APPROVED, self.Status.READY, self.Status.CLOSED):
            return "success"
        if self.status in (self.Status.REJECTED, self.Status.CANCELLED):
            return "muted"
        if self.status in (self.Status.PENDING_MANAGER, self.Status.PENDING_HR, self.Status.WAITING_EMPLOYEE):
            return "warning"
        return "info"

    def steps(self):
        paths = {
            "leave": [("pending_manager", "المدير"), ("pending_hr", "HR"), ("approved", "معتمدة")],
            "it": [("new", "جديد"), ("in_progress", "قيد العمل"), ("resolved", "تم الحل"), ("closed", "مغلق")],
            "certificate": [("pending_hr", "عند HR"), ("ready", "جاهزة")],
            "review": [("pending_manager", "المدير"), ("pending_hr", "HR"), ("approved", "تم التقييم")],
            "resignation": [("pending_manager", "المدير"), ("pending_hr", "HR"), ("approved", "مكتملة")],
            "training": [("pending_manager", "المدير"), ("pending_hr", "HR"), ("approved", "معتمد")],
        }
        path = paths.get(str(self.type), [])
        status = "in_progress" if self.status == self.Status.WAITING_EMPLOYEE else str(self.status)
        positions = [value for value, _ in path]
        position = positions.index(status) if status in positions else -1
        return [(label, "done" if index < position else "current" if index == position else "todo") for index, (_, label) in enumerate(path)]


class LeaveDetails(models.Model):
    class LeaveType(models.TextChoices):
        ANNUAL = "annual", "سنوية"
        SICK = "sick", "مرضية"
        EMERGENCY = "emergency", "اضطرارية"
        UNPAID = "unpaid", "بدون راتب"

    request = models.OneToOneField(Request, models.CASCADE, related_name="leave", verbose_name="الطلب")
    start_date = models.DateField("تاريخ البداية")
    end_date = models.DateField("تاريخ النهاية")
    leave_type = models.CharField("نوع الإجازة", max_length=10, choices=LeaveType.choices, default=LeaveType.ANNUAL)

    class Meta:
        verbose_name = "تفاصيل إجازة"
        verbose_name_plural = "تفاصيل الإجازات"
        constraints = [models.CheckConstraint(condition=models.Q(end_date__gte=models.F("start_date")), name="leave_end_not_before_start")]

    def __str__(self):
        return f"{self.request}: {self.start_date} – {self.end_date}"

    def days(self):
        return (self.end_date - self.start_date).days + 1

    def deducts_balance(self):
        return self.leave_type == self.LeaveType.ANNUAL

    @staticmethod
    def active_overlaps(user, start, end, exclude_request_id=None):
        leaves = LeaveDetails.objects.filter(request__created_by=user, request__status__in=["pending_manager", "pending_hr", "approved"], start_date__lte=end, end_date__gte=start)
        if exclude_request_id is not None:
            leaves = leaves.exclude(request_id=exclude_request_id)
        return leaves

    def clean(self):
        super().clean()
        if not self.start_date or not self.end_date or not self.request_id:
            return
        if self.request.type != Request.Type.LEAVE:
            raise ValidationError("تفاصيل الإجازة تتطلب طلب إجازة.")
        if self._state.adding and self.start_date < timezone.localdate():
            raise ValidationError("ما ينفع إنشاء طلب إجازة بتاريخ مضى.")
        if self.end_date < self.start_date:
            raise ValidationError("تاريخ النهاية يجب ألا يسبق تاريخ البداية.")
        if self.request.status in ("pending_manager", "pending_hr", "approved"):
            if self.active_overlaps(self.request.created_by, self.start_date, self.end_date, self.request_id).exists():
                raise ValidationError("لديك إجازة أخرى تتداخل مع هذه الفترة.")
            if self.deducts_balance() and self.request.status != "approved":
                balance = Employee.objects.get(user_id=self.request.created_by_id).leave_balance
                if self.days() > balance:
                    raise ValidationError("عدد الأيام يتجاوز رصيد الإجازات.")

    def save(self, *args, **kwargs):
        with transaction.atomic():
            # All leave submissions for this owner share the same employee lock.
            Employee.objects.select_for_update().get(user_id=self.request.created_by_id)
            if not self._state.adding and not self.request.can_edit(self.request.created_by):
                raise ValidationError("لا يمكن تعديل تفاصيل الإجازة بعد بدء معالجتها.")
            self.full_clean()
            super().save(*args, **kwargs)

    def team_overlaps(self):
        employee = Employee.objects.get(user_id=self.request.created_by_id)
        leaves = LeaveDetails.objects.filter(request__company_id=self.request.company_id, request__status="approved", start_date__lte=self.end_date, end_date__gte=self.start_date).exclude(request__created_by_id=employee.user_id)
        if employee.department_id:
            leaves = leaves.filter(request__created_by__employee__department_id=employee.department_id)
        return leaves


class Comment(models.Model):
    request = models.ForeignKey(Request, models.CASCADE, related_name="comments", verbose_name="الطلب")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, verbose_name="الكاتب")
    text = models.TextField("النص")
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        verbose_name = "تعليق"
        verbose_name_plural = "التعليقات"

    def __str__(self):
        return self.text[:80]

    def clean(self):
        super().clean()
        if self.request_id and self.author_id and not self.request.can_view(self.author):
            raise ValidationError("ليس لديك صلاحية للتعليق على هذا الطلب.")

    def save(self, *args, **kwargs):
        creating = self._state.adding
        with transaction.atomic():
            self.full_clean()
            super().save(*args, **kwargs)
            if creating:
                self.request.employee_replied(self.author)


class StatusChange(models.Model):
    request = models.ForeignKey(Request, models.CASCADE, related_name="history", verbose_name="الطلب")
    from_status = models.CharField("الحالة السابقة", max_length=20, choices=Request.Status.choices, blank=True)
    to_status = models.CharField("الحالة الجديدة", max_length=20, choices=Request.Status.choices)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.SET_NULL, null=True, blank=True, verbose_name="غيّرها")
    note = models.TextField("الملاحظة", blank=True)
    created_at = models.DateTimeField("تاريخ التغيير", auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        verbose_name = "تغيير حالة"
        verbose_name_plural = "سجل تغييرات الحالات"

    def __str__(self):
        return f"{self.from_status} → {self.to_status}"
