"""
Models for companies, plans, employees, invitations and payments.

Code and comments are in English; verbose_name values are in Arabic
because they are shown to users in forms and in the admin.
"""

import uuid
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone

from .uploads import photo_path


# =============================================================================
# Plans and companies
# =============================================================================

class Plan(models.Model):
    """A paid subscription plan (e.g. Basic, Pro)."""

    name = models.CharField("اسم الباقة", max_length=100)
    price = models.DecimalField("السعر الشهري (ريال)", max_digits=8, decimal_places=2)
    max_employees = models.PositiveIntegerField("الحد الأقصى للموظفين", null=True, blank=True)

    class Meta:
        ordering = ["price"]
        verbose_name = "باقة"
        verbose_name_plural = "الباقات"

    def __str__(self):
        return f"{self.name} ({self.price} ر.س)"

    @property
    def amount_halalas(self):
        """Price in halalas (1 SAR = 100 halalas), the unit Moyasar expects."""
        return int(self.price * 100)


# A company with no active subscription can have at most this many employees.
FREE_PLAN_LIMIT = 5


def ensure_default_plans():
    """Create any missing default plans without changing existing company plans."""
    Plan.objects.get_or_create(
        max_employees=20,
        defaults={"name": "الأساسية", "price": Decimal("49.00")},
    )
    Plan.objects.get_or_create(
        max_employees=100,
        defaults={"name": "الاحترافية", "price": Decimal("99.00")},
    )
    Plan.objects.get_or_create(
        name="المؤسسات",
        defaults={"price": Decimal("199.00"), "max_employees": None},
    )


class Company(models.Model):
    """A customer company. Every employee and record belongs to one company."""

    name = models.CharField("اسم الشركة", max_length=200)
    plan = models.ForeignKey(
        Plan,
        on_delete=models.SET_NULL,  # deleting a plan must not delete companies
        null=True,
        blank=True,
        related_name="companies",
        verbose_name="الباقة",
    )
    subscription_ends = models.DateField("نهاية الاشتراك", null=True, blank=True)
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)

    class Meta:
        verbose_name = "شركة"
        verbose_name_plural = "الشركات"

    def __str__(self):
        return self.name

    def has_active_subscription(self):
        """True if the company has a plan and it has not expired yet."""
        return (
            self.plan is not None
            and self.subscription_ends is not None
            and self.subscription_ends >= timezone.localdate()
        )

    def employee_limit(self):
        """How many seats the company may use right now."""
        if self.has_active_subscription():
            return self.plan.max_employees
        return FREE_PLAN_LIMIT

    def seats_used(self):
        """Current employees + invitations not accepted yet (they reserve a seat)."""
        pending = self.invitations.filter(accepted=False).count()
        return self.employees.count() + pending

    def has_free_seat(self):
        """True if one more employee can be invited."""
        limit = self.employee_limit()
        return limit is None or self.seats_used() < limit


class Department(models.Model):
    """A department inside a company (e.g. Sales, Finance)."""

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="departments",
        verbose_name="الشركة",
    )
    name = models.CharField("اسم القسم", max_length=100)
    description = models.TextField("وصف القسم", blank=True)
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,  # if the manager leaves, keep the department
        null=True,
        blank=True,
        related_name="managed_departments",
        verbose_name="مدير القسم",
    )

    class Meta:
        ordering = ["name"]
        verbose_name = "قسم"
        verbose_name_plural = "الأقسام"
        constraints = [
            # Two companies may both have "Sales", but one company cannot have it twice
            models.UniqueConstraint(
                fields=["company", "name"], name="unique_department_per_company"
            ),
        ]

    def __str__(self):
        return f"{self.name} — {self.company}"


# =============================================================================
# Employees and roles
# =============================================================================

class Employee(models.Model):
    """Links a Django User to one company, with a role and a leave balance."""

    class Role(models.TextChoices):
        MANAGER = "manager", "مدير"
        HR = "hr", "موارد بشرية"
        IT = "it", "تقنية المعلومات"
        STAFF = "staff", "موظف"

    # OneToOne (not ForeignKey): one user belongs to exactly one company,
    # so request.user.employee.company always gives a single company.
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="employee",
        verbose_name="المستخدم",
    )
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="employees",
        verbose_name="الشركة",
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employees",
        verbose_name="القسم",
    )
    role = models.CharField(
        "الدور", max_length=10, choices=Role.choices, default=Role.STAFF
    )
    job_title = models.CharField("المسمى الوظيفي", max_length=100, blank=True)
    phone = models.CharField(
        "رقم الجوال", max_length=20, blank=True,
        validators=[RegexValidator(r"^\+?[0-9 ]{9,19}$", "اكتب رقم جوال صحيح، مثل 0551234567 أو ‎+966551234567.")],
    )
    bio = models.TextField("نبذة", max_length=500, blank=True)
    leave_balance = models.PositiveIntegerField("رصيد الإجازات (أيام)", default=21)
    # Private file, shown only through views.employee_photo
    photo = models.FileField("الصورة الشخصية", upload_to=photo_path, blank=True)
    linkedin = models.URLField("لينكدإن", blank=True)
    twitter = models.URLField("إكس (تويتر)", blank=True)
    instagram = models.URLField("إنستقرام", blank=True)
    facebook = models.URLField("فيسبوك", blank=True)

    class Meta:
        verbose_name = "موظف"
        verbose_name_plural = "الموظفون"
        permissions = [
            ("invite_employee", "يقدر يدعو موظفين"),
            ("manage_team", "يقدر يغيّر أدوار الموظفين وأقسامهم"),
        ]

    def __str__(self):
        return f"{self.display_name} ({self.get_role_display()})"

    @property
    def display_name(self):
        """Full name if set, otherwise the email."""
        return self.user.get_full_name() or self.user.email

    @property
    def initial(self):
        """First letter of the display name, for the avatar circle."""
        return self.display_name[:1].upper()

    @property
    def photo_url(self):
        """Link to the photo, or "". ?v= changes with every new photo, so browsers don't show the old one."""
        if not self.photo:
            return ""
        version = self.photo.name.rsplit("/", 1)[-1][:8]
        return f"{reverse('accounts:employee_photo', args=[self.pk])}?v={version}"

    @property
    def social_links(self):
        """Every social network as (icon name, label, url). The url is "" when not filled in."""
        return [
            ("linkedin", "لينكدإن", self.linkedin),
            ("twitter", "إكس", self.twitter),
            ("instagram", "إنستقرام", self.instagram),
            ("facebook", "فيسبوك", self.facebook),
        ]

    @property
    def whatsapp_number(self):
        """The phone in international form for wa.me links: 0551234567 -> 966551234567."""
        digits = "".join(ch for ch in self.phone if ch.isdigit())
        if digits.startswith("05") and len(digits) == 10:
            return "966" + digits[1:]
        return digits

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # Keep the user's Django groups in step with the role after every save
        self.sync_groups()

    def sync_groups(self):
        """Put the user in the group that matches their role, and no other role group."""
        groups = ensure_role_groups()
        # Remove every role group first (the role may have changed)
        self.user.groups.remove(*groups.values())
        # Staff has no group: they only have the basics every employee has
        if self.role in groups:
            self.user.groups.add(groups[self.role])


