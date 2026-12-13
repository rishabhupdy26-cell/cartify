import os
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.mail import EmailMessage
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from orders.analytics.exports import FORMATS, WRITERS
from orders.analytics.filters import Selection, dates_for
from orders.analytics.reports import make_reports
from orders.analytics_models import AnalyticsDelivery


PERMISSION = 'orders.view_business_analytics'
CUTOFF = timedelta(minutes=15)


class Command(BaseCommand):
    help = 'Generate a Cartify analytics report and optionally email verified staff recipients.'

    def add_arguments(self, parser):
        parser.add_argument('--period', choices=('daily', 'weekly', 'monthly'), default='daily')
        parser.add_argument('--output', choices=FORMATS, default='pdf')
        parser.add_argument('--directory', type=Path, help='Write the report to an existing directory.')
        parser.add_argument('--send', action='store_true', help='Send to the named or configured analytics staff.')
        parser.add_argument('--recipient', action='append', default=[])
        parser.add_argument('--alerts', action='store_true', help='Send only if low stock or significant revenue change exists.')
        parser.add_argument('--change-threshold', type=int, default=25, help='Minimum absolute revenue change percent for --alerts.')

    def handle(self, **options):
        if not 1 <= options['change_threshold'] <= 1000:
            raise CommandError('Revenue change threshold must be between 1 and 1000 percent.')
        selection = self.get_selection(options['period'])
        recipients = self.recipients(options['recipient']) if options['send'] else []
        destination = options['directory']
        if destination and not destination.is_dir():
            raise CommandError('Output directory must already exist.')

        report = make_reports(selection)
        title = 'Business Alerts' if options['alerts'] else options['period'].title() + ' Business Report'
        text = self.message(report, selection, options['change_threshold'], alerts_only=options['alerts'])
        if text is None:
            self.stdout.write('No configured business alerts matched this window.')
            return
        format_ = options['output']
        filename = f"cartify-{options['period']}-{selection.last.isoformat()}.{format_}"
        payload = WRITERS[format_](report, 'overview', 'All records') if destination or recipients else b''
        if destination:
            try:
                with (destination / filename).open('xb') as stream:
                    stream.write(payload)
            except FileExistsError as exc:
                raise CommandError('This report already exists in the selected directory.') from exc
            self.stdout.write(self.style.SUCCESS(f'Wrote {destination / filename}'))

        sent = 0
        for user in recipients:
            kind = ('alert-' if options['alerts'] else '') + options['period']
            if self.send_report(user, kind, selection.last, title, text, filename, payload, FORMATS[format_].split(';', 1)[0]):
                sent += 1
        self.stdout.write(text)
        if options['send']:
            self.stdout.write(f'Sent to {sent} authorised staff recipients.')

    @staticmethod
    def get_selection(period):
        today = timezone.localdate()
        if period == 'weekly':
            end = today - timedelta(days=today.weekday() + 1)
            return Selection(end - timedelta(days=6), end)
        start, end = dates_for('last-month' if period == 'monthly' else 'yesterday', today)
        return Selection(start, end)

    @staticmethod
    def recipients(explicit):
        addresses = explicit or os.environ.get('ANALYTICS_REPORT_RECIPIENTS', '').split(',')
        addresses = {address.strip().casefold() for address in addresses if address.strip()}
        if not addresses:
            raise CommandError('Supply authorised staff emails with --recipient or ANALYTICS_REPORT_RECIPIENTS.')
        recipients = []
        for address in sorted(addresses):
            user = get_user_model().objects.filter(email__iexact=address, is_active=True, is_staff=True).first()
            if user is None or not user.has_perm(PERMISSION):
                raise CommandError('One or more report recipients lack active staff analytics permission.')
            recipients.append(user)
        return recipients

    @staticmethod
    def message(report, selection, threshold, alerts_only):
        metrics = {row['label']: row['value'] for row in report['metrics']}
        growth = metrics['Revenue Growth']
        low = metrics['Low Stock Products']
        out = metrics['Out-of-Stock Products']
        changed = growth is not None and abs(growth) >= threshold
        if alerts_only and not (low or out or changed):
            return None
        lines = [f'Cartify analytics from {selection.first} to {selection.last}.',
                 f"Recognised revenue: INR {metrics['Total Revenue']:,.2f}.",
                 f"Orders placed: {metrics['Total Orders']}. Low stock: {low}. Out of stock: {out}."]
        if changed:
            lines.append(f'Revenue changed {growth:+.2f}% from the previous equivalent period.')
        return '\n'.join(lines)

    @staticmethod
    def send_report(user, kind, end, title, summary, filename, content, mimetype):
        now = timezone.now()
        mark, created = AnalyticsDelivery.objects.get_or_create(recipient=user, kind=kind, period_end=end)
        if not created and not AnalyticsDelivery.objects.filter(pk=mark.pk, delivered_at__isnull=True,
                                                                 claimed_at__lte=now - CUTOFF).update(claimed_at=now):
            return False
        try:
            message = EmailMessage('Cartify ' + title, summary, to=[user.email])
            message.attach(filename, content, mimetype)
            if message.send() != 1:
                raise RuntimeError('Mail backend did not accept this report')
            AnalyticsDelivery.objects.filter(pk=mark.pk).update(delivered_at=timezone.now())
        except Exception as exc:
            AnalyticsDelivery.objects.filter(pk=mark.pk, delivered_at__isnull=True).update(claimed_at=now - CUTOFF)
            raise CommandError('The mail backend could not send the analytics report.') from exc
        return True
