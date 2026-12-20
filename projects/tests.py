import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Company, Department, Employee
from notifications.models import Notification

from .models import Project, Task


def make_user(company, name, role="staff", department=None):
    user = get_user_model().objects.create_user(
        username=f"{name}@x.test", email=f"{name}@x.test", password="Pass@12345", first_name=name
    )
    Employee.objects.create(user=user, company=company, role=role, department=department)
    return get_user_model().objects.get(pk=user.pk)


class ProjectTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="A")
        self.dept = Department.objects.create(company=self.company, name="Dev")
        self.manager = make_user(self.company, "boss", "manager")
        self.staff = make_user(self.company, "ali", "staff", self.dept)
        self.other = make_user(self.company, "sara", "staff")
        self.outsider = make_user(Company.objects.create(name="B"), "eve", "manager")
        self.project = Project.objects.create(company=self.company, name="Launch", owner=self.manager)

    def test_manager_creates_project_and_assigns_task_with_email(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse("projects:create"), {"name": "Site", "status": "active"})
        project = Project.objects.get(name="Site")
        self.assertRedirects(response, project.get_absolute_url())
        self.assertEqual(project.owner, self.manager)

        # Emails go out after the transaction commits
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("projects:task_create", args=[project.pk]), {
                "title": "Write copy", "assignee": self.staff.pk, "priority": "high",
                "due_date": (timezone.localdate() + timedelta(days=3)).isoformat(),
            })
        task = Task.objects.get(title="Write copy")
        self.assertEqual(task.assignee, self.staff)
        self.assertTrue(project.members.filter(pk=self.staff.pk).exists())
        self.assertTrue(Notification.objects.filter(recipient=self.staff, kind="task").exists())
        self.assertEqual(mail.outbox[-1].to, [self.staff.email])

    def test_staff_cannot_create_projects_or_see_others(self):
        self.client.force_login(self.staff)
        self.client.post(reverse("projects:create"), {"name": "Nope", "status": "active"})
        self.assertFalse(Project.objects.filter(name="Nope").exists())
        self.assertEqual(self.client.get(self.project.get_absolute_url()).status_code, 404)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(self.project.get_absolute_url()).status_code, 404)

    def test_assignee_moves_to_review_but_cannot_mark_done(self):
        task = Task.objects.create(project=self.project, title="T", assignee=self.staff, created_by=self.manager)
        self.client.force_login(self.staff)
        url = reverse("projects:task_status", args=[task.pk])
        self.client.post(url, {"status": "done"})
        task.refresh_from_db()
        self.assertEqual(task.status, "todo")

        response = self.client.post(url, {"status": "review"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(response.json()["status"], "review")
        self.assertTrue(Notification.objects.filter(recipient=self.manager, title__contains="للمراجعة").exists())

        self.client.force_login(self.manager)
        self.client.post(url, {"status": "done"})
        task.refresh_from_db()
        self.assertEqual(task.status, "done")
        self.assertIsNotNone(task.completed_at)

    def test_other_staff_cannot_move_someone_elses_task(self):
        task = Task.objects.create(project=self.project, title="T", assignee=self.staff, created_by=self.manager)
        self.project.members.add(self.other)
        self.client.force_login(self.other)
        self.client.post(reverse("projects:task_status", args=[task.pk]), {"status": "in_progress"})
        task.refresh_from_db()
        self.assertEqual(task.status, "todo")

    def test_progress_and_overdue(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        Task.objects.create(project=self.project, title="a", status="done")
        Task.objects.create(project=self.project, title="b", due_date=yesterday)
        counts = self.project.task_counts()
        self.assertEqual((counts["total"], counts["percent"], counts["overdue"]), (2, 50, 1))

    def test_pages_render(self):
        Task.objects.create(project=self.project, title="T", assignee=self.staff, created_by=self.manager)
        self.client.force_login(self.manager)
        for url in [reverse("projects:list"), self.project.get_absolute_url(), reverse("projects:my_tasks"),
                    reverse("projects:task_create", args=[self.project.pk])]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse("projects:my_tasks")), "T")


class TaskDeliveryTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="A")
        self.manager = make_user(self.company, "boss", "manager")
        self.staff = make_user(self.company, "ali")
        self.project = Project.objects.create(company=self.company, name="P", owner=self.manager)
        self.task = Task.objects.create(project=self.project, title="Design", assignee=self.staff,
                                        created_by=self.manager, status="in_progress")
        self.url = reverse("projects:task_status", args=[self.task.pk])

    def test_board_marks_my_tasks_and_offers_the_next_step(self):
        self.client.force_login(self.staff)
        page = self.client.get(self.project.get_absolute_url())
        self.assertContains(page, "مهمتك")
        self.assertContains(page, "سلّمت المهمة")
        self.client.force_login(self.manager)
        self.assertNotContains(self.client.get(self.project.get_absolute_url()), "مهمتك")

    def test_deliver_with_note_reaches_manager(self):
        self.client.force_login(self.staff)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url, {"status": "review", "note": "Files are in the shared folder"})
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, "review")
        self.assertTrue(self.task.comments.filter(text__contains="shared folder").exists())
        notification = Notification.objects.get(recipient=self.manager)
        self.assertIn("shared folder", notification.body)
        self.assertIn("shared folder", mail.outbox[-1].body)
        # The manager's task page shows the review form
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(self.task.get_absolute_url()), "إرجاع للموظف")

    def test_sending_back_needs_a_reason(self):
        self.task.status = "review"
        self.task.save()
        self.client.force_login(self.manager)
        self.client.post(self.url, {"status": "in_progress"})
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, "review")
        self.client.post(self.url, {"status": "in_progress", "note": "Use the new logo"})
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, "in_progress")
        self.assertTrue(Notification.objects.filter(recipient=self.staff, body="Use the new logo").exists())

    def test_next_url_must_stay_on_site(self):
        self.client.force_login(self.staff)
        response = self.client.post(self.url, {"status": "review", "next": "//evil.com"})
        self.assertEqual(response["Location"], self.task.get_absolute_url())


class TaskFilesTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)

        company = Company.objects.create(name="A")
        self.manager = make_user(company, "boss", "manager")
        self.staff = make_user(company, "ali")
        self.member = make_user(company, "omar")
        self.stranger = make_user(company, "sara")
        self.project = Project.objects.create(company=company, name="Launch", owner=self.manager)
        self.project.members.add(self.member)
        self.task = Task.objects.create(project=self.project, title="T", assignee=self.staff, status="in_progress")

    def upload(self, name="a.pdf", content=b"%PDF-1.4"):
        return SimpleUploadedFile(name, content)

    def test_manager_attaches_files_to_new_and_existing_task(self):
        self.client.force_login(self.manager)
        data = {"title": "Brief", "assignee": self.staff.pk, "priority": "normal"}
        self.client.post(reverse("projects:task_create", args=[self.project.pk]), {**data, "files": [self.upload(), self.upload("b.txt", b"x")]})
        task = Task.objects.get(title="Brief")
        self.assertEqual([f.name for f in task.files.all()], ["a.pdf", "b.txt"])
        self.client.post(reverse("projects:task_edit", args=[task.pk]), {**data, "status": "todo", "files": [self.upload("c.zip", b"PK")]})
        self.assertEqual(task.files.count(), 3)
        self.assertContains(self.client.get(task.get_absolute_url()), "c.zip")

    def test_deliver_with_file_and_access(self):
        self.client.force_login(self.staff)
        self.client.post(reverse("projects:task_status", args=[self.task.pk]), {"status": "review", "files": self.upload()})
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, "review")
        file = self.task.comments.get().files.get()
        for user, expected in [(self.staff, 200), (self.manager, 200), (self.member, 200), (self.stranger, 404)]:
            self.client.force_login(user)
            response = self.client.get(file.url)
            response.close()
            self.assertEqual(response.status_code, expected, user)

    def test_bad_file_does_not_deliver(self):
        self.client.force_login(self.staff)
        self.client.post(reverse("projects:task_status", args=[self.task.pk]), {"status": "review", "note": "done", "files": self.upload("x.exe", b"MZ")})
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, "in_progress")
        self.assertFalse(self.task.comments.exists())

    def test_comment_file_deleted_only_by_uploader_or_manager(self):
        self.client.force_login(self.staff)
        self.client.post(reverse("projects:task_comment", args=[self.task.pk]), {"text": "", "files": self.upload()})
        file = self.task.files.get()
        self.assertContains(self.client.get(self.task.get_absolute_url()), file.delete_url)
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(self.task.get_absolute_url()), file.delete_url)
        self.assertEqual(self.client.post(file.delete_url).status_code, 404)
        self.client.force_login(self.staff)
        self.client.post(file.delete_url)
        self.assertFalse(self.task.files.exists())
        self.assertFalse(self.task.comments.exists())

    def test_page_opens_without_creator_or_assignee(self):
        task = Task.objects.create(project=self.project, title="Unassigned")
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(task.get_absolute_url()).status_code, 200)
