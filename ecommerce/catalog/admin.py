from django.contrib import admin, messages
from django.utils.html import format_html

from .models import Category, Product, ProductImage, ProductReview, PriceHistory


@admin.register(ProductReview)
class ProductReviewAdmin(admin.ModelAdmin):
    list_display = ('product', 'customer', 'rating', 'is_approved', 'created_at')
    list_filter = ('is_approved', 'rating')
    search_fields = ('product__name', 'comment')
    readonly_fields = ('product', 'customer', 'rating', 'comment', 'created_at')

    def has_add_permission(self, request):
        return False


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1
    fields = ['image', 'sort_order']


class PriceHistoryInline(admin.TabularInline):
    model = PriceHistory
    extra = 0
    fields = ['price', 'recorded_at']
    readonly_fields = ['recorded_at']
    can_delete = False
    ordering = ['-recorded_at']

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'parent', 'product_count', 'is_active']
    prepopulated_fields = {'slug': ('name',)}
    list_filter = ['is_active', 'parent']
    search_fields = ['name']

    def product_count(self, obj):
        count = obj.products.count()
        return format_html('<span style="font-weight:700;">{}</span>', count)
    product_count.short_description = 'Products'


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = [
        'image_thumbnail', 'name', 'category', 'price_display',
        'stock_status_badge', 'stock', 'is_active', 'is_featured',
        'created_at',
    ]
    list_filter = ['is_active', 'is_featured', 'category', 'brand']
    list_editable = ['stock', 'is_active', 'is_featured']
    list_display_links = ['name']
    prepopulated_fields = {'slug': ('name',)}
    search_fields = ['name', 'description', 'brand']
    list_per_page = 25
    ordering = ['-created_at']
    inlines = [ProductImageInline, PriceHistoryInline]
    actions = ['create_flash_sale_for_selected']
    fieldsets = (
        (None, {'fields': ('name', 'slug', 'category', 'brand', 'description')}),
        ('Pricing & Stock', {'fields': ('price', 'compare_price', 'stock')}),
        ('Comparison Attributes', {'fields': ('features', 'comparison_attributes')}),
        ('Media', {'fields': ('image',)}),
        ('Status', {'fields': ('is_active', 'is_featured')}),
    )

    def image_thumbnail(self, obj):
        img = obj.images.first()
        url = None
        if img and img.image:
            url = img.image.url
        elif obj.image:
            url = obj.image.url
        if url:
            return format_html(
                '<img src="{}" style="width:40px;height:40px;object-fit:cover;'
                'border-radius:8px;border:1px solid var(--border-color,#e2e8f0);" />',
                url
            )
        return format_html(
            '<span style="display:inline-flex;width:40px;height:40px;border-radius:8px;'
            'background:#f1f5f9;align-items:center;justify-content:center;'
            'color:#94a3b8;font-size:.85rem;">—</span>'
        )
    image_thumbnail.short_description = ''

    def price_display(self, obj):
        if obj.compare_price and obj.compare_price > obj.price:
            return format_html(
                '<span style="font-weight:700;">₹{}</span> '
                '<span style="text-decoration:line-through;color:#94a3b8;font-size:.8em;">₹{}</span> '
                '<span style="color:#10b981;font-size:.75em;font-weight:700;">-{}%</span>',
                obj.price, obj.compare_price, obj.discount_percent
            )
        return format_html('<span style="font-weight:700;">₹{}</span>', obj.price)
    price_display.short_description = 'Price'
    price_display.admin_order_field = 'price'

    def stock_status_badge(self, obj):
        if obj.stock == 0:
            return format_html(
                '<span style="background:#ef444422;color:#ef4444;padding:2px 10px;'
                'border-radius:999px;font-size:.75rem;font-weight:700;">Out of Stock</span>'
            )
        if obj.stock <= 20:
            return format_html(
                '<span style="background:#f59e0b22;color:#f59e0b;padding:2px 10px;'
                'border-radius:999px;font-size:.75rem;font-weight:700;">Low Stock</span>'
            )
        return format_html(
            '<span style="background:#10b98122;color:#10b981;padding:2px 10px;'
            'border-radius:999px;font-size:.75rem;font-weight:700;">In Stock</span>'
        )
    stock_status_badge.short_description = 'Status'
    stock_status_badge.admin_order_field = 'stock'

    @admin.action(description='⚡ Create flash sale for selected products')
    def create_flash_sale_for_selected(self, request, queryset):
        """Hand the selected products to the promotions bulk flash-sale form."""
        from django.shortcuts import redirect
        from django.urls import reverse
        if not request.user.has_perm('promotions.add_flashsale'):
            self.message_user(request, 'You do not have permission to add flash sales.', level=messages.ERROR)
            return
        ids = ','.join(str(pk) for pk in queryset.values_list('pk', flat=True))
        return redirect(f"{reverse('admin:promotions_flashsale_bulk_create')}?ids={ids}")


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = ['product', 'image_preview', 'sort_order', 'created_at']
    list_filter = ['product']
    search_fields = ['product__name']

    def image_preview(self, obj):
        if obj.image:
            return format_html(
                '<img src="{}" style="width:36px;height:36px;object-fit:cover;border-radius:6px;" />',
                obj.image.url
            )
        return '—'
    image_preview.short_description = 'Preview'


@admin.register(PriceHistory)
class PriceHistoryAdmin(admin.ModelAdmin):
    list_display = ['product', 'price', 'recorded_at']
    list_filter = ['recorded_at']
    search_fields = ['product__name']
    readonly_fields = ['recorded_at']
    date_hierarchy = 'recorded_at'
