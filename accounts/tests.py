import shutil
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import Company, Department, Employee
from projects.models import Project, Task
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
            details += [reverse("chat:detail", args=[c.pk]) for c in user.conversations.all()]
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


PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


class ProfileFilesTests(TestCase):
    """Profile photo, social links and the tasks tab."""

    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        settings = override_settings(MEDIA_ROOT=self.media)
        settings.enable()
        self.addCleanup(settings.disable)

        company = Company.objects.create(name="A")
        self.manager = make_user(company, "boss", "manager")
        self.hr = make_user(company, "hr", "hr")
        self.staff = make_user(company, "ali")
        self.colleague = make_user(company, "omar")
        self.outsider = make_user(Company.objects.create(name="B"), "z", "manager")
        self.pk = self.staff.employee.pk
        self.profile_url = reverse("accounts:profile", args=[self.pk])

    def stored_files(self):
        return [p for p in Path(self.media).rglob("*") if p.is_file()]

    def status(self, user, url):
        self.client.force_login(user)
        response = self.client.get(url)
        response.close()
        return response.status_code

    def test_bad_photos_rejected(self):
        self.client.force_login(self.staff)
        url = reverse("accounts:photo_upload")
        self.client.post(url, {"photo": SimpleUploadedFile("x.png", b"<script>alert(1)</script>")})
        with override_settings(MAX_UPLOAD_SIZE=5):
            self.client.post(url, {"photo": SimpleUploadedFile("big.png", PNG)})
        self.assertEqual(self.stored_files(), [])

    def test_tasks_tab_follows_project_access(self):
        company = self.staff.employee.company
        shared = Project.objects.create(company=company, name="Shared", owner=self.manager)
        shared.members.add(self.colleague)
        secret = Project.objects.create(company=company, name="Secret", owner=self.manager)
        Task.objects.create(project=shared, title="shared-task", assignee=self.staff, status="in_progress")
        Task.objects.create(project=secret, title="secret-task", assignee=self.staff, status="review")

        for user, sees_secret in [(self.staff, True), (self.manager, True), (self.colleague, False), (self.hr, False)]:
            self.client.force_login(user)
            page = self.client.get(self.profile_url)
            titles = [task.title for _, items in page.context["task_groups"] for task in items]
            self.assertEqual("secret-task" in titles, sees_secret, user)
            self.assertEqual("shared-task" in titles, user != self.hr, user)
            # Only project managers may approve from here, not HR
            self.assertEqual("اعتماد" in page.content.decode(), user == self.manager, user)

    def test_photo(self):
        self.client.force_login(self.staff)
        for _ in range(2):
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(reverse("accounts:photo_upload"), {"photo": SimpleUploadedFile("me.png", PNG)})
        self.assertEqual(len(self.stored_files()), 1)
        url = reverse("accounts:employee_photo", args=[self.pk])
        self.assertContains(self.client.get(self.profile_url), url)
        self.assertEqual(self.status(self.colleague, url), 200)
        self.assertEqual(self.status(self.outsider, url), 404)

        self.client.force_login(self.staff)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("accounts:photo_delete"))
        self.assertEqual(self.stored_files(), [])
        self.assertEqual(self.status(self.staff, url), 404)

    def test_social_links(self):
        self.client.force_login(self.staff)
        url = reverse("accounts:my_profile")
        bad = self.client.post(url, {"first_name": "Ali", "linkedin": "https://evil.example/linkedin.com"})
        self.assertEqual(bad.status_code, 200)
        self.client.post(url, {"first_name": "Ali", "linkedin": "https://www.linkedin.com/in/ali"})
        self.assertContains(self.client.get(self.profile_url), "https://www.linkedin.com/in/ali")


class DeploymentTests(TestCase):
    """The Railway helpers: the admin account from env variables and the share card."""

    env = {
        "DJANGO_SUPERUSER_USERNAME": "admin",
        "DJANGO_SUPERUSER_EMAIL": "admin@example.com",
        "DJANGO_SUPERUSER_PASSWORD": "Secret-Pass-987",
    }

    def run_ensure_superuser(self):
        from io import StringIO
        from unittest import mock

        from django.core.management import call_command

        out = StringIO()
        with mock.patch.dict("os.environ", self.env):
            call_command("ensure_superuser", stdout=out)
        return out.getvalue()

    def test_ensure_superuser_runs_twice_safely_and_admin_works(self):
        from django.contrib.auth.models import User

        first = self.run_ensure_superuser()
        second = self.run_ensure_superuser()
        self.assertIn("created", first)
        self.assertIn("already exists", second)
        self.assertNotIn(self.env["DJANGO_SUPERUSER_PASSWORD"], first + second)
        self.assertEqual(User.objects.filter(username="admin", is_superuser=True).count(), 1)

        # The superuser has no Employee/company, but the admin site still opens
        self.assertTrue(self.client.login(username="admin", password=self.env["DJANGO_SUPERUSER_PASSWORD"]))
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        self.assertEqual(self.client.get("/admin/accounts/company/").status_code, 200)

    def test_pages_have_share_card_and_favicon(self):
        response = self.client.get(reverse("accounts:landing"))
        self.assertContains(response, 'property="og:image" content="http://testserver/static/img/og-image.png"')
        self.assertContains(response, 'property="og:url" content="http://testserver/"')
        self.assertContains(response, 'name="twitter:card" content="summary_large_image"')
        self.assertContains(response, "img/favicon.svg")
