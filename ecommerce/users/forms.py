from django import forms
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from .models import User

class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True)
    first_name = forms.CharField(max_length=50)
    last_name = forms.CharField(max_length=50)
    
    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email', 'username', 'password1', 'password2']

class LoginForm(AuthenticationForm):
    username = forms.EmailField(label='Email')

class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'phone', 'address', 'city', 'state', 'pincode']


# ============================================================
# FEATURE 1 : OTP LOGIN  (email-based)
# ============================================================
class OTPRequestForm(forms.Form):
    """User enters their email address to receive an OTP."""
    identifier = forms.EmailField(
        max_length=150,
        label='Email Address',
        error_messages={
            'required': 'Please enter your email address.',
            'invalid': 'Please enter a valid email address (e.g. name@example.com).',
            'max_length': 'That email address is too long.',
        },
        widget=forms.EmailInput(attrs={
            'class': 'form-control form-control-lg',
            'placeholder': 'your@email.com',
            'autocomplete': 'email',
            'autofocus': True,
            'required': True,
            'maxlength': 150,
        })
    )
    # Optional safe-redirect target carried from ?next= (validated in the view).
    next = forms.CharField(required=False, widget=forms.HiddenInput())

    def clean_identifier(self):
        email = self.cleaned_data['identifier'].strip().lower()
        if any(ch.isspace() for ch in email) or len(email) > 150:
            raise forms.ValidationError('Please enter a valid email address.')
        return email


class OTPVerifyForm(forms.Form):
    """User enters the 6-digit OTP they received."""
    otp_code = forms.CharField(
        max_length=6,
        min_length=6,
        label='OTP Code',
        error_messages={
            'required': 'Please enter the 6-digit code from your email.',
            'min_length': 'The code must be exactly 6 digits.',
            'max_length': 'The code must be exactly 6 digits.',
        },
        widget=forms.TextInput(attrs={
            'class': 'form-control otp-input',
            'placeholder': '000000',
            'autocomplete': 'one-time-code',
            'inputmode': 'numeric',
            'pattern': '[0-9]{6}',
            'maxlength': 6,
        })
    )

    def clean_otp_code(self):
        code = (self.cleaned_data.get('otp_code') or '').strip()
        if len(code) != 6 or not code.isdigit():
            raise forms.ValidationError('The code must be exactly 6 digits.')
        return code
