import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create or update the configured Django superuser."

    def add_arguments(self, parser):
        parser.add_argument("--create-only", action="store_true",
                            help="Bootstrap an empty installation without changing existing accounts.")

    def handle(self, *args, **options):
        username = os.environ.get("ADMIN_USERNAME", "").strip()
        email = os.environ.get("ADMIN_EMAIL", "").strip()
        password = os.environ.get("ADMIN_PASSWORD", "").strip()
        User = get_user_model()
        if options["create_only"] and (
            User.objects.filter(is_superuser=True).exists()
            or User.objects.filter(username=username).exists()
            or User.objects.filter(email__iexact=email).exists()
        ):
            self.stdout.write("Keeping existing accounts unchanged.")
            return

        if options["create_only"] and not (username and email and password):
            self.stdout.write("Admin bootstrap skipped. Use createsuperuser or provide all admin settings.")
            return
        if not username:
            raise CommandError("ADMIN_USERNAME cannot be empty.")
        if not email:
            raise CommandError("ADMIN_EMAIL cannot be empty.")
        if not password:
            raise CommandError("ADMIN_PASSWORD must be set.")

        user = User.objects.filter(username=username).first()

        if user is not None and not user.is_superuser:
            raise CommandError("Refusing to promote an existing customer.")
        if User.objects.filter(email__iexact=email).exclude(username=username).exists():
            raise CommandError("Email already belongs to another account.")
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

        self.stdout.write(self.style.SUCCESS(f"Superuser '{username}' {action}."))
