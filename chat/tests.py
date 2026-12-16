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
