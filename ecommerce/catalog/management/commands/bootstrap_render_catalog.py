from django.core.management import BaseCommand, call_command
from django.db import connection, transaction

from catalog.models import Category


class Command(BaseCommand):
    help = 'Install the bundled demo catalog on an empty Render database.'

    @transaction.atomic
    def handle(self, *args, **options):
        if connection.vendor == 'postgresql':
            # Serialize the initial seed across concurrent application starts.
            with connection.cursor() as cursor:
                cursor.execute('LOCK TABLE catalog_category IN SHARE ROW EXCLUSIVE MODE')

        if not Category.objects.exists():
            call_command('loaddata', 'render_catalog', verbosity=options['verbosity'])
