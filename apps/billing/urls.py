from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views.auth import (
    ThrottledTokenBlacklistView,
    ThrottledTokenObtainPairView,
    ThrottledTokenRefreshView,
    plumber_smoke_test,
)
from .views.billing_reads import (
    account_unpaid_bills_api,
    bill_statement_view,
    smoke_test,
)
from .views.history import (
    plumber_reading_detail_view,
    plumber_readings_collection_view,
)
from .views.images import plumber_reading_image_view
from .views.payments import PaymentViewSet, payment_receipt_view
from .views.submission import plumber_submission_view
from .views.worklist import plumber_worklist_detail_view, plumber_worklist_view

router = DefaultRouter()
router.register(r"payments", PaymentViewSet, basename="payment")

urlpatterns = [
    path("", smoke_test, name="api-smoke"),
    # JWT Authentication Endpoints
    path("token/", ThrottledTokenObtainPairView.as_view(), name="token-obtain-pair"),
    path("token/refresh/", ThrottledTokenRefreshView.as_view(), name="token-refresh"),
    path("token/blacklist/", ThrottledTokenBlacklistView.as_view(), name="token-blacklist"),
    # Plumber Endpoints
    path("plumber/smoke/", plumber_smoke_test, name="plumber-smoke"),
    path("plumber/submission/", plumber_submission_view, name="plumber-submission"),
    path("plumber/readings/", plumber_readings_collection_view, name="plumber-readings"),
    path(
        "plumber/readings/<int:reading_id>/",
        plumber_reading_detail_view,
        name="plumber-reading-detail",
    ),
    path("plumber/worklist/", plumber_worklist_view, name="plumber-worklist"),
    path(
        "plumber/worklist/<int:assignment_id>/",
        plumber_worklist_detail_view,
        name="plumber-worklist-detail",
    ),
    path(
        "plumber/readings/<int:reading_id>/image/",
        plumber_reading_image_view,
        name="plumber-reading-image",
    ),
    # Utility Bill & Payment Endpoints
    path("bills/<int:pk>/statement/", bill_statement_view, name="bill-statement"),
    path("payments/<int:pk>/receipt/", payment_receipt_view, name="payment-receipt"),
    path(
        "accounts/<str:account_number>/unpaid-bills/",
        account_unpaid_bills_api,
        name="account-unpaid-bills",
    ),
    path("", include(router.urls)),
]
