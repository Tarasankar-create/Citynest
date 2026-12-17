from django.apps import AppConfig


class AnalyticsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "Analytics"

    def ready(self):
        import Analytics.signals  # noqa
