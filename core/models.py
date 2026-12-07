from django.conf import settings
from django.db import models


class CompanySettings(models.Model):
    THEME_CHOICES = [
        ('light', 'Claro'),
        ('dark', 'Escuro'),
        ('custom', 'Personalizado'),
    ]

    DEFAULT_CUSTOM_COLORS = {
        'primary_color': '#1e40af',
        'secondary_color': '#0f172a',
        'background_color': '#f8fafc',
        'text_color': '#0f172a',
    }

    company_name = models.CharField('Nome da Empresa', max_length=150, default='EBBEL')
    logo = models.ImageField('Logo', upload_to='logos/', blank=True, null=True)
    default_city = models.CharField('Cidade Padrão', max_length=100, default='Ananindeua')
    signature_label = models.CharField('Rótulo da Assinatura', max_length=100, default='EBBEL')

    theme_mode = models.CharField('Tema', max_length=20, choices=THEME_CHOICES, default='light')
    primary_color = models.CharField('Cor Primária', max_length=7, default=DEFAULT_CUSTOM_COLORS['primary_color'])
    secondary_color = models.CharField('Cor Secundária', max_length=7, default=DEFAULT_CUSTOM_COLORS['secondary_color'])
    background_color = models.CharField('Cor de Fundo (Personalizado)', max_length=7, default=DEFAULT_CUSTOM_COLORS['background_color'])
    text_color = models.CharField('Cor do Texto (Personalizado)', max_length=7, default=DEFAULT_CUSTOM_COLORS['text_color'])

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Configuração da Empresa'
        verbose_name_plural = 'Configurações da Empresa'

    def __str__(self):
        return f'{self.company_name} ({self.get_theme_mode_display()})'

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def reset_custom_colors(self):
        for field, value in self.DEFAULT_CUSTOM_COLORS.items():
            setattr(self, field, value)
        self.theme_mode = 'custom'
        self.save()


class UserProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
        verbose_name='Usuário',
    )
    code = models.CharField('ID do Usuário', max_length=10, unique=True)
    theme_mode = models.CharField(
        'Tema', max_length=20, choices=CompanySettings.THEME_CHOICES, default='light'
    )

    class Meta:
        ordering = ['code', 'user__username']
        verbose_name = 'Perfil de Usuário'
        verbose_name_plural = 'Perfis de Usuários'

    def __str__(self):
        return f'{self.code} - {self.user.username}'


def format_user_label(user):
    if not user:
        return '-'
    profile = getattr(user, 'profile', None)
    if profile and profile.code:
        return f'{profile.code} - {user.username}'
    return user.username
