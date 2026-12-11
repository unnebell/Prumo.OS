from django.contrib import messages
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from proposals.models import Proposal

from .forms import ClientForm, ConstructionCompanyForm, EnterpriseForm
from .models import Client, ConstructionCompany, Enterprise


def _is_safe_next(request, next_url):
    return bool(
        next_url
        and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        )
    )


def client_list(request):
    query = request.GET.get('q', '').strip()
    clients = (
        Client.objects.prefetch_related('proposals')
        .filter(Q(proposals__isnull=True) | Q(proposals__construction_company__isnull=True))
        .annotate(
            final_proposals_count=Count(
                'proposals',
                filter=Q(proposals__construction_company__isnull=True),
                distinct=True,
            )
        )
        .distinct()
    )
    if query:
        clients = clients.filter(
            Q(name__icontains=query)
            | Q(document__icontains=query)
            | Q(city__icontains=query)
            | Q(building_or_reference__icontains=query)
            | Q(address__icontains=query)
            | Q(proposals__condominium_name__icontains=query)
            | Q(proposals__apartment_number__icontains=query)
        ).distinct()
    return render(request, 'clients/client_list.html', {'clients': clients, 'query': query})


def client_create(request):
    if request.method == 'POST':
        form = ClientForm(request.POST)
        if form.is_valid():
            client = form.save()
            messages.success(request, f'Cliente "{client.name}" cadastrado com sucesso.')
            return redirect('clients:detail', pk=client.pk)
    else:
        form = ClientForm()
    return render(request, 'clients/client_form.html', {'form': form, 'is_edit': False})


def client_detail(request, pk):
    client = get_object_or_404(Client.objects.prefetch_related('proposals'), pk=pk)
    proposals = client.proposals.prefetch_related('items', 'tables__items').all()
    return render(request, 'clients/client_detail.html', {'client': client, 'proposals': proposals})


def client_edit(request, pk):
    client = get_object_or_404(Client, pk=pk)
    if request.method == 'POST':
        form = ClientForm(request.POST, instance=client)
        if form.is_valid():
            form.save()
            messages.success(request, f'Dados de "{client.name}" atualizados.')
            return redirect('clients:detail', pk=client.pk)
    else:
        form = ClientForm(instance=client)
    return render(
        request, 'clients/client_form.html', {'form': form, 'client': client, 'is_edit': True}
    )


@require_POST
def client_delete(request, pk):
    client = get_object_or_404(Client, pk=pk)
    next_url = request.POST.get('next', '').strip()
    is_safe_next = bool(
        next_url
        and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        )
    )
    if client.proposals.exists():
        messages.error(
            request,
            f'Não é possível excluir "{client.name}" pois existem propostas vinculadas a este cliente.',
        )
        if is_safe_next:
            return redirect(next_url)
        return redirect('clients:detail', pk=client.pk)
    name = client.name
    client.delete()
    messages.success(request, f'Cliente "{name}" removido.')
    if is_safe_next:
        return redirect(next_url)
    return redirect('clients:list')


def builder_list(request):
    query = request.GET.get('q', '').strip()
    builders = (
        ConstructionCompany.objects.prefetch_related('enterprises', 'proposals')
        .annotate(
            enterprises_count=Count('enterprises', distinct=True),
            proposals_count=Count('proposals', distinct=True),
        )
        .all()
    )
    if query:
        builders = builders.filter(
            Q(name__icontains=query)
            | Q(cnpj__icontains=query)
            | Q(city__icontains=query)
            | Q(enterprises__name__icontains=query)
        ).distinct()
    return render(request, 'clients/builder_list.html', {'builders': builders, 'query': query})


def builder_create(request):
    if request.method == 'POST':
        form = ConstructionCompanyForm(request.POST)
        if form.is_valid():
            builder = form.save()
            messages.success(request, f'Construtora "{builder.name}" cadastrada com sucesso.')
            return redirect('builders:detail', pk=builder.pk)
    else:
        form = ConstructionCompanyForm()
    return render(request, 'clients/builder_form.html', {'form': form, 'is_edit': False})


