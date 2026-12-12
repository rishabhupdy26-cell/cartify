def gamification_processor(request):
    """Add gamification data to all templates for navbar display."""
    if not request.user.is_authenticated:
        return {}
    try:
        from .models import GamificationProfile
        profile = GamificationProfile.objects.select_related('current_level').filter(
            user=request.user
        ).first()
        if profile:
            return {
                'gam_points': profile.available_points,
                'gam_level': profile.level_title,
                'gam_level_num': profile.level_number,
            }
    except Exception:
        pass
    return {}
