from django.apps import AppConfig


class BuilderConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'Builder'

    def ready(self):
        import Builder.signals  # noqa: F401
