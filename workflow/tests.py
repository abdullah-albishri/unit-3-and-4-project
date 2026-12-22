"""Exercise permissions, workflow rules, and transactional rollback."""

from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.models import Company, Department, Employee
from .ai import summarize
from .models import Comment, LeaveDetails, Request


class WorkflowTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name="Diwan test")
        self.department = Department.objects.create(company=self.company, name="Engineering")
        self.manager = self.make_user("manager", Employee.Role.MANAGER)
        self.hr = self.make_user("hr", Employee.Role.HR)
        self.it = self.make_user("it", Employee.Role.IT)
        self.staff = self.make_user("staff", Employee.Role.STAFF)
        self.department.manager = self.manager
        self.department.save()

    def make_user(self, name, role, company=None):
        user = get_user_model().objects.create_user(username=name)
        Employee.objects.create(user=user, company=company or self.company, department=None if company else self.department, role=role)
        # A fresh User has no cached permission results.
        return get_user_model().objects.get(pk=user.pk)

    def leave(self, owner=None, start=date(2030, 1, 1), end=date(2030, 1, 2), leave_type="annual"):
        request = Request.objects.create(company=self.company, created_by=owner or self.staff, type="leave", title="Leave")
        LeaveDetails.objects.create(request=request, start_date=start, end_date=end, leave_type=leave_type)
        return request

    def test_approval_deducts_only_at_hr_and_records_creation(self):
        request = self.leave()
        self.assertEqual(request.current_assignee, self.manager)
        request.perform("approve", self.manager)
        self.assertEqual(Employee.objects.get(user=self.staff).leave_balance, 21)
        request.perform("hr_approve", self.hr)
        self.assertEqual(request.status, "approved")
        self.assertEqual(Employee.objects.get(user=self.staff).leave_balance, 19)
        self.assertEqual(request.history.count(), 3)
        with self.assertRaises(ValidationError):
            request.perform("hr_approve", self.hr)
        self.assertEqual(Employee.objects.get(user=self.staff).leave_balance, 19)

    def test_insufficient_balance_rolls_back(self):
        request = self.leave()
        request.perform("approve", self.manager)
        Employee.objects.filter(user=self.staff).update(leave_balance=1)
        with self.assertRaises(ValidationError):
            request.perform("hr_approve", self.hr)
        request.refresh_from_db()
        self.assertEqual(request.status, "pending_hr")
        self.assertEqual(request.history.count(), 2)

    def test_sick_leave_does_not_deduct(self):
        request = self.leave(leave_type="sick")
        request.perform("approve", self.manager)
        request.perform("hr_approve", self.hr)
        self.assertEqual(Employee.objects.get(user=self.staff).leave_balance, 21)

    def test_hr_approves_requests_without_leave_details(self):
        for type_ in ("review", "resignation", "training"):
            with self.subTest(type=type_):
                request = Request.objects.create(company=self.company, created_by=self.staff, type=type_, title=type_)
                request.perform("approve", self.manager)
                self.client.force_login(self.hr)
                response = self.client.post(reverse("workflow:perform_action", args=[request.pk]), {"action": "hr_approve"}, follow=True)
                request.refresh_from_db()
                self.assertEqual(request.status, "approved")
                self.assertNotContains(response, "تم: اعتماد الإجازة")
        self.assertEqual(Employee.objects.get(user=self.staff).leave_balance, 21)

    def test_owner_sees_one_delete_button_and_manager_keeps_actions(self):
        leave = self.leave()
        delete_url = reverse("workflow:delete_request", args=[leave.pk])
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(leave.get_absolute_url()), "إجراءاتك")

        self.client.force_login(self.staff)
        page = self.client.get(leave.get_absolute_url())
        self.assertContains(page, delete_url, count=1)
        self.assertNotContains(page, "إلغاء الطلب")
        self.assertNotContains(page, "إجراءاتك")
        self.client.post(delete_url)
        self.assertFalse(Request.objects.filter(pk=leave.pk).exists())

    def test_menu_badges_for_waiting_requests_and_notifications(self):
        self.client.force_login(self.staff)
        self.client.post(reverse("workflow:new_leave"), {"leave_type": "annual", "start_date": "2030-01-01", "end_date": "2030-01-02"})
        badge = '<span class="count" data-badge="%s">1</span>'
        self.assertNotContains(self.client.get(reverse("workflow:dashboard")), 'data-badge="incoming"')

        self.client.force_login(self.manager)
        page = self.client.get(reverse("workflow:dashboard"))
        self.assertContains(page, badge % "incoming", html=True)
        self.assertContains(page, badge % "notifications", html=True)
        self.assertEqual(self.client.get(reverse("notifications:count")).json(), {"notifications": 1, "chat": 0, "incoming": 1})

        Request.objects.get().perform("approve", self.manager)
        self.assertEqual(self.client.get(reverse("notifications:count")).json()["incoming"], 0)

    def test_every_request_form_can_be_sent_from_the_site(self):
        self.client.force_login(self.staff)
        forms = {
            "leave": {"leave_type": "annual", "start_date": "2030-01-01", "end_date": "2030-01-02"},
            "it": {"title": "Office", "description": "Excel", "priority": "high"},
            "certificate": {"kind": "شهادة خبرة", "addressed_to": "x"},
            "review": {"month": "2030-01", "achievements": "a", "challenges": "", "goals": "g"},
            "resignation": {"last_day": "2030-01-01", "reason": "r", "handover": ""},
            "training": {"course": "c", "provider": "", "preferred_date": "", "goal": "g"},
        }
        for type_, data in forms.items():
            with self.subTest(type=type_):
                response = self.client.post(reverse(f"workflow:new_{type_}"), data)
                self.assertEqual(response.status_code, 302, response.context and response.context["form"].errors)
                self.assertTrue(Request.objects.filter(type=type_, created_by=self.staff, company=self.company).exists())

        ticket = Request.objects.get(type="it")
        self.assertEqual((ticket.title, ticket.priority), ("Office", "high"))
        self.client.post(reverse("workflow:edit_request", args=[ticket.pk]), {"title": "Excel", "description": "", "priority": "low"})
        ticket.refresh_from_db()
        self.assertEqual((ticket.title, ticket.priority), ("Excel", "low"))

    def test_manager_own_leave_bypasses_manager(self):
        request = self.leave(owner=self.manager)
        self.assertEqual(request.status, "pending_hr")
        with self.assertRaises(ValidationError):
            request.perform("hr_approve", self.manager)

    def test_overlap_and_invalid_dates(self):
        self.leave()
        with self.assertRaises(ValidationError):
            self.leave(start=date(2030, 1, 2), end=date(2030, 1, 3))
        with self.assertRaises(ValidationError):
            self.leave(start=date(2030, 2, 2), end=date(2030, 2, 1))

    def test_rejection_needs_note_and_stale_instance_fails(self):
        request = self.leave()
        stale = Request.objects.get(pk=request.pk)
        with self.assertRaises(ValidationError):
            request.perform("reject", self.manager, note=" ")
        request.perform("reject", self.manager, note="Team coverage")
        self.assertEqual(request.comments.count(), 1)
        with self.assertRaises(ValidationError):
            stale.perform("approve", self.manager)

    def test_company_isolation_and_unrelated_manager(self):
        request = self.leave()
        other_manager = self.make_user("other-manager", Employee.Role.MANAGER)
        outsider = self.make_user("outsider", Employee.Role.HR, Company.objects.create(name="Other"))
        for user in (outsider, other_manager):
            self.assertFalse(request.can_view(user))
            self.assertEqual(request.available_actions(user), [])
        with self.assertRaises(ValidationError):
            Comment.objects.create(request=request, author=outsider, text="Private")

    def test_it_reply_reopen_confirm_and_edit_history(self):
        request = Request.objects.create(company=self.company, created_by=self.staff, type="it", title="Laptop")
        self.assertTrue(request.can_edit(self.staff))
        request.perform("take", self.it)
        request.perform("ask", self.it, note="Which device?")
        Comment.objects.create(request=request, author=self.staff, text="My laptop")
        request.refresh_from_db()
        self.assertEqual(request.status, "in_progress")
        request.perform("resolve", self.it)
        request.perform("reopen", self.staff, note="Still broken")
        request.perform("resolve", self.it)
        request.perform("confirm", self.staff)
        self.assertEqual(request.status, "closed")
        self.assertFalse(request.can_edit(self.staff))

    def test_certificate_requires_file(self):
        request = Request.objects.create(company=self.company, created_by=self.staff, type="certificate", title="Certificate")
        with self.assertRaises(ValidationError):
            request.perform("issue", self.hr)

    def test_status_cannot_be_saved_directly(self):
        request = self.leave()
        request.status = "approved"
        with self.assertRaises(ValidationError):
            request.save()

    def test_steps_and_team_overlap(self):
        approved = self.leave()
        approved.perform("approve", self.manager)
        approved.perform("hr_approve", self.hr)
        colleague = self.make_user("colleague", Employee.Role.STAFF)
        request = self.leave(owner=colleague)
        self.assertEqual(request.leave.team_overlaps().get(), approved.leave)
        self.assertEqual(request.steps()[0], ("المدير", "current"))


