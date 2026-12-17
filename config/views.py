"""Friendly error pages (used when DEBUG=False)."""

from django.http import HttpResponseServerError
from django.shortcuts import render
from django.template import loader


def page_not_found(request, exception=None):
    return render(request, "errors/404.html", status=404)


def permission_denied(request, exception=None):
    return render(request, "errors/403.html", status=403)


def csrf_failure(request, reason=""):
    """The form's CSRF token was missing or expired (e.g. the page was open too long)."""
    return render(request, "errors/403.html", {"csrf": True}, status=403)


def server_error(request):
    # No request context here: if the database or a context processor is what
    # failed, using them again would fail again. The 500 page needs nothing.
    html = loader.get_template("errors/500.html").render({})
    return HttpResponseServerError(html)
