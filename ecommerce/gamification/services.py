"""
Gamification services — ALL point logic lives here.
Every function is called from Django backend only. Never trust frontend data.
"""
import uuid
import string
import random
from datetime import timedelta

from django.db import transaction
from django.db.models import Sum, F
from django.utils import timezone

from .models import (
    GamificationProfile, PointTransaction, DailyStreak,
    Badge, UserBadge, Mission, MissionProgress, Level,
    Reward, RewardRedemption,
)

# ---- Point values (single source of truth) ----
POINTS = {
    'registration': 50,
    'daily_login': 10,
    'wishlist_add': 5,
    'product_views_5': 10,
    'review': 25,
    'order_complete': 100,
    'referral': 200,
}

STREAK_MILESTONES = {
    3: 25,
    7: 100,
    30: 500,
}


def get_or_create_profile(user):
    profile, _ = GamificationProfile.objects.get_or_create(user=user)
    if not profile.current_level:
        first_level = Level.objects.order_by('level_number').first()
        if first_level:
            profile.current_level = first_level
            profile.save(update_fields=['current_level'])
    return profile


def _has_ref(user, reference_id):
    """Check if a transaction with this reference already exists."""
    return PointTransaction.objects.filter(
        user=user, reference_id=reference_id
    ).exists()


@transaction.atomic
def award_points(user, points, category, description, reference_id=''):
    profile = get_or_create_profile(user)
    if profile.is_suspended:
        return None
    if reference_id and _has_ref(user, reference_id):
        return None
    profile.total_points = F('total_points') + points
    profile.available_points = F('available_points') + points
    profile.xp = F('xp') + points
    profile.save(update_fields=['total_points', 'available_points', 'xp', 'updated_at'])
    profile.refresh_from_db()
    txn = PointTransaction.objects.create(
        user=user, points=points, category=category,
        description=description, reference_id=reference_id,
        balance_after=profile.available_points,
    )
    leveled_up = _check_level_up(profile)
    _check_badges(user, profile)
    return profile, txn, leveled_up


@transaction.atomic
def deduct_points(user, points, category, description, reference_id=''):
    profile = get_or_create_profile(user)
    if profile.is_suspended or profile.available_points < points:
        return None
    profile.available_points = F('available_points') - points
    profile.save(update_fields=['available_points', 'updated_at'])
    profile.refresh_from_db()
    txn = PointTransaction.objects.create(
        user=user, points=-points, category=category,
        description=description, reference_id=reference_id,
        balance_after=profile.available_points,
    )
    return profile, txn


def _check_level_up(profile):
    levels = Level.objects.order_by('-level_number')
    for level in levels:
        if profile.xp >= level.xp_required:
            if profile.current_level != level:
                profile.current_level = level
                profile.save(update_fields=['current_level'])
                return level
            break
    return None


def award_registration_points(user):
    ref = f'registration_{user.id}'
    return award_points(user, POINTS['registration'], 'registration',
                        'Welcome bonus for joining Cartify!', ref)


def award_daily_login(user):
    today = timezone.now().date()
    ref = f'daily_login_{user.id}_{today.isoformat()}'
    result = award_points(user, POINTS['daily_login'], 'daily_login',
                          'Daily login bonus', ref)
    _update_streak(user, today)
    return result


def _update_streak(user, today):
    streak, _ = DailyStreak.objects.get_or_create(user=user)
    if streak.last_login_date == today:
        return
    yesterday = today - timedelta(days=1)
    if streak.last_login_date == yesterday:
        streak.current_streak += 1
    elif streak.last_login_date is None or streak.last_login_date < yesterday:
        streak.current_streak = 1
    streak.last_login_date = today
    if streak.current_streak > streak.longest_streak:
        streak.longest_streak = streak.current_streak
    streak.save()
    if streak.current_streak in STREAK_MILESTONES:
        pts = STREAK_MILESTONES[streak.current_streak]
        ref = f'streak_{user.id}_{streak.current_streak}d_{today.isoformat()}'
        award_points(user, pts, 'streak',
                     f'{streak.current_streak}-day streak bonus!', ref)
    _advance_missions(user, 'daily_login')


