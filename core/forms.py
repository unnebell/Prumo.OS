from django import forms
from django.contrib.auth import get_user_model
from .models import CompanySettings, UserProfile

User = get_user_model()


class LoginForm(forms.Form):
    identifier = forms.CharField(
        label='Usuário ou ID',
        max_length=150,
        widget=forms.TextInput(attrs={
            'placeholder': 'Digite seu usuário ou ID',
            'autofocus': 'autofocus',
            'autocomplete': 'username',
        }),
    )
    password = forms.CharField(
        label='Senha',
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Digite sua senha',
            'autocomplete': 'current-password',
        }),
    )


class CreateUserForm(forms.Form):
    code = forms.CharField(
        label='ID',
        max_length=10,
        widget=forms.TextInput(attrs={'placeholder': 'Ex: 04'}),
    )
    username = forms.CharField(
        label='Usuário',
        max_length=150,
        widget=forms.TextInput(attrs={'placeholder': 'Nome de usuário'}),
    )
    password = forms.CharField(
        label='Senha',
        min_length=4,
        widget=forms.PasswordInput(attrs={'placeholder': 'Crie uma senha'}),
    )

    def clean_code(self):
        code = (self.cleaned_data.get('code') or '').strip()
        if not code:
            raise forms.ValidationError('Informe um ID.')
        if UserProfile.objects.filter(code=code).exists():
            raise forms.ValidationError('Este ID já está em uso.')
        return code

    def clean_username(self):
        username = (self.cleaned_data.get('username') or '').strip()
        if not username:
            raise forms.ValidationError('Informe o nome de usuário.')
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('Este usuário já existe.')
        return username


class EditUserForm(forms.Form):
    code = forms.CharField(
        label='ID',
        max_length=10,
        widget=forms.TextInput(attrs={'placeholder': 'Ex: 04'}),
    )
    username = forms.CharField(
        label='Usuário',
        max_length=150,
        widget=forms.TextInput(attrs={'placeholder': 'Nome de usuário'}),
    )
    password = forms.CharField(
        label='Nova Senha (opcional)',
        min_length=4,
        required=False,
        widget=forms.PasswordInput(attrs={'placeholder': 'Deixe em branco para manter a atual'}),
    )
    is_active = forms.BooleanField(
        label='Usuário ativo',
        required=False,
    )

    def __init__(self, *args, instance_user=None, **kwargs):
        self.instance_user = instance_user
        super().__init__(*args, **kwargs)

    def clean_code(self):
        code = (self.cleaned_data.get('code') or '').strip()
        if not code:
            raise forms.ValidationError('Informe um ID.')
        qs = UserProfile.objects.filter(code=code)
        if self.instance_user is not None:
            qs = qs.exclude(user=self.instance_user)
        if qs.exists():
            raise forms.ValidationError('Este ID já está em uso.')
        return code

    def clean_username(self):
        username = (self.cleaned_data.get('username') or '').strip()
        if not username:
            raise forms.ValidationError('Informe o nome de usuário.')
        qs = User.objects.filter(username__iexact=username)
        if self.instance_user is not None:
            qs = qs.exclude(pk=self.instance_user.pk)
        if qs.exists():
            raise forms.ValidationError('Este usuário já existe.')
        return username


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
