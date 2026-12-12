from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from shopping_assistant.models import ChatRateBucket, ChatSession


class Command(BaseCommand):
    help = 'Delete expired guest conversations and rate-limit counters older than seven days.'

    def handle(self, *args, **options):
        now = timezone.now()
        _, deleted = ChatSession.objects.filter(expires_at__lte=now).delete()
        buckets, _ = ChatRateBucket.objects.filter(window__lt=now - timedelta(days=7)).delete()
        self.stdout.write(self.style.SUCCESS(
            f'Deleted {deleted.get("shopping_assistant.ChatSession", 0)} expired conversations and {buckets} counters.'
        ))
