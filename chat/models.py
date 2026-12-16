"""Private company conversations and their messages."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.signals import m2m_changed
from django.dispatch import receiver
from django.utils import timezone

from accounts.models import Company, Employee


class Conversation(models.Model):
    company = models.ForeignKey(Company, models.CASCADE, related_name="conversations", verbose_name="الشركة")
    participants = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="conversations", verbose_name="المشاركون")
    is_group = models.BooleanField("محادثة جماعية", default=False)
    name = models.CharField("اسم المجموعة", max_length=150, blank=True)
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)
    updated_at = models.DateTimeField("آخر تحديث", auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-pk"]
        verbose_name = "محادثة"
        verbose_name_plural = "المحادثات"

    def __str__(self):
        return self.name or f"محادثة {self.pk}"

    def title_for(self, user):
        if not user.is_authenticated or not self.participants.filter(pk=user.pk).exists():
            raise ValidationError("لست مشاركاً في هذه المحادثة.")
        if self.is_group and self.name:
            return self.name
        return "، ".join(person.get_full_name() or person.email or person.get_username() for person in self.participants.exclude(pk=user.pk).order_by("pk"))

    def last_message(self):
        return self.messages.order_by("-created_at", "-pk").first()

    def save(self, *args, **kwargs):
        if not self._state.adding and type(self).objects.filter(pk=self.pk).exclude(company_id=self.company_id).exists():
            raise ValidationError("لا يمكن نقل المحادثة إلى شركة أخرى.")
        super().save(*args, **kwargs)


@receiver(m2m_changed, sender=Conversation.participants.through)
def validate_participants(sender, instance, action, reverse, pk_set, **kwargs):
    """Validate both conversation.participants.add() and user.conversations.add()."""
    if action != "pre_add" or not pk_set:
        return
    if reverse:
        employee = Employee.objects.filter(user_id=instance.pk).first()
        valid = employee is not None and not Conversation.objects.filter(pk__in=pk_set).exclude(company_id=employee.company_id).exists()
    else:
        valid = Employee.objects.filter(user_id__in=pk_set, company_id=instance.company_id).count() == len(pk_set)
    if not valid:
        raise ValidationError("جميع المشاركين يجب أن يكونوا من نفس الشركة.")


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, models.CASCADE, related_name="messages", verbose_name="المحادثة")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, verbose_name="المرسل")
    text = models.TextField("النص")
    created_at = models.DateTimeField("تاريخ الإرسال", auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        verbose_name = "رسالة"
        verbose_name_plural = "الرسائل"

    def __str__(self):
        return self.text[:80]

    def clean(self):
        super().clean()
        if not self.conversation_id or not self.sender_id:
            return
        if not Employee.objects.filter(user_id=self.sender_id, company_id=self.conversation.company_id).exists() or not self.conversation.participants.filter(pk=self.sender_id).exists():
            raise ValidationError("المرسل يجب أن يكون مشاركاً ومن نفس الشركة.")

    def save(self, *args, **kwargs):
        with transaction.atomic():
            self.full_clean()
            super().save(*args, **kwargs)
            # auto_now only runs on Conversation.save(), not when a message is saved.
            Conversation.objects.filter(pk=self.conversation_id).update(updated_at=timezone.now())
