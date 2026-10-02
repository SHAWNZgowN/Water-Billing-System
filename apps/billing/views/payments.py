from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from ..models import Payment
from ..permissions import IsCashierOrAdministrator
from ..serializers import PaymentCreateSerializer, PaymentSerializer
from ..services import PaymentService


@login_required
def payment_receipt_view(request, pk):
    """Protected HTML official receipt view intended for browser printing."""
    if not request.user.is_staff:
        raise PermissionDenied("Only staff members may view payment receipts.")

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


class PaymentViewSet(viewsets.ModelViewSet):
    """REST API ViewSet for utility bill payments."""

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
        # Group required service inputs as a single payload clump so a
        # service-signature change touches one mapping, not every call site.
        required_keys = ("bill", "amount", "receipt_number")
        required_payload = {k: validated_data[k] for k in required_keys}
        payment = PaymentService.post_payment(
            **required_payload,
            user=self.request.user,
            payment_date=validated_data.get("payment_date"),
            remarks=validated_data.get("remarks", ""),
        )
        serializer.instance = payment

    def destroy(self, request, *args, **kwargs):
        raise PermissionDenied("Payment records cannot be deleted.")
