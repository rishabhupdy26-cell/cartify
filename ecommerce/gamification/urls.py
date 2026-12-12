from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard_view, name='gamification_dashboard'),
    path('rewards/', views.rewards_view, name='gamification_rewards'),
    path('history/', views.history_view, name='gamification_history'),
    path('api/claim-mission/', views.claim_mission_api, name='gamification_claim_mission'),
    path('api/redeem-reward/', views.redeem_reward_api, name='gamification_redeem_reward'),
]