@receiver(post_delete, sender=Employee)
def delete_photo_file(sender, instance, **kwargs):
    """Django keeps files on disk when a row is deleted, so remove the photo too."""
    if instance.photo:
        instance.photo.delete(save=False)


# Permissions each role gets, as "app_label.codename".
# Keys are PLAIN STRINGS, not Employee.Role members: TextChoices members hash
# by their name, so ROLE_PERMISSIONS[employee.role] with the stored string
# "manager" would not find a key written as Employee.Role.MANAGER.
_ANNOUNCEMENT_PERMISSIONS = [
    "announcements.add_announcement",
    "announcements.change_announcement",
    "announcements.delete_announcement",
]

ROLE_PERMISSIONS = {
    "manager": [
        "workflow.approve_leave",
        "accounts.invite_employee",
        "accounts.manage_team",
        "projects.manage_projects",
        *_ANNOUNCEMENT_PERMISSIONS,
    ],
    "hr": [
        "workflow.finalize_leave",
        "workflow.issue_certificate",
        "accounts.invite_employee",
        "accounts.manage_team",
        *_ANNOUNCEMENT_PERMISSIONS,
    ],
    "it": [
        "workflow.handle_it",
        *_ANNOUNCEMENT_PERMISSIONS,
    ],
}


def ensure_role_groups():
    """
    Create one Group per role with its permissions, and return {role: Group}.

    Safe to call many times (idempotent). Permissions whose app is not
    installed yet (workflow, announcements) are skipped instead of crashing,
    and the group picks them up on a later call once they exist.
    """
    groups = {}
    for role, perm_names in ROLE_PERMISSIONS.items():
        group, _ = Group.objects.get_or_create(name=role)

        wanted = set()
        for name in perm_names:
            app_label, codename = name.split(".")
            perm = Permission.objects.filter(
                content_type__app_label=app_label, codename=codename
            ).first()
            if perm is not None:  # skip permissions that don't exist yet
                wanted.add(perm)

        # Only write to the database when something actually changed
        if set(group.permissions.all()) != wanted:
            group.permissions.set(wanted)

        groups[role] = group
    return groups


# =============================================================================
# Invitations
# =============================================================================

class Invitation(models.Model):
    """An invitation for one email to join a company through a unique link."""

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="invitations",
        verbose_name="الشركة",
    )
    email = models.EmailField("البريد الإلكتروني")
    role = models.CharField(
        "الدور", max_length=10, choices=Employee.Role.choices, default=Employee.Role.STAFF
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invitations",
        verbose_name="القسم",
    )
    # The token is the secret in the join link: random and impossible to guess.
    token = models.UUIDField("رمز الدعوة", default=uuid.uuid4, unique=True, editable=False)
    accepted = models.BooleanField("تم القبول", default=False)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sent_invitations",
        verbose_name="أرسلها",
    )
    created_at = models.DateTimeField("تاريخ الإرسال", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "دعوة"
        verbose_name_plural = "الدعوات"

    def __str__(self):
        return f"{self.email} → {self.company}"


# =============================================================================
# Payments
# =============================================================================

class Payment(models.Model):
    """One subscription payment made through Moyasar."""

    class Status(models.TextChoices):
        PENDING = "pending", "قيد الانتظار"
        PAID = "paid", "مدفوع"
        FAILED = "failed", "فشل"

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="payments",
        verbose_name="الشركة",
    )
    plan = models.ForeignKey(
        Plan,
        on_delete=models.PROTECT,  # a plan with payments cannot be deleted
        related_name="payments",
        verbose_name="الباقة",
    )
    amount = models.PositiveIntegerField("المبلغ (هللة)")
    # Unique so one paid Moyasar transaction can't be reused for a second subscription.
    moyasar_id = models.CharField(
        "رقم العملية في ميسّر", max_length=100, unique=True, null=True, blank=True
    )
    status = models.CharField(
        "الحالة", max_length=10, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "عملية دفع"
        verbose_name_plural = "عمليات الدفع"

    def __str__(self):
        return f"{self.company} — {self.amount_riyals} ر.س ({self.get_status_display()})"

    @property
    def amount_riyals(self):
        """Amount converted from halalas to riyals."""
        return self.amount / 100
