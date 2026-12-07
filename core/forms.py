from django import forms
from .models import CompanySettings


class CompanySettingsForm(forms.ModelForm):
    class Meta:
        model = CompanySettings
        fields = [
            'company_name',
            'logo',
            'default_city',
            'signature_label',
            'theme_mode',
            'primary_color',
            'secondary_color',
            'background_color',
            'text_color',
        ]
        widgets = {
            'logo': forms.ClearableFileInput(attrs={'accept': 'image/*'}),
            'primary_color': forms.TextInput(attrs={'type': 'color'}),
            'secondary_color': forms.TextInput(attrs={'type': 'color'}),
            'background_color': forms.TextInput(attrs={'type': 'color'}),
            'text_color': forms.TextInput(attrs={'type': 'color'}),
        }
