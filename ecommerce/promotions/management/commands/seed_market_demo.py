from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from catalog.models import Product
from promotions.price_compare.sync import seed_demo


class Command(BaseCommand):
    help = 'Generate labelled sample retailer history for one existing product.'

    def add_arguments(self, parser):
        parser.add_argument('slug')

    def handle(self, *args, **options):
        if not settings.MARKET_ENABLE_DEMO:
            raise CommandError('Enable MARKET_ENABLE_DEMO before generating sample records.')
        try:
            product = Product.objects.get(slug=options['slug'], is_active=True)
        except Product.DoesNotExist as exc:
            raise CommandError('No active product has that slug.') from exc
        seed_demo(product)
        self.stdout.write(self.style.SUCCESS(f'Sample offers and history created for {product.slug}.'))
