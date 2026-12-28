from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta

from django import forms
from django.utils import timezone

from catalog.models import Category, Product
from orders.models import Order
from payments.models import Payment


DAY = timedelta(days=1)
PRESETS = {
    'today': 'Today', 'yesterday': 'Yesterday', '7': 'Last 7 days', '30': 'Last 30 days',
    '90': 'Last 90 days', 'month': 'This month', 'last-month': 'Last month',
    'year': 'This year', 'custom': 'Custom dates',
}
GRAINS = dict(hour='Hourly', day='Daily', week='Weekly', month='Monthly', quarter='Quarterly', year='Yearly')


@dataclass(frozen=True)
class Selection:
    first: date
    last: date
    grain: str = 'day'
    category: int | None = None
    product: int | None = None
    brand: str = ''
    status: str = ''
    method: str = ''

    @property
    def previous(self):
        return replace(self, first=self.first - (self.last - self.first + DAY), last=self.first - DAY)

    @property
    def window(self):
        return timezone.make_aware(datetime.combine(self.first, time.min)), timezone.make_aware(
            datetime.combine(self.last + DAY, time.min),
        )

    @property
    def product_scoped(self):
        return bool(self.category or self.product or self.brand)

    @property
    def order_scoped(self):
        return bool(self.status or self.method)


def dates_for(period, today):
    month_start = today.replace(day=1)
    if period == 'today':
        return today, today
    if period == 'yesterday':
        return today - DAY, today - DAY
    if period == 'month':
        return month_start, today
    if period == 'last-month':
        last = month_start - DAY
        return last.replace(day=1), last
    if period == 'year':
        return today.replace(month=1, day=1), today
    return today - DAY * (int(period) - 1), today


class ReportFilters(forms.Form):
    period = forms.ChoiceField(choices=PRESETS.items(), required=False, initial='30')
    start = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    end = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    grain = forms.ChoiceField(choices=[('', 'Automatic'), *GRAINS.items()], required=False, label='Group by')
    category = forms.ModelChoiceField(queryset=Category.objects.order_by('name'), required=False)
    product = forms.ModelChoiceField(queryset=Product.objects.order_by('name'), required=False)
    brand = forms.CharField(required=False, max_length=150)
    status = forms.ChoiceField(choices=[('', 'All statuses'), *Order.STATUS_CHOICES], required=False)
    method = forms.ChoiceField(choices=[('', 'All payment methods'), *Payment.PAYMENT_METHOD_CHOICES],
                               required=False, label='Payment method')

    def clean(self):
        data = super().clean()
        today = timezone.localdate()
        period = data.get('period') or '30'
        if period == 'custom':
            first, last = data.get('start'), data.get('end')
            if not first or not last or not date(2000, 1, 1) <= first <= last <= today or last - first >= DAY * 1096:
                raise forms.ValidationError('Choose valid start and end dates within a three-year range, ending today or earlier.')
        else:
            first, last = dates_for(period, today)
        grain = data.get('grain') or ('month' if (last - first).days > 90 else 'day')
        if grain == 'hour' and last - first >= DAY * 7:
            raise forms.ValidationError('Choose up to seven days for hourly analytics.')
        self.selection = Selection(first, last, grain, getattr(data.get('category'), 'pk', None),
                                   getattr(data.get('product'), 'pk', None), data.get('brand', ''),
                                   data.get('status', ''), data.get('method', ''))
        return data
