from django.apps import AppConfig


class AvailabilityconfigConfig(AppConfig):
    name = 'AvailabilityConfig'

    def ready(self):
        import AvailabilityConfig.signals  # noqa: F401