def award_wishlist_points(user, product_id):
    ref = f'wishlist_{user.id}_{product_id}'
    result = award_points(user, POINTS['wishlist_add'], 'wishlist',
                          'Added product to wishlist', ref)
    _advance_missions(user, 'wishlist_add')
    return result


def award_product_view_points(user, product_id):
    today = timezone.now().date()
    ref = f'pv_{user.id}_{product_id}_{today.isoformat()}'
    if _has_ref(user, ref):
        return None
    profile = get_or_create_profile(user)
    PointTransaction.objects.create(
        user=user, points=0, category='product_view',
        description=f'Viewed product #{product_id}',
        reference_id=ref, balance_after=profile.available_points,
    )
    view_count = PointTransaction.objects.filter(
        user=user, category='product_view',
        reference_id__startswith=f'pv_{user.id}_',
        reference_id__endswith=f'_{today.isoformat()}',
    ).count()
    _advance_missions(user, 'product_view')
    if view_count > 0 and view_count % 5 == 0:
        batch_ref = f'pv_bonus_{user.id}_{today.isoformat()}_{view_count}'
        return award_points(user, POINTS['product_views_5'], 'product_view',
                            f'Viewed {view_count} products today!', batch_ref)
    return None


def award_order_points(user, order_id, total_amount):
    ref = f'order_{order_id}'
    result = award_points(user, POINTS['order_complete'], 'order',
                          f'Order #{order_id} completed', ref)
    _advance_missions(user, 'purchase')
    return result


def award_review_points(user, review_ref):
    ref = f'review_{review_ref}'
    result = award_points(user, POINTS['review'], 'review',
                          'Product review submitted', ref)
    _advance_missions(user, 'review')
    return result


def _advance_missions(user, mission_type):
    today = timezone.now().date()
    missions = Mission.objects.filter(is_active=True, mission_type=mission_type)
    for mission in missions:
        progress, _ = MissionProgress.objects.get_or_create(
            user=user, mission=mission, date=today,
            defaults={'current_count': 0},
        )
        if progress.is_completed:
            continue
        progress.current_count += 1
        if progress.current_count >= mission.target_count:
            progress.is_completed = True
            progress.completed_at = timezone.now()
        progress.save()


@transaction.atomic
def claim_mission_reward(user, mission_progress_id):
    try:
        progress = MissionProgress.objects.select_for_update().get(
            id=mission_progress_id, user=user,
        )
    except MissionProgress.DoesNotExist:
        return None
    if not progress.is_completed or progress.is_claimed:
        return None
    profile = get_or_create_profile(user)
    if profile.is_suspended:
        return None
    progress.is_claimed = True
    progress.claimed_at = timezone.now()
    progress.save()
    ref = f'mission_{progress.id}_{progress.date.isoformat()}'
    return award_points(user, progress.mission.reward_xp, 'mission',
                        f'Mission completed: {progress.mission.title}', ref)


def _check_badges(user, profile):
    """Check all badges and award any that are newly qualified."""
    earned_ids = set(UserBadge.objects.filter(user=user).values_list('badge_id', flat=True))
    badges = Badge.objects.filter(is_active=True).exclude(id__in=earned_ids)
    for badge in badges:
        if _qualifies_for_badge(user, profile, badge):
            ub, created = UserBadge.objects.get_or_create(user=user, badge=badge)
            if created and badge.bonus_points > 0:
                ref = f'badge_{badge.id}_{user.id}'
                if not _has_ref(user, ref):
                    profile.total_points += badge.bonus_points
                    profile.available_points += badge.bonus_points
                    profile.xp += badge.bonus_points
                    profile.save(update_fields=['total_points', 'available_points', 'xp'])
                    PointTransaction.objects.create(
                        user=user, points=badge.bonus_points, category='badge',
                        description=f'Badge earned: {badge.name}',
                        reference_id=ref, balance_after=profile.available_points,
                    )
                    _check_level_up(profile)


