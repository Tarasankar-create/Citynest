from django.apps import AppConfig


class AgentCommissionConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'AgentCommission'

    def ready(self):
        import AgentCommission.signals  # noqa: F401
