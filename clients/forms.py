from django import forms
from .models import Client, ConstructionCompany, Enterprise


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


class ConstructionCompanyForm(forms.ModelForm):
    class Meta:
        model = ConstructionCompany
        fields = [
            'name',
            'cnpj',
            'email',
            'phone',
            'address',
            'neighborhood',
            'city',
            'state',
            'notes',
        ]
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'Ex: Quadra Engenharia'}),
            'cnpj': forms.TextInput(attrs={'placeholder': '00.000.000/0001-00'}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }


class EnterpriseForm(forms.ModelForm):
    class Meta:
        model = Enterprise
        fields = [
            'name',
            'address',
            'neighborhood',
            'city',
            'state',
            'notes',
        ]
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'Ex: Ares da Brás'}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }
