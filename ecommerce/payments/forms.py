from django import forms
from payments.models import Payment

class PaymentForm(forms.ModelForm):
    card_number = forms.CharField(max_length=16, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Card Number'}), required=False)
    expiry_date = forms.CharField(max_length=5, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'MM/YY'}), required=False)
    cvv = forms.CharField(max_length=4, widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'CVV'}), required=False)
    
    class Meta:
        model = Payment
        fields = ['payment_method']
        widgets = {
            'payment_method': forms.Select(attrs={'class': 'form-control'}),
        }
