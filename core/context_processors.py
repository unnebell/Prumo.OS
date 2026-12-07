from .models import CompanySettings


def company_settings(request):
    """Injects the singleton CompanySettings (and active theme) into all templates."""
    return {
        'company_settings': CompanySettings.get_solo(),
    }
