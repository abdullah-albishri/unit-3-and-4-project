import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse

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
        self.company = Company.objects.create(name="Chat company")
        self.user = get_user_model().objects.create_user(username="sender", first_name="Sender")
        self.colleague = get_user_model().objects.create_user(username="colleague", first_name="Colleague")
        self.outsider = get_user_model().objects.create_user(username="outsider")
        for user in (self.user, self.colleague):
            Employee.objects.create(user=user, company=self.company)
        Employee.objects.create(user=self.outsider, company=Company.objects.create(name="Other company"))
        self.conversation = Conversation.objects.create(company=self.company)
        self.conversation.participants.add(self.user, self.colleague)

    def test_chat_send_poll_and_nonparticipant_is_404(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse("chat:detail", args=[self.conversation.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'data-poll-url=')
        response = self.client.post(reverse("chat:send", args=[self.conversation.pk]), {"text": "hello"})
        self.assertEqual(response.status_code, 302)  # regular form works without JavaScript
        response = self.client.get(reverse("chat:messages", args=[self.conversation.pk]), {"after": "bad"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["messages"][0]["text"], "hello")
        outsider_client = Client(raise_request_exception=False)
        outsider_client.force_login(self.outsider)
        self.assertEqual(outsider_client.get(reverse("chat:detail", args=[self.conversation.pk])).status_code, 404)
        self.assertEqual(outsider_client.get(reverse("chat:messages", args=[self.conversation.pk])).status_code, 404)
        self.assertEqual(outsider_client.post(reverse("chat:summarize", args=[self.conversation.pk])).status_code, 404)
        self.assertEqual(outsider_client.post(reverse("chat:suggest", args=[self.conversation.pk])).status_code, 404)
        self.assertEqual(outsider_client.post(reverse("chat:send", args=[self.conversation.pk]), {"text": "private"}).status_code, 404)

    def test_direct_conversation_is_reused_and_group_needs_name(self):
        self.client.force_login(self.user)
        before = Conversation.objects.count()
        response = self.client.post(reverse("chat:new"), {"participants": [self.colleague.pk], "name": ""})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Conversation.objects.count(), before)
        response = self.client.post(reverse("chat:new"), {"participants": [self.colleague.pk, self.user.pk], "name": ""})
        self.assertEqual(response.status_code, 200)

    def test_three_person_group_requires_and_saves_its_name(self):
        third = get_user_model().objects.create_user(username="third")
        Employee.objects.create(user=third, company=self.company)
        self.client.force_login(self.user)
        response = self.client.post(reverse("chat:new"), {
            "participants": [self.colleague.pk, third.pk], "name": "Project team"
        })
        self.assertEqual(response.status_code, 302)
        group = Conversation.objects.get(name="Project team")
        self.assertTrue(group.is_group)
        self.assertEqual(group.participants.count(), 3)


class ChatUnreadAndDirectTests(TestCase):
    """Unread badges, the profile "مراسلة" button and leaving a group."""

    def setUp(self):
        from projects.tests import make_user

        self.company = Company.objects.create(name="A")
        self.a = make_user(self.company, "a")
        self.b = make_user(self.company, "b")
        self.outsider = make_user(Company.objects.create(name="B"), "z")

    def test_direct_chat_is_reused_and_unread_clears_when_read(self):
        from .models import unread_conversations_count

        self.client.force_login(self.a)
        response = self.client.post(reverse("chat:direct"), {"user_id": self.b.pk})
        conversation = Conversation.objects.get()
        self.assertRedirects(response, reverse("chat:detail", args=[conversation.pk]))
        self.client.post(reverse("chat:direct"), {"user_id": self.b.pk})
        self.assertEqual(Conversation.objects.count(), 1)

        self.client.post(reverse("chat:send", args=[conversation.pk]), {"text": "hi"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(unread_conversations_count(self.b), 1)
        self.assertEqual(unread_conversations_count(self.a), 0)

        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse("notifications:count")).json()["chat"], 1)
        self.client.get(reverse("chat:detail", args=[conversation.pk]))
        self.assertEqual(unread_conversations_count(self.b), 0)

    def test_cannot_start_chat_with_another_company(self):
        self.client.force_login(self.a)
        response = Client(raise_request_exception=False)
        response.force_login(self.a)
        self.assertEqual(response.post(reverse("chat:direct"), {"user_id": self.outsider.pk}).status_code, 404)

    def test_leave_group(self):
        group = Conversation.objects.create(company=self.company, is_group=True, name="G")
        group.participants.add(self.a, self.b)
        self.client.force_login(self.a)
        self.client.post(reverse("chat:leave", args=[group.pk]))
        self.assertFalse(group.participants.filter(pk=self.a.pk).exists())


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


class ChatFilesTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(media.cleanup)
        self.media = Path(media.name)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)

        company = Company.objects.create(name="Files")
        self.users = []
        for name in ["one", "two", "three"]:
            user = get_user_model().objects.create_user(username=name)
            Employee.objects.create(user=user, company=company)
            self.users.append(user)
        self.conversation = Conversation.objects.create(company=company)
        self.conversation.participants.add(*self.users[:2])
        self.client.force_login(self.users[0])

    def send(self, *uploads, text=""):
        return self.client.post(
            reverse("chat:send", args=[self.conversation.pk]),
            {"text": text, "files": [SimpleUploadedFile(name, content) for name, content in uploads]},
            HTTP_X_REQUESTED_WITH="fetch",
        )

    def test_files_without_text_reach_only_participants(self):
        response = self.send(("صورة.png", PNG), ("report.pdf", b"%PDF-1.4"))
        self.assertEqual(response.status_code, 200)
        image, pdf = response.json()["message"]["files"]
        self.assertEqual((image["name"], image["image"], pdf["image"]), ("صورة.png", True, False))

        self.client.force_login(self.users[1])
        polled = self.client.get(reverse("chat:messages", args=[self.conversation.pk])).json()["messages"]
        self.assertEqual(len(polled[0]["files"]), 2)
        self.assertContains(self.client.get(reverse("chat:detail", args=[self.conversation.pk])), image["url"])
        for file, disposition in [(image, "inline"), (pdf, "attachment")]:
            download = self.client.get(file["url"])
            self.assertTrue(download["Content-Disposition"].startswith(disposition))
            self.assertEqual(download["X-Content-Type-Options"], "nosniff")
            download.close()

        self.client.force_login(self.users[2])
        self.assertEqual(self.client.get(image["url"]).status_code, 404)

    def test_bad_files_send_nothing(self):
        bad = [
            [("x.exe", b"MZ")], [("x.svg", b"<svg/>")], [("x.html", b"<p>")], [("fake.png", b"<script>")],
            [(f"{i}.txt", b"a") for i in range(6)],
        ]
        for uploads in bad:
            response = self.send(*uploads, text="hi")
            self.assertEqual(response.status_code, 400, uploads)
            self.assertTrue(response.json()["error"])
        with override_settings(MAX_UPLOAD_SIZE=3):
            self.assertEqual(self.send(("big.txt", b"12345")).status_code, 400)
        self.assertEqual(self.send(text="  ").status_code, 400)
        self.assertFalse(Message.objects.exists())

    def test_deleting_conversation_removes_files(self):
        self.send(("a.txt", b"hello"))
        self.assertEqual(len([p for p in self.media.rglob("*") if p.is_file()]), 1)
        self.conversation.delete()
        self.assertEqual([p for p in self.media.rglob("*") if p.is_file()], [])
