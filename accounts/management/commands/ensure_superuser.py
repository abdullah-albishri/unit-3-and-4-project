"""
Create the admin (superuser) account from environment variables, once.

    DJANGO_SUPERUSER_USERNAME=admin
    DJANGO_SUPERUSER_EMAIL=admin@example.com
    DJANGO_SUPERUSER_PASSWORD=...
    python manage.py ensure_superuser

Safe to run on every deploy: if the user already exists, nothing changes.
The password is never printed.
"""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Creates the superuser from DJANGO_SUPERUSER_* variables if it does not exist."

    def handle(self, *args, **options):
        username = os.getenv("DJANGO_SUPERUSER_USERNAME", "").strip()
        email = os.getenv("DJANGO_SUPERUSER_EMAIL", "").strip()
        password = os.getenv("DJANGO_SUPERUSER_PASSWORD", "")

        if not username or not password:
            self.stdout.write(self.style.WARNING(
                "ensure_superuser: DJANGO_SUPERUSER_USERNAME or DJANGO_SUPERUSER_PASSWORD "
                "is not set, so no superuser was created."
            ))
            return

        User = get_user_model()
        if User.objects.filter(username=username).exists():
            self.stdout.write(f"ensure_superuser: superuser '{username}' already exists, nothing to do.")
            return

        User.objects.create_superuser(username=username, email=email, password=password)
        self.stdout.write(self.style.SUCCESS(f"ensure_superuser: superuser '{username}' created."))