def builder_detail(request, pk):
    proposal_qs = (
        Proposal.objects.select_related('client', 'created_by', 'created_by__profile')
        .prefetch_related('items', 'tables__items', 'recipients')
        .order_by('-created_at')
    )
    builder = get_object_or_404(
        ConstructionCompany.objects.prefetch_related(
            Prefetch('enterprises', queryset=Enterprise.objects.prefetch_related(Prefetch('proposals', queryset=proposal_qs)))
        ),
        pk=pk,
    )
    enterprises = list(builder.enterprises.all())
    unassigned_proposals = list(proposal_qs.filter(construction_company=builder, enterprise__isnull=True))
    total_proposals = sum(len(ent.proposals.all()) for ent in enterprises) + len(unassigned_proposals)
    return render(
        request,
        'clients/builder_detail.html',
        {
            'builder': builder,
            'enterprises': enterprises,
            'unassigned_proposals': unassigned_proposals,
            'total_proposals': total_proposals,
        },
    )


def builder_edit(request, pk):
    builder = get_object_or_404(ConstructionCompany, pk=pk)
    if request.method == 'POST':
        form = ConstructionCompanyForm(request.POST, instance=builder)
        if form.is_valid():
            form.save()
            messages.success(request, f'Dados da construtora "{builder.name}" atualizados.')
            return redirect('builders:detail', pk=builder.pk)
    else:
        form = ConstructionCompanyForm(instance=builder)
    return render(
        request,
        'clients/builder_form.html',
        {'form': form, 'builder': builder, 'is_edit': True},
    )


@require_POST
def builder_delete(request, pk):
    builder = get_object_or_404(ConstructionCompany, pk=pk)
    next_url = request.POST.get('next', '').strip()
    safe_next = _is_safe_next(request, next_url)
    if builder.proposals.exists():
        messages.error(
            request,
            f'Não é possível excluir "{builder.name}" pois existem propostas vinculadas a esta construtora.',
        )
        if safe_next:
            return redirect(next_url)
        return redirect('builders:detail', pk=builder.pk)
    name = builder.name
    builder.delete()
    messages.success(request, f'Construtora "{name}" removida.')
    if safe_next:
        return redirect(next_url)
    return redirect('builders:list')


def enterprise_create(request, builder_pk):
    builder = get_object_or_404(ConstructionCompany, pk=builder_pk)
    if request.method == 'POST':
        form = EnterpriseForm(request.POST)
        if form.is_valid():
            enterprise = form.save(commit=False)
            enterprise.construction_company = builder
            enterprise.save()
            messages.success(request, f'Empreendimento "{enterprise.name}" adicionado à construtora "{builder.name}".')
            return redirect('builders:detail', pk=builder.pk)
    else:
        form = EnterpriseForm(initial={
            'city': builder.city,
            'state': builder.state,
        })
    return render(
        request,
        'clients/enterprise_form.html',
        {'form': form, 'builder': builder, 'is_edit': False},
    )


def enterprise_edit(request, pk):
    enterprise = get_object_or_404(Enterprise.objects.select_related('construction_company'), pk=pk)
    builder = enterprise.construction_company
    if request.method == 'POST':
        form = EnterpriseForm(request.POST, instance=enterprise)
        if form.is_valid():
            form.save()
            messages.success(request, f'Empreendimento "{enterprise.name}" atualizado.')
            return redirect('builders:detail', pk=builder.pk)
    else:
        form = EnterpriseForm(instance=enterprise)
    return render(
        request,
        'clients/enterprise_form.html',
        {'form': form, 'builder': builder, 'enterprise': enterprise, 'is_edit': True},
    )


@require_POST
def enterprise_delete(request, pk):
    enterprise = get_object_or_404(Enterprise.objects.select_related('construction_company'), pk=pk)
    builder = enterprise.construction_company
    if enterprise.proposals.exists():
        messages.error(
            request,
            f'Não é possível excluir "{enterprise.name}" pois existem propostas vinculadas a este empreendimento.',
        )
        return redirect('builders:detail', pk=builder.pk)
    name = enterprise.name
    enterprise.delete()
    messages.success(request, f'Empreendimento "{name}" removido.')
    return redirect('builders:detail', pk=builder.pk)
