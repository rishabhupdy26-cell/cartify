from django.contrib import admin
from django.db.models import Sum, Count
from django.utils.html import format_html

from .models import (
    Level, GamificationProfile, PointTransaction, DailyStreak,
    Badge, UserBadge, Mission, MissionProgress,
    Reward, RewardRedemption,
)


@admin.register(Level)
class LevelAdmin(admin.ModelAdmin):
    list_display = ['level_number', 'title', 'xp_required', 'icon', 'color']
    list_editable = ['title', 'xp_required']
    ordering = ['level_number']


@admin.register(GamificationProfile)
class GamificationProfileAdmin(admin.ModelAdmin):
    list_display = ['user', 'total_points', 'available_points', 'xp',
                    'current_level', 'is_suspended', 'updated_at']
    list_filter = ['is_suspended', 'current_level']
    search_fields = ['user__username', 'user__email']
    list_editable = ['is_suspended']
    readonly_fields = ['total_points', 'available_points', 'xp', 'created_at', 'updated_at']
    actions = ['suspend_users', 'unsuspend_users']

    def suspend_users(self, request, queryset):
        queryset.update(is_suspended=True)
    suspend_users.short_description = "Suspend selected users from gamification"

    def unsuspend_users(self, request, queryset):
        queryset.update(is_suspended=False)
    unsuspend_users.short_description = "Unsuspend selected users"


@admin.register(PointTransaction)
class PointTransactionAdmin(admin.ModelAdmin):
    list_display = ['user', 'points_display', 'category', 'description',
                    'balance_after', 'created_at']
    list_filter = ['category', 'created_at']
    search_fields = ['user__username', 'user__email', 'description', 'reference_id']
    readonly_fields = ['created_at']
    date_hierarchy = 'created_at'

    def points_display(self, obj):
        color = '#00c853' if obj.points > 0 else '#ff3b30'
        sign = '+' if obj.points > 0 else ''
        return format_html(
            '<span style="color:{};font-weight:700;">{}{}</span>',
            color, sign, obj.points
        )
    points_display.short_description = 'Points'


@admin.register(DailyStreak)
class DailyStreakAdmin(admin.ModelAdmin):
    list_display = ['user', 'current_streak', 'longest_streak', 'last_login_date']
    search_fields = ['user__username']


@admin.register(Badge)
class BadgeAdmin(admin.ModelAdmin):
    list_display = ['emoji', 'name', 'requirement_type', 'requirement_value',
                    'bonus_points', 'earner_count', 'is_active']
    list_editable = ['is_active', 'bonus_points']
    list_filter = ['requirement_type', 'is_active']

    def earner_count(self, obj):
        return obj.earners.count()
    earner_count.short_description = 'Earned By'


@admin.register(UserBadge)
class UserBadgeAdmin(admin.ModelAdmin):
    list_display = ['user', 'badge', 'earned_at']
    list_filter = ['badge', 'earned_at']
    search_fields = ['user__username']


@admin.register(Mission)
class MissionAdmin(admin.ModelAdmin):
    list_display = ['title', 'mission_type', 'target_count', 'reward_xp',
                    'completions_today', 'is_active']
    list_editable = ['is_active', 'reward_xp', 'target_count']
    list_filter = ['mission_type', 'is_active']

    def completions_today(self, obj):
        from django.utils import timezone
        today = timezone.now().date()
        return obj.progress_records.filter(date=today, is_completed=True).count()
    completions_today.short_description = "Completed Today"


@admin.register(MissionProgress)
class MissionProgressAdmin(admin.ModelAdmin):
    list_display = ['user', 'mission', 'date', 'current_count',
                    'is_completed', 'is_claimed']
    list_filter = ['is_completed', 'is_claimed', 'date']
    search_fields = ['user__username']


@admin.register(Reward)
class RewardAdmin(admin.ModelAdmin):
    list_display = ['emoji', 'name', 'reward_type', 'value',
                    'points_required', 'stock', 'redemption_count', 'is_active']
    list_editable = ['is_active', 'points_required', 'stock']
    list_filter = ['reward_type', 'is_active']

    def redemption_count(self, obj):
        return obj.redemptions.count()
    redemption_count.short_description = 'Redeemed'


@admin.register(RewardRedemption)
class RewardRedemptionAdmin(admin.ModelAdmin):
    list_display = ['user', 'reward', 'points_spent', 'coupon_code',
                    'is_used', 'created_at']
    list_filter = ['is_used', 'created_at']
    search_fields = ['user__username', 'coupon_code']
    readonly_fields = ['created_at']
