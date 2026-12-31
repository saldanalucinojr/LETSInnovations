from django.urls import path

from . import views

urlpatterns = [
    path("chat/messages/", views.MessagesView.as_view(), name="chat-messages"),
    path("chat/unread/", views.UnreadView.as_view(), name="chat-unread"),
    path("chat/read/", views.ReadView.as_view(), name="chat-read"),
]
