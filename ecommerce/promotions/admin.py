from django.contrib import admin, messages
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import redirect, render
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html
from orders.models import Order

from .forms import FlashSaleAdminForm, FlashSaleBulkForm
from .models import (
    FlashSale, Offer,
    DailyCoupon, ComparisonLog, Coupon, CouponUsage,
    SpinWheelReward, WheelConfig, SpinWheelSpin,
)


def _pill(text, color):
    return format_html(
        '<span style="background:{}22;color:{};padding:3px 12px;'
        'border-radius:999px;font-size:.75rem;font-weight:700;">{}</span>',
        color, color, text
    )


class FlashSaleStatusFilter(admin.SimpleListFilter):
    title = 'status'
    parameter_name = 'status'

    def lookups(self, request, model_admin):
        return [('live', 'Live now'), ('upcoming', 'Upcoming'), ('expired', 'Expired'), ('inactive', 'Inactive')]

    def queryset(self, request, queryset):
        now = timezone.now()
        value = self.value()
        if value == 'live':
            return queryset.filter(is_active=True, start_date__lte=now, end_date__gt=now)
        if value == 'upcoming':
            return queryset.filter(is_active=True, start_date__gt=now)
        if value == 'expired':
            return queryset.filter(end_date__lte=now)
        if value == 'inactive':
            return queryset.filter(is_active=False)
        return queryset


