from django.apps import AppConfig
from django.db.models.signals import post_migrate


def sync_role_groups(sender, **kwargs):
    """After every migrate, give the role groups any permissions added since (e.g. new apps)."""
    from .models import ensure_role_groups

    ensure_role_groups()


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"
    verbose_name = "الشركات والحسابات"

    def ready(self):
        # Runs once after all apps have created their permissions
        post_migrate.connect(sync_role_groups, dispatch_uid="accounts.sync_role_groups")
