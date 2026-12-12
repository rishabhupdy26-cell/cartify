from datetime import timedelta
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.db.models import Sum, Count

from .models import (
    GamificationProfile, PointTransaction, DailyStreak,
    Badge, UserBadge, Mission, MissionProgress, Level,
    Reward, RewardRedemption,
)
from .services import get_or_create_profile, claim_mission_reward, redeem_reward


@login_required
def dashboard_view(request):
    profile = get_or_create_profile(request.user)
    today = timezone.now().date()

    # Streak
    streak, _ = DailyStreak.objects.get_or_create(user=request.user)
    streak_days = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        completed = streak.last_login_date is not None and d <= streak.last_login_date and (
            streak.current_streak >= (today - d).days + 1
            if d >= (today - timedelta(days=streak.current_streak - 1)) else False
        )
        streak_days.append({'date': d, 'day': d.strftime('%a'), 'completed': completed})

    # Recalculate streak_days properly
    streak_days = []
    streak_start = today - timedelta(days=streak.current_streak - 1) if streak.current_streak > 0 and streak.last_login_date == today else (
        today - timedelta(days=streak.current_streak) if streak.current_streak > 0 else today
    )
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        completed = (streak.current_streak > 0 and
                     streak.last_login_date is not None and
                     streak_start <= d <= streak.last_login_date)
        streak_days.append({'date': d, 'day': d.strftime('%a'), 'completed': completed})

    # Badges
    earned_badge_ids = set(UserBadge.objects.filter(user=request.user).values_list('badge_id', flat=True))
    earned_badges_qs = UserBadge.objects.filter(user=request.user).select_related('badge')
    all_badges = Badge.objects.filter(is_active=True)
    badges = []
    for badge in all_badges:
        badges.append({
            'badge': badge,
            'earned': badge.id in earned_badge_ids,
            'earned_at': next((ub.earned_at for ub in earned_badges_qs if ub.badge_id == badge.id), None),
        })

    # Missions
    missions = []
    active_missions = Mission.objects.filter(is_active=True)
    for mission in active_missions:
        progress, _ = MissionProgress.objects.get_or_create(
            user=request.user, mission=mission, date=today,
            defaults={'current_count': 0},
        )
        missions.append({'mission': mission, 'progress': progress})

    # Levels
    levels = Level.objects.all()

    # Rewards (top 4)
    rewards = Reward.objects.filter(is_active=True)[:4]

    # Recent transactions
    recent_txns = PointTransaction.objects.filter(
        user=request.user
    ).exclude(points=0)[:5]

    context = {
        'profile': profile,
        'streak': streak,
        'streak_days': streak_days,
        'badges': badges,
        'missions': missions,
        'levels': levels,
        'rewards': rewards,
        'recent_txns': recent_txns,
        'earned_count': len(earned_badge_ids),
        'total_badges': all_badges.count(),
    }
    return render(request, 'gamification/dashboard.html', context)


@login_required
def rewards_view(request):
    profile = get_or_create_profile(request.user)
    rewards = Reward.objects.filter(is_active=True)
    redemptions = RewardRedemption.objects.filter(user=request.user)[:10]
    return render(request, 'gamification/rewards.html', {
        'profile': profile,
        'rewards': rewards,
        'redemptions': redemptions,
    })


@login_required
def history_view(request):
    profile = get_or_create_profile(request.user)
    filter_type = request.GET.get('filter', 'all')
    txns = PointTransaction.objects.filter(user=request.user).exclude(points=0)
    if filter_type == 'earned':
        txns = txns.filter(points__gt=0)
    elif filter_type == 'spent':
        txns = txns.filter(points__lt=0)
    return render(request, 'gamification/history.html', {
        'profile': profile,
        'transactions': txns[:50],
        'filter_type': filter_type,
    })


@login_required
def claim_mission_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    progress_id = request.POST.get('progress_id')
    if not progress_id:
        return JsonResponse({'error': 'Missing progress_id'}, status=400)
    result = claim_mission_reward(request.user, int(progress_id))
    if result is None:
        return JsonResponse({'error': 'Cannot claim this mission'}, status=400)
    profile, txn, leveled_up = result
    data = {
        'success': True,
        'points': txn.points,
        'total_points': profile.available_points,
        'xp': profile.xp,
    }
    if leveled_up:
        data['level_up'] = {
            'level': leveled_up.level_number,
            'title': leveled_up.title,
        }
    return JsonResponse(data)


@login_required
def redeem_reward_api(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    reward_id = request.POST.get('reward_id')
    if not reward_id:
        return JsonResponse({'error': 'Missing reward_id'}, status=400)
    redemption = redeem_reward(request.user, int(reward_id))
    if redemption is None:
        return JsonResponse({'error': 'Cannot redeem this reward. Check your points balance.'}, status=400)
    profile = get_or_create_profile(request.user)
    return JsonResponse({
        'success': True,
        'coupon_code': redemption.coupon_code,
        'points_spent': redemption.points_spent,
        'remaining_points': profile.available_points,
        'reward_name': redemption.reward.name,
    })