@admin.register(FlashSale)
class FlashSaleAdmin(admin.ModelAdmin):
    form = FlashSaleAdminForm
    list_display = [
        'product', 'discount_display', 'sale_price_display',
        'start_date', 'end_date', 'status_badge',
        'stock_display', 'is_active',
    ]
    list_filter = [FlashSaleStatusFilter, 'is_active', 'product__category']
    search_fields = ['product__name', 'title']
    list_editable = ['is_active']
    readonly_fields = ['sold_count', 'created_at', 'pricing_preview']
    autocomplete_fields = ['product']
    date_hierarchy = 'start_date'
    list_per_page = 25
    actions = ['activate_sales', 'deactivate_sales', 'end_sales_now']
    fieldsets = (
        ('Product', {'fields': ('product', 'title')}),
        ('Pricing', {
            'fields': ('discount_percent', 'fixed_sale_price', 'pricing_preview'),
            'description': 'Choose ONE pricing mode. The sale price is always derived from the '
                           'current product price, so a discount is never applied twice.',
        }),
        ('Schedule', {'fields': ('start_date', 'end_date')}),
        ('Stock & Status', {'fields': ('stock_limit', 'sold_count', 'is_active', 'created_at')}),
    )

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path('bulk-create/', self.admin_site.admin_view(self.bulk_create_view),
                 name='promotions_flashsale_bulk_create'),
        ]
        return custom + urls

    def bulk_create_view(self, request):
        """Create the same flash sale for several products at once."""
        if not self.has_add_permission(request):
            messages.error(request, 'You do not have permission to add flash sales.')
            return redirect('admin:promotions_flashsale_changelist')

        initial = {}
        ids = request.GET.get('ids')
        if ids:
            initial['products'] = [int(x) for x in ids.split(',') if x.strip().isdigit()]

        if request.method == 'POST':
            form = FlashSaleBulkForm(request.POST)
            if form.is_valid():
                created = form.save()
                for sale in created:
                    self.log_addition(request, sale, 'Created via bulk flash-sale form')
                messages.success(request, f'Created {len(created)} flash sale(s).')
                return redirect('admin:promotions_flashsale_changelist')
        else:
            form = FlashSaleBulkForm(initial=initial)

        context = {
            **self.admin_site.each_context(request),
            'title': 'Create flash sale for multiple products',
            'form': form,
            'opts': self.model._meta,
            'has_view_permission': True,
        }
        return render(request, 'admin/promotions/flashsale/bulk_create.html', context)

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context['bulk_create_url'] = reverse('admin:promotions_flashsale_bulk_create')
        return super().changelist_view(request, extra_context=extra_context)

    # ---- columns ----
    def discount_display(self, obj):
        if obj.fixed_sale_price is not None:
            return format_html('<b style="color:#ef4444;">₹{}</b> <span style="color:#94a3b8;font-size:.8em;">(-{}%)</span>',
                               obj.fixed_sale_price, obj.effective_discount_percent)
        return format_html('<b style="color:#ef4444;">-{}%</b>', obj.discount_percent or 0)
    discount_display.short_description = 'Discount'

    def sale_price_display(self, obj):
        return format_html(
            '<b>₹{}</b> <s style="color:#94a3b8;font-size:.8em;">₹{}</s>',
            obj.sale_price, obj.product.price)
    sale_price_display.short_description = 'Sale Price'

    def pricing_preview(self, obj):
        if not obj or not obj.pk:
            return 'Save to preview the computed sale price.'
        return format_html(
            'Regular <s>₹{}</s> → Sale <b style="color:#ef4444;">₹{}</b> (saves ₹{}, -{}%)',
            obj.product.price, obj.sale_price, obj.savings, obj.effective_discount_percent)
    pricing_preview.short_description = 'Computed price'

    def status_badge(self, obj):
        status = obj.status
        if status == 'live':
            return _pill('🔴 LIVE', '#10b981')
        if status == 'upcoming':
            return _pill('🕐 UPCOMING', '#3b82f6')
        if status == 'inactive':
            return _pill('INACTIVE', '#f59e0b')
        return _pill('EXPIRED', '#94a3b8')
    status_badge.short_description = 'Status'

    def stock_display(self, obj):
        return format_html('<b>{}</b> left <span style="color:#94a3b8;font-size:.8em;">({} sold)</span>',
                           obj.remaining_stock, obj.sold_count)
    stock_display.short_description = 'Stock'

    # ---- actions (permission-checked) ----
    @admin.action(description='Activate selected flash sales')
    def activate_sales(self, request, queryset):
        if not self.has_change_permission(request):
            self.message_user(request, 'Permission denied.', level=messages.ERROR)
            return
        updated = queryset.update(is_active=True)
        self.message_user(request, f'{updated} flash sale(s) activated.')

    @admin.action(description='Deactivate selected flash sales')
    def deactivate_sales(self, request, queryset):
        if not self.has_change_permission(request):
            self.message_user(request, 'Permission denied.', level=messages.ERROR)
            return
        updated = queryset.update(is_active=False)
        self.message_user(request, f'{updated} flash sale(s) deactivated.')

    @admin.action(description='End selected flash sales now')
    def end_sales_now(self, request, queryset):
        if not self.has_change_permission(request):
            self.message_user(request, 'Permission denied.', level=messages.ERROR)
            return
        now = timezone.now()
        updated = queryset.filter(end_date__gt=now).update(end_date=now)
        self.message_user(request, f'{updated} flash sale(s) ended.')


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ['title', 'product', 'category', 'discount_display',
                    'start_date', 'end_date', 'is_active', 'live_badge']
    list_filter = ['is_active']
    search_fields = ['title', 'product__name', 'category__name']
    list_editable = ['is_active']
    list_per_page = 25

    def discount_display(self, obj):
        return format_html('<b style="color:#ef4444;">{} OFF</b>', obj.discount_label)
    discount_display.short_description = 'Discount'

    def live_badge(self, obj):
        return _pill('LIVE', '#10b981') if obj.is_live else _pill('INACTIVE', '#94a3b8')
    live_badge.short_description = 'Status'


class DailyCouponUsedFilter(admin.SimpleListFilter):
    title = 'used'
    parameter_name = 'is_used'

    def lookups(self, request, model_admin):
        return [('yes', 'Yes'), ('no', 'No')]

    def queryset(self, request, queryset):
        if self.value() not in {'yes', 'no'}:
            return queryset
        completed_orders = Order.objects.filter(daily_coupon=OuterRef('pk')).exclude(
            status__in=['pending', 'cancelled'],
        ).exclude(payment_status='failed')
        used = Q(is_used=True) | Q(Exists(completed_orders))
        return queryset.filter(used if self.value() == 'yes' else ~used)


