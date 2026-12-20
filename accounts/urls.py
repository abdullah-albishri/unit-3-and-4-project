from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("", views.landing, name="landing"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("register/", views.register, name="register"),
    path("no-company/", views.no_company, name="no_company"),
    path("join/<uuid:token>/", views.join, name="join"),
    # Team page: invitations, employees and departments
    path("team/", views.team, name="team"),
    path("team/invite/", views.invite, name="invite"),
    path("team/invite/<int:pk>/resend/", views.resend_invitation, name="resend_invitation"),
    path("team/invite/<int:pk>/cancel/", views.cancel_invitation, name="cancel_invitation"),
    path("team/employee/<int:pk>/", views.edit_employee, name="edit_employee"),
    path("team/departments/", views.department_list, name="departments"),
    path("team/departments/<int:pk>/", views.department_detail, name="department_detail"),
    path("team/people/<int:pk>/", views.profile, name="profile"),
    path("team/people/<int:pk>/photo/", views.employee_photo, name="employee_photo"),
    path("profile/", views.my_profile, name="my_profile"),
    path("profile/photo/", views.photo_upload, name="photo_upload"),
    path("profile/photo/delete/", views.photo_delete, name="photo_delete"),
    path("profile/password/", views.change_password, name="change_password"),
    path("team/departments/new/", views.department_create, name="department_create"),
    path("team/departments/<int:pk>/edit/", views.department_edit, name="department_edit"),
    path("team/departments/<int:pk>/delete/", views.department_delete, name="department_delete"),
    # Plans and payments (Moyasar)
    path("billing/", views.billing, name="billing"),
    path("billing/checkout/<int:plan_id>/", views.checkout, name="checkout"),
    path("billing/callback/", views.payment_callback, name="payment_callback"),
]
