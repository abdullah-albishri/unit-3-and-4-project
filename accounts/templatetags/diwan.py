"""Template helpers used by base.html."""

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def versioned_static(path):
    """
    The static URL plus ?v=<last change time>, e.g. /static/css/style.css?v=1766207000.

    Browsers keep CSS and JS in their cache; a new ?v= after every edit makes
    them download the new file instead of showing the page with old styles.
    """
    url = static(path)
    found = finders.find(path)
    if not found:
        return url
    from pathlib import Path

    return f"{url}?v={int(Path(found).stat().st_mtime)}"
