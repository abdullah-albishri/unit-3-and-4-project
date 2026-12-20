from django.core import mail
from django.test import TestCase
from django.urls import reverse

from accounts.models import Company
from projects.tests import make_user

from .models import Notification
from .services import notify


class NotificationTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="A")
        self.a = make_user(self.company, "a")
        self.b = make_user(self.company, "b")
        self.outsider = make_user(Company.objects.create(name="B"), "z")

    def test_notify_skips_actor_and_other_companies_and_emails(self):
        with self.captureOnCommitCallbacks(execute=True):
            count = notify([self.a, self.b, self.outsider, None], company=self.company, actor=self.a,
                           kind="team", title="Hello", url="/app/")
        self.assertEqual(count, 1)
        self.assertEqual(Notification.objects.get().recipient, self.b)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("http://127.0.0.1:8000/app/", mail.outbox[0].body)

    def test_open_marks_read_and_only_owner_can_open(self):
        notify([self.b], company=self.company, kind="team", title="x", url="/app/", email=False)
        item = Notification.objects.get()
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(reverse("notifications:open", args=[item.pk])).status_code, 404)
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse("notifications:count")).json()["notifications"], 1)
        self.assertRedirects(self.client.get(reverse("notifications:open", args=[item.pk])), "/app/",
                             fetch_redirect_response=False)
        item.refresh_from_db()
        self.assertTrue(item.is_read)

    def test_external_urls_are_not_followed(self):
        notify([self.b], company=self.company, kind="team", title="x", url="//evil.com", email=False)
        self.client.force_login(self.b)
        response = self.client.get(reverse("notifications:open", args=[Notification.objects.get().pk]))
        self.assertEqual(response["Location"], "/")