def _qualifies_for_badge(user, profile, badge):
    from orders.models import Order
    rt = badge.requirement_type
    rv = badge.requirement_value
    if rt == 'first_purchase':
        return Order.objects.filter(user=user, status__in=['confirmed', 'packed', 'shipped', 'out_for_delivery', 'delivered']).exists()
    elif rt == 'order_count':
        return Order.objects.filter(user=user, status__in=['confirmed', 'packed', 'shipped', 'out_for_delivery', 'delivered']).count() >= rv
    elif rt == 'wishlist_count':
        return PointTransaction.objects.filter(user=user, category='wishlist').count() >= rv
    elif rt == 'review_count':
        return PointTransaction.objects.filter(user=user, category='review').count() >= rv
    elif rt == 'streak_days':
        try:
            streak = DailyStreak.objects.get(user=user)
            return streak.longest_streak >= rv
        except DailyStreak.DoesNotExist:
            return False
    elif rt == 'total_spent':
        total = Order.objects.filter(
            user=user, status__in=['confirmed', 'packed', 'shipped', 'out_for_delivery', 'delivered']
        ).aggregate(total=Sum('total_amount'))['total'] or 0
        return total >= rv
    elif rt == 'mission_count':
        return MissionProgress.objects.filter(user=user, is_claimed=True).count() >= rv
    elif rt == 'max_level':
        max_lvl = Level.objects.order_by('-level_number').first()
        return max_lvl and profile.current_level == max_lvl
    return False


@transaction.atomic
def redeem_reward(user, reward_id):
    """Redeem a reward. Returns (redemption, coupon_code) or None."""
    try:
        reward = Reward.objects.select_for_update().get(id=reward_id)
    except Reward.DoesNotExist:
        return None
    if not reward.is_available:
        return None
    profile = get_or_create_profile(user)
    if profile.is_suspended or profile.available_points < reward.points_required:
        return None

    # Generate coupon code
    code = f'CARTIFY-{uuid.uuid4().hex[:8].upper()}'

    # Create coupon in promotions system
    from promotions.models import Coupon
    expiry = timezone.now() + timedelta(days=30)
    if reward.reward_type == 'flat_coupon':
        Coupon.objects.create(
            code=code, discount_type='flat', discount_value=reward.value,
            min_order_amount=0, max_discount_limit=0,
            start_date=timezone.now(), expiry_date=expiry,
            usage_limit=1, per_user_limit=1, is_active=True,
        )
    elif reward.reward_type == 'percent_coupon':
        Coupon.objects.create(
            code=code, discount_type='percent', discount_value=reward.value,
            min_order_amount=0, max_discount_limit=0,
            start_date=timezone.now(), expiry_date=expiry,
            usage_limit=1, per_user_limit=1, is_active=True,
        )
    elif reward.reward_type == 'free_shipping':
        Coupon.objects.create(
            code=code, discount_type='flat', discount_value=0,
            min_order_amount=0, max_discount_limit=0,
            start_date=timezone.now(), expiry_date=expiry,
            usage_limit=1, per_user_limit=1, is_active=True,
        )

    # Deduct points
    ref = f'redeem_{reward.id}_{user.id}_{timezone.now().isoformat()}'
    deduct_points(user, reward.points_required, 'redemption',
                  f'Redeemed: {reward.name}', ref)

    # Decrease stock
    if reward.stock > 0:
        reward.stock -= 1
        reward.save(update_fields=['stock'])

    redemption = RewardRedemption.objects.create(
        user=user, reward=reward,
        points_spent=reward.points_required,
        coupon_code=code,
    )
    return redemption
