from datetime import timedelta

from django.contrib import messages
from django.db.models import Case, IntegerField, Q, Sum, When
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import employee_required
from accounts.models import Employee
from accounts.utils import company_of, employee_of
from .forms import apply_filters
from .models import LeaveDetails, Request


def company_requests(request):
    return Request.objects.filter(company=company_of(request)).select_related("created_by", "current_assignee")


def get_visible_request(request, pk):
    req = get_object_or_404(company_requests(request), pk=pk)
    if not req.can_view(request.user):
        raise Http404
    return req


def queue_for(user, queryset):
    queryset = queryset.exclude(created_by=user).filter(status__in=Request.OPEN_STATUSES)
    queue = Q(current_assignee=user)
    if user.has_perm("workflow.finalize_leave"):
        queue |= Q(type=Request.Type.LEAVE, status=Request.Status.PENDING_HR)
    if user.has_perm("workflow.issue_certificate"):
        queue |= Q(type=Request.Type.CERTIFICATE, status=Request.Status.PENDING_HR)
    if user.has_perm("workflow.handle_it"):
        queue |= Q(type=Request.Type.IT, status=Request.Status.NEW)
    return queryset.filter(queue)


def _ordered_queue(user, queryset):
    if user.has_perm("workflow.handle_it"):
        return queryset.annotate(priority_order=Case(
            When(priority=Request.Priority.HIGH, then=0),
            When(priority=Request.Priority.NORMAL, then=1),
            When(priority=Request.Priority.LOW, then=2), default=3,
            output_field=IntegerField(),
        )).order_by("priority_order", "created_at", "pk")
    return queryset.order_by("created_at", "pk")


@employee_required
def dashboard(request):
    company = company_of(request)
    employee = employee_of(request)
    base = company_requests(request)
    mine = base.filter(created_by=request.user)
    my_open = mine.filter(status__in=Request.OPEN_STATUSES).select_related("leave")[:6]
    waiting_reply = mine.filter(status=Request.Status.WAITING_EMPLOYEE).count()
    pending_leaves = LeaveDetails.objects.filter(
        request__in=mine,
        request__status__in=[Request.Status.PENDING_MANAGER, Request.Status.PENDING_HR],
        leave_type=LeaveDetails.LeaveType.ANNUAL,
    )
    reserved_days = sum(item.days() for item in pending_leaves)
    context = {"my_open_requests": my_open, "waiting_reply_count": waiting_reply,
               "reserved_days": reserved_days, "queue": None, "queue_count": 0,
               "team_on_leave": None, "employee": employee}
    if employee.role != Employee.Role.STAFF:
        queue = _ordered_queue(request.user, queue_for(request.user, base))
        context["queue_count"] = queue.count()
        context["queue"] = queue[:5]
    if employee.role == Employee.Role.MANAGER:
        today = timezone.localdate()
        context["team_on_leave"] = LeaveDetails.objects.filter(
            request__company=company, request__status=Request.Status.APPROVED,
            start_date__lte=today + timedelta(days=6), end_date__gte=today,
        ).select_related("request__created_by", "request__created_by__employee")
    return render(request, "workflow/dashboard.html", context)


@employee_required
def my_requests(request):
    queryset, form = apply_filters(request, company_requests(request).filter(created_by=request.user))
    return render(request, "workflow/my_requests.html", {"requests": queryset, "filter_form": form})


@employee_required
def inbox(request):
    if employee_of(request).role == Employee.Role.STAFF:
        messages.info(request, "ما عندك طلبات واردة حالياً.")
        return redirect("workflow:dashboard")
    queryset = _ordered_queue(request.user, queue_for(request.user, company_requests(request)))
    queryset, form = apply_filters(request, queryset)
    return render(request, "workflow/inbox.html", {"requests": queryset, "filter_form": form})


@employee_required
def new_request(request):
    return render(request, "workflow/new_request.html")


@employee_required
def coming_soon(request):
    return render(request, "coming_soon.html")
