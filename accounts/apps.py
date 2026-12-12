from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'

    def ready(self):
        import accounts.signals
        import accounts.profile_completion  # noqa: F401
        import accounts.profile_facts  # noqa: F401
