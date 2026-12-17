from django.urls import path
from . import recovery, views

urlpatterns = [
    path('register/', views.register_view, name='register'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('profile/', views.profile_view, name='profile'),

    path('forgot-password/', recovery.start, name='password_reset'),
    path('forgot-password/verify/', recovery.verify, name='password_reset_verify'),
    path('forgot-password/resend/', recovery.resend, name='password_reset_resend'),
    path('forgot-password/new/', recovery.choose, name='password_reset_confirm'),

    # FEATURE 1: OTP LOGIN
    path('otp-login/', views.otp_login_view, name='otp_login'),
    path('otp-verify/', views.otp_verify_view, name='otp_verify'),
    path('otp-resend/', views.otp_resend_api, name='otp_resend_api'),
    path('otp-status/', views.otp_status_api, name='otp_status_api'),
]
