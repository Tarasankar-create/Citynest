from rest_framework.permissions import BasePermission


class IsPlatformAdmin(BasePermission):
    """
    Allows access only to authenticated users who possess Platform Admin privileges:
    - User is authenticated
    - is_admin is True, is_staff is True, is_superuser is True, or role == 'ADMIN'
    """

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        return bool(
            getattr(user, "is_admin", False)
            or getattr(user, "is_staff", False)
            or getattr(user, "is_superuser", False)
            or str(getattr(user, "role", "")).upper() == "ADMIN"
        )
