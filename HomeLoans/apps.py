from django.apps import AppConfig


class HomeLoansConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'HomeLoans'

    def ready(self):
        import HomeLoans.signals  # noqa: F401
