from rest_framework.permissions import BasePermission


class IsAdminRole(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        return bool(
            str(getattr(user, "role", "")).upper() == "ADMIN"
            or getattr(user, "is_admin", False)
            or getattr(user, "is_staff", False)
            or getattr(user, "is_superuser", False)
        )


class IsOwnerRole(BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.role == "OWNER"
        )


class IsCityNestAgentRole(BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.role == "CITY_NEST_AGENT"
        )


class IsCreatorRole(BasePermission):
    """Allows Admin, Owner, Builder Agent, or Builder to create/manage listings."""
    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.role in ("ADMIN", "OWNER", "BUILDER_AGENT", "BUILDER")
        )
