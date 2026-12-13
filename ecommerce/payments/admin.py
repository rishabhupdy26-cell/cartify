from django import forms
from django.contrib import admin
from django.db import connection
from django.urls import reverse
from django.utils.html import format_html

from . import upi
from .models import Payment, UPIConfiguration

@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ['id', 'order', 'amount', 'payment_method', 'status', 'created_at', 'upi_review']
    list_filter = ['status', 'payment_method', 'created_at']
    search_fields = ['order__id', 'transaction_id']
    readonly_fields = ['created_at', 'updated_at', 'payment_gateway_response', 'payment_method']

    def get_fields(self, request, obj=None):
        if obj and obj.payment_method == 'upi':
            return ('id', 'order', 'amount', 'status', 'created_at', 'upi_review')
        return ('order', 'user', 'amount', 'payment_method', 'status', 'transaction_id',
                'gateway_order_id', 'payment_gateway_response', 'created_at', 'updated_at')

    def get_readonly_fields(self, request, obj=None):
        return self.get_fields(request, obj) if obj and obj.payment_method == 'upi' else self.readonly_fields

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return (obj is None or obj.payment_method != 'upi') and super().has_delete_permission(request, obj)

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, queryset.exclude(payment_method='upi'))

    @admin.display(description='Manual review')
    def upi_review(self, obj):
        if obj and obj.payment_method == 'upi':
            return format_html('<a href="{}">Open payment review</a>', reverse('upi_admin_review', args=[obj.pk]))
        return '—'


class UPIConfigurationForm(forms.ModelForm):
    qr_upload = forms.FileField(required=False, label='Original receiving QR (PNG or JPEG)')
    confirm_destination = forms.BooleanField(
        required=False, label='I verified the receiving account and am authorised to receive Cartify payments',
    )

    class Meta:
        model = UPIConfiguration
        fields = ('recipient', 'verified_vpa', 'enabled', 'minutes', 'qr_upload', 'confirm_destination')
        help_texts = {'verified_vpa': 'Optional. Enter the verified merchant UPI ID to enable amount-specific QR codes and app links.'}

    def clean(self):
        data = super().clean()
        upload = data.get('qr_upload')
        original = upload or self.instance.qr_image
        if self.instance.pk and self.instance.payment_set.exists() and (
            upload or any(name in self.changed_data for name in ('recipient', 'verified_vpa'))
        ):
            raise forms.ValidationError('This receiving account is already linked to orders. Create a new configuration for account changes.')
        if not original:
            raise forms.ValidationError('Upload a scannable receiving QR.')
        image, mime, encoded_vpa = upi.read_image(original, original=True)
        supplied = data.get('verified_vpa', '').strip()
        if supplied and supplied.casefold() != encoded_vpa.casefold():
            self.add_error('verified_vpa', 'The verified UPI ID must match the account encoded by the receiving QR.')
        if (data.get('enabled') and not self.instance.enabled or 'verified_vpa' in self.changed_data and supplied
                or data.get('enabled') and upload) and not data.get('confirm_destination'):
            self.add_error('confirm_destination', 'Confirm the receiving account before activating payments or app links.')
        self.instance.qr_image, self.instance.qr_content_type = image, mime
        return data


@admin.register(UPIConfiguration)
class UPIConfigurationAdmin(admin.ModelAdmin):
    form = UPIConfigurationForm
    list_display = ('id', 'recipient', 'enabled', 'minutes', 'created_at')
    list_filter = ('enabled',)

    def get_queryset(self, request):
        rows = super().get_queryset(request)
        if request.method == 'POST' and connection.in_atomic_block:
            return rows.select_for_update()
        return rows

    def has_delete_permission(self, request, obj=None):
        return False
