from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register(r"payments", views.PaymentViewSet, basename="payment")

urlpatterns = [
    path("", views.smoke_test, name="api-smoke"),
    path("bills/<int:pk>/statement/", views.bill_statement_view, name="bill-statement"),
    path("payments/<int:pk>/receipt/", views.payment_receipt_view, name="payment-receipt"),
    path(
        "accounts/<str:account_number>/unpaid-bills/",
        views.account_unpaid_bills_api,
        name="account-unpaid-bills",
    ),
    path("", include(router.urls)),
]
