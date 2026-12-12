"""Create delivery partners in the database for Cartify order tracking."""
from django.core.management.base import BaseCommand
from order_tracking.models import DeliveryAgent


PARTNERS = [
    {'name': 'Rahul Sharma',   'phone': '9876543210', 'vehicle_type': 'Bike',    'vehicle_number': 'MH-12-AB-1234', 'rating': 4.8},
    {'name': 'Priya Patel',    'phone': '9876543211', 'vehicle_type': 'Scooter', 'vehicle_number': 'GJ-05-CD-5678', 'rating': 4.9},
    {'name': 'Amit Kumar',     'phone': '9876543212', 'vehicle_type': 'Bike',    'vehicle_number': 'DL-02-EF-9012', 'rating': 4.6},
    {'name': 'Sneha Reddy',    'phone': '9876543213', 'vehicle_type': 'Van',     'vehicle_number': 'KA-01-GH-3456', 'rating': 4.7},
    {'name': 'Vikram Singh',   'phone': '9876543214', 'vehicle_type': 'Bike',    'vehicle_number': 'RJ-14-IJ-7890', 'rating': 4.5},
    {'name': 'Deepa Nair',     'phone': '9876543215', 'vehicle_type': 'Scooter', 'vehicle_number': 'TN-07-KL-2345', 'rating': 4.8},
]


class Command(BaseCommand):
    help = 'Create delivery partners for Cartify order tracking.'

    def handle(self, *args, **options):
        created = 0
        for p in PARTNERS:
            _, was_created = DeliveryAgent.objects.get_or_create(
                phone=p['phone'],
                defaults=p,
            )
            if was_created:
                created += 1
                self.stdout.write(f'  Created: {p["name"]}')
            else:
                self.stdout.write(f'  Exists:  {p["name"]}')
        self.stdout.write(self.style.SUCCESS(
            f'\nDone. {created} new partner(s) created, '
            f'{len(PARTNERS) - created} already existed.'
        ))
