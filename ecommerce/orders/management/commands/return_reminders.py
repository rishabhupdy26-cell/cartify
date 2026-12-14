from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from orders.aftercare import FLOW, ReturnRequest
from orders.return_service import notify


class Command(BaseCommand):
    help = "Remind return reviewers once per step after 48 hours."

    def handle(self, **options):
        pending = ReturnRequest.objects.filter(
            status__in=FLOW, reminded=False, updated__lt=timezone.now() - timedelta(hours=48)
        )
        for case in pending:
            if pending.filter(pk=case.pk, updated=case.updated).update(reminded=True):
                notify(case, delayed=True)
