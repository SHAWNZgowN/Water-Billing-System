from django.urls import path

from . import views

urlpatterns = [
    path("", views.smoke_test, name="api-smoke"),
]
