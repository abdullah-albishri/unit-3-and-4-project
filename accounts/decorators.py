"""Access-control decorators for views."""

from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

from .utils import employee_of


def employee_required(view):
    """
    Allow only logged-in users who belong to a company.

    - Not logged in -> login page with ?next=<this page> (same as @login_required)
    - Logged in but no Employee -> "accounts:no_company"
    """

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if employee_of(request) is None:
            return redirect("accounts:no_company")
        return view(request, *args, **kwargs)

    # login_required runs first, so wrapper only sees logged-in users
    return login_required(wrapper)


def permission_required_or_message(perm, redirect_to="workflow:dashboard"):
    """
    Allow only users with the given permission, e.g. "accounts.invite_employee".

    Others get a friendly error message and are redirected, instead of a bare 403 page.
    Put it under @employee_required so the user is already logged in.
    """

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.has_perm(perm):
                messages.error(request, "ما عندك صلاحية لهذي الصفحة.")
                return redirect(redirect_to)
            return view(request, *args, **kwargs)

        return wrapper

    return decorator
