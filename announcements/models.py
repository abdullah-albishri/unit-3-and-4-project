"""Company announcements, optionally for one department only."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse

from accounts.models import Company, Department


class AnnouncementQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Announcements this user's company published for everyone or for their department."""
        employee = getattr(user, "employee", None)
        if employee is None:
            return self.none()
        audience = Q(department=None) | Q(author=user)
        if employee.department_id:
            audience |= Q(department_id=employee.department_id)
        return self.filter(audience, company_id=employee.company_id)


class Announcement(models.Model):
    company = models.ForeignKey(Company, models.CASCADE, related_name="announcements", verbose_name="الشركة")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.SET_NULL, null=True, related_name="announcements", verbose_name="الناشر"
    )
    title = models.CharField("العنوان", max_length=200)
    body = models.TextField("نص الإعلان")
    department = models.ForeignKey(
        Department, models.SET_NULL, null=True, blank=True, related_name="announcements",
        verbose_name="موجّه إلى",
    )
    pinned = models.BooleanField("تثبيت في الأعلى", default=False)
    created_at = models.DateTimeField("تاريخ النشر", auto_now_add=True)
    updated_at = models.DateTimeField("آخر تعديل", auto_now=True)
    readers = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through="AnnouncementRead", related_name="read_announcements", blank=True
    )

    objects = AnnouncementQuerySet.as_manager()

    class Meta:
        ordering = ["-pinned", "-created_at", "-pk"]
        verbose_name = "إعلان"
        verbose_name_plural = "الإعلانات"

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("announcements:detail", args=[self.pk])

    def audience_label(self):
        return f"قسم {self.department.name}" if self.department_id else "كل الشركة"

    def audience(self):
        """The users who should see it."""
        employees = self.company.employees.select_related("user").filter(user__is_active=True)
        if self.department_id:
            employees = employees.filter(department_id=self.department_id)
        return [employee.user for employee in employees]

    def can_edit(self, user):
        employee = getattr(user, "employee", None)
        if employee is None or employee.company_id != self.company_id:
            return False
        return self.author_id == user.pk or user.has_perm("announcements.change_announcement")

    def can_delete(self, user):
        employee = getattr(user, "employee", None)
        if employee is None or employee.company_id != self.company_id:
            return False
        return self.author_id == user.pk or user.has_perm("announcements.delete_announcement")


class AnnouncementRead(models.Model):
    announcement = models.ForeignKey(Announcement, models.CASCADE, related_name="reads")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="+")
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["announcement", "user"], name="one_read_per_user")]


def unread_announcements_count(user):
    return Announcement.objects.visible_to(user).exclude(author=user).exclude(reads__user=user).count()
