from django.core.management.base import BaseCommand
from django.db import OperationalError
from django.utils import timezone

from payments.models import Payment
from payments.upi import EXPIRABLE, check_expiry


class Command(BaseCommand):
    help = 'Release expired unpaid UPI reservations while retaining payment records.'

    def handle(self, *args, **options):
        ids = Payment.objects.filter(payment_method='upi', status__in=EXPIRABLE,
                                     expires_at__lte=timezone.now()).values_list('pk', flat=True)
        checked = 0
        for payment_id in list(ids):
            try:
                check_expiry(payment_id)
            except OperationalError:
                self.stderr.write(f'Payment {payment_id} is busy. It can be retried on the next run.')
            else:
                checked += 1
        self.stdout.write(f'Checked {checked} expired UPI reservations.')
