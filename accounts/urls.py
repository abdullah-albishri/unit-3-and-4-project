from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("", views.landing, name="landing"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("register/", views.register, name="register"),
    path("no-company/", views.no_company, name="no_company"),
    # TEMPORARY placeholders: base.html links to these, real pages come later
    path("team/", views.coming_soon, name="team"),
    path("billing/", views.coming_soon, name="billing"),
]
