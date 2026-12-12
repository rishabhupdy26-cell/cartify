from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from google.genai import types

from shopping_assistant.gemini import api_error_type, open_client, public_error


class Command(BaseCommand):
    help = 'Verify that the configured Google Gemini model responds to a real request.'

    def handle(self, *args, **options):
        if not settings.GEMINI_API_KEY:
            raise CommandError(public_error('unconfigured'))

        try:
            with open_client() as client:
                model = client.models.get(model=settings.GEMINI_MODEL)
                result = client.models.generate_content(
                    model=settings.GEMINI_MODEL,
                    contents='What is the capital city of Japan? Answer with the city name only.',
                    config=types.GenerateContentConfig(max_output_tokens=100),
                )
        except Exception as error:
            raise CommandError(public_error(api_error_type(error))) from None

        if not result.text or 'tokyo' not in result.text.casefold():
            raise CommandError('Gemini returned an unexpected reply to the verification question.')
        self.stdout.write(self.style.SUCCESS(f'{model.name} answered a real Gemini request successfully.'))
