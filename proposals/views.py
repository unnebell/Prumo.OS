from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from clients.models import Client
from core.models import CompanySettings, format_user_label

from .forms import ProposalForm
from .models import (
    COMPOSITION_PRESETS,
    DEFAULT_COMPOSITION_TEXT,
    DEFAULT_IMPORTANT_NOTES,
    DEFAULT_INTRO_TEXT,
    INTRO_MODALITY_CHOICES,
    NormPreset,
    Proposal,
    ProposalItem,
    ProposalLog,
)
from .services import (
    format_brl,
    format_date_ptbr,
    format_decimal_ptbr,
    format_installation_deadline_text,
    format_material_deadline_text,
    generate_proposal_docx,
    generate_proposal_pdf,
    parse_spreadsheet_file,
    parse_spreadsheet_text,
    render_proposal_text,
)


def _parse_decimal(raw_val, default=None):
    text = str(raw_val or '').strip()
    if not text:
        return default
    if ',' in text and '.' in text:
        text = text.replace('.', '').replace(',', '.')
    elif ',' in text:
        text = text.replace(',', '.')
    try:
        return Decimal(text)
    except InvalidOperation:
        return default


def _next_reference_code():
    year_suffix = timezone.localdate().strftime('%y')
    base = 260 + Proposal.objects.count() + 1
    candidate = f'{base}K_{year_suffix}'
    while Proposal.objects.filter(reference_code=candidate).exists():
        base += 1
        candidate = f'{base}K_{year_suffix}'
    return candidate


def _sync_proposal_items(proposal, request_post):
    orders = request_post.getlist('item_order[]')
    widths = request_post.getlist('item_width[]')
    heights = request_post.getlist('item_height[]')
    quantities = request_post.getlist('item_qty[]')
    descriptions = request_post.getlist('item_desc[]')
    prices = request_post.getlist('item_price[]')
    prices_m2 = request_post.getlist('item_price_m2[]')

    proposal.items.all().delete()
    total_rows = max(len(descriptions), len(prices), len(prices_m2), len(quantities), 0)
    seq = 1
    for idx in range(total_rows):
        desc = (descriptions[idx] if idx < len(descriptions) else '').strip()
        price = _parse_decimal(prices[idx] if idx < len(prices) else None)
        price_m2 = _parse_decimal(prices_m2[idx] if idx < len(prices_m2) else None)
        if not desc and price is None and price_m2 is None:
            continue
        order_raw = orders[idx] if idx < len(orders) else ''
        try:
            order = int(order_raw) if str(order_raw).strip() else seq
        except ValueError:
            order = seq
        try:
            qty = max(1, int(quantities[idx] if idx < len(quantities) and str(quantities[idx]).strip() else 1))
        except ValueError:
            qty = 1
        width = _parse_decimal(widths[idx] if idx < len(widths) else None)
        height = _parse_decimal(heights[idx] if idx < len(heights) else None)
        if width is not None and width < 0:
            width = Decimal('0.000')
        if height is not None and height < 0:
            height = Decimal('0.000')
        if price is None and price_m2 is not None and width is not None and height is not None:
            area = (width * height * Decimal(qty)).quantize(Decimal('0.01'))
            if area > 0:
                price = (max(Decimal('0.00'), price_m2) * area).quantize(Decimal('0.01'))
        if price is not None and price < 0:
            price = Decimal('0.00')

        ProposalItem.objects.create(
            proposal=proposal,
            order=order,
            width=width,
            height=height,
            quantity=qty,
            description=desc or 'Item da proposta',
            total_price=price if price is not None else Decimal('0.00'),
        )
        seq += 1


User = get_user_model()


def _record_proposal_log(request, action, proposal=None, reference='', title='', client_name='', details=''):
    actor = request.user if getattr(request, 'user', None) and request.user.is_authenticated else None
    ProposalLog.objects.create(
        proposal=proposal if action != 'deleted' else None,
        proposal_reference=reference or (proposal.reference_code if proposal else ''),
        proposal_title=title or (proposal.title if proposal else ''),
        client_name=client_name or (proposal.client.name if proposal and proposal.client_id else ''),
        action=action,
        user=actor,
        user_label=format_user_label(actor),
        details=details,
    )


def proposal_list(request):
    query = request.GET.get('q', '').strip()
    status = request.GET.get('status', '').strip()
    user_id = request.GET.get('user', '').strip()
    proposals = (
        Proposal.objects.select_related('client', 'created_by', 'created_by__profile', 'updated_by', 'updated_by__profile')
        .prefetch_related('items')
        .all()
    )
    if query:
        proposals = proposals.filter(
            Q(reference_code__icontains=query)
            | Q(title__icontains=query)
            | Q(client__name__icontains=query)
        )
    if status:
        proposals = proposals.filter(status=status)
    if user_id and user_id.isdigit():
        proposals = proposals.filter(created_by_id=int(user_id))
    users_list = User.objects.select_related('profile').order_by('profile__code', 'username')
    return render(
        request,
        'proposals/proposal_list.html',
        {
            'proposals': proposals,
            'query': query,
            'selected_status': status,
            'selected_user': user_id,
            'users_list': users_list,
            'status_choices': Proposal.STATUS_CHOICES,
        },
    )


