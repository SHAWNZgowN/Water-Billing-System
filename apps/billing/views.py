from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Bill


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def smoke_test(request):
    """Protected smoke endpoint. Returns OK for authenticated staff."""
    return Response({"status": "ok"})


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
