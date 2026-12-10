import re
import unicodedata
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
    ProposalRecipient,
)
from .services import (
    format_acceptance_date_br,
    format_brl,
    format_date_ptbr,
    format_decimal_ptbr,
    format_installation_deadline_text,
    format_material_deadline_text,
    generate_proposal_docx,
    generate_proposal_pdf,
    generate_service_order_docx,
    generate_service_order_pdf,
    get_proposal_header_lines,
    get_proposal_recipient_lines,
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


def _ascii_letters(text):
    normalized = unicodedata.normalize('NFKD', (text or '').strip())
    return ''.join(ch.upper() for ch in normalized if 'A' <= ch.upper() <= 'Z')


def _user_initial(user):
    if not user or not getattr(user, 'is_authenticated', False):
        return 'P'
    user_model = get_user_model()
    used_codes = set()
    assigned = {}
    for u in user_model.objects.select_related('profile').order_by('profile__code', 'id'):
        letters = _ascii_letters(getattr(u, 'username', ''))
        if not letters:
            continue
        code = None
        for length in range(1, len(letters) + 1):
            cand = letters[:length]
            if cand not in used_codes:
                code = cand
                break
        if code is None:
            idx = 2
            while f'{letters}{idx}' in used_codes:
                idx += 1
            code = f'{letters}{idx}'
        used_codes.add(code)
        assigned[u.pk] = code

    if getattr(user, 'pk', None) in assigned:
        return assigned[user.pk]
    letters = _ascii_letters(getattr(user, 'username', ''))
    return letters[0] if letters else 'P'


def _next_reference_code(user=None):
    year_suffix = timezone.localdate().strftime('%y')
    initial = _user_initial(user)
    seq = 0
    while True:
        candidate = f'{seq:03d}{initial}_{year_suffix}'
        if not Proposal.objects.filter(reference_code=candidate).exists():
            return candidate
        seq += 1


def _next_duplicate_reference_code(source_ref):
    source_clean = (source_ref or '').strip()
    match_std = re.match(r'^(.+_\d{2})_(\d+)$', source_clean)
    if match_std:
        base = match_std.group(1)
    else:
        match_generic = re.match(r'^(.+)_(\d+)$', source_clean)
        if match_generic and Proposal.objects.filter(reference_code=match_generic.group(1)).exists():
            base = match_generic.group(1)
        else:
            base = source_clean

    seq = 2
    while True:
        suffix = f'_{seq}'
        candidate = f'{base[:50 - len(suffix)]}{suffix}'
        if not Proposal.objects.filter(reference_code=candidate).exists():
            return candidate
        seq += 1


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
            | Q(recipients__name__icontains=query)
        ).distinct()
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


def _extract_recipients_from_post(request_post, include_empty=False):
    prefixes = request_post.getlist('recipient_prefix[]')
    names = request_post.getlist('recipient_name[]')
    phones = request_post.getlist('recipient_phone[]')
    emails = request_post.getlist('recipient_email[]')
    total = max(len(prefixes), len(names), len(phones), len(emails), 0)
    rows = []
    for idx in range(total):
        prefix = (prefixes[idx] if idx < len(prefixes) else 'At.').strip()
        name = (names[idx] if idx < len(names) else '').strip()
        phone = (phones[idx] if idx < len(phones) else '').strip()
        email = (emails[idx] if idx < len(emails) else '').strip()
        if not name and not include_empty:
            continue
        rows.append({
            'prefix': prefix,
            'name': name,
            'phone': phone,
            'email': email,
        })
    return rows


def _sync_proposal_recipients(proposal, request_post):
    if 'recipient_name[]' in request_post:
        rows = _extract_recipients_from_post(request_post)
        proposal.recipients.all().delete()
        for seq, row in enumerate(rows, start=1):
            ProposalRecipient.objects.create(
                proposal=proposal,
                order=seq,
                prefix=row['prefix'],
                name=row['name'],
                phone=row['phone'],
                email=row['email'],
            )
    else:
        proposal.recipients.all().delete()
        if proposal.client_id and (proposal.client.name or '').strip():
            ProposalRecipient.objects.create(
                proposal=proposal,
                order=1,
                prefix='At.',
                name=proposal.client.name,
                phone=proposal.client.phone or '',
                email=proposal.client.email or '',
            )


