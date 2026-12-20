"""In-app notifications (the bell in the top bar)."""

from django.conf import settings
from django.db import models

from accounts.models import Company


class Notification(models.Model):
    class Kind(models.TextChoices):
        REQUEST = "request", "طلب"
        TASK = "task", "مهمة"
        PROJECT = "project", "مشروع"
        ANNOUNCEMENT = "announcement", "إعلان"
        TEAM = "team", "الفريق"

    company = models.ForeignKey(Company, models.CASCADE, related_name="notifications", verbose_name="الشركة")
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.CASCADE, related_name="notifications", verbose_name="المستلم"
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.SET_NULL, null=True, blank=True,
        related_name="+", verbose_name="بواسطة",
    )
    kind = models.CharField("النوع", max_length=20, choices=Kind.choices)
    title = models.CharField("العنوان", max_length=200)
    body = models.TextField("التفاصيل", blank=True)
    # A path inside the site, e.g. /app/requests/12/
    url = models.CharField("الرابط", max_length=300, blank=True)
    is_read = models.BooleanField("مقروء", default=False)
    created_at = models.DateTimeField("الوقت", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "تنبيه"
        verbose_name_plural = "التنبيهات"
        indexes = [models.Index(fields=["recipient", "is_read"])]

    def __str__(self):
        return self.title
