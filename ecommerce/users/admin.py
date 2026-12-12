from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User, OTPVerification


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ['username', 'email', 'first_name', 'last_name', 'phone', 'is_staff', 'is_active']
    search_fields = ['username', 'email', 'phone']
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Cartify Profile', {'fields': ('phone', 'address', 'city', 'state', 'pincode')}),
    )


@admin.register(OTPVerification)
class OTPVerificationAdmin(admin.ModelAdmin):
    """Read-only audit log of OTP logins.

    The OTP code itself is never shown: only an HMAC hash is stored, and even
    that is hidden from the admin so staff can never obtain a usable code.
    """
    list_display = ['identifier', 'status_badge', 'attempts', 'max_attempts', 'ip_address', 'created_at', 'expires_at', 'verified_at']
    list_filter = ['is_verified', 'created_at']
    search_fields = ['identifier', 'ip_address']
    date_hierarchy = 'created_at'
    ordering = ['-created_at']
    fields = ['identifier', 'is_verified', 'verified_at', 'attempts', 'max_attempts', 'ip_address', 'created_at', 'last_sent_at', 'expires_at']
    readonly_fields = fields  # everything is read-only (audit log)

    def has_add_permission(self, request):
        return False  # codes must only be issued through the login flow

    def has_change_permission(self, request, obj=None):
        return False  # view-only; prevents un-verifying / unlocking codes

    @admin.display(description='Status')
    def status_badge(self, obj):
        if obj.is_verified:
            return 'VERIFIED'
        if obj.is_locked:
            return 'LOCKED'
        if obj.is_expired:
            return 'EXPIRED'
        return 'PENDING'
