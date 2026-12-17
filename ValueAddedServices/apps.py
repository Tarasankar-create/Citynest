from django.apps import AppConfig


class ValueAddedServicesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'ValueAddedServices'

    def ready(self):
        import ValueAddedServices.signals  # noqa: F401
