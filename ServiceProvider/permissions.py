import logging
from rest_framework.permissions import BasePermission

logger = logging.getLogger(__name__)


def is_admin_user(user):
    if not user or not user.is_authenticated:
        return False
    return bool(
        getattr(user, "is_admin", False)
        or getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
        or str(getattr(user, "role", "")).upper() == "ADMIN"
    )


class IsServiceProvider(BasePermission):
    """
    Permission class that grants access to:
    - Service Providers (SERVICE_PROVIDER)
    - Platform Admins
    """
    message = "This portal is for Service Providers only."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            self.message = "Authentication credentials were not provided."
            return False

        if is_admin_user(user):
            return True

        role_upper = str(getattr(user, "role", "") or "").upper()
        if role_upper in ("SERVICE_PROVIDER", "SERVICE PROVIDER"):
            return True

        self.message = f"Permission denied. Role '{role_upper}' cannot access Service Provider advertise portal."
        return False
