"""Views for the landing page, sign-up, login, logout, invitations and the team page."""

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .decorators import employee_required, permission_required_or_message
from .emails import send_invitation_email
from .forms import (
    CompanySignupForm,
    DepartmentForm,
    EmployeeUpdateForm,
    InviteForm,
    JoinForm,
    LoginForm,
)
from .models import Company, Department, Employee, Invitation
from .utils import company_of, employee_of

# Permissions used on the team pages
INVITE_PERM = "accounts.invite_employee"
MANAGE_PERM = "accounts.manage_team"


def split_name(full_name):
    """'Abdullah Saleh Alharbi' -> ('Abdullah', 'Saleh Alharbi')."""
    first, _, last = full_name.strip().partition(" ")
    return first, last.strip()


def landing(request):
    """Public home page. Logged-in users go straight to their dashboard."""
    if request.user.is_authenticated:
        return redirect("workflow:dashboard")
    return render(request, "accounts/landing.html")


def login_view(request):
    if request.user.is_authenticated:
        return redirect("workflow:dashboard")

    # AuthenticationForm takes the request as its first argument
    form = LoginForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.get_user())

        # Go back to the page that asked for login, but only inside our site:
        # "/requests/" is fine; "//evil.com" or "https://evil.com" is not.
        next_url = request.POST.get("next") or request.GET.get("next") or ""
        if next_url.startswith("/") and not next_url.startswith("//"):
            return redirect(next_url)
        return redirect("workflow:dashboard")

    return render(request, "accounts/login.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "سجّلت خروج. نشوفك قريب.")
    return redirect("accounts:login")


def register(request):
    """Sign up a new company: creates the company, the user and the manager employee."""
    if request.user.is_authenticated:
        return redirect("workflow:dashboard")

    form = CompanySignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        first, last = split_name(data["full_name"])

        # All three rows are saved together, or none of them is
        with transaction.atomic():
            company = Company.objects.create(name=data["company_name"])
            user = User.objects.create_user(
                username=data["email"],
                email=data["email"],
                password=data["password"],
                first_name=first,
                last_name=last,
            )
            # The company comes from here, never from the form
            Employee.objects.create(
                user=user,
                company=company,
                role=Employee.Role.MANAGER,
                job_title="المدير العام",
            )

        login(request, user)
        messages.success(
            request, f"أهلاً بك في ديوان! تم تسجيل {company.name}. ابدأ بدعوة فريقك."
        )
        return redirect("accounts:team")

    return render(request, "accounts/register.html", {"form": form})


@login_required
def no_company(request):
    """Shown to logged-in users that are not linked to any company."""
    if employee_of(request) is not None:
        return redirect("workflow:dashboard")
    return render(request, "accounts/no_company.html")


@employee_required
def coming_soon(request):
    """Temporary page for links whose real page is not built yet."""
    return render(request, "coming_soon.html")


# =============================================================================
# Joining a company by invitation link
# =============================================================================

def join(request, token):
    """The page behind the invitation link: the invited person creates their account."""
    # Unknown or already used token -> 404, so the link works only once
    invitation = get_object_or_404(
        Invitation.objects.select_related("company", "invited_by", "department"),
        token=token,
        accepted=False,
    )

    if request.user.is_authenticated:
        messages.info(request, "أنت مسجّل دخول بحساب ثاني. سجّل خروج أول عشان تقبل الدعوة.")
        return redirect("workflow:dashboard")

    form = JoinForm(request.POST or None, email=invitation.email)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        first, last = split_name(data["full_name"])

        with transaction.atomic():
            # Lock the invitation row: if the link is submitted twice at the
            # same moment, the second request waits here and then sees accepted=True.
            invitation = Invitation.objects.select_for_update().get(pk=invitation.pk)
            if invitation.accepted or User.objects.filter(username=invitation.email).exists():
                messages.error(request, "هذي الدعوة مستخدمة مسبقاً. سجّل دخول بحسابك.")
                return redirect("accounts:login")

            user = User.objects.create_user(
                username=invitation.email,
                email=invitation.email,
                password=data["password"],
                first_name=first,
                last_name=last,
            )
            # Company, role and department come from the invitation, not from the form
            Employee.objects.create(
                user=user,
                company=invitation.company,
                role=invitation.role,
                department=invitation.department,
            )
            invitation.accepted = True
            invitation.save(update_fields=["accepted"])

        login(request, user)
        messages.success(request, f"أهلاً بك في {invitation.company.name}!")
        return redirect("workflow:dashboard")

    return render(request, "accounts/join.html", {"form": form, "invitation": invitation})


# =============================================================================
# Team page
# =============================================================================

def render_team(request, invite_form=None):
    """
    Build the team page. Used by team() and by invite() when the form has
    errors, so the page shows again with those errors.
    """
    company = company_of(request)
    can_invite = request.user.has_perm(INVITE_PERM)
    can_manage = request.user.has_perm(MANAGE_PERM)

    employees = (
        company.employees.select_related("user", "department")
        .order_by("department__name", "user__first_name", "user__last_name")
    )
    # Optional ?role=hr filter; ignore unknown values
    current_role = request.GET.get("role", "")
    if current_role in Employee.Role.values:
        employees = employees.filter(role=current_role)
    else:
        current_role = ""

    departments = (
        company.departments.select_related("manager")
        .annotate(size=Count("employees"))
    )

    context = {
        "company": company,
        "employees": employees,
        "departments": departments,
        "role_choices": Employee.Role.choices,
        "current_role": current_role,
        "can_invite": can_invite,
        "can_manage": can_manage,
        "seats_used": company.seats_used(),
        "seat_limit": company.employee_limit(),
    }
    if can_invite:
        context["invitations"] = company.invitations.filter(accepted=False).select_related("department")
        context["invite_form"] = invite_form or InviteForm(company=company)

    return render(request, "accounts/team.html", context)


@employee_required
def team(request):
    return render_team(request)


@employee_required
@permission_required_or_message(INVITE_PERM, redirect_to="accounts:team")
@require_POST
def invite(request):
    company = company_of(request)
    form = InviteForm(request.POST, company=company)
    if not form.is_valid():
        return render_team(request, invite_form=form)

    invitation = form.save(commit=False)
    # Set in the view, never taken from the form
    invitation.company = company
    invitation.invited_by = request.user
    invitation.save()

    if send_invitation_email(request, invitation):
        messages.success(request, f"أرسلنا الدعوة لـ {invitation.email}.")
    else:
        messages.warning(request, "أنشأنا الدعوة، بس ما قدرنا نرسل الإيميل. انسخ الرابط وأرسله بنفسك.")
    return redirect("accounts:team")


@employee_required
@permission_required_or_message(INVITE_PERM, redirect_to="accounts:team")
@require_POST
def resend_invitation(request, pk):
    invitation = get_object_or_404(
        Invitation, pk=pk, company=company_of(request), accepted=False
    )
    if send_invitation_email(request, invitation):
        messages.success(request, f"أعدنا إرسال الدعوة لـ {invitation.email}.")
    else:
        messages.warning(request, "ما قدرنا نرسل الإيميل. انسخ الرابط وأرسله بنفسك.")
    return redirect("accounts:team")


@employee_required
@permission_required_or_message(INVITE_PERM, redirect_to="accounts:team")
def cancel_invitation(request, pk):
    invitation = get_object_or_404(
        Invitation, pk=pk, company=company_of(request), accepted=False
    )
    if request.method == "POST":
        invitation.delete()
        messages.success(request, f"ألغينا دعوة {invitation.email}.")
        return redirect("accounts:team")

    return render(request, "confirm_delete.html", {
        "title": "إلغاء الدعوة",
        "message": f"متأكد تبي تلغي دعوة {invitation.email}؟ الرابط اللي أرسلناه بيتوقف.",
        "cancel_url": reverse("accounts:team"),
    })


# =============================================================================
# Employees and departments
# =============================================================================

@employee_required
@permission_required_or_message(MANAGE_PERM, redirect_to="accounts:team")
def edit_employee(request, pk):
    company = company_of(request)
    employee = get_object_or_404(Employee.objects.select_related("user"), pk=pk, company=company)
    # Remember the role now: form.is_valid() copies the new values onto employee
    old_role = employee.role

    form = EmployeeUpdateForm(request.POST or None, instance=employee, company=company)
    if request.method == "POST" and form.is_valid():
        new_role = form.cleaned_data["role"]

        if employee.user_id == request.user.id and new_role != old_role:
            form.add_error("role", "ما تقدر تغيّر دورك بنفسك.")
        elif (
            old_role == Employee.Role.MANAGER
            and new_role != Employee.Role.MANAGER
            and company.employees.filter(role=Employee.Role.MANAGER).count() <= 1
        ):
            form.add_error("role", "لازم يبقى في الشركة مدير واحد على الأقل.")
        else:
            form.save()  # Employee.save() also updates the user's role group
            messages.success(request, f"حفظنا بيانات {employee.display_name}.")
            return redirect("accounts:team")

    return render(request, "accounts/employee_form.html", {"form": form, "employee": employee})


@employee_required
@permission_required_or_message(MANAGE_PERM, redirect_to="accounts:team")
def department_create(request):
    company = company_of(request)
    form = DepartmentForm(request.POST or None, company=company)
    if request.method == "POST" and form.is_valid():
        department = form.save(commit=False)
        department.company = company  # set in the view, never from the form
        department.save()
        messages.success(request, f"أضفنا قسم {department.name}.")
        return redirect("accounts:team")

    return render(request, "accounts/department_form.html", {"form": form, "department": None})


@employee_required
@permission_required_or_message(MANAGE_PERM, redirect_to="accounts:team")
def department_edit(request, pk):
    company = company_of(request)
    department = get_object_or_404(Department, pk=pk, company=company)
    form = DepartmentForm(request.POST or None, instance=department, company=company)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"حفظنا قسم {department.name}.")
        return redirect("accounts:team")

    return render(request, "accounts/department_form.html", {"form": form, "department": department})


@employee_required
@permission_required_or_message(MANAGE_PERM, redirect_to="accounts:team")
def department_delete(request, pk):
    department = get_object_or_404(Department, pk=pk, company=company_of(request))
    if request.method == "POST":
        # Employee.department is SET_NULL, so its employees become «بدون قسم»
        department.delete()
        messages.success(request, f"حذفنا قسم {department.name}.")
        return redirect("accounts:team")

    size = department.employees.count()
    return render(request, "confirm_delete.html", {
        "title": f"حذف قسم {department.name}",
        "message": f"الموظفين اللي في هذا القسم ({size}) بيصيرون «بدون قسم». ما ينحذف أي موظف.",
        "cancel_url": reverse("accounts:team"),
    })
