from django.apps import AppConfig


class LoginaccessConfig(AppConfig):
    name = 'LoginAccess'

    def ready(self):
        import LoginAccess.signals  # noqa: F401

        from django.conf import settings

        if getattr(settings, "OTP_IN_RESPONSE", False):
            import logging

            logging.getLogger(__name__).warning(
                "OTP_IN_RESPONSE is enabled: API responses include OTPs. "
                "Testing only, never enable in production."
            )
