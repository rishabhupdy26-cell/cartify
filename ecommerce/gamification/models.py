import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class Level(models.Model):
    level_number = models.PositiveIntegerField(unique=True)
    title = models.CharField(max_length=100)
    xp_required = models.PositiveIntegerField(help_text="Minimum XP to reach this level")
    icon = models.CharField(max_length=50, default='fa-star')
    color = models.CharField(max_length=20, default='#ff2d55')
    benefits = models.TextField(blank=True, help_text="One benefit per line")

    class Meta:
        ordering = ['level_number']

    def __str__(self):
        return f"Level {self.level_number} — {self.title}"

    @property
    def benefit_list(self):
        return [b.strip() for b in self.benefits.splitlines() if b.strip()]


class GamificationProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='gamification_profile')
    total_points = models.PositiveIntegerField(default=0)
    available_points = models.PositiveIntegerField(default=0)
    xp = models.PositiveIntegerField(default=0)
    current_level = models.ForeignKey(Level, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    is_suspended = models.BooleanField(default=False, help_text="Suspend from earning/redeeming")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Gamification Profile'
        verbose_name_plural = 'Gamification Profiles'

    def __str__(self):
        lvl = self.current_level.title if self.current_level else 'Beginner'
        return f"{self.user.username} — {lvl} ({self.xp} XP)"

    @property
    def level_title(self):
        return self.current_level.title if self.current_level else 'Beginner'

    @property
    def level_number(self):
        return self.current_level.level_number if self.current_level else 1

    @property
    def next_level(self):
        if not self.current_level:
            return Level.objects.order_by('level_number').first()
        return Level.objects.filter(level_number__gt=self.current_level.level_number).order_by('level_number').first()

    @property
    def xp_for_next_level(self):
        nl = self.next_level
        return nl.xp_required if nl else self.xp

    @property
    def xp_progress_percent(self):
        nl = self.next_level
        if not nl:
            return 100
        cl_xp = self.current_level.xp_required if self.current_level else 0
        total_needed = nl.xp_required - cl_xp
        if total_needed <= 0:
            return 100
        return min(100, int(((self.xp - cl_xp) / total_needed) * 100))


class PointTransaction(models.Model):
    CATEGORY_CHOICES = [
        ('registration', 'Account Registration'),
        ('daily_login', 'Daily Login'),
        ('wishlist', 'Wishlist Add'),
        ('product_view', 'Product Views'),
        ('review', 'Product Review'),
        ('order', 'Order Completed'),
        ('referral', 'Friend Referral'),
        ('mission', 'Mission Completed'),
        ('streak', 'Streak Milestone'),
        ('redemption', 'Reward Redeemed'),
        ('admin_adjust', 'Admin Adjustment'),
        ('badge', 'Badge Earned'),
    ]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='point_transactions')
    points = models.IntegerField(help_text="Positive=earned, Negative=spent")
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES)
    description = models.CharField(max_length=300)
    reference_id = models.CharField(max_length=200, blank=True, db_index=True,
                                    help_text="Unique ref to prevent duplicates")
    balance_after = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'category']),
            models.Index(fields=['user', 'created_at']),
        ]

    def __str__(self):
        sign = '+' if self.points > 0 else ''
        return f"{self.user.username} {sign}{self.points} ({self.category})"


class DailyStreak(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='daily_streak')
    current_streak = models.PositiveIntegerField(default=0)
    longest_streak = models.PositiveIntegerField(default=0)
    last_login_date = models.DateField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Daily Streak'

    def __str__(self):
        return f"{self.user.username} — {self.current_streak} day streak"


class Badge(models.Model):
    REQUIREMENT_TYPES = [
        ('first_purchase', 'First Purchase'),
        ('wishlist_count', 'Wishlist Item Count'),
        ('review_count', 'Review Count'),
        ('streak_days', 'Streak Days'),
        ('total_spent', 'Total Amount Spent'),
        ('mission_count', 'Missions Completed'),
        ('max_level', 'Reached Max Level'),
        ('order_count', 'Order Count'),
    ]
    name = models.CharField(max_length=100)
    description = models.TextField()
    icon = models.CharField(max_length=50, default='fa-trophy')
    emoji = models.CharField(max_length=10, default='🏆')
    color = models.CharField(max_length=20, default='#ff2d55')
    requirement_type = models.CharField(max_length=30, choices=REQUIREMENT_TYPES)
    requirement_value = models.PositiveIntegerField(default=1)
    bonus_points = models.PositiveIntegerField(default=0)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sort_order', 'id']

    def __str__(self):
        return f"{self.emoji} {self.name}"


class UserBadge(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='earned_badges')
    badge = models.ForeignKey(Badge, on_delete=models.CASCADE, related_name='earners')
    earned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ['user', 'badge']
        ordering = ['-earned_at']

    def __str__(self):
        return f"{self.user.username} earned {self.badge.name}"


class Mission(models.Model):
    MISSION_TYPES = [
        ('wishlist_add', 'Add Products to Wishlist'),
        ('product_view', 'View Products'),
        ('purchase', 'Complete a Purchase'),
        ('review', 'Write a Review'),
        ('daily_login', 'Daily Login'),
    ]
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    mission_type = models.CharField(max_length=30, choices=MISSION_TYPES)
    target_count = models.PositiveIntegerField(default=1)
    reward_xp = models.PositiveIntegerField(default=20)
    icon = models.CharField(max_length=50, default='fa-bullseye')
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['sort_order', 'id']

    def __str__(self):
        return f"{self.title} (+{self.reward_xp} XP)"


class MissionProgress(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='mission_progress')
    mission = models.ForeignKey(Mission, on_delete=models.CASCADE, related_name='progress_records')
    date = models.DateField(default=timezone.now)
    current_count = models.PositiveIntegerField(default=0)
    is_completed = models.BooleanField(default=False)
    is_claimed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ['user', 'mission', 'date']
        ordering = ['-date', 'mission__sort_order']

    def __str__(self):
        status = 'claimed' if self.is_claimed else ('done' if self.is_completed else f'{self.current_count}/{self.mission.target_count}')
        return f"{self.user.username} — {self.mission.title} [{status}]"

    @property
    def progress_percent(self):
        if self.mission.target_count <= 0:
            return 100
        return min(100, int((self.current_count / self.mission.target_count) * 100))


class Reward(models.Model):
    REWARD_TYPES = [
        ('flat_coupon', 'Flat Amount Coupon (₹)'),
        ('percent_coupon', 'Percentage Coupon (%)'),
        ('free_shipping', 'Free Shipping'),
    ]
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    reward_type = models.CharField(max_length=30, choices=REWARD_TYPES)
    value = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    points_required = models.PositiveIntegerField()
    icon = models.CharField(max_length=50, default='fa-gift')
    emoji = models.CharField(max_length=10, default='🎁')
    color = models.CharField(max_length=20, default='#ff2d55')
    stock = models.IntegerField(default=-1, help_text="-1 = unlimited")
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sort_order', 'points_required']

    def __str__(self):
        return f"{self.emoji} {self.name} ({self.points_required} pts)"

    @property
    def is_available(self):
        if not self.is_active:
            return False
        return self.stock == -1 or self.stock > 0


class RewardRedemption(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='reward_redemptions')
    reward = models.ForeignKey(Reward, on_delete=models.CASCADE, related_name='redemptions')
    points_spent = models.PositiveIntegerField()
    coupon_code = models.CharField(max_length=50, blank=True)
    is_used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} redeemed {self.reward.name} for {self.points_spent} pts"
