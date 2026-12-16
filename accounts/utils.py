"""
Helpers to get the logged-in user's employee and company.

Every query in the project must be filtered by the logged-in user's company,
so data from one company never leaks into another. Use these helpers instead
of reading request.user.employee directly:

    Request.objects.filter(company=company_of(request))
"""


def employee_of(request):
    """Return the logged-in user's Employee, or None (anonymous or no company)."""
    # A missing OneToOne relation raises RelatedObjectDoesNotExist,
    # a subclass of AttributeError, so getattr's default catches it.
    return getattr(request.user, "employee", None)


def company_of(request):
    """Return the logged-in user's Company. Use inside @employee_required views."""
    return request.user.employee.company
