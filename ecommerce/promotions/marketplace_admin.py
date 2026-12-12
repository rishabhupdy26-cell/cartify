from datetime import timedelta

from django import forms
from django.contrib import admin, messages
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .marketplace_models import ExternalPriceHistory, ExternalProduct, PriceAlert, PriceAlertNotice, PriceSyncLog, ProductMatch, ShoppingPlatform
from .price_compare.matching import evaluate
from .price_compare.sync import queue_refresh, save_match


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ShoppingPlatform)
class ShoppingPlatformAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'enabled', 'refresh_minutes', 'stale_minutes', 'next_sync_at', 'requests_last_30_days')
    list_filter = ('enabled',)
    readonly_fields = ('next_sync_at', 'last_sync_started_at', 'retry_not_before')
    actions = ('schedule_refresh',)
    prepopulated_fields = {'slug': ('name',)}

    @admin.display(description='Requests (30 days)')
    def requests_last_30_days(self, obj):
        return obj.sync_logs.filter(started_at__gte=timezone.now() - timedelta(days=30)).aggregate(total=Sum('requests'))['total'] or 0

    @admin.action(description='Queue eligible provider refreshes')
    def schedule_refresh(self, request, platforms):
        count = queue_refresh(platforms)
        self.message_user(request, f'{count} provider refreshes queued for the next scheduled run.')


@admin.register(ExternalProduct)
class ExternalProductAdmin(ReadOnlyAdmin):
    list_display = ('title', 'platform', 'mode', 'seller', 'price', 'shipping', 'availability', 'observed_at')
    list_filter = ('platform', 'mode', 'availability')
    search_fields = ('title', 'external_id', 'seller')


class MatchAdminForm(forms.ModelForm):
    class Meta:
        model = ProductMatch
        fields = ('product', 'listing')

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('product') and cleaned.get('listing'):
            if ProductMatch.objects.filter(product=cleaned['product'], listing=cleaned['listing']).exists():
                raise forms.ValidationError('This mapping already exists.')
        return cleaned


@admin.register(ProductMatch)
class ProductMatchAdmin(admin.ModelAdmin):
    form = MatchAdminForm
    list_display = ('product', 'listing', 'status', 'confidence', 'reviewed_at')
    list_filter = ('status', 'listing__platform', 'listing__mode')
    search_fields = ('product__name', 'listing__title', 'listing__external_id')
    autocomplete_fields = ('product', 'listing')
    actions = ('approve', 'reject')
    readonly_fields = ('status', 'confidence', 'evidence', 'fingerprint', 'reviewed_by', 'reviewed_at')

    def get_readonly_fields(self, request, obj=None):
        return (*self.readonly_fields, 'product', 'listing') if obj else self.readonly_fields

    def save_model(self, request, obj, form, change):
        if not change:
            obj.status, obj.confidence, obj.evidence, obj.fingerprint = evaluate(obj.product, obj.listing.title, obj.listing.identity)
            if obj.status == ProductMatch.Status.APPROVED:
                obj.status = ProductMatch.Status.REVIEW
        super().save_model(request, obj, form, change)

    @admin.action(description='Approve selected compatible matches')
    def approve(self, request, queryset):
        approved = 0
        for match in queryset.select_related('product__category', 'listing'):
            with transaction.atomic():
                listing = ExternalProduct.objects.select_for_update().get(pk=match.listing_id)
                match = save_match(match.product, listing, allow_auto=False)
                if evaluate(match.product, listing.title, listing.identity)[0] == ProductMatch.Status.REJECTED or ProductMatch.objects.filter(
                    listing=listing, status=ProductMatch.Status.APPROVED,
                ).exclude(pk=match.pk).exists():
                    continue
                ProductMatch.objects.filter(pk=match.pk).update(
                    status=ProductMatch.Status.APPROVED, reviewed_by=request.user, reviewed_at=timezone.now(),
                )
                approved += 1
        self.message_user(request, f'{approved} matches approved. Conflicting or competing mappings require correction.',
                          level=messages.INFO)

    @admin.action(description='Reject selected matches')
    def reject(self, request, queryset):
        count = queryset.update(status=ProductMatch.Status.REJECTED, reviewed_by=request.user,
                                reviewed_at=timezone.now())
        self.message_user(request, f'{count} matches rejected.')


@admin.register(ExternalPriceHistory)
class ExternalPriceHistoryAdmin(ReadOnlyAdmin):
    list_display = ('listing', 'date', 'price', 'shipping', 'observed_at')
    list_filter = ('listing__platform', 'listing__mode', 'date')
    search_fields = ('listing__title',)


@admin.register(PriceAlert)
class PriceAlertAdmin(ReadOnlyAdmin):
    list_display = ('product', 'target', 'enabled', 'in_app', 'email', 'armed', 'created_at')
    list_filter = ('enabled', 'armed', 'in_app', 'email')


@admin.register(PriceAlertNotice)
class PriceAlertNoticeAdmin(ReadOnlyAdmin):
    list_display = ('alert', 'platform', 'total', 'created_at', 'email_pending', 'email_failed', 'emailed_at')
    list_filter = ('email_pending', 'email_failed')


@admin.register(PriceSyncLog)
class PriceSyncLogAdmin(ReadOnlyAdmin):
    list_display = ('platform', 'started_at', 'status', 'requests', 'processed', 'rejected', 'detail')
    list_filter = ('platform', 'status')
