import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create or update the configured Django superuser."

    def handle(self, *args, **options):
        username = os.environ.get("ADMIN_USERNAME", "admin").strip()
        email = os.environ.get("ADMIN_EMAIL", "admin@shop.com").strip()
        password = os.environ.get("ADMIN_PASSWORD", "").strip()

        if not username:
            raise CommandError("ADMIN_USERNAME cannot be empty.")
        if not email:
            raise CommandError("ADMIN_EMAIL cannot be empty.")
        if not password:
            raise CommandError("ADMIN_PASSWORD must be set.")

        User = get_user_model()
        user = User.objects.filter(username=username).first()

        if user is None:
            user = User.objects.create_superuser(username, email, password)
            action = "created"
        else:
            user.email = email
            user.set_password(password)
            user.is_active = True
            user.is_staff = True
            user.is_superuser = True
            user.save()
            action = "updated"

        duplicate_admins = User.objects.filter(is_superuser=True).exclude(pk=user.pk)
        duplicate_count = duplicate_admins.count()
        duplicate_admins.delete()

        self.stdout.write(
            self.style.SUCCESS(
                f"Superuser '{username}' {action}; password synchronized; "
                f"{duplicate_count} duplicate superuser account(s) removed."
            )
        )
