"""Views for the landing page, sign-up, login, logout, invitations, the team page and billing."""

from datetime import timedelta

import requests
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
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
    PhotoForm,
    ProfileForm,
)
from .models import (
    FREE_PLAN_LIMIT,
    Company,
    Department,
    Employee,
    Invitation,
    Payment,
    Plan,
    ensure_default_plans,
)
from .uploads import CONTENT_TYPES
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
    ensure_default_plans()
    return render(request, "accounts/landing.html", {
        "plans": Plan.objects.all(),
        "free_limit": FREE_PLAN_LIMIT,
    })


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
    return redirect("accounts:landing")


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
            request, f"أهلاً بك في devHive! تم تسجيل {company.name}. ابدأ بدعوة فريقك."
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
            if invitation.accepted or User.objects.filter(
                username__iexact=invitation.email
            ).exists() or User.objects.filter(email__iexact=invitation.email).exists():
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
        form.save_members()
        messages.success(request, f"أضفنا قسم {department.name}.")
        return redirect("accounts:department_detail", pk=department.pk)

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
        return redirect("accounts:department_detail", pk=department.pk)

    return render(request, "accounts/department_form.html", {"form": form, "department": department})


@employee_required
@permission_required_or_message(MANAGE_PERM, redirect_to="accounts:team")
def department_delete(request, pk):
    department = get_object_or_404(Department, pk=pk, company=company_of(request))
    if request.method == "POST":
        # Employee.department is SET_NULL, so its employees become «بدون قسم»
        department.delete()
        messages.success(request, f"حذفنا قسم {department.name}.")
        return redirect("accounts:departments")

    size = department.employees.count()
    return render(request, "confirm_delete.html", {
        "title": f"حذف قسم {department.name}",
        "message": f"الموظفين اللي في هذا القسم ({size}) بيصيرون «بدون قسم». ما ينحذف أي موظف.",
        "cancel_url": reverse("accounts:team"),
    })


@employee_required
def department_list(request):
    company = company_of(request)
    departments = (
        company.departments.select_related("manager")
        .annotate(
            size=Count("employees", distinct=True),
            project_count=Count("projects", filter=~Q(projects__status="completed"), distinct=True),
        )
    )
    return render(request, "accounts/department_list.html", {
        "departments": departments,
        "unassigned": company.employees.filter(department=None).select_related("user"),
        "can_manage": request.user.has_perm(MANAGE_PERM),
    })


@employee_required
def department_detail(request, pk):
    from announcements.models import Announcement
    from projects.models import Task

    company = company_of(request)
    department = get_object_or_404(Department.objects.select_related("manager"), pk=pk, company=company)
    members = department.employees.select_related("user").order_by("user__first_name")
    projects = department.projects.annotate(
        total=Count("tasks", distinct=True),
        done=Count("tasks", filter=Q(tasks__status="done"), distinct=True),
    )
    for project in projects:
        project.percent = round(project.done * 100 / project.total) if project.total else 0

    open_tasks = Task.objects.open().filter(assignee__employee__department=department)
    return render(request, "accounts/department_detail.html", {
        "department": department,
        "members": members,
        "projects": projects,
        "open_tasks": open_tasks.count(),
        "overdue_tasks": open_tasks.overdue().count(),
        "announcements": Announcement.objects.filter(company=company, department=department)[:5],
        "can_manage": request.user.has_perm(MANAGE_PERM),
    })


# =============================================================================
# Profiles
# =============================================================================

@employee_required
def profile(request, pk):
    """A colleague's card: contact details, position, department and current work."""
    from projects.models import Project, Task

    company = company_of(request)
    person = get_object_or_404(
        Employee.objects.select_related("user", "department", "department__manager"), pk=pk, company=company
    )
    is_me = person.user_id == request.user.pk
    can_manage = request.user.has_perm(MANAGE_PERM)
    tasks = Task.objects.filter(assignee=person.user, project__company=company)
    # Task details follow the project rules: colleagues see only the projects they share
    can_manage_projects = request.user.has_perm("projects.manage_projects")
    visible_tasks = tasks.select_related("project", "assignee__employee")
    if not (is_me or can_manage_projects):
        visible_tasks = visible_tasks.filter(
            Q(project__members=request.user) | Q(project__owner=request.user)
        ).distinct()
    task_groups = [
        ("شغّال عليها الآن", visible_tasks.filter(status=Task.Status.IN_PROGRESS)),
        ("بانتظار المراجعة", visible_tasks.filter(status=Task.Status.REVIEW)),
        ("للتنفيذ", visible_tasks.filter(status=Task.Status.TODO)),
        ("آخر ما أنجزه", visible_tasks.filter(status=Task.Status.DONE).order_by("-completed_at")[:4]),
    ]
    return render(request, "accounts/profile.html", {
        "task_groups": [(label, items) for label, items in task_groups if items],
        "can_manage_projects": can_manage_projects,
        "person": person,
        "is_me": is_me,
        "can_manage": can_manage,
        # Leave balance is private: only the person and HR/managers see it
        "show_private": is_me or can_manage,
        "projects": Project.objects.filter(company=company, members=person.user).exclude(status="completed")[:6],
        "open_tasks": tasks.open().count(),
        "done_tasks": tasks.filter(status=Task.Status.DONE).count(),
        "overdue_tasks": tasks.overdue().count(),
        "colleagues": (
            company.employees.filter(department=person.department).exclude(pk=person.pk).select_related("user")[:8]
            if person.department_id else []
        ),
    })


