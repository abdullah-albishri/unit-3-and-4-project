"""Template context processors for the accounts app."""


def current_employee(request):
    """
    Put the logged-in user's Employee in every template as {{ me }}.

    Returns None for anonymous visitors and for users with no Employee
    (for example a superuser created with createsuperuser).
    """
    # getattr(..., "employee", None) is safe: a missing OneToOne relation
    # raises RelatedObjectDoesNotExist, which is a subclass of AttributeError.
    return {"me": getattr(request.user, "employee", None)}
