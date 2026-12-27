from django.urls import path

from . import views

urlpatterns = [
    path("files/", views.FilesView.as_view(), name="files"),
    path("files/<int:pk>/", views.FileView.as_view(), name="file"),
    path("files/<int:pk>/download/", views.FileDownloadView.as_view(), name="file-download"),
]
