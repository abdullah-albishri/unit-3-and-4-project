"""Root URL configuration for devHive."""

from django.contrib import admin
from django.urls import include, path
from django.conf.urls.i18n import i18n_patterns

admin.site.site_header = "devHive — لوحة الإدارة"
admin.site.site_title = "devHive"
admin.site.index_title = "إدارة بيانات المنصة"

urlpatterns = [
    path("i18n/", include("django.conf.urls.i18n")),
    path("admin/", admin.site.urls),
    # Partner's apps go here, above accounts
    path("app/", include("workflow.urls")),
    path("announcements/", include("announcements.urls")),
    path("chat/", include("chat.urls")),
    path("projects/", include("projects.urls")),
    path("notifications/", include("notifications.urls")),
    # accounts has the "" landing page, so it stays LAST
    path("", include("accounts.urls")),
]

# Friendly error pages (only used when DEBUG=False)
handler403 = "config.views.permission_denied"
handler404 = "config.views.page_not_found"
handler500 = "config.views.server_error"