@employee_required
def my_profile(request):
    employee = employee_of(request)
    form = ProfileForm(request.POST or None, instance=employee)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "حفظنا بياناتك.")
        return redirect("accounts:profile", pk=employee.pk)
    return render(request, "accounts/profile_form.html", {"form": form, "employee": employee})


# =============================================================================
# Profile photo (a private file, served only from here)
# =============================================================================

def delete_stored_file(storage, name):
    """Remove a replaced file, only after the database change is really saved."""
    if name:
        transaction.on_commit(lambda: storage.delete(name))


@employee_required
def employee_photo(request, pk):
    person = get_object_or_404(Employee, pk=pk, company=company_of(request))
    if not person.photo:
        raise Http404
    try:
        file = person.photo.open("rb")
    except (OSError, ValueError):
        raise Http404
    extension = person.photo.name.rsplit(".", 1)[-1]
    response = FileResponse(file, content_type=CONTENT_TYPES.get(extension, "application/octet-stream"))
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, max-age=86400"
    return response


@employee_required
@require_POST
def photo_upload(request):
    employee = employee_of(request)
    form = PhotoForm(request.POST, request.FILES)
    if form.is_valid():
        old = employee.photo.name
        with transaction.atomic():
            employee.photo = form.cleaned_data["photo"]
            employee.save(update_fields=["photo"])
            delete_stored_file(employee.photo.storage, old)
        messages.success(request, "حدّثنا صورتك.")
    else:
        messages.error(request, form.errors["photo"][0])
    return redirect("accounts:profile", pk=employee.pk)


@employee_required
@require_POST
def photo_delete(request):
    employee = employee_of(request)
    with transaction.atomic():
        delete_stored_file(employee.photo.storage, employee.photo.name)
        employee.photo = ""
        employee.save(update_fields=["photo"])
    messages.success(request, "حذفنا صورتك.")
    return redirect("accounts:my_profile")


