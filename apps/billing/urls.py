from django.urls import path

from . import views

urlpatterns = [
    path("", views.smoke_test, name="api-smoke"),
    path("bills/<int:pk>/statement/", views.bill_statement_view, name="bill-statement"),
]
