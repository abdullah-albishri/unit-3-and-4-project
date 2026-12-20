from django.test import TestCase
from django.urls import reverse

from accounts.models import Company, Department, Employee
from projects.tests import make_user


class ProfileAndDepartmentTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="A")
        self.manager = make_user(self.company, "boss", "manager")
        self.staff = make_user(self.company, "ali")
        self.outsider = make_user(Company.objects.create(name="B"), "z")

    def test_edit_own_profile_and_view_colleague(self):
        self.client.force_login(self.staff)
        self.client.post(reverse("accounts:my_profile"), {
            "first_name": "Ali", "last_name": "Saleh", "phone": "0551234567", "bio": "hi",
        })
        employee = Employee.objects.get(user=self.staff)
        self.assertEqual((employee.phone, employee.user.get_full_name()), ("0551234567", "Ali Saleh"))
        self.assertEqual(employee.whatsapp_number, "966551234567")

        self.client.force_login(self.manager)
        page = self.client.get(reverse("accounts:profile", args=[employee.pk]))
        self.assertContains(page, "0551234567")
        self.assertContains(page, self.staff.email)

        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse("accounts:profile", args=[employee.pk])).status_code, 404)

    def test_bad_phone_rejected(self):
        self.client.force_login(self.staff)
        response = self.client.post(reverse("accounts:my_profile"), {"first_name": "A", "phone": "abc"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Employee.objects.get(user=self.staff).phone, "")

    def test_department_with_members(self):
        self.client.force_login(self.manager)
        staff_employee = Employee.objects.get(user=self.staff)
        self.client.post(reverse("accounts:department_create"), {
            "name": "Sales", "description": "", "manager": self.manager.pk, "members": [staff_employee.pk],
        })
        department = Department.objects.get(name="Sales")
        staff_employee.refresh_from_db()
        self.assertEqual(staff_employee.department, department)
        self.assertEqual(self.client.get(reverse("accounts:department_detail", args=[department.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("accounts:departments")).status_code, 200)

        self.client.post(reverse("accounts:department_edit", args=[department.pk]), {"name": "Sales", "members": []})
        staff_employee.refresh_from_db()
        self.assertIsNone(staff_employee.department)


class DemoDataSmokeTests(TestCase):
    """Every main page opens for every demo role."""

    def test_pages_open_for_demo_users(self):
        from django.core.management import call_command
        from django.contrib.auth.models import User

        from io import StringIO

        call_command("seed_demo", password="Diwan@2026", stdout=StringIO())
        urls = ["workflow:dashboard", "projects:list", "projects:my_tasks", "chat:list", "announcements:list",
                "notifications:list", "accounts:team", "accounts:departments", "accounts:my_profile"]
        for email in ["manager@nukhba.test", "hr@nukhba.test", "sara@nukhba.test", "lama@ufuq.test"]:
            user = User.objects.get(username=email)
            self.client.force_login(user)
            for name in urls:
                self.assertEqual(self.client.get(reverse(name)).status_code, 200, (email, name))

            # Detail pages this person can open
            from announcements.models import Announcement
            from projects.models import Task

            details = [reverse("accounts:profile", args=[user.employee.pk])]
            details += [p.get_absolute_url() for p in user.projects.all()]
            details += [t.get_absolute_url() for t in Task.objects.filter(assignee=user)]
            details += [reverse("chat:conversation", args=[c.pk]) for c in user.conversations.all()]
            details += [a.get_absolute_url() for a in Announcement.objects.visible_to(user)]
            details += [reverse("accounts:department_detail", args=[d.pk]) for d in user.employee.company.departments.all()]
            for url in details:
                self.assertEqual(self.client.get(url).status_code, 200, (email, url))


class LandingTests(TestCase):
    def test_visitors_see_landing_and_logout_returns_there(self):
        page = self.client.get(reverse("accounts:landing"))
        self.assertContains(page, "سجّل شركتك مجاناً")
        self.assertContains(page, 'id="pricing"')

        company = Company.objects.create(name="A")
        user = make_user(company, "boss", "manager")
        self.client.force_login(user)
        self.assertRedirects(self.client.get(reverse("accounts:landing")), reverse("workflow:dashboard"))
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:landing"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("accounts:landing")), "سجّلت خروج")