def proposal_logs(request):
    query = request.GET.get('q', '').strip()
    action = request.GET.get('action', '').strip()
    user_id = request.GET.get('user', '').strip()
    logs = ProposalLog.objects.select_related('proposal', 'user', 'user__profile').all()
    if query:
        logs = logs.filter(
            Q(proposal_reference__icontains=query)
            | Q(proposal_title__icontains=query)
            | Q(client_name__icontains=query)
            | Q(user_label__icontains=query)
        )
    if action:
        logs = logs.filter(action=action)
    if user_id and user_id.isdigit():
        logs = logs.filter(user_id=int(user_id))
    users_list = User.objects.select_related('profile').order_by('profile__code', 'username')
    return render(
        request,
        'proposals/proposal_logs.html',
        {
            'logs': logs[:200],
            'query': query,
            'selected_action': action,
            'selected_user': user_id,
            'action_choices': ProposalLog.ACTION_CHOICES,
            'users_list': users_list,
        },
    )


def _resolve_or_create_client(form, request_post):
    name = (form.cleaned_data.get('client_name') or '').strip()
    if not name:
        legacy_id = request_post.get('client')
        if legacy_id and str(legacy_id).isdigit():
            return get_object_or_404(Client, pk=int(legacy_id))
    client = Client.objects.filter(name__iexact=name).first()
    if not client:
        client = Client(name=name)
    building = (form.cleaned_data.get('client_building') or '').strip()
    address = (form.cleaned_data.get('client_address') or '').strip()
    neighborhood = (form.cleaned_data.get('client_neighborhood') or '').strip()
    city = (form.cleaned_data.get('client_city') or '').strip()
    state = (form.cleaned_data.get('client_state') or '').strip().upper()
    if building or not client.pk:
        client.building_or_reference = building
    if address or not client.pk:
        client.address = address
    if neighborhood or not client.pk:
        client.neighborhood = neighborhood
    if city or not client.pk:
        client.city = city
    if state or not client.pk:
        client.state = state
    client.save()
    return client


def proposal_create(request):
    company = CompanySettings.get_solo()

    if request.method == 'POST':
        form = ProposalForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                proposal = form.save(commit=False)
                proposal.client = _resolve_or_create_client(form, request.POST)
                if request.user.is_authenticated:
                    proposal.created_by = request.user
                    proposal.updated_by = request.user
                proposal.save()
                _sync_proposal_items(proposal, request.POST)
                _record_proposal_log(request, 'created', proposal=proposal)
            messages.success(request, f'Proposta "{proposal.reference_code}" salva com sucesso.')
            return redirect('proposals:preview', pk=proposal.pk)
    else:
        initial = {
            'reference_code': _next_reference_code(),
            'city': company.default_city,
            'issue_date': timezone.localdate(),
            'title': '',
            'intro_text': DEFAULT_INTRO_TEXT,
            'technical_composition': DEFAULT_COMPOSITION_TEXT,
            'important_notes': DEFAULT_IMPORTANT_NOTES,
            'table_title': 'Esquadrias',
            'has_dimensions_columns': True,
        }
        client_id = request.GET.get('client')
        if client_id and client_id.isdigit():
            c_obj = Client.objects.filter(pk=int(client_id)).first()
            if c_obj:
                initial.update({
                    'client_name': c_obj.name,
                    'client_building': c_obj.building_or_reference,
                    'client_address': c_obj.address,
                    'client_neighborhood': c_obj.neighborhood,
                    'client_city': c_obj.city,
                    'client_state': c_obj.state,
                })
        form = ProposalForm(initial=initial)

    return render(
        request,
        'proposals/proposal_form.html',
        {
            'form': form,
            'is_edit': False,
            'items': [],
            'norm_presets': NormPreset.objects.all(),
            'intro_modalities': INTRO_MODALITY_CHOICES,
            'composition_presets': COMPOSITION_PRESETS,
            'existing_clients': Client.objects.all(),
        },
    )


def proposal_edit(request, pk):
    proposal = get_object_or_404(Proposal.objects.select_related('client'), pk=pk)
    if request.method == 'POST':
        form = ProposalForm(request.POST, instance=proposal)
        if form.is_valid():
            with transaction.atomic():
                proposal = form.save(commit=False)
                proposal.client = _resolve_or_create_client(form, request.POST)
                if request.user.is_authenticated:
                    proposal.updated_by = request.user
                proposal.save()
                _sync_proposal_items(proposal, request.POST)
                _record_proposal_log(request, 'updated', proposal=proposal)
            messages.success(request, f'Proposta "{proposal.reference_code}" atualizada.')
            return redirect('proposals:preview', pk=proposal.pk)
    else:
        form = ProposalForm(instance=proposal)

    return render(
        request,
        'proposals/proposal_form.html',
        {
            'form': form,
            'proposal': proposal,
            'is_edit': True,
            'items': proposal.items.all(),
            'norm_presets': NormPreset.objects.all(),
            'intro_modalities': INTRO_MODALITY_CHOICES,
            'composition_presets': COMPOSITION_PRESETS,
            'existing_clients': Client.objects.all(),
        },
    )


