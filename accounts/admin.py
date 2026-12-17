"""Django admin for companies, plans, employees, invitations and payments."""

from datetime import timedelta

from django.contrib import admin, messages
from django.db.models import Count
from django.utils import timezone

from .models import Company, Department, Employee, Invitation, Payment, Plan


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ["name", "price", "max_employees"]


class DepartmentInline(admin.TabularInline):
    """Edit a company's departments on the company page."""

    model = Department
    fields = ["name", "manager"]
    extra = 0


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ["name", "plan", "subscription_ends", "employee_count", "is_active"]
    search_fields = ["name"]  # also needed by autocomplete_fields in EmployeeAdmin
    list_filter = ["plan"]
    list_select_related = ["plan"]
    inlines = [DepartmentInline]
    actions = ["extend_subscription"]

    def get_queryset(self, request):
        # Count employees in the same query, so the column can be sorted
        return super().get_queryset(request).annotate(employee_count=Count("employees", distinct=True))

    @admin.display(description="عدد الموظفين", ordering="employee_count")
    def employee_count(self, company):
        return company.employee_count

    @admin.display(description="الاشتراك فعّال", boolean=True)
    def is_active(self, company):
        return company.has_active_subscription()

    @admin.action(description="تمديد الاشتراك 30 يوم")
    def extend_subscription(self, request, queryset):
        """Add 30 days to each selected company that has a plan."""
        today = timezone.localdate()
        extended = 0
        for company in queryset.filter(plan__isnull=False):
            # Still active: add after the current end. Expired or empty: start from today.
            start = max(company.subscription_ends or today, today)
            company.subscription_ends = start + timedelta(days=30)
            company.save(update_fields=["subscription_ends"])
            extended += 1

        skipped = queryset.count() - extended
        self.message_user(request, f"مددنا اشتراك {extended} شركة 30 يوم.", messages.SUCCESS)
        if skipped:
            self.message_user(
                request, f"تجاهلنا {skipped} شركة لأنها بدون باقة.", messages.WARNING
            )


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ["name", "email", "company", "department", "role", "leave_balance"]
    list_filter = ["role", "company"]
    search_fields = ["user__first_name", "user__last_name", "user__email", "company__name"]
    list_select_related = ["user", "company", "department"]
    autocomplete_fields = ["company"]

    @admin.display(description="الاسم", ordering="user__first_name")
    def name(self, employee):
        return employee.user.get_full_name() or "—"

    @admin.display(description="الإيميل", ordering="user__email")
    def email(self, employee):
        return employee.user.email


@admin.register(Invitation)
class InvitationAdmin(admin.ModelAdmin):
    list_display = ["email", "company", "role", "accepted", "created_at"]
    list_filter = ["accepted", "role"]
    search_fields = ["email", "company__name"]
    list_select_related = ["company"]
    readonly_fields = ["token", "created_at"]


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ["company", "plan", "amount_sar", "status", "moyasar_id", "created_at"]
    list_filter = ["status", "plan"]
    search_fields = ["moyasar_id", "company__name"]
    list_select_related = ["company", "plan"]
    # These come from Moyasar and must not be edited by hand
    readonly_fields = ["moyasar_id", "amount", "created_at"]

    @admin.display(description="المبلغ (ريال)", ordering="amount")
    def amount_sar(self, payment):
        return f"{payment.amount_riyals:.2f}"
