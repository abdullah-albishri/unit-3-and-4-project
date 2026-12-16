"""Views for the landing page, sign-up, login and logout."""

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .decorators import employee_required
from .forms import CompanySignupForm, LoginForm
from .models import Company, Employee
from .utils import employee_of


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
