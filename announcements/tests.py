from django.core import mail
from django.test import TestCase
from django.urls import reverse

from accounts.models import Company, Department
from notifications.models import Notification
from projects.tests import make_user

from .models import Announcement, unread_announcements_count


class AnnouncementTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="A")
        self.sales = Department.objects.create(company=self.company, name="Sales")
        self.hr = make_user(self.company, "hr", "hr")
        self.seller = make_user(self.company, "seller", "staff", self.sales)
        self.other = make_user(self.company, "other", "staff")

    def test_hr_publishes_to_department_only(self):
        self.client.force_login(self.hr)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("announcements:create"), {
                "title": "Targets", "body": "Hit them", "department": self.sales.pk, "notify_email": "on",
            })
        item = Announcement.objects.get(title="Targets")
        self.assertTrue(Notification.objects.filter(recipient=self.seller).exists())
        self.assertFalse(Notification.objects.filter(recipient=self.other).exists())
        self.assertEqual([m.to for m in mail.outbox], [[self.seller.email]])

        self.assertEqual(unread_announcements_count(self.seller), 1)
        self.client.force_login(self.seller)
        self.assertEqual(self.client.get(item.get_absolute_url()).status_code, 200)
        self.assertEqual(unread_announcements_count(self.seller), 0)

        self.client.force_login(self.other)
        self.assertEqual(self.client.get(item.get_absolute_url()).status_code, 404)

    def test_staff_cannot_publish(self):
        self.client.force_login(self.other)
        self.client.post(reverse("announcements:create"), {"title": "x", "body": "y"})
        self.assertFalse(Announcement.objects.exists())
        self.assertEqual(self.client.get(reverse("announcements:list")).status_code, 200)