@employee_required
def change_password(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        # Changing the password logs out other sessions; keep this one signed in
        update_session_auth_hash(request, user)
        messages.success(request, "غيّرنا كلمة المرور.")
        return redirect("accounts:my_profile")
    return render(request, "accounts/password_form.html", {"form": form})


# =============================================================================
# Billing: plans and payments with Moyasar
# =============================================================================

# How long one payment extends the subscription
SUBSCRIPTION_DAYS = 30


def moyasar_ready():
    """True only if both Moyasar keys are set in .env."""
    return bool(settings.MOYASAR_PUBLISHABLE_KEY and settings.MOYASAR_SECRET_KEY)


@employee_required
def billing(request):
    ensure_default_plans()
    company = company_of(request)
    return render(request, "billing/billing.html", {
        "plans": Plan.objects.all(),
        "company": company,
        "is_manager": employee_of(request).role == Employee.Role.MANAGER,
        # Only finished payments: abandoned checkouts stay "pending" and are noise
        "payments": company.payments.exclude(status=Payment.Status.PENDING).select_related("plan")[:5],
    })


@employee_required
def checkout(request, plan_id):
    """Create a pending Payment and show Moyasar's card form for it."""
    if employee_of(request).role != Employee.Role.MANAGER:
        messages.error(request, "الاشتراك يديره مدير الشركة.")
        return redirect("accounts:billing")

    if not moyasar_ready():
        messages.error(request, "مفاتيح Moyasar مو مضبوطة في ملف .env.")
        return redirect("accounts:billing")

    company = company_of(request)
    plan = get_object_or_404(Plan, pk=plan_id)

    # Reuse the pending payment from this session if it is for the same plan,
    # so refreshing the page doesn't create a new row every time.
    payment = Payment.objects.filter(
        pk=request.session.get("payment_id"),
        company=company,
        plan=plan,
        status=Payment.Status.PENDING,
    ).first()
    if payment is None:
        payment = Payment.objects.create(
            company=company,  # set in the view, never from the browser
            plan=plan,
            amount=plan.amount_halalas,
            status=Payment.Status.PENDING,
        )
    request.session["payment_id"] = payment.pk

    return render(request, "billing/checkout.html", {
        "plan": plan,
        "payment": payment,
        "publishable_key": settings.MOYASAR_PUBLISHABLE_KEY,  # the public key only
        "callback_url": request.build_absolute_uri(reverse("accounts:payment_callback")),
    })


def fetch_moyasar_payment(moyasar_id):
    """
    Ask Moyasar's API for the real state of a payment, using the SECRET key.
    Returns a dict, or None if Moyasar can't be reached or the answer is not usable.
    """
    try:
        response = requests.get(
            f"https://api.moyasar.com/v1/payments/{moyasar_id}",
            auth=(settings.MOYASAR_SECRET_KEY, ""),  # basic auth: secret key, empty password
            timeout=10,
        )
        data = response.json()
    except (requests.RequestException, ValueError):  # network error or bad JSON
        return None
    return data if isinstance(data, dict) else None


@employee_required
def payment_callback(request):
    """Moyasar sends the user back here with ?id=<moyasar payment id>."""
    company = company_of(request)
    moyasar_id = (request.GET.get("id") or "").strip()[:100]

    # Verify with Moyasar before recovering the local payment. The callback URL's
    # status and metadata are user-controlled until confirmed by Moyasar's API.
    if not moyasar_id:
        messages.error(request, "ما لقينا رقم عملية الدفع. ابدأ الاشتراك من جديد.")
        return redirect("accounts:billing")

    data = fetch_moyasar_payment(moyasar_id)
    if data is None:
        messages.error(request, "تعذر التحقق من الدفع مع Moyasar. حاول مرة ثانية.")
        return redirect("accounts:billing")

    # Normally the session identifies our pending payment. If the browser session
    # expired while Moyasar was open, recover it from metadata returned by the
    # authenticated Moyasar API, scoped to this company and still-pending orders.
    payment = Payment.objects.select_related("plan").filter(
        pk=request.session.get("payment_id"),
        company=company,
        status=Payment.Status.PENDING,
    ).first()

    metadata = data.get("metadata") or {}
    metadata_payment_id = metadata.get("payment_id")
    if payment is None and str(metadata_payment_id or "").isdigit():
        payment = Payment.objects.select_related("plan").filter(
            pk=int(metadata_payment_id), company=company, status=Payment.Status.PENDING
        ).first()

    if payment is None or (metadata_payment_id is not None and str(metadata_payment_id) != str(payment.pk)):
        messages.error(request, "ما لقينا عملية الدفع المعلّقة المطابقة لهذا الحساب.")
        return redirect("accounts:billing")

    if Payment.objects.filter(moyasar_id=moyasar_id).exists():
        request.session.pop("payment_id", None)
        messages.error(request, "هذي العملية مستخدمة من قبل.")
        return redirect("accounts:billing")

    is_paid = (
        data.get("status") == "paid"
        and data.get("amount") == payment.amount  # in halalas, the full price
        and data.get("currency") == "SAR"
    )

    try:
        with transaction.atomic():
            # Lock our row so two callbacks for the same payment can't both run
            payment = Payment.objects.select_for_update().select_related("plan").get(pk=payment.pk)
            if payment.status != Payment.Status.PENDING:
                raise IntegrityError("payment already processed")

            payment.moyasar_id = moyasar_id
            if is_paid:
                payment.status = Payment.Status.PAID
                company = Company.objects.select_for_update().get(pk=company.pk)
                today = timezone.localdate()
                # Renewing the same active plan: add 30 days after the current end
                if company.has_active_subscription() and company.plan_id == payment.plan_id:
                    start = company.subscription_ends
                else:
                    start = today
                company.plan = payment.plan
                company.subscription_ends = start + timedelta(days=SUBSCRIPTION_DAYS)
                company.save(update_fields=["plan", "subscription_ends"])
            else:
                payment.status = Payment.Status.FAILED
            payment.save(update_fields=["moyasar_id", "status"])
    except IntegrityError:
        # moyasar_id is unique: the same transaction was saved by another request
        request.session.pop("payment_id", None)
        messages.error(request, "هذي العملية مستخدمة من قبل.")
        return redirect("accounts:billing")

    request.session.pop("payment_id", None)

    if is_paid:
        messages.success(
            request,
            f"تم تفعيل باقة {payment.plan.name} حتى {company.subscription_ends:%Y-%m-%d}.",
        )
        return redirect("workflow:dashboard")

    messages.error(request, "لم تتم عملية الدفع. تأكد من بيانات البطاقة وحاول مرة ثانية.")
    return redirect("accounts:billing")
