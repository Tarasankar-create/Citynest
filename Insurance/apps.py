from django.apps import AppConfig


class InsuranceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "Insurance"
    verbose_name = "Property & Home Insurance"

    def ready(self):
        import Insurance.signals  # noqa: F401
