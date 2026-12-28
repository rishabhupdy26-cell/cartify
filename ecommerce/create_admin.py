"""Compatibility entry point for explicitly provisioning a new account."""
if __name__ == "__main__":
    import os

    import django
    from django.core.management import call_command

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")
    django.setup()
    call_command("reset_admin", create_only=True)
