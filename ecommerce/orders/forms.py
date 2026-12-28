import re

from django import forms
from orders.models import Order

class CheckoutForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ['full_name', 'email', 'phone', 'address', 'city', 'state', 'pincode', 'payment_method', 'notes']
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Full Name'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Email'}),
            'phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Phone'}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Address'}),
            'city': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'City'}),
            'state': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'State'}),
            'pincode': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Pincode'}),
            'payment_method': forms.Select(attrs={'class': 'form-control'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Order Notes (Optional)'}),
        }

    def clean_phone(self):
        value = re.sub(r'[ ()-]', '', self.cleaned_data['phone'])
        match = re.fullmatch(r'(?:\+91|91|0)?([6-9][0-9]{9})', value)
        if not match:
            raise forms.ValidationError("Enter a 10-digit Indian mobile number, optionally starting with +91.")
        return match.group(1)

    def clean_pincode(self):
        value = self.cleaned_data['pincode']
        if not re.fullmatch(r'[1-9][0-9]{5}', value):
            raise forms.ValidationError("Enter a six-digit Indian PIN code.")
        return value