class SummaryTests(TestCase):
    @patch("workflow.ai._ask_claude")
    def test_prompt_asks_for_the_json_we_read(self, ask):
        ask.return_value = '{"points": ["a", "b", "c"]}'
        result = summarize(["Sara: hello"], None)
        self.assertIn("points", ask.call_args.args[0])
        self.assertEqual(result, {"points": ["a", "b", "المطلوب منك: c"], "used_ai": True})


class RequestModalTests(TestCase):
    """The "new request" pages open inside a window (workflow/modal.py)."""

    def setUp(self):
        company = Company.objects.create(name="Modal")
        self.user = get_user_model().objects.create_user(username="m@x.test", email="m@x.test", password="Pass@12345")
        Employee.objects.create(user=self.user, company=company)
        self.client.force_login(self.user)

    def test_window_gets_the_form_without_the_site_frame(self):
        for name in ["new_request", "new_leave", "new_it", "new_certificate", "new_review", "new_resignation", "new_training"]:
            window = self.client.get(reverse(f"workflow:{name}"), HTTP_X_MODAL="1")
            page = self.client.get(reverse(f"workflow:{name}"))
            self.assertEqual((window.status_code, page.status_code), (200, 200), name)
            self.assertNotContains(window, 'class="sidenav"')
            self.assertNotContains(window, "<html")
            self.assertContains(page, 'class="sidenav"')
            self.assertContains(page, 'id="request-modal"')

    def test_errors_stay_in_the_window_and_success_opens_the_request(self):
        url = reverse("workflow:new_certificate")
        invalid = self.client.post(url, {"kind": "nope"}, HTTP_X_MODAL="1")
        self.assertEqual(invalid.status_code, 200)
        self.assertContains(invalid, "has-error")
        self.assertFalse(Request.objects.exists())

        sent = self.client.post(url, {"kind": "شهادة خبرة", "addressed_to": "x"}, HTTP_X_MODAL="1")
        request = Request.objects.get()
        self.assertEqual(sent.json(), {"redirect": request.get_absolute_url()})
        # The success message waits for the request page
        self.assertContains(self.client.get(request.get_absolute_url()), "أُرسل طلب الشهادة")

        # Without the window, the normal redirect
        self.assertRedirects(self.client.post(url, {"kind": "شهادة خبرة", "addressed_to": "y"}),
                             Request.objects.latest("pk").get_absolute_url())
