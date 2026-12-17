from django.apps import AppConfig


class WishlistcompareConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "WishlistCompare"

    def ready(self):
        import WishlistCompare.signals  # noqa
