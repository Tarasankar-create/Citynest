from django.apps import AppConfig


class BuyerPortalConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'BuyerPortal'
    verbose_name = 'Buyer Portal & Dashboard'

    def ready(self):
        import BuyerPortal.signals
