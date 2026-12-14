from django import forms
from django.contrib import admin
from django.db import connection
from django.utils.html import format_html
from .models import Order, OrderItem


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ['item_image', 'product_name', 'price', 'quantity', 'item_subtotal']
    fields = ['item_image', 'product_name', 'price', 'quantity', 'item_subtotal']

    def get_readonly_fields(self, request, obj=None):
        if obj and (obj.payment_method == 'replacement' or obj.items.filter(returns__isnull=False).exists()):
            return [*self.readonly_fields, 'product', 'quantity']
        return self.readonly_fields

    def item_image(self, obj):
        if obj.product:
            img = obj.product.images.first()
            url = None
            if img and img.image:
                url = img.image.url
            elif obj.product.image:
                url = obj.product.image.url
            if url:
                return format_html(
                    '<img src="{}" style="width:36px;height:36px;object-fit:cover;border-radius:6px;" />',
                    url
                )
        return '—'
    item_image.short_description = ''

    def item_subtotal(self, obj):
        if obj.price is not None and obj.quantity is not None:
            return format_html('<b>₹{}</b>', obj.price * obj.quantity)
        return '—'
    item_subtotal.short_description = 'Subtotal'


STATUS_COLORS = {
    'pending': ('#f59e0b', '#f59e0b22'),
    'confirmed': ('#3b82f6', '#3b82f622'),
    'packed': ('#8b5cf6', '#8b5cf622'),
    'shipped': ('#06b6d4', '#06b6d422'),
    'out_for_delivery': ('#f97316', '#f9731622'),
    'delivered': ('#10b981', '#10b98122'),
    'cancelled': ('#ef4444', '#ef444422'),
}

