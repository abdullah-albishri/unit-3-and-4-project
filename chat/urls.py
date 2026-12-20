from django.urls import path

from . import views

app_name = "chat"

urlpatterns = [
    path("", views.chat_home, name="list"),
    path("<int:pk>/", views.chat_home, name="conversation"),
    path("<int:pk>/send/", views.send_message, name="send"),
    path("<int:pk>/poll/", views.poll_messages, name="poll"),
    path("<int:pk>/leave/", views.leave_group, name="leave"),
    path("direct/", views.start_direct, name="direct"),
    path("group/new/", views.new_group, name="new_group"),
]
