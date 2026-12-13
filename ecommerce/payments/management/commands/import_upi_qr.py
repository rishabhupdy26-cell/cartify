from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from payments.models import UPIConfiguration
from payments.upi import read_image


class Command(BaseCommand):
    help = 'Import an original receiving QR into a disabled UPI configuration.'

    def add_arguments(self, parser):
        parser.add_argument('image', type=Path)
        parser.add_argument('--recipient', required=True)

    def handle(self, *args, **options):
        recipient = options['recipient'].strip()
        if not recipient or len(recipient) > 120:
            raise CommandError('Supply the display name printed on the verified QR.')
        try:
            with options['image'].open('rb') as source:
                raw, mime, _ = read_image(source, original=True)
        except (OSError, ValidationError) as exc:
            raise CommandError(str(exc)) from exc
        if UPIConfiguration.objects.filter(recipient=recipient, qr_image=raw).exists():
            self.stdout.write('The original QR is already stored.')
            return
        record = UPIConfiguration.objects.create(recipient=recipient, qr_image=raw, qr_content_type=mime)
        self.stdout.write(f'Imported scannable original QR into disabled configuration #{record.pk}.')
