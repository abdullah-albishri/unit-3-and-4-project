"""Root URL configuration for Diwan."""

from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "ديوان — لوحة الإدارة"
admin.site.site_title = "ديوان"

urlpatterns = [
    path("admin/", admin.site.urls),
    # Partner's apps go here, above accounts
    # accounts has the "" landing page, so it stays LAST
    path("", include("accounts.urls")),
]
