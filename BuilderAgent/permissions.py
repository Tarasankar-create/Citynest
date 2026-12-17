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


class IsBuilderAgent(BasePermission):
    """
    Permission class that grants access to:
    - Independent Builder Agents / Commercial Brokers (BUILDER_AGENT, AGENT)
    - Platform Admins

    Explicitly denies City Nest Field Verification Agents (CITY_NEST_AGENT)
    with clear guidance to use their dedicated inspection API (/api/agent/).
    """
    message = "This portal is for Builder Agents / Independent Brokers only. City Nest Field Agents should use /api/agent/."

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            self.message = "Authentication credentials were not provided."
            return False

        if is_admin_user(user):
            return True

        role_upper = str(getattr(user, "role", "")).upper()

        if role_upper == "CITY_NEST_AGENT":
            self.message = (
                "City Nest Field Agents are inspection officers and cannot use the Builder Agent portal. "
                "Please use your dedicated inspection portal at /api/agent/."
            )
            return False

        if role_upper in ("BUILDER_AGENT", "AGENT"):
            return True

        self.message = "This portal is for Builder Agents / Independent Brokers only. City Nest Field Agents should use /api/agent/."
        return False
