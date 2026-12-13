from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from orders.analytics_models import AnalyticsEvent


class Command(BaseCommand):
    help = 'Preview or apply retention for anonymous shopping events, preserving delivery timestamps.'

    def add_arguments(self, parser):
        parser.add_argument('--keep-days', type=int, default=365)
        parser.add_argument('--apply', action='store_true')

    def handle(self, **options):
        if options['keep_days'] < 30:
            raise CommandError('The minimum supported event retention window is 30 days.')
        cutoff = timezone.now() - timedelta(days=options['keep_days'])
        expired = AnalyticsEvent.objects.filter(occurred_at__lt=cutoff)
        delivery = expired.filter(kind=AnalyticsEvent.Kind.COMPLETE, session_token__isnull=False)
        disposable = expired.exclude(kind=AnalyticsEvent.Kind.COMPLETE)
        self.stdout.write(f'{disposable.count()} old events and {delivery.count()} old delivery correlations matched.')
        if options['apply']:
            delivery.update(session_token=None)
            deleted, _ = disposable.delete()
            self.stdout.write(f'Pruned {deleted} old events and cleared old delivery correlations.')
