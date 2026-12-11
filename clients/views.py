from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import ClientForm
from .models import Client


def client_list(request):
    query = request.GET.get('q', '').strip()
    clients = Client.objects.prefetch_related('proposals').all()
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
