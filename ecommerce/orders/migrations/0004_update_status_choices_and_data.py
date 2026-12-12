"""
Replace Order.status choice 'processing' with 'packed', add 'out_for_delivery',
and set database-driven statuses for specific orders:
    ORD000032 (id=32) → packed
    ORD000031 (id=31) → shipped
    ORD000030 (id=30) → out_for_delivery
    ORD000014 (id=14) → delivered + payment_status='paid'
"""
from django.db import migrations, models


def update_order_statuses(apps, schema_editor):
    Order = apps.get_model('orders', 'Order')
    # Convert any existing 'processing' rows to 'packed'
    Order.objects.filter(status='processing').update(status='packed')
    # Set specific order statuses per the requirement
    Order.objects.filter(id=32).update(status='packed')
    Order.objects.filter(id=31).update(status='shipped')
    Order.objects.filter(id=30).update(status='out_for_delivery')
    Order.objects.filter(id=14).update(status='delivered', payment_status='paid')


def reverse_statuses(apps, schema_editor):
    Order = apps.get_model('orders', 'Order')
    Order.objects.filter(status='packed').update(status='processing')
    Order.objects.filter(status='out_for_delivery').update(status='shipped')


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0003_order_coupon_code_order_discount_amount'),
    ]

    operations = [
        migrations.AlterField(
            model_name='order',
            name='status',
            field=models.CharField(
                choices=[
                    ('pending', 'Pending'),
                    ('confirmed', 'Confirmed'),
                    ('packed', 'Packed'),
                    ('shipped', 'Shipped'),
                    ('out_for_delivery', 'Out for Delivery'),
                    ('delivered', 'Delivered'),
                    ('cancelled', 'Cancelled'),
                ],
                default='pending',
                max_length=20,
            ),
        ),
        migrations.RunPython(update_order_statuses, reverse_statuses),
    ]
