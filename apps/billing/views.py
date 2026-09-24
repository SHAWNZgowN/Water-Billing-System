from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from rest_framework import status, viewsets
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import Bill, Payment, WaterAccount
from .permissions import IsCashierOrAdministrator, IsPlumberOrAdministrator
from .serializers import (
    BillSerializer,
    PaymentCreateSerializer,
    PaymentSerializer,
)
from .services import PaymentService


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def smoke_test(request):
    """Protected smoke endpoint. Returns OK for authenticated staff."""
    return Response({"status": "ok"})


@api_view(["GET"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated, IsPlumberOrAdministrator])
def plumber_smoke_test(request):
    """Protected plumber API smoke endpoint requiring JWT authentication and Plumber/Admin role."""
    return Response({"status": "ok", "role": "plumber", "user": request.user.username})


@api_view(["POST"])
@authentication_classes([JWTAuthentication])
@permission_classes([IsAuthenticated, IsPlumberOrAdministrator])
def plumber_submission_view(request):
    """Protected plumber reading submission endpoint requiring JWT and Plumber/Admin role.

    Full meter reading submission and server calculation workflow is delivered in Issue #17.
    """
    return Response(
        {"status": "ok", "message": "Plumber submission access granted."},
        status=status.HTTP_200_OK,
    )


@login_required
def bill_statement_view(request, pk):
    """Protected HTML statement view intended for browser printing."""
    if not request.user.is_staff:
        raise PermissionDenied("Only staff members may view billing statements.")

    bill = get_object_or_404(
        Bill.objects.select_related(
            "account",
            "account__customer",
            "account__classification",
            "reading",
            "reading__meter",
            "tariff",
            "issuing_user",
        ),
        pk=pk,
    )

    return render(request, "billing/statement.html", {"bill": bill})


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
        bill = serializer.validated_data["bill"]
        amount = serializer.validated_data["amount"]
        receipt_number = serializer.validated_data["receipt_number"]
        payment_date = serializer.validated_data.get("payment_date")
        remarks = serializer.validated_data.get("remarks", "")
        payment = PaymentService.post_payment(
            bill=bill,
            amount=amount,
            receipt_number=receipt_number,
            user=self.request.user,
            payment_date=payment_date,
            remarks=remarks,
        )
        serializer.instance = payment

    def destroy(self, request, *args, **kwargs):
        raise PermissionDenied("Payment records cannot be deleted.")


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def account_unpaid_bills_api(request, account_number):
    """API endpoint to query an account's unpaid bills and balance."""
    account = get_object_or_404(
        WaterAccount.objects.select_related("customer"),
        account_number=account_number,
    )
    unpaid_bills = PaymentService.get_unpaid_bills_for_account(account)
    serializer = BillSerializer(unpaid_bills, many=True)
    return Response(
        {
            "account_number": account.account_number,
            "customer_name": account.customer.full_name,
            "total_balance": str(account.balance),
            "unpaid_bills": serializer.data,
        }
    )
