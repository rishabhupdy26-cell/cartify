import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from catalog.models import Category, Product
from order_tracking.models import DeliveryAgent
from orders.aftercare import DeliveryRecord
from orders.models import Order, OrderItem


class Command(BaseCommand):
    help = "Create isolated return demonstration accounts and a delivered order."

    @transaction.atomic
    def handle(self, **options):
        if (
            not getattr(settings, "RETURNS_DEMO", False)
            or settings.DATABASES["default"]["NAME"] != settings.BASE_DIR / "return-demo.sqlite3"
        ):
            raise CommandError("Use --settings=core.return_demo only.")
        for username, staff in [("demo-manager", True), ("demo-buyer", False)]:
            user, _ = get_user_model().objects.get_or_create(
                username=username,
                defaults={"is_staff": staff, "is_superuser": staff, "email": username + "@example.test"},
            )
            password = secrets.token_urlsafe(15)
            user.set_password(password)
            user.save()
            self.stdout.write(f"DEMO ONLY {username} {password}")
        category, _ = Category.objects.get_or_create(name="Demo goods")
        product, _ = Product.objects.get_or_create(
            name="DEMO headphones", defaults={"category": category, "price": 1000, "stock": 30}
        )
        DeliveryAgent.objects.get_or_create(name="DEMO pickup", defaults={"phone": "0000000000"})
        order = Order.objects.create(
            user=user,
            status="delivered",
            full_name="Demo customer",
            address="Demo address",
            city="Mumbai",
            state="MH",
            pincode="400001",
            total_amount=2800,
            discount_amount=200,
            notes="DEMO ONLY",
        )
        OrderItem.objects.create(
            order=order, product=product, product_name=product.name, price=1000, quantity=3
        )
        DeliveryRecord.objects.create(order=order, delivered=timezone.now())