@require_POST
def proposal_import_spreadsheet(request):
    uploaded = request.FILES.get('file')
    raw_text = request.POST.get('raw_text', '')
    if uploaded:
        try:
            items = parse_spreadsheet_file(uploaded)
        except Exception:
            return JsonResponse(
                {'error': 'Não foi possível ler a planilha. Use um arquivo .xlsx ou .csv válido.'},
                status=400,
            )
    else:
        items = parse_spreadsheet_text(raw_text)
    return JsonResponse({'items': items})


@require_POST
def proposal_duplicate(request, pk):
    original = get_object_or_404(Proposal.objects.select_related('client'), pk=pk)
    source_ref = original.reference_code
    with transaction.atomic():
        items_copy = list(original.items.all())
        original.pk = None
        original.reference_code = _next_reference_code()
        original.status = 'draft'
        original.issue_date = timezone.localdate()
        if request.user.is_authenticated:
            original.created_by = request.user
            original.updated_by = request.user
        original.save()
        for item in items_copy:
            item.pk = None
            item.proposal = original
            item.save()
        _record_proposal_log(
            request,
            'duplicated',
            proposal=original,
            details=f'Duplicada a partir de {source_ref}',
        )
    messages.success(request, f'Proposta duplicada como "{original.reference_code}".')
    return redirect('proposals:edit', pk=original.pk)


@require_POST
def proposal_delete(request, pk):
    proposal = get_object_or_404(Proposal.objects.select_related('client'), pk=pk)
    ref = proposal.reference_code
    title = proposal.title
    client_name = proposal.client.name if proposal.client_id else ''
    with transaction.atomic():
        _record_proposal_log(
            request,
            'deleted',
            reference=ref,
            title=title,
            client_name=client_name,
        )
        proposal.delete()
    messages.success(request, f'Proposta "{ref}" excluída.')
    next_url = request.POST.get('next', '').strip()
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect('proposals:list')


def proposal_preview(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items'),
        pk=pk,
    )
    company = CompanySettings.get_solo()
    items = [
        {
            'order': item.order,
            'width': format_decimal_ptbr(item.width, 3) if item.width is not None else '-',
            'height': format_decimal_ptbr(item.height, 3) if item.height is not None else '-',
            'quantity': item.quantity,
            'area_m2': format_decimal_ptbr(item.area_m2, 2) if item.area_m2 is not None else '-',
            'description': item.description,
            'total_price': format_brl(item.total_price),
        }
        for item in proposal.items.all()
    ]
    remaining_percent = Decimal('100') - proposal.entry_percent
    return render(
        request,
        'proposals/proposal_preview.html',
        {
            'proposal': proposal,
            'company': company,
            'rendered_intro': render_proposal_text(proposal.intro_text, proposal, company),
            'rendered_norms': [
                line.lstrip('-• ').strip()
                for line in render_proposal_text(proposal.regulatory_norms, proposal, company).splitlines()
                if line.strip()
            ],
            'rendered_composition': [
                line for line in render_proposal_text(proposal.technical_composition, proposal, company).splitlines() if line.strip()
            ],
            'rendered_notes': [
                line for line in render_proposal_text(proposal.important_notes, proposal, company).splitlines() if line.strip()
            ],
            'formatted_date': format_date_ptbr(proposal.issue_date),
            'material_deadline_display': format_material_deadline_text(proposal),
            'installation_deadline_display': format_installation_deadline_text(proposal),
            'formatted_total': format_brl(proposal.total_value),
            'formatted_entry': format_brl(proposal.entry_value),
            'formatted_remaining': format_brl(proposal.remaining_value),
            'formatted_installment': format_brl(proposal.installment_value),
            'installments_count': proposal.installments_count,
            'entry_is_zero': (proposal.entry_percent or 0) <= 0,
            'formatted_cash': format_brl(proposal.cash_value),
            'entry_percent_display': format_decimal_ptbr(proposal.entry_percent, 0),
            'remaining_percent_display': format_decimal_ptbr(remaining_percent, 0),
            'items': items,
        },
    )


def proposal_pdf(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items'), pk=pk
    )
    company = CompanySettings.get_solo()
    pdf_bytes = generate_proposal_pdf(proposal, company)
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="proposta_{proposal.reference_code}.pdf"'
    return response


def proposal_docx(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items'), pk=pk
    )
    company = CompanySettings.get_solo()
    docx_bytes = generate_proposal_docx(proposal, company)
    response = HttpResponse(
        docx_bytes,
        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    )
    response['Content-Disposition'] = f'attachment; filename="proposta_{proposal.reference_code}.docx"'
    return response
