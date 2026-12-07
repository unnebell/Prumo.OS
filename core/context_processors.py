from .models import CompanySettings


THEME_LABELS = dict(CompanySettings.THEME_CHOICES)


def company_settings(request):
    """Injects singleton CompanySettings and per-user active theme (default: light)."""
    settings_obj = CompanySettings.get_solo()
    active_theme = 'light'
    user = getattr(request, 'user', None)
    if user and user.is_authenticated:
        profile = getattr(user, 'profile', None)
        if profile and profile.theme_mode:
            active_theme = profile.theme_mode
    return {
        'company_settings': settings_obj,
        'active_theme': active_theme,
        'active_theme_label': THEME_LABELS.get(active_theme, 'Claro'),
    }
