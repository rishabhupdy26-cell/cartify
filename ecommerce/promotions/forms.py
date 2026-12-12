"""Forms for the Flash Sale admin.

Validation of a single sale lives on ``FlashSale.clean()`` (so it runs for
the ModelAdmin change form, the bulk form and any programmatic ``full_clean``
call). ``FlashSaleBulkForm`` lets an admin create the same sale window for
several products in one go.
"""
from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from catalog.models import Product

from .models import FlashSale


class FlashSaleAdminForm(forms.ModelForm):
    class Meta:
        model = FlashSale
        fields = [
            'product', 'title', 'discount_percent', 'fixed_sale_price',
            'start_date', 'end_date', 'stock_limit', 'is_active',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['product'].queryset = (
            Product.objects.filter(is_active=True).select_related('category').order_by('name')
        )
        self.fields['product'].label_from_instance = (
            lambda p: f'{p.name} — ₹{p.price} (stock {p.stock})'
        )
        if not self.instance.pk and not self.initial.get('start_date'):
            self.initial['start_date'] = timezone.localtime(timezone.now()).replace(second=0, microsecond=0)


class FlashSaleBulkForm(forms.Form):
    """Create one FlashSale per selected product with a shared window."""
    products = forms.ModelMultipleChoiceField(
        queryset=Product.objects.filter(is_active=True).order_by('name'),
        widget=forms.SelectMultiple(attrs={'size': 12, 'style': 'min-width:420px;'}),
        help_text='Hold Ctrl / Cmd to select several products.',
    )
    title = forms.CharField(max_length=200, required=False, help_text='Optional banner title for every sale.')
    discount_percent = forms.IntegerField(
        required=False, min_value=FlashSale.MIN_DISCOUNT, max_value=FlashSale.MAX_DISCOUNT,
        help_text='1-99. Leave blank to use a fixed sale price instead.',
    )
    fixed_sale_price = forms.DecimalField(
        required=False, min_value=0.01, max_digits=10, decimal_places=2,
        help_text='Absolute ₹ price (must be lower than every selected product price).',
    )
    start_date = forms.DateTimeField(widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}))
    end_date = forms.DateTimeField(widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}))
    stock_limit = forms.IntegerField(min_value=0, initial=0, help_text='0 = use product stock.')
    is_active = forms.BooleanField(required=False, initial=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['products'].label_from_instance = (
            lambda p: f'{p.name} — ₹{p.price} (stock {p.stock})'
        )

    def clean(self):
        cleaned = super().clean()
        pct = cleaned.get('discount_percent')
        fixed = cleaned.get('fixed_sale_price')
        if pct is None and fixed is None:
            raise ValidationError('Enter a discount percentage or a fixed sale price.')
        if pct is not None and fixed is not None:
            raise ValidationError('Set either a discount percentage OR a fixed sale price, not both.')

        start, end = cleaned.get('start_date'), cleaned.get('end_date')
        if start and end and end <= start:
            self.add_error('end_date', 'End date/time must be after the start date/time.')

        # Validate each would-be sale with the model's own rules so bulk
        # creation can never bypass overlap / price checks.
        products = cleaned.get('products')
        if products and start and end and not self.errors:
            self._prepared = []
            for product in products:
                sale = FlashSale(
                    product=product,
                    title=cleaned.get('title') or '',
                    discount_percent=pct,
                    fixed_sale_price=fixed,
                    start_date=start,
                    end_date=end,
                    stock_limit=cleaned.get('stock_limit') or 0,
                    is_active=cleaned.get('is_active', True),
                )
                try:
                    sale.full_clean()
                except ValidationError as exc:
                    msgs = '; '.join(
                        f'{field}: {" ".join(errs)}' if field != '__all__' else ' '.join(errs)
                        for field, errs in exc.message_dict.items()
                    )
                    raise ValidationError(f'{product.name}: {msgs}')
                self._prepared.append(sale)
        return cleaned

    def save(self):
        created = []
        for sale in getattr(self, '_prepared', []):
            sale.save()
            created.append(sale)
        return created
