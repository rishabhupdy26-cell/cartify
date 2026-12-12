from django.core.management.base import BaseCommand, CommandError

from promotions.price_compare.alerts import process_alerts
from promotions.price_compare.sync import sync_enabled


class Command(BaseCommand):
    help = 'Refresh due authorized retailer feeds and evaluate live Cartify and marketplace price alerts.'

    def add_arguments(self, parser):
        parser.add_argument('--platform', help='Refresh just the selected platform slug.')
        parser.add_argument('--force', action='store_true', help='Refresh early, subject to the minimum interval.')
        parser.add_argument('--alerts-only', action='store_true', help='Evaluate alerts without requesting external prices.')

    def handle(self, *args, **options):
        logs = [] if options['alerts_only'] else sync_enabled(options['platform'], options['force'])
        for item in logs:
            self.stdout.write(f'{item.platform.slug}: {item.status}; requests={item.requests}; accepted={item.processed}; '
                              f'rejected={item.rejected}; {item.detail}')
        count = process_alerts()
        self.stdout.write(f'Provider runs: {len(logs)}. New alerts: {count}.')
        if any(item.status == 'failed' for item in logs):
            raise CommandError('One or more provider refreshes failed. See the price sync log.')
