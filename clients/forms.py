from django import forms
from .models import Client


class ClientForm(forms.ModelForm):
    class Meta:
        model = Client
        fields = [
            'name',
            'document',
            'email',
            'phone',
            'building_or_reference',
            'address',
            'neighborhood',
            'city',
            'state',
            'notes',
        ]
        widgets = {
            'notes': forms.Textarea(attrs={'rows': 3}),
        }
