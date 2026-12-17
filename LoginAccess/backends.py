from django.contrib.auth.backends import BaseBackend

from .models import Admin


class MobileNumberBackend(BaseBackend):
    def authenticate(self, request, mobile_number=None, password=None, **kwargs):
        if not mobile_number or not password:
            return None

        user = Admin.objects.filter(mobile_number=mobile_number).first()
        if user is None:
            return None

        if not getattr(user, "is_active", False):
            return None

        if user.check_password(password):
            return user

        return None

    def get_user(self, user_id):
        return Admin.objects.filter(pk=user_id).first()