def _resolve_or_create_client(form, request_post):
    post_recipients = _extract_recipients_from_post(request_post)
    first_recipient = post_recipients[0] if post_recipients else None
    name = (
        first_recipient['name']
        if first_recipient
        else (form.cleaned_data.get('client_name') or '').strip()
    )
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
    if first_recipient:
        if first_recipient['phone'] and (not client.pk or not client.phone):
            client.phone = first_recipient['phone']
        if first_recipient['email'] and (not client.pk or not client.email):
            client.email = first_recipient['email']
    client.save()
    return client


def _default_recipient_rows():
    return [{'prefix': 'At.', 'name': '', 'phone': '', 'email': ''}]


def proposal_create(request):
    company = CompanySettings.get_solo()
    recipients_ctx = _default_recipient_rows()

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
                _sync_proposal_recipients(proposal, request.POST)
                _sync_proposal_items(proposal, request.POST)
                _record_proposal_log(request, 'created', proposal=proposal)
            messages.success(request, f'Proposta "{proposal.reference_code}" salva com sucesso.')
            return redirect('proposals:preview', pk=proposal.pk)
        posted_rows = _extract_recipients_from_post(request.POST, include_empty=True)
        if posted_rows:
            recipients_ctx = posted_rows
    else:
        initial = {
            'reference_code': _next_reference_code(request.user),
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
                recipients_ctx = [{
                    'prefix': 'At.',
                    'name': c_obj.name,
                    'phone': c_obj.phone or '',
                    'email': c_obj.email or '',
                }]
        form = ProposalForm(initial=initial)

    return render(
        request,
        'proposals/proposal_form.html',
        {
            'form': form,
            'is_edit': False,
            'items': [],
            'recipients': recipients_ctx,
            'norm_presets': NormPreset.objects.all(),
            'intro_modalities': INTRO_MODALITY_CHOICES,
            'composition_presets': COMPOSITION_PRESETS,
            'existing_clients': Client.objects.all(),
        },
    )


def proposal_edit(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('recipients'),
        pk=pk,
    )
    if proposal.is_service_order or proposal.status == 'approved':
        messages.info(
            request,
            f'A proposta "{proposal.reference_code}" já foi aprovada e não pode ser editada. Você pode visualizá-la ou duplicá-la.',
        )
        return redirect('proposals:service_order_preview', pk=proposal.pk)
    if request.method == 'POST':
        form = ProposalForm(request.POST, instance=proposal)
        if form.is_valid():
            is_approving = request.POST.get('approve_proposal') == '1'
            with transaction.atomic():
                proposal = form.save(commit=False)
                proposal.client = _resolve_or_create_client(form, request.POST)
                if request.user.is_authenticated:
                    proposal.updated_by = request.user
                if is_approving:
                    proposal.status = 'approved'
                    proposal.is_service_order = True
                    if not proposal.acceptance_date:
                        proposal.acceptance_date = timezone.localdate()
                proposal.save()
                _sync_proposal_recipients(proposal, request.POST)
                _sync_proposal_items(proposal, request.POST)
                if is_approving:
                    _record_proposal_log(
                        request,
                        'approved',
                        proposal=proposal,
                        details='Proposta aprovada e convertida em Ordem de Serviço',
                    )
                else:
                    _record_proposal_log(request, 'updated', proposal=proposal)
            if is_approving:
                messages.success(
                    request,
                    f'Proposta "{proposal.reference_code}" aprovada e convertida em Ordem de Serviço.',
                )
                return redirect('proposals:service_order_preview', pk=proposal.pk)
            messages.success(request, f'Proposta "{proposal.reference_code}" atualizada.')
            return redirect('proposals:preview', pk=proposal.pk)
        posted_rows = _extract_recipients_from_post(request.POST, include_empty=True)
        recipients_ctx = posted_rows if posted_rows else _default_recipient_rows()
    else:
        form = ProposalForm(instance=proposal)
        existing_recipients = list(proposal.recipients.all())
        if existing_recipients:
            recipients_ctx = [
                {
                    'prefix': r.prefix,
                    'name': r.name,
                    'phone': r.phone,
                    'email': r.email,
                }
                for r in existing_recipients
            ]
        elif proposal.client_id:
            recipients_ctx = [{
                'prefix': 'At.',
                'name': proposal.client.name,
                'phone': proposal.client.phone or '',
                'email': proposal.client.email or '',
            }]
        else:
            recipients_ctx = _default_recipient_rows()

    return render(
        request,
        'proposals/proposal_form.html',
        {
            'form': form,
            'proposal': proposal,
            'is_edit': True,
            'items': proposal.items.all(),
            'recipients': recipients_ctx,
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
    original = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients'),
        pk=pk,
    )
    source_ref = original.reference_code
    with transaction.atomic():
        items_copy = list(original.items.all())
        recipients_copy = list(original.recipients.all())
        original.pk = None
        original.reference_code = _next_duplicate_reference_code(source_ref)
        original.status = 'draft'
        original.is_service_order = False
        original.acceptance_date = None
        original.issue_date = timezone.localdate()
        if request.user.is_authenticated:
            original.created_by = request.user
            original.updated_by = request.user
        original.save()
        for recipient in recipients_copy:
            recipient.pk = None
            recipient.proposal = original
            recipient.save()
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
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients'),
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
            'header_lines': get_proposal_header_lines(proposal),
            'recipient_lines': get_proposal_recipient_lines(proposal),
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
            'rendered_observations': [
                line for line in render_proposal_text(proposal.observations, proposal, company).splitlines() if line.strip()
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
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients'), pk=pk
    )
    company = CompanySettings.get_solo()
    pdf_bytes = generate_proposal_pdf(proposal, company)
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="proposta_{proposal.reference_code}.pdf"'
    return response


def proposal_docx(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients'), pk=pk
    )
    company = CompanySettings.get_solo()
    docx_bytes = generate_proposal_docx(proposal, company)
    response = HttpResponse(
        docx_bytes,
        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    )
    response['Content-Disposition'] = f'attachment; filename="proposta_{proposal.reference_code}.docx"'
    return response


@require_POST
def proposal_approve(request, pk):
    proposal = get_object_or_404(Proposal.objects.select_related('client'), pk=pk)
    with transaction.atomic():
        proposal.status = 'approved'
        proposal.is_service_order = True
        if not proposal.acceptance_date:
            proposal.acceptance_date = timezone.localdate()
        if request.user.is_authenticated:
            proposal.updated_by = request.user
        proposal.save()
        _record_proposal_log(
            request,
            'approved',
            proposal=proposal,
            details='Proposta aprovada e convertida em Ordem de Serviço',
        )
    messages.success(
        request,
        f'Proposta "{proposal.reference_code}" aprovada e convertida em Ordem de Serviço.',
    )
    return redirect('proposals:service_order_preview', pk=proposal.pk)


def service_order_preview(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients'),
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
        }
        for item in proposal.items.all()
    ]
    return render(
        request,
        'proposals/service_order_preview.html',
        {
            'proposal': proposal,
            'company': company,
            'header_lines': get_proposal_header_lines(proposal),
            'rendered_intro': render_proposal_text(proposal.intro_text, proposal, company),
            'rendered_norms': [
                line.lstrip('-• ').strip()
                for line in render_proposal_text(proposal.regulatory_norms, proposal, company).splitlines()
                if line.strip()
            ],
            'rendered_composition': [
                line for line in render_proposal_text(proposal.technical_composition, proposal, company).splitlines() if line.strip()
            ],
            'formatted_date': format_date_ptbr(proposal.issue_date),
            'acceptance_date_display': format_acceptance_date_br(proposal),
            'material_deadline_display': format_material_deadline_text(proposal),
            'installation_deadline_display': format_installation_deadline_text(proposal),
            'items': items,
        },
    )


def service_order_pdf(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients'), pk=pk
    )
    company = CompanySettings.get_solo()
    pdf_bytes = generate_service_order_pdf(proposal, company)
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="ordem_servico_{proposal.reference_code}.pdf"'
    return response


def service_order_docx(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients'), pk=pk
    )
    company = CompanySettings.get_solo()
    docx_bytes = generate_service_order_docx(proposal, company)
    response = HttpResponse(
        docx_bytes,
        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    )
    response['Content-Disposition'] = f'attachment; filename="ordem_servico_{proposal.reference_code}.docx"'
    return response
