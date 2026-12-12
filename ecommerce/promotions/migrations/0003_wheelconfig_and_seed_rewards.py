from django.db import migrations, models


def seed_rewards(apps, schema_editor):
    SpinWheelReward = apps.get_model('promotions', 'SpinWheelReward')
    WheelConfig = apps.get_model('promotions', 'WheelConfig')

    # Only seed if no rewards exist yet, to avoid clobbering admin customizations.
    if not SpinWheelReward.objects.exists():
        rewards = [
            {'label': '5% OFF', 'reward_type': 'percent', 'value': 5, 'weight': 20, 'color': '#ff2d55'},
            {'label': '10% OFF', 'reward_type': 'percent', 'value': 10, 'weight': 15, 'color': '#ff9500'},
            {'label': '15% OFF', 'reward_type': 'percent', 'value': 15, 'weight': 10, 'color': '#ffcc00'},
            {'label': '20% OFF', 'reward_type': 'percent', 'value': 20, 'weight': 5, 'color': '#00c853'},
            {'label': '₹100 OFF', 'reward_type': 'flat_coupon', 'value': 100, 'weight': 8, 'color': '#007aff'},
            {'label': '₹250 OFF', 'reward_type': 'flat_coupon', 'value': 250, 'weight': 3, 'color': '#5ac8fa'},
            {'label': 'Free Shipping', 'reward_type': 'free_shipping', 'value': 0, 'weight': 12, 'color': '#8b5cf6'},
            {'label': 'Better Luck Next Time', 'reward_type': 'none', 'value': 0, 'weight': 27, 'color': '#8e8e93'},
        ]
        for r in rewards:
            SpinWheelReward.objects.create(**r)

    WheelConfig.objects.get_or_create(pk=1, defaults={
        'title': 'Spin & Win',
        'is_enabled': True,
        'spin_cooldown_hours': 24,
    })


def reverse_seed(apps, schema_editor):
    # Non-destructive: leave rewards/config as-is on reverse migration.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('promotions', '0002_coupon_couponusage'),
    ]

    operations = [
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
        migrations.AlterModelOptions(
            name='spinwheelspin',
            options={'ordering': ['-created_at'], 'verbose_name': 'Spin Result', 'verbose_name_plural': 'Spin History'},
        ),
        migrations.AlterUniqueTogether(
            name='spinwheelspin',
            unique_together=set(),
        ),
        migrations.RunPython(seed_rewards, reverse_seed),
    ]
