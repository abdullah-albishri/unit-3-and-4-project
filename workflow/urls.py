from django.urls import path
from . import views

app_name = "workflow"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("requests/", views.my_requests, name="my_requests"),
    path("inbox/", views.inbox, name="inbox"),
    path("requests/new/", views.new_request, name="new_request"),
    path("requests/new/leave/", views.coming_soon, name="new_leave"),
    path("requests/new/it/", views.coming_soon, name="new_it"),
    path("requests/new/certificate/", views.coming_soon, name="new_certificate"),
    path("requests/new/smart/", views.coming_soon, name="new_smart"),
    path("requests/<int:pk>/", views.coming_soon, name="request_detail"),
]