PAYMENT_COLORS = {
    'paid': ('#10b981', '#10b98122'),
    'pending': ('#f59e0b', '#f59e0b22'),
    'failed': ('#ef4444', '#ef444422'),
}


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = [
        'order_number_display', 'customer_display', 'date_display',
        'items_count', 'total_display', 'status_badge', 'payment_badge',
        'actions_display',
    ]
    list_filter = ['status', 'payment_method', 'payment_status', 'created_at']
    list_display_links = None
    search_fields = ['full_name', 'email', 'phone', 'id']
    list_per_page = 25
    ordering = ['-created_at']
    date_hierarchy = 'created_at'
    inlines = [OrderItemInline]
    readonly_fields = ['created_at', 'updated_at', 'order_number']
    fieldsets = (
        ('Order', {'fields': ('order_number', 'status', 'notes')}),
        ('Customer', {'fields': ('user', 'full_name', 'email', 'phone')}),
        ('Shipping', {'fields': ('address', 'city', 'state', 'pincode')}),
        ('Payment', {'fields': ('payment_method', 'payment_status', 'transaction_id')}),
        ('Totals', {'fields': ('total_amount', 'coupon_code', 'discount_amount')}),
        ('Dates', {'fields': ('created_at', 'updated_at')}),
    )

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if obj and (obj.payment_method in ('upi', 'replacement') or obj.items.filter(returns__isnull=False).exists()):
            return (*fields, 'user', 'payment_method', 'payment_status', 'transaction_id',
                    'total_amount', 'coupon_code', 'discount_amount')
        return fields

    def get_queryset(self, request):
        rows = super().get_queryset(request)
        if request.method == 'POST' and connection.in_atomic_block:
            return rows.select_for_update()
        return rows

    def get_form(self, request, obj=None, **kwargs):
        base_form = super().get_form(request, obj, **kwargs)
        if obj and obj.payment_method == 'replacement':
            class ReplacementForm(base_form):
                def clean_status(self):
                    next_status = {'confirmed': ('packed','shipped'), 'packed': ('shipped',),
                                   'shipped': ('out_for_delivery','delivered'), 'out_for_delivery': ('delivered',)}
                    wanted = self.cleaned_data['status']
                    if wanted != obj.status and wanted not in next_status.get(obj.status, ()):
                        raise forms.ValidationError('Follow the replacement shipping sequence.')
                    return wanted
            return ReplacementForm
        if not obj or obj.payment_method != 'upi':
            return base_form

        class UPIOrderForm(base_form):
            def clean_status(self):
                wanted = self.cleaned_data['status']
                current = self.instance
                if wanted != current.status and (current.payment_status != 'paid' or wanted in ('cancelled', 'pending')
                                                or current.status == 'cancelled'):
                    raise forms.ValidationError('Use UPI Payment Management for payment verification or cancellation.')
                return wanted

        return UPIOrderForm

    def has_delete_permission(self, request, obj=None):
        return (obj is None or obj.payment_method != 'upi') and super().has_delete_permission(request, obj)

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset.exclude(payment_method='upi'))

    def order_number_display(self, obj):
        return format_html(
            '<a href="/admin/orders/order/{}/change/" style="font-weight:700;color:var(--text-primary,#0f172a);text-decoration:none;">{}</a>',
            obj.id, obj.order_number
        )
    order_number_display.short_description = 'Order #'
    order_number_display.admin_order_field = 'id'

    def customer_display(self, obj):
        return format_html(
            '<span style="font-weight:600;">{}</span>',
            obj.full_name
        )
    customer_display.short_description = 'Customer'
    customer_display.admin_order_field = 'full_name'

    def date_display(self, obj):
        return format_html(
            '<div style="white-space:nowrap;">{}</div>'
            '<div style="font-size:.78em;color:#94a3b8;white-space:nowrap;">{}</div>',
            obj.created_at.strftime('%d %b %Y'),
            obj.created_at.strftime('%I:%M %p'),
        )
    date_display.short_description = 'Date'
    date_display.admin_order_field = 'created_at'

    def items_count(self, obj):
        count = obj.items.count()
        return format_html('<span style="font-weight:600;">{}</span>', count)
    items_count.short_description = 'Items'

    def total_display(self, obj):
        return format_html('<span style="font-weight:800;">₹{}</span>', obj.total_amount)
    total_display.short_description = 'Total'
    total_display.admin_order_field = 'total_amount'

    def status_badge(self, obj):
        color, bg = STATUS_COLORS.get(obj.status, ('#94a3b8', '#94a3b822'))
        return format_html(
            '<span style="display:inline-flex;align-items:center;gap:5px;background:{};color:{};padding:4px 12px;border-radius:999px;'
            'font-size:.75rem;font-weight:700;white-space:nowrap;">'
            '<span style="width:7px;height:7px;border-radius:50%;background:{};display:inline-block;"></span>{}</span>',
            bg, color, color, obj.get_status_display()
        )
    status_badge.short_description = 'Status'
    status_badge.admin_order_field = 'status'

    def payment_badge(self, obj):
        color, bg = PAYMENT_COLORS.get(obj.payment_status, ('#94a3b8', '#94a3b822'))
        return format_html(
            '<span style="display:inline-flex;align-items:center;gap:5px;background:{};color:{};padding:4px 12px;border-radius:999px;'
            'font-size:.75rem;font-weight:700;white-space:nowrap;">'
            '<span style="width:7px;height:7px;border-radius:50%;background:{};display:inline-block;"></span>{}</span>',
            bg, color, color, obj.payment_status.title()
        )
    payment_badge.short_description = 'Payment'
    payment_badge.admin_order_field = 'payment_status'

    def actions_display(self, obj):
        return format_html(
            '<a href="/admin/orders/order/{}/change/" style="color:#3b82f6;font-size:.8rem;font-weight:600;text-decoration:none;margin-right:10px;">'
            '<i class="fa-solid fa-eye" style="margin-right:3px;"></i>View</a>'
            '<a href="/admin/orders/order/{}/change/" style="color:#8b5cf6;font-size:.8rem;font-weight:600;text-decoration:none;">'
            '<i class="fa-solid fa-pen" style="margin-right:3px;"></i>Edit</a>',
            obj.id, obj.id
        )
    actions_display.short_description = 'Actions'

from .aftercare import DeliveryRecord, ReturnPolicy

@admin.register(ReturnPolicy)
class PolicyAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'days', 'mode', 'change_of_mind', 'include_shipping']
    raw_id_fields = ['product','category']


@admin.register(DeliveryRecord)
class DeliveryAdmin(admin.ModelAdmin):
    raw_id_fields = ['order']
    list_display = ['order','delivered','exception_until']

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return ['order','delivered'] if obj else []
