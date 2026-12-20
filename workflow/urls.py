from django.urls import path
from . import views

app_name = "workflow"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("requests/", views.my_requests, name="my_requests"),
    path("inbox/", views.inbox, name="inbox"),
    path("requests/new/", views.new_request, name="new_request"),
    path("requests/new/leave/", views.new_leave, name="new_leave"),
    path("requests/new/it/", views.new_it, name="new_it"),
    path("requests/new/certificate/", views.new_certificate, name="new_certificate"),
    path("requests/new/review/", views.new_review, name="new_review"),
    path("requests/new/resignation/", views.new_resignation, name="new_resignation"),
    path("requests/new/training/", views.new_training, name="new_training"),
    path("requests/new/smart/", views.coming_soon, name="new_smart"),
    path("requests/<int:pk>/", views.request_detail, name="request_detail"),
    path("requests/<int:pk>/comment/", views.add_comment, name="add_comment"),
    path("requests/<int:pk>/action/", views.perform_action, name="perform_action"),
    path("requests/<int:pk>/edit/", views.edit_request, name="edit_request"),
    path("requests/<int:pk>/delete/", views.delete_request, name="delete_request"),
    path("requests/<int:pk>/file/", views.download_file, name="download_file"),
]
