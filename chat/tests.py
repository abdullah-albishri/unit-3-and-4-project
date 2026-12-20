from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.test import TestCase

from accounts.models import Company, Employee
from .models import Conversation, Message


class ChatTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="Test")
        self.user = get_user_model().objects.create_user(username="member", first_name="Saleh")
        self.other = get_user_model().objects.create_user(username="other")
        Employee.objects.create(user=self.user, company=self.company)
        Employee.objects.create(user=self.other, company=Company.objects.create(name="Other"))
        self.conversation = Conversation.objects.create(company=self.company)
        self.conversation.participants.add(self.user)

    def test_cross_company_participants_rejected_in_both_directions(self):
        with self.assertRaises(ValidationError), transaction.atomic():
            self.conversation.participants.add(self.other)
        with self.assertRaises(ValidationError), transaction.atomic():
            self.other.conversations.add(self.conversation)

    def test_messages_require_membership_and_update_conversation(self):
        before = self.conversation.updated_at
        with patch("chat.models.timezone.now", return_value=before + timedelta(seconds=1)):
            message = Message.objects.create(conversation=self.conversation, sender=self.user, text="Hello")
        self.conversation.refresh_from_db()
        self.assertGreater(self.conversation.updated_at, before)
        self.assertEqual(self.conversation.last_message(), message)
        with self.assertRaises(ValidationError):
            Message.objects.create(conversation=self.conversation, sender=self.other, text="No")

    def test_group_title(self):
        self.conversation.is_group = True
        self.conversation.name = "Engineering"
        self.assertEqual(self.conversation.title_for(self.user), "Engineering")


class ChatViewTests(TestCase):
    def setUp(self):
        from django.urls import reverse
        from projects.tests import make_user

        self.reverse = reverse
        self.company = Company.objects.create(name="A")
        self.a = make_user(self.company, "a")
        self.b = make_user(self.company, "b")
        self.outsider = make_user(Company.objects.create(name="B"), "z")

    def test_direct_chat_send_poll_and_unread(self):
        from .models import unread_conversations_count

        self.client.force_login(self.a)
        response = self.client.post(self.reverse("chat:direct"), {"user_id": self.b.pk})
        conversation = Conversation.objects.get()
        self.assertRedirects(response, self.reverse("chat:conversation", args=[conversation.pk]))
        # Same pair again opens the same conversation
        self.client.post(self.reverse("chat:direct"), {"user_id": self.b.pk})
        self.assertEqual(Conversation.objects.count(), 1)

        data = self.client.post(self.reverse("chat:send", args=[conversation.pk]), {"text": "<b>hi</b>"},
                                HTTP_X_REQUESTED_WITH="fetch").json()
        self.assertEqual(data["message"]["text"], "<b>hi</b>")
        self.assertEqual(unread_conversations_count(self.b), 1)
        self.assertEqual(unread_conversations_count(self.a), 0)

        self.client.force_login(self.b)
        polled = self.client.get(self.reverse("chat:poll", args=[conversation.pk]) + "?after=0").json()
        self.assertEqual(len(polled["messages"]), 1)
        self.assertEqual(unread_conversations_count(self.b), 0)
        page = self.client.get(self.reverse("chat:conversation", args=[conversation.pk]))
        self.assertContains(page, "&lt;b&gt;hi&lt;/b&gt;")

    def test_cannot_chat_across_companies_or_read_others(self):
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(self.reverse("chat:direct"), {"user_id": self.outsider.pk}).status_code, 404)
        conversation = Conversation.objects.create(company=self.company)
        conversation.participants.add(self.b)
        self.assertEqual(self.client.get(self.reverse("chat:conversation", args=[conversation.pk])).status_code, 404)

    def test_group_create(self):
        self.client.force_login(self.a)
        self.client.post(self.reverse("chat:new_group"), {"name": "Team", "participants": [self.b.pk]})
        group = Conversation.objects.get(is_group=True)
        self.assertEqual(set(group.participants.values_list("pk", flat=True)), {self.a.pk, self.b.pk})
