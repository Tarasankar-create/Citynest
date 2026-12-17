from django.apps import AppConfig


class BuilderAgentConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'BuilderAgent'
    verbose_name = 'Builder Agent Portal'

    def ready(self):
        import BuilderAgent.signals  # noqa: F401

