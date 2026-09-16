from rest_framework.permissions import BasePermission

ADMIN_GROUP_NAME = 'Administrator'


class AdminOnlyMixin:
    """Restricts write access in Django Admin to superusers or Administrator group.

    All staff can view/search; only administrators can add or change.
    Hard delete is never permitted — deactivate or close records instead.
    """

    def _is_admin(self, request):
        return request.user.is_superuser or request.user.groups.filter(
            name=ADMIN_GROUP_NAME
        ).exists()

    def has_view_permission(self, request, obj=None):
        """Allow all staff to view/list/search — no model-level perm required."""
        return request.user.is_staff

    def has_add_permission(self, request):
        return self._is_admin(request)

    def has_change_permission(self, request, obj=None):
        return self._is_admin(request)

    def has_delete_permission(self, request, obj=None):
        return False  # Never hard delete — deactivate/close instead


class IsAdministrator(BasePermission):
    """DRF permission: allows access only to superusers or members of the Administrator group."""

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and (
                request.user.is_superuser
                or request.user.groups.filter(name=ADMIN_GROUP_NAME).exists()
            )
        )
