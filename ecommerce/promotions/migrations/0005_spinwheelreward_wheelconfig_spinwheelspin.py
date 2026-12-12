from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def seed_rewards(apps, schema_editor):
    SpinWheelReward = apps.get_model('promotions', 'SpinWheelReward')
    WheelConfig = apps.get_model('promotions', 'WheelConfig')

    if not SpinWheelReward.objects.exists():
        rewards = [
            {'label': '5% OFF', 'reward_type': 'percent', 'value': 5, 'weight': 20, 'color': '#ff2d55', 'icon': 'fa-percent'},
            {'label': '10% OFF', 'reward_type': 'percent', 'value': 10, 'weight': 15, 'color': '#ff6b35', 'icon': 'fa-percent'},
            {'label': '15% OFF', 'reward_type': 'percent', 'value': 15, 'weight': 10, 'color': '#8b5cf6', 'icon': 'fa-percent'},
            {'label': '20% OFF', 'reward_type': 'percent', 'value': 20, 'weight': 5, 'color': '#ec4899', 'icon': 'fa-percent'},
            {'label': '₹100 OFF', 'reward_type': 'flat_coupon', 'value': 100, 'weight': 8, 'color': '#3b82f6', 'icon': 'fa-indian-rupee-sign'},
            {'label': '₹250 OFF', 'reward_type': 'flat_coupon', 'value': 250, 'weight': 3, 'color': '#f59e0b', 'icon': 'fa-indian-rupee-sign'},
            {'label': 'FREE SHIPPING', 'reward_type': 'free_shipping', 'value': 0, 'weight': 12, 'color': '#10b981', 'icon': 'fa-truck-fast'},
            {'label': 'BETTER LUCK', 'reward_type': 'none', 'value': 0, 'weight': 27, 'color': '#6b7280', 'icon': 'fa-face-sad-tear'},
        ]
        for r in rewards:
            SpinWheelReward.objects.create(**r)

    WheelConfig.objects.get_or_create(pk=1, defaults={
        'title': 'Spin & Win',
        'is_enabled': True,
        'spin_cooldown_hours': 24,
    })


def reverse_seed(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('promotions', '0004_remove_spin_wheel'),
    ]

    operations = [
        migrations.CreateModel(
            name='SpinWheelReward',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('label', models.CharField(help_text='e.g. "10% OFF", "Free Shipping"', max_length=100)),
                ('reward_type', models.CharField(choices=[('percent', 'Percentage Discount'), ('free_shipping', 'Free Shipping'), ('flat_coupon', 'Flat Amount Coupon'), ('none', 'Better Luck Next Time')], default='percent', max_length=20)),
                ('value', models.DecimalField(decimal_places=2, default=0, help_text='Percent or flat ₹ amount', max_digits=10)),
                ('weight', models.PositiveIntegerField(default=10, help_text='Higher weight = higher probability')),
                ('color', models.CharField(default='#ff2d55', help_text='Hex color for wheel segment', max_length=20)),
                ('icon', models.CharField(default='fa-percent', help_text='Font Awesome icon class', max_length=50)),
                ('is_active', models.BooleanField(default=True)),
            ],
            options={
                'ordering': ['id'],
                'verbose_name': 'Spin Wheel Reward',
                'verbose_name_plural': 'Spin Wheel Rewards',
            },
        ),
        migrations.CreateModel(
            name='WheelConfig',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(default='Spin & Win', max_length=150)),
                ('is_enabled', models.BooleanField(default=True, help_text='Master ON/OFF switch for the spin wheel feature')),
                ('spin_cooldown_hours', models.PositiveIntegerField(default=24, help_text='Hours a user must wait between spins')),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Wheel Configuration',
                'verbose_name_plural': 'Wheel Configuration',
            },
        ),
        migrations.CreateModel(
            name='SpinWheelSpin',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('coupon_code', models.CharField(blank=True, max_length=30)),
                ('is_applied', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('reward', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='wins', to='promotions.spinwheelreward')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='spin_results', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-created_at'],
                'verbose_name': 'Spin Result',
                'verbose_name_plural': 'Spin History',
            },
        ),
        migrations.RunPython(seed_rewards, reverse_seed),
    ]
