from django.apps import AppConfig


class ServiceProviderConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'ServiceProvider'

    def ready(self):
        import ServiceProvider.signals  # noqa: F401
