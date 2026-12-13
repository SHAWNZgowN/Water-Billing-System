from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.shortcuts import get_object_or_404, render
from rest_framework import mixins, status, viewsets
from rest_framework.exceptions import APIException
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated

from ..models import Payment
from ..permissions import IsCashierOrAdministrator, is_office_staff
from ..serializers import PaymentCreateSerializer, PaymentSerializer
from ..services import PaymentService


class PaymentConflictError(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"
    default_detail = "Payment could not be posted due to a concurrent conflict."


@login_required
def payment_receipt_view(request, pk):
    """Protected HTML official receipt view intended for browser printing."""
    if not is_office_staff(request.user):
        raise PermissionDenied("Only office staff members may view payment receipts.")

    payment = get_object_or_404(
        Payment.objects.select_related(
            "bill",
            "bill__account",
            "bill__account__customer",
            "bill__account__classification",
            "bill__tariff",
            "posting_user",
        ),
        pk=pk,
    )

    return render(request, "billing/receipt.html", {"payment": payment})


class PaymentViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """REST API ViewSet for utility bill payments (immutable: list, retrieve, create only)."""

    queryset = Payment.objects.select_related(
        "bill", "bill__account", "bill__account__customer", "posting_user"
    )
    permission_classes = [IsAuthenticated, IsCashierOrAdministrator]

    def get_serializer_class(self):
        if self.action in ["create"]:
            return PaymentCreateSerializer
        return PaymentSerializer

    def perform_create(self, serializer):
        validated_data = serializer.validated_data
        required_keys = ("bill", "amount", "receipt_number")
        required_payload = {k: validated_data[k] for k in required_keys}
        try:
            payment = PaymentService.post_payment(
                **required_payload,
                user=self.request.user,
                payment_date=validated_data.get("payment_date"),
                remarks=validated_data.get("remarks", ""),
            )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            raise DRFValidationError(detail) from exc
        except IntegrityError as exc:
            raise PaymentConflictError(
                "A payment with this official receipt number already exists "
                "or conflicts with a concurrent update."
            ) from exc
        serializer.instance = payment
