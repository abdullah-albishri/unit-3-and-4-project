from django.urls import path
from . import views

app_name = "chat"
urlpatterns = [
    path("", views.chat_page, name="list"),
    path("new/", views.new_conversation, name="new"),
    path("<int:pk>/", views.chat_page, name="detail"),
    path("<int:pk>/send/", views.send_message, name="send"),
    path("<int:pk>/files/<int:file_pk>/", views.message_file, name="file"),
    path("<int:pk>/messages/", views.poll_messages, name="messages"),
    path("<int:pk>/summarize/", views.summarize_chat, name="summarize"),
    path("<int:pk>/suggest/", views.suggest_chat_reply, name="suggest"),
    path("<int:pk>/leave/", views.leave_group, name="leave"),
    path("direct/", views.start_direct, name="direct"),
]
