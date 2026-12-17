from django.apps import AppConfig


class InspectionConfig(AppConfig):
    name = 'Inspection'

    def ready(self):
        import Inspection.signals  # noqa: F401
