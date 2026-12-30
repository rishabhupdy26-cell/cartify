from django.contrib import admin
from .models import DeliveryAgent, DeliveryLocation, OrderTracking


class DeliveryLocationInline(admin.TabularInline):
    model = DeliveryLocation
    extra = 0
    readonly_fields = ['order', 'latitude', 'longitude', 'speed', 'timestamp']
    max_num = 10


@admin.register(DeliveryAgent)
class DeliveryAgentAdmin(admin.ModelAdmin):
    list_display = ['name', 'phone', 'vehicle_type', 'vehicle_number', 'rating', 'is_active', 'active_delivery_count']
    list_filter = ['is_active', 'vehicle_type']
    list_editable = ['is_active', 'rating']
    search_fields = ['name', 'phone', 'vehicle_number']
    inlines = [DeliveryLocationInline]


@admin.register(DeliveryLocation)
class DeliveryLocationAdmin(admin.ModelAdmin):
    readonly_fields = ['order']
    list_display = ['order', 'agent', 'latitude', 'longitude', 'speed', 'timestamp']
    list_filter = ['agent', 'timestamp']
    search_fields = ['agent__name']


@admin.register(OrderTracking)
class OrderTrackingAdmin(admin.ModelAdmin):
    list_display = ['order', 'status', 'agent', 'window_start', 'estimated_delivery_time', 'details_confirmed', 'progress_percentage', 'updated_at']
    list_filter = ['status', 'agent']
    list_editable = ['status', 'agent', 'window_start', 'estimated_delivery_time']
    search_fields = ['order__full_name', 'order__email', 'order__phone', 'order__id__exact']
    readonly_fields = ['created_at', 'updated_at', 'progress_percentage', 'distance_remaining_km']
    fieldsets = [
        ('Order Info', {'fields': ['order', 'status', 'agent']}),
        ('Location', {'fields': ['delivery_latitude', 'delivery_longitude', 'destination_confirmed']}),
        ('Delivery Info', {'fields': ['window_start', 'estimated_delivery_time', 'details_confirmed', 'driver_notes']}),
        ('Computed', {'fields': ['progress_percentage', 'distance_remaining_km']}),
        ('Timestamps', {'fields': ['created_at', 'updated_at']}),
    ]