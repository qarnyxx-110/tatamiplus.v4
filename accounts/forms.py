import re

from django import forms

from .models import User
from .phone import normalize_iranian_phone
from .signals import profile_completed


class PhoneLoginForm(forms.Form):
    phone = forms.CharField(label='شمارهٔ همراه', max_length=20)
    role = forms.ChoiceField(
        label='نقش کاربری',
        choices=User.Role.choices,
        initial=User.Role.STUDENT,
    )
    invite_code = forms.CharField(
        label='کد دعوت مربی',
        required=False,
        max_length=64,
        help_text='برای ثبت‌نام تازهٔ هنرجو وارد کنید؛ ورود به حساب قبلی به کد دعوت نیاز ندارد.',
        widget=forms.TextInput(attrs={'placeholder': 'کد دعوت مربی', 'autocomplete': 'off', 'autocapitalize': 'characters', 'dir': 'ltr'}),
    )
    next_url = forms.CharField(required=False, widget=forms.HiddenInput)

    def clean_phone(self):
        try:
            return normalize_iranian_phone(self.cleaned_data['phone'])
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc

    def clean_role(self):
        role = self.cleaned_data['role']
        if role not in User.Role.values:
            raise forms.ValidationError('نقش انتخاب‌شده معتبر نیست.')
        return role

    def clean_invite_code(self):
        code = (self.cleaned_data.get('invite_code') or '').strip().upper()
        code = code.translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789'))
        if self.cleaned_data.get('role') != User.Role.STUDENT:
            return ''
        # Existing accounts must not be blocked by stale/autofilled invite text.
        # New students are validated in InviteCodeEntryForm after OTP success.
        return code


class OTPVerifyForm(forms.Form):
    code = forms.CharField(label='کد یک‌بارمصرف', max_length=8)

    def clean_code(self):
        code = self.cleaned_data['code'].translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789'))
        # Provider-side OTP width can change (currently tested with 6 digits).
        # The HTML templates remain untouched and the field accepts 4-8 digits.
        if not re.fullmatch(r'\d{4,8}', code):
            raise forms.ValidationError('کد باید بین چهار تا هشت رقم باشد.')
        return code


class ProfileCompletionForm(forms.Form):
    name = forms.CharField(label='نام', max_length=150)
    city = forms.CharField(label='شهر', max_length=100)

    def save(self, user):
        # Role is selected and stored during OTP signup. Profile completion must
        # not let a member promote their own account to another role.
        user.first_name = self.cleaned_data['name'].strip()
        user.city = self.cleaned_data['city'].strip()
        user.is_profile_complete = True
        user.save(update_fields=['first_name', 'city', 'is_profile_complete'])
        profile_completed.send(sender=User, user=user)
        return user
