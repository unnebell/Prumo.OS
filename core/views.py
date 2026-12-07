from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from clients.models import Client
from proposals.models import Proposal

from .forms import CompanySettingsForm
from .models import CompanySettings


def dashboard(request):
    recent_proposals = Proposal.objects.select_related('client').prefetch_related('items').all()[:8]
    stats = {
        'proposals_count': Proposal.objects.count(),
        'approved_count': Proposal.objects.filter(status='approved').count(),
        'clients_count': Client.objects.count(),
    }
    return render(
        request,
        'core/dashboard.html',
        {
            'recent_proposals': recent_proposals,
            'stats': stats,
        },
    )


def settings_view(request):
    settings_obj = CompanySettings.get_solo()
    if request.method == 'POST':
        form = CompanySettingsForm(request.POST, request.FILES, instance=settings_obj)
        if form.is_valid():
            form.save()
            messages.success(request, 'Configurações e tema atualizados com sucesso.')
            return redirect('core:settings')
    else:
        form = CompanySettingsForm(instance=settings_obj)
    return render(request, 'core/settings.html', {'form': form, 'settings_obj': settings_obj})


@require_POST
def switch_theme(request):
    theme_mode = request.POST.get('theme_mode', 'light')
    valid_modes = {choice[0] for choice in CompanySettings.THEME_CHOICES}
    if theme_mode in valid_modes:
        settings_obj = CompanySettings.get_solo()
        settings_obj.theme_mode = theme_mode
        settings_obj.save(update_fields=['theme_mode', 'updated_at'])
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or 'core:dashboard'
    return redirect(next_url)


@require_POST
def reset_custom_theme(request):
    settings_obj = CompanySettings.get_solo()
    settings_obj.reset_custom_colors()
    messages.success(request, 'Cores do tema personalizado restauradas para o padrão.')
    return redirect('core:settings')
