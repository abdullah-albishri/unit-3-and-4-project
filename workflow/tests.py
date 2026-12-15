"""Exercise permissions, workflow rules, and transactional rollback."""

from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import Company, Department, Employee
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
