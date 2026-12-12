"""
Signals for automatic gamification triggers.
Connects to existing Django signals to award points without modifying existing code.
"""
from django.contrib.auth.signals import user_logged_in
from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(user_logged_in)
def on_user_login(sender, request, user, **kwargs):
    """Award daily login points and update streak on every login."""
    from gamification.services import award_daily_login
    try:
        award_daily_login(user)
    except Exception:
        pass  # Never break login flow


@receiver(post_save, sender='users.User')
def on_user_created(sender, instance, created, **kwargs):
    """Award registration bonus for new users."""
    if created:
        from gamification.services import award_registration_points
        try:
            award_registration_points(instance)
        except Exception:
            pass
