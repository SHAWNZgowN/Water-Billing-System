from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)

from . import views

router = DefaultRouter()
router.register(r"payments", views.PaymentViewSet, basename="payment")

urlpatterns = [
    path("", views.smoke_test, name="api-smoke"),
    # JWT Authentication Endpoints
    path("token/", TokenObtainPairView.as_view(), name="token-obtain-pair"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    # Plumber Endpoints
    path("plumber/smoke/", views.plumber_smoke_test, name="plumber-smoke"),
    path("plumber/submission/", views.plumber_submission_view, name="plumber-submission"),
    path("plumber/readings/", views.plumber_submission_view, name="plumber-readings"),
    path(
        "plumber/readings/<int:reading_id>/image/",
        views.plumber_reading_image_view,
        name="plumber-reading-image",
    ),
    # Utility Bill & Payment Endpoints
    path("bills/<int:pk>/statement/", views.bill_statement_view, name="bill-statement"),
    path("payments/<int:pk>/receipt/", views.payment_receipt_view, name="payment-receipt"),
    path(
        "accounts/<str:account_number>/unpaid-bills/",
        views.account_unpaid_bills_api,
        name="account-unpaid-bills",
    ),
    path("", include(router.urls)),
]
