from django.apps import AppConfig


class ListingsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "Listings"

    def ready(self):
        import Listings.signals  # noqa
