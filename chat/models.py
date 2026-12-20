"""Private company conversations and their messages."""

from datetime import datetime, timezone as dt_timezone

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.signals import m2m_changed
from django.dispatch import receiver
from django.db.models import Exists, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.utils import timezone

from accounts.attachments import Attachment
from accounts.models import Company, Employee


# "Never read": any message is newer than this
EPOCH = datetime(2000, 1, 1, tzinfo=dt_timezone.utc)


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
    # Empty only when the message has files (MessageForm checks this)
    text = models.TextField("النص", blank=True)
    created_at = models.DateTimeField("تاريخ الإرسال", auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        verbose_name = "رسالة"
        verbose_name_plural = "الرسائل"

    def __str__(self):
        return self.preview[:80]

    @property
    def preview(self):
        """One line for the conversation list and the AI helpers."""
        return self.text or "📎 مرفق"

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


class MessageFile(Attachment):
    message = models.ForeignKey(Message, models.CASCADE, related_name="files", verbose_name="الرسالة")

    class Meta(Attachment.Meta):
        verbose_name = "مرفق رسالة"
        verbose_name_plural = "مرفقات الرسائل"

    @property
    def url(self):
        return reverse("chat:file", args=[self.message.conversation_id, self.pk])


class ReadState(models.Model):
    """When each participant last opened a conversation (for the unread badge)."""

    conversation = models.ForeignKey(Conversation, models.CASCADE, related_name="read_states")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="+")
    last_read_at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["conversation", "user"], name="one_read_state_per_user")]


def mark_read(conversation, user):
    ReadState.objects.update_or_create(conversation=conversation, user=user, defaults={"last_read_at": timezone.now()})


def with_unread(conversations, user):
    """Annotate each conversation with has_unread: a message from someone else after my last visit."""
    last_read = ReadState.objects.filter(conversation=OuterRef("pk"), user=user).values("last_read_at")[:1]
    newer = Message.objects.filter(
        conversation=OuterRef("pk"),
        created_at__gt=Coalesce(OuterRef("last_read"), Value(EPOCH)),
    ).exclude(sender=user)
    return conversations.annotate(last_read=Subquery(last_read)).annotate(has_unread=Exists(newer))


def unread_conversations_count(user):
    return with_unread(user.conversations.all(), user).filter(has_unread=True).count()
