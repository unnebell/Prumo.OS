from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_not_required
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from clients.models import Client, ConstructionCompany
from proposals.models import Proposal

from .forms import CompanySettingsForm, CreateUserForm, EditUserForm, LoginForm
from .models import CompanySettings, UserProfile

User = get_user_model()


def _next_user_code():
    existing = set(UserProfile.objects.values_list('code', flat=True))
    idx = 0
    while f'{idx:02d}' in existing:
        idx += 1
    return f'{idx:02d}'


@login_not_required
def login_view(request):
    if request.user.is_authenticated:
        return redirect('core:dashboard')

    next_url = request.POST.get('next') or request.GET.get('next') or ''
    if request.method == 'POST':
        form = LoginForm(request.POST)
        if form.is_valid():
            identifier = form.cleaned_data['identifier'].strip()
            password = form.cleaned_data['password']
            user_obj = None
            profile = UserProfile.objects.select_related('user').filter(code=identifier).first()
            if profile:
                user_obj = profile.user
            else:
                user_obj = User.objects.filter(username__iexact=identifier).first()

            auth_user = (
                authenticate(request, username=user_obj.username, password=password)
                if user_obj
                else None
            )
            if auth_user is not None and auth_user.is_active:
                login(request, auth_user)
                if next_url and url_has_allowed_host_and_scheme(
                    next_url,
                    allowed_hosts={request.get_host()},
                    require_https=request.is_secure(),
                ):
                    return redirect(next_url)
                return redirect('core:dashboard')
            if user_obj is None:
                form.add_error(None, 'ID ou usuário não encontrado.')
            else:
                form.add_error(None, 'Senha incorreta.')
    else:
        form = LoginForm()

    users_lookup = {
        p.code: p.user.username
        for p in UserProfile.objects.select_related('user').filter(user__is_active=True)
    }
    return render(
        request,
        'core/login.html',
        {'form': form, 'next_url': next_url, 'users_lookup': users_lookup},
    )


@require_POST
def logout_view(request):
    logout(request)
    return redirect('core:login')


def users_view(request):
    if request.method == 'POST':
        if not request.user.is_superuser:
            messages.error(request, 'Apenas o administrador (00 - admin) pode cadastrar novos usuários.')
            return redirect('core:users')
        form = CreateUserForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                new_user = User.objects.create_user(
                    username=form.cleaned_data['username'],
                    password=form.cleaned_data['password'],
                )
                UserProfile.objects.create(
                    user=new_user,
                    code=form.cleaned_data['code'],
                )
            messages.success(
                request,
                f'Usuário "{form.cleaned_data["code"]} - {new_user.username}" criado com sucesso.',
            )
            return redirect('core:users')
    else:
        form = CreateUserForm(initial={'code': _next_user_code()})

    users = (
        User.objects.select_related('profile')
        .annotate(proposals_created=Count('created_proposals'))
        .order_by('profile__code', 'username')
    )
    return render(request, 'core/users.html', {'form': form, 'users': users})


def user_edit(request, pk):
    if not request.user.is_superuser:
        messages.error(request, 'Apenas o administrador (00 - admin) pode editar usuários.')
        return redirect('core:users')

    target_user = get_object_or_404(User.objects.select_related('profile'), pk=pk)
    profile = getattr(target_user, 'profile', None)
    if request.method == 'POST':
        form = EditUserForm(request.POST, instance_user=target_user)
        if form.is_valid():
            new_active = form.cleaned_data['is_active']
            if target_user.pk == request.user.pk and not new_active:
                form.add_error('is_active', 'Você não pode desativar o próprio usuário administrador logado.')
            else:
                with transaction.atomic():
                    target_user.username = form.cleaned_data['username']
                    target_user.is_active = new_active
                    new_password = form.cleaned_data.get('password')
                    if new_password:
                        target_user.set_password(new_password)
                    target_user.save()
                    UserProfile.objects.update_or_create(
                        user=target_user,
                        defaults={'code': form.cleaned_data['code']},
                    )
                if target_user.pk == request.user.pk and new_password:
                    update_session_auth_hash(request, target_user)
                messages.success(
                    request,
                    f'Usuário "{form.cleaned_data["code"]} - {target_user.username}" atualizado com sucesso.',
                )
                return redirect('core:users')
    else:
        form = EditUserForm(
            instance_user=target_user,
            initial={
                'code': profile.code if profile else _next_user_code(),
                'username': target_user.username,
                'is_active': target_user.is_active,
            },
        )
    return render(
        request,
        'core/user_edit.html',
        {'form': form, 'target_user': target_user},
    )


@require_POST
def user_delete(request, pk):
    if not request.user.is_superuser:
        messages.error(request, 'Apenas o administrador (00 - admin) pode excluir usuários.')
        return redirect('core:users')

    target_user = get_object_or_404(User.objects.select_related('profile'), pk=pk)
    if target_user.pk == request.user.pk:
        messages.error(request, 'Você não pode excluir o próprio usuário administrador logado.')
        return redirect('core:users')
    if target_user.is_superuser:
        messages.error(request, 'Não é possível excluir um usuário administrador.')
        return redirect('core:users')

    label = f'{target_user.profile.code} - {target_user.username}' if getattr(target_user, 'profile', None) else target_user.username
    target_user.delete()
    messages.success(request, f'Usuário "{label}" excluído.')
    return redirect('core:users')


def dashboard(request):
    recent_proposals = (
        Proposal.objects.select_related('client', 'created_by', 'created_by__profile')
        .prefetch_related('items', 'tables__items')
        .all()[:8]
    )
    stats = {
        'proposals_count': Proposal.objects.count(),
        'approved_count': Proposal.objects.filter(status='approved').count(),
        'clients_count': (
            Client.objects.filter(Q(proposals__isnull=True) | Q(proposals__construction_company__isnull=True))
            .distinct()
            .count()
        ),
        'builders_count': ConstructionCompany.objects.count(),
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
            saved = form.save()
            profile = getattr(request.user, 'profile', None)
            if profile:
                profile.theme_mode = saved.theme_mode
                profile.save(update_fields=['theme_mode'])
            messages.success(request, 'Configurações e tema atualizados com sucesso.')
            return redirect('core:settings')
    else:
        form = CompanySettingsForm(instance=settings_obj)
    return render(request, 'core/settings.html', {'form': form, 'settings_obj': settings_obj})


@require_POST
def switch_theme(request):
    theme_mode = request.POST.get('theme_mode', 'light')
    valid_modes = {choice[0] for choice in CompanySettings.THEME_CHOICES}
    if theme_mode in valid_modes and request.user.is_authenticated:
        profile, _ = UserProfile.objects.get_or_create(
            user=request.user,
            defaults={'code': _next_user_code()},
        )
        profile.theme_mode = theme_mode
        profile.save(update_fields=['theme_mode'])
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or 'core:dashboard'
    return redirect(next_url)


@require_POST
def reset_custom_theme(request):
    settings_obj = CompanySettings.get_solo()
    settings_obj.reset_custom_colors()
    profile = getattr(request.user, 'profile', None)
    if profile:
        profile.theme_mode = 'custom'
        profile.save(update_fields=['theme_mode'])
    messages.success(request, 'Cores do tema personalizado restauradas para o padrão.')
    return redirect('core:settings')