@admin.register(DailyCoupon)
class DailyCouponAdmin(admin.ModelAdmin):
    list_display = ['code', 'user', 'discount_percent', 'claim_date', 'expires_at', 'valid_badge']
    list_filter = [DailyCouponUsedFilter, 'claim_date']
    search_fields = ['code', 'user__username', 'user__email']
    readonly_fields = ['code', 'expires_at', 'created_at']

    def valid_badge(self, obj):
        status = obj.redemption_status
        if status:
            return _pill(status.upper(), '#94a3b8')
        if obj.expires_at <= timezone.now():
            return _pill('EXPIRED', '#f59e0b')
        return _pill('VALID', '#10b981')
    valid_badge.short_description = 'Validity'


@admin.register(ComparisonLog)
class ComparisonLogAdmin(admin.ModelAdmin):
    list_display = ['product', 'user', 'session_key', 'created_at']
    list_filter = ['created_at']
    search_fields = ['product__name', 'user__username']
    readonly_fields = ['created_at']


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = [
        'code_display', 'discount_type', 'discount_display',
        'min_order_amount', 'date_range', 'usage_display', 'active_badge',
    ]
    list_filter = ['discount_type', 'is_active']
    search_fields = ['code']
    readonly_fields = ['created_at']
    list_per_page = 25

    def code_display(self, obj):
        return format_html(
            '<span style="font-family:monospace;font-weight:800;font-size:.9rem;'
            'background:var(--bg-hover,#f1f5f9);padding:4px 10px;border-radius:6px;">{}</span>',
            obj.code)
    code_display.short_description = 'Code'
    code_display.admin_order_field = 'code'

    def discount_display(self, obj):
        if obj.discount_type == 'percent':
            return format_html('<b style="color:#8b5cf6;">{}% OFF</b>', obj.discount_value)
        return format_html('<b style="color:#10b981;">₹{} OFF</b>', obj.discount_value)
    discount_display.short_description = 'Value'

    def date_range(self, obj):
        s = obj.start_date.strftime('%d %b %Y') if obj.start_date else '—'
        e = obj.expiry_date.strftime('%d %b %Y') if obj.expiry_date else '—'
        return format_html('<span style="font-size:.82em;">{} → {}</span>', s, e)
    date_range.short_description = 'Valid Period'

    def usage_display(self, obj):
        used = obj.usage_count
        limit = obj.usage_limit or '∞'
        return format_html('<b>{}</b> / {}', used, limit)
    usage_display.short_description = 'Used / Limit'

    def active_badge(self, obj):
        if obj.is_active:
            now = timezone.now()
            if obj.expiry_date and now > obj.expiry_date:
                return _pill('EXPIRED', '#f59e0b')
            return _pill('ACTIVE', '#10b981')
        return _pill('INACTIVE', '#94a3b8')
    active_badge.short_description = 'Status'


@admin.register(CouponUsage)
class CouponUsageAdmin(admin.ModelAdmin):
    list_display = ['user', 'coupon', 'order', 'redemption_status', 'discount_amount', 'created_at']
    list_select_related = ['user', 'coupon', 'order']
    list_filter = ['created_at']
    search_fields = ['user__username', 'user__email', 'coupon__code']
    readonly_fields = ['created_at']

    @admin.display(description='Redemption')
    def redemption_status(self, obj):
        if obj.order:
            if obj.order.status == 'cancelled' or obj.order.payment_status == 'failed':
                return 'Released'
            if obj.order.status == 'pending':
                return 'Reserved'
        return 'Used'


@admin.register(SpinWheelReward)
class SpinWheelRewardAdmin(admin.ModelAdmin):
    list_display = ['label', 'reward_type', 'value', 'weight', 'color', 'icon', 'is_active']
    list_editable = ['is_active', 'weight']
    list_filter = ['reward_type', 'is_active']


@admin.register(WheelConfig)
class WheelConfigAdmin(admin.ModelAdmin):
    list_display = ['title', 'is_enabled', 'spin_cooldown_hours', 'updated_at']


@admin.register(SpinWheelSpin)
class SpinWheelSpinAdmin(admin.ModelAdmin):
    list_display = ['user', 'reward', 'coupon_code', 'is_applied', 'created_at']
    list_filter = ['is_applied', 'created_at']
    search_fields = ['user__username', 'coupon_code']
    readonly_fields = ['created_at']
from . import marketplace_admin  # noqa: F401  (register marketplace admin)
