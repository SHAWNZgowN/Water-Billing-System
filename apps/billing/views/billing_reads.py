from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ..models import Bill, WaterAccount
from ..permissions import IsOfficeStaff, is_office_staff
from ..serializers import BillSerializer
from ..services import PaymentService


@extend_schema(responses={200: OpenApiTypes.OBJECT})
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def smoke_test(request):
    """Protected smoke endpoint. Returns OK for authenticated staff."""
    return Response({"status": "ok"})


@login_required
def bill_statement_view(request, pk):
    """Protected HTML statement view intended for browser printing."""
    if not is_office_staff(request.user):
        raise PermissionDenied("Only office staff members may view billing statements.")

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


@extend_schema(responses={200: OpenApiTypes.OBJECT})
@api_view(["GET"])
@permission_classes([IsAuthenticated, IsOfficeStaff])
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
