from rest_framework.permissions import SAFE_METHODS, BasePermission

ADMIN_GROUP_NAME = "Administrator"
SUPERVISOR_GROUP_NAME = "Supervisor"
BILLING_CLERK_GROUP_NAME = "Billing Clerk"
CASHIER_GROUP_NAME = "Cashier"
PLUMBER_GROUP_NAME = "Plumber"
OFFICE_STAFF_GROUPS = (
    ADMIN_GROUP_NAME,
    SUPERVISOR_GROUP_NAME,
    BILLING_CLERK_GROUP_NAME,
    CASHIER_GROUP_NAME,
)


def _has_role(user, *group_names: str) -> bool:
    """Check whether an active authenticated user is a superuser or in any given group."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    return user.groups.filter(name__in=group_names).exists()


def is_plumber(user) -> bool:
    """Check whether a user is an active authenticated member of the Plumber group."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    return user.groups.filter(name=PLUMBER_GROUP_NAME).exists()


def is_office_staff(user) -> bool:
    """Check whether a user is an active superuser or member of an office staff role."""
    return _has_role(user, *OFFICE_STAFF_GROUPS)


def is_plumber_or_admin(user) -> bool:
    """Check whether a user is a superuser or belongs to Administrator or Plumber groups."""
    return _has_role(user, ADMIN_GROUP_NAME, PLUMBER_GROUP_NAME)


def is_supervisor_or_admin(user) -> bool:
    """Check whether a user is a superuser or belongs to Administrator or Supervisor groups."""
    return _has_role(user, ADMIN_GROUP_NAME, SUPERVISOR_GROUP_NAME)


def is_cashier_or_admin(user) -> bool:
    """Check whether a user is a superuser or belongs to Administrator or Cashier groups."""
    return _has_role(user, ADMIN_GROUP_NAME, CASHIER_GROUP_NAME)


def is_billing_clerk_or_admin(user) -> bool:
    """Check whether a user is a superuser or belongs to Administrator or Billing Clerk groups."""
    return _has_role(user, ADMIN_GROUP_NAME, BILLING_CLERK_GROUP_NAME)


def is_admin(user) -> bool:
    """Check whether a user is a superuser or belongs to Administrator group."""
    return _has_role(user, ADMIN_GROUP_NAME)


class RoleBasedAdminMixin:
    """Base mixin that restricts Django Admin write access based on group membership.

    All staff can view/search; only users in ``allowed_groups`` (or superusers) can add or change.
    Hard delete is never permitted — deactivate or close records instead.
    """

    allowed_groups: tuple[str, ...] = ()

    def _has_write_access(self, request):
        return _has_role(request.user, *self.allowed_groups)

    def has_view_permission(self, request, obj=None):
        """Allow active office-role staff to view/list/search — no model-level perm required."""
        return is_office_staff(request.user)

    def has_add_permission(self, request):
        return self._has_write_access(request)

    def has_change_permission(self, request, obj=None):
        return self._has_write_access(request)

    def has_delete_permission(self, request, obj=None):
        return False  # Never hard delete — deactivate/close instead


class AdminOnlyMixin(RoleBasedAdminMixin):
    """Restricts write access in Django Admin to superusers or Administrator group.

    All staff can view/search; only administrators can add or change.
    Hard delete is never permitted — deactivate or close records instead.
    """

    allowed_groups = (ADMIN_GROUP_NAME,)


class SupervisorOrAdminMixin(RoleBasedAdminMixin):
    """Allows Supervisors and Administrators to create and modify records in Django Admin.

    All staff can view; only supervisors or administrators can add/change/action.
    Hard delete is never permitted.
    """

    allowed_groups = (ADMIN_GROUP_NAME, SUPERVISOR_GROUP_NAME)


class BillingClerkOrAdminMixin(RoleBasedAdminMixin):
    """Allows Billing Clerks and Administrators to create and modify records in Django Admin.

    All staff can view; only billing clerks or administrators can add/change/action.
    Hard delete is never permitted.
    """

    allowed_groups = (ADMIN_GROUP_NAME, BILLING_CLERK_GROUP_NAME)


class CashierOrAdminMixin(RoleBasedAdminMixin):
    """Allows Cashiers and Administrators to post payments in Django Admin.

    All staff can view; only cashiers or administrators can post payments.
    Editing posted payments and hard delete are never permitted.
    """

    allowed_groups = (ADMIN_GROUP_NAME, CASHIER_GROUP_NAME)

    def has_change_permission(self, request, obj=None):
        return False


class IsAdministrator(BasePermission):
    """DRF permission: allows access only to superusers or members of the Administrator group."""

    def has_permission(self, request, view):
        return is_admin(request.user)


class IsOfficeStaff(BasePermission):
    """DRF permission: allows access only to active superusers or office-role staff."""

    def has_permission(self, request, view):
        return is_office_staff(request.user)


class IsSupervisorOrAdministrator(BasePermission):
    """DRF permission: allows access to superusers, administrators, or supervisors."""

    def has_permission(self, request, view):
        return is_supervisor_or_admin(request.user)


class IsBillingClerkOrAdministrator(BasePermission):
    """DRF permission: allows access to superusers, administrators, or billing clerks."""

    def has_permission(self, request, view):
        return is_billing_clerk_or_admin(request.user)


class IsCashierOrAdministrator(BasePermission):
    """DRF permission: allows access to superusers, administrators, or cashiers."""

    def has_permission(self, request, view):
        return is_cashier_or_admin(request.user)


class IsPlumberOrAdministrator(BasePermission):
    """DRF permission: allows access to superusers, administrators, or plumbers."""

    def has_permission(self, request, view):
        return is_plumber_or_admin(request.user)


class IsPlumber(BasePermission):
    """DRF permission: allows access strictly to active members of the Plumber group."""

    def has_permission(self, request, view):
        return is_plumber(request.user)


class IsReadingHistoryReader(BasePermission):
    """DRF permission for the reading-history endpoints.

    Read requests are open to Plumbers, Supervisors, and Administrators so
    support and audit staff can inspect submitted readings. Write requests on
    the shared collection path are the submission alias and stay restricted to
    Plumbers and Administrators.
    """

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return is_plumber_or_admin(request.user) or is_supervisor_or_admin(request.user)
        return is_plumber_or_admin(request.user)
