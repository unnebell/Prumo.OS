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

from clients.models import Client, ConstructionCompany, Enterprise
from core.models import CompanySettings, format_user_label

from .forms import ProposalDocumentationForm, ProposalForm, ProposalPaymentForm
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
    ProposalTable,
)
from .services import (
    build_proposal_download_header,
    format_acceptance_date_br,
    format_brl,
    format_date_ptbr,
    format_decimal_ptbr,
    format_installation_deadline_text,
    format_material_deadline_text,
    format_simplified_payment_lines,
    generate_proposal_docx,
    generate_proposal_pdf,
    generate_service_order_docx,
    generate_service_order_pdf,
    get_proposal_header_lines,
    get_proposal_option_scenarios,
    get_proposal_recipient_lines,
    get_proposal_tables,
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
    elif re.match(r'^\d{1,3}(\.\d{3})+$', text):
        text = text.replace('.', '')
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
    table_keys = request_post.getlist('table_key[]')
    table_titles = request_post.getlist('table_title[]')
    table_roles = request_post.getlist('table_role[]')
    table_dims = request_post.getlist('table_has_dims[]')

    item_table_keys = request_post.getlist('item_table_key[]')
    orders = request_post.getlist('item_order[]')
    widths = request_post.getlist('item_width[]')
    heights = request_post.getlist('item_height[]')
    quantities = request_post.getlist('item_qty[]')
    descriptions = request_post.getlist('item_desc[]')
    prices = request_post.getlist('item_price[]')
    prices_m2 = request_post.getlist('item_price_m2[]')

    proposal.items.all().delete()
    proposal.tables.all().delete()

    table_map = {}
    default_table = None
    if table_keys:
        for t_idx, key in enumerate(table_keys):
            t_title = (table_titles[t_idx] if t_idx < len(table_titles) else '').strip() or 'Esquadrias'
            raw_role = (table_roles[t_idx] if t_idx < len(table_roles) else 'main').strip()
            t_role = raw_role if raw_role in ('main', 'option') else 'main'
            raw_dim = table_dims[t_idx] if t_idx < len(table_dims) else '1'
            has_dims = str(raw_dim).strip().lower() in ('1', 'true', 'on', 'yes')
            tbl_obj = ProposalTable.objects.create(
                proposal=proposal,
                order=t_idx + 1,
                title=t_title[:120],
                role=t_role,
                has_dimensions_columns=has_dims,
            )
            table_map[str(key)] = tbl_obj
            if default_table is None:
                default_table = tbl_obj
                Proposal.objects.filter(pk=proposal.pk).update(
                    table_title=tbl_obj.title[:100],
                    has_dimensions_columns=tbl_obj.has_dimensions_columns,
                )
    else:
        default_table = ProposalTable.objects.create(
            proposal=proposal,
            order=1,
            title=(proposal.table_title or 'Esquadrias')[:120],
            has_dimensions_columns=bool(proposal.has_dimensions_columns),
        )

    total_rows = max(len(descriptions), len(prices), len(prices_m2), len(quantities), 0)
    seq_by_table = {}
    for idx in range(total_rows):
        desc = (descriptions[idx] if idx < len(descriptions) else '').strip()
        price = _parse_decimal(prices[idx] if idx < len(prices) else None)
        price_m2 = _parse_decimal(prices_m2[idx] if idx < len(prices_m2) else None)
        if not desc and price is None and price_m2 is None:
            continue

        row_tkey = str(item_table_keys[idx]) if idx < len(item_table_keys) else ''
        target_table = table_map.get(row_tkey, default_table)
        t_id = target_table.pk if target_table else 0
        next_seq = seq_by_table.get(t_id, 1)

        order_raw = orders[idx] if idx < len(orders) else ''
        try:
            order = int(order_raw) if str(order_raw).strip() else next_seq
        except ValueError:
            order = next_seq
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
            table=target_table,
            order=order,
            width=width,
            height=height,
            quantity=qty,
            description=desc or 'Item da proposta',
            total_price=price if price is not None else Decimal('0.00'),
        )
        seq_by_table[t_id] = next_seq + 1


def _build_tables_context(proposal=None, request_post=None):
    if request_post and 'table_key[]' in request_post:
        table_keys = request_post.getlist('table_key[]')
        table_titles = request_post.getlist('table_title[]')
        table_roles = request_post.getlist('table_role[]')
        table_dims = request_post.getlist('table_has_dims[]')
        item_table_keys = request_post.getlist('item_table_key[]')
        orders = request_post.getlist('item_order[]')
        widths = request_post.getlist('item_width[]')
        heights = request_post.getlist('item_height[]')
        quantities = request_post.getlist('item_qty[]')
        descriptions = request_post.getlist('item_desc[]')
        prices = request_post.getlist('item_price[]')
        prices_m2 = request_post.getlist('item_price_m2[]')

        tables = []
        by_key = {}
        for idx, key in enumerate(table_keys):
            raw_role = (table_roles[idx] if idx < len(table_roles) else 'main').strip()
            entry = {
                'key': str(key),
                'title': (table_titles[idx] if idx < len(table_titles) else '').strip() or 'Esquadrias',
                'role': raw_role if raw_role in ('main', 'option') else 'main',
                'has_dimensions_columns': str(table_dims[idx] if idx < len(table_dims) else '1').strip() in ('1', 'true', 'on'),
                'items': [],
            }
            tables.append(entry)
            by_key[str(key)] = entry
        if tables:
            total_rows = max(len(descriptions), len(prices), len(quantities), 0)
            for idx in range(total_rows):
                tkey = str(item_table_keys[idx]) if idx < len(item_table_keys) else tables[0]['key']
                target = by_key.get(tkey, tables[0])
                target['items'].append({
                    'order': orders[idx] if idx < len(orders) else len(target['items']) + 1,
                    'width_str': widths[idx] if idx < len(widths) else '',
                    'height_str': heights[idx] if idx < len(heights) else '',
                    'quantity': quantities[idx] if idx < len(quantities) else '1',
                    'area_str': '-',
                    'description': descriptions[idx] if idx < len(descriptions) else '',
                    'price_m2_str': prices_m2[idx] if idx < len(prices_m2) else '',
                    'price_str': prices[idx] if idx < len(prices) else '',
                })
            return tables

    if proposal is not None and proposal.pk:
        db_tables = list(proposal.tables.prefetch_related('items').all())
        if db_tables:
            result = []
            for tbl in db_tables:
                result.append({
                    'key': f't{tbl.pk}',
                    'title': tbl.title,
                    'role': tbl.role or 'main',
                    'has_dimensions_columns': tbl.has_dimensions_columns,
                    'items': [
                        {
                            'order': i.order,
                            'width_str': format_decimal_ptbr(i.width, 3) if i.width is not None else '',
                            'height_str': format_decimal_ptbr(i.height, 3) if i.height is not None else '',
                            'quantity': i.quantity,
                            'area_str': format_decimal_ptbr(i.area_m2, 2) if i.area_m2 is not None else '-',
                            'description': i.description,
                            'price_m2_str': format_decimal_ptbr(i.price_per_m2, 2) if i.price_per_m2 is not None else '',
                            'price_str': format_decimal_ptbr(i.total_price, 2),
                        }
                        for i in tbl.items.all()
                    ],
                })
            return result
        return [{
            'key': 't1',
            'title': proposal.table_title or 'Esquadrias',
            'role': 'main',
            'has_dimensions_columns': proposal.has_dimensions_columns,
            'items': [
                {
                    'order': i.order,
                    'width_str': format_decimal_ptbr(i.width, 3) if i.width is not None else '',
                    'height_str': format_decimal_ptbr(i.height, 3) if i.height is not None else '',
                    'quantity': i.quantity,
                    'area_str': format_decimal_ptbr(i.area_m2, 2) if i.area_m2 is not None else '-',
                    'description': i.description,
                    'price_m2_str': format_decimal_ptbr(i.price_per_m2, 2) if i.price_per_m2 is not None else '',
                    'price_str': format_decimal_ptbr(i.total_price, 2),
                }
                for i in proposal.items.all()
            ],
        }]

    return [{
        'key': 't1',
        'title': 'Esquadrias',
        'role': 'main',
        'has_dimensions_columns': True,
        'items': [],
    }]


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
        .prefetch_related('items', 'tables__items')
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


@require_POST
def proposal_logs_clear(request):
    if not request.user.is_superuser:
        messages.error(request, 'Apenas o administrador (00 - admin) pode limpar os logs.')
        return redirect('proposals:logs')
    deleted_count, _ = ProposalLog.objects.all().delete()
    messages.success(request, f'Logs de atividades limpos com sucesso ({deleted_count} registro(s) removido(s)).')
    return redirect('proposals:logs')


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
    if 'client_building' in request_post or not client.pk:
        client.building_or_reference = building
    if 'client_address' in request_post or not client.pk:
        client.address = address
    if 'client_neighborhood' in request_post or not client.pk:
        client.neighborhood = neighborhood
    if 'client_city' in request_post or not client.pk:
        client.city = city
    if 'client_state' in request_post or not client.pk:
        client.state = state
    if first_recipient:
        if first_recipient['phone'] and (not client.pk or not client.phone):
            client.phone = first_recipient['phone']
        if first_recipient['email'] and (not client.pk or not client.email):
            client.email = first_recipient['email']
    client.save()
    return client


def _sync_proposal_builder_and_enterprise(proposal, form):
    comp_name = (proposal.responsible_company_name or '').strip()
    comp_cnpj = (proposal.responsible_company_cnpj or '').strip()
    if not comp_name:
        proposal.construction_company = None
        proposal.enterprise = None
        return

    builder = ConstructionCompany.objects.filter(name__iexact=comp_name).first()
    if not builder:
        builder = ConstructionCompany.objects.create(
            name=comp_name,
            cnpj=comp_cnpj,
            city=proposal.city or '',
        )
    elif comp_cnpj and not builder.cnpj:
        builder.cnpj = comp_cnpj
        builder.save(update_fields=['cnpj'])
    proposal.construction_company = builder

    obra_name = (form.cleaned_data.get('client_building') or '').strip()
    if obra_name:
        ent = Enterprise.objects.filter(
            construction_company=builder,
            name__iexact=obra_name,
        ).first()
        if not ent:
            ent = Enterprise.objects.create(
                construction_company=builder,
                name=obra_name,
                address=(form.cleaned_data.get('client_address') or '').strip(),
                neighborhood=(form.cleaned_data.get('client_neighborhood') or '').strip(),
                city=(form.cleaned_data.get('client_city') or '').strip() or (proposal.city or ''),
                state=(form.cleaned_data.get('client_state') or '').strip().upper(),
            )
        proposal.enterprise = ent
    else:
        proposal.enterprise = None


def _default_recipient_rows():
    return [{'prefix': 'At.', 'name': '', 'phone': '', 'email': ''}]


def proposal_create(request):
    company = CompanySettings.get_solo()
    recipients_ctx = _default_recipient_rows()

    if request.method == 'POST':
        form = ProposalDocumentationForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                proposal = form.save(commit=False)
                proposal.client = _resolve_or_create_client(form, request.POST)
                _sync_proposal_builder_and_enterprise(proposal, form)
                if request.user.is_authenticated:
                    proposal.created_by = request.user
                    proposal.updated_by = request.user
                proposal.save()
                _sync_proposal_recipients(proposal, request.POST)
                if 'table_key[]' in request.POST or 'item_desc[]' in request.POST:
                    _sync_proposal_items(proposal, request.POST)
                _record_proposal_log(request, 'created', proposal=proposal)
            messages.success(
                request,
                f'Documentação da proposta "{proposal.reference_code}" salva. Agora adicione os produtos e serviços.',
            )
            return redirect('proposals:tables_edit', pk=proposal.pk)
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
        }
        enterprise_id = request.GET.get('enterprise')
        builder_id = request.GET.get('builder')
        client_id = request.GET.get('client')
        if enterprise_id and enterprise_id.isdigit():
            ent_obj = Enterprise.objects.select_related('construction_company').filter(pk=int(enterprise_id)).first()
            if ent_obj:
                b_obj = ent_obj.construction_company
                initial.update({
                    'responsible_company_name': b_obj.name,
                    'responsible_company_cnpj': b_obj.cnpj,
                    'client_building': ent_obj.name,
                    'client_address': ent_obj.address,
                    'client_neighborhood': ent_obj.neighborhood,
                    'client_city': ent_obj.city,
                    'client_state': ent_obj.state,
                })
        elif builder_id and builder_id.isdigit():
            b_obj = ConstructionCompany.objects.filter(pk=int(builder_id)).first()
            if b_obj:
                initial.update({
                    'responsible_company_name': b_obj.name,
                    'responsible_company_cnpj': b_obj.cnpj,
                    'client_address': b_obj.address,
                    'client_neighborhood': b_obj.neighborhood,
                    'client_city': b_obj.city,
                    'client_state': b_obj.state,
                })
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
        form = ProposalDocumentationForm(initial=initial)

    return render(
        request,
        'proposals/proposal_form.html',
        {
            'form': form,
            'is_edit': False,
            'items': [],
            'editor_tables': _build_tables_context(
                request_post=request.POST if request.method == 'POST' else None
            ),
            'recipients': recipients_ctx,
            'norm_presets': NormPreset.objects.all(),
            'intro_modalities': INTRO_MODALITY_CHOICES,
            'composition_presets': COMPOSITION_PRESETS,
            'existing_clients': Client.objects.all(),
            'existing_builders': ConstructionCompany.objects.all(),
            'existing_enterprises': Enterprise.objects.select_related('construction_company').all(),
        },
    )


def proposal_edit(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('recipients', 'tables__items', 'items'),
        pk=pk,
    )
    if proposal.is_service_order or proposal.status == 'approved':
        messages.info(
            request,
            f'A proposta "{proposal.reference_code}" já foi aprovada e não pode ser editada. Você pode visualizá-la ou duplicá-la.',
        )
        return redirect('proposals:service_order_preview', pk=proposal.pk)
    if request.method == 'POST':
        form = ProposalDocumentationForm(request.POST, instance=proposal)
        if form.is_valid():
            is_approving = request.POST.get('approve_proposal') == '1'
            with transaction.atomic():
                proposal = form.save(commit=False)
                proposal.client = _resolve_or_create_client(form, request.POST)
                _sync_proposal_builder_and_enterprise(proposal, form)
                if request.user.is_authenticated:
                    proposal.updated_by = request.user
                if is_approving:
                    proposal.status = 'approved'
                    proposal.is_service_order = True
                    if not proposal.acceptance_date:
                        proposal.acceptance_date = timezone.localdate()
                proposal.save()
                _sync_proposal_recipients(proposal, request.POST)
                if 'table_key[]' in request.POST or 'item_desc[]' in request.POST:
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
            after_save = request.POST.get('after_save', '')
            if after_save == 'preview':
                messages.success(request, f'Proposta "{proposal.reference_code}" atualizada.')
                return redirect('proposals:preview', pk=proposal.pk)
            if after_save == 'payment':
                messages.success(request, f'Documentação da proposta "{proposal.reference_code}" salva.')
                return redirect('proposals:payment_edit', pk=proposal.pk)
            messages.success(request, f'Documentação da proposta "{proposal.reference_code}" salva.')
            return redirect('proposals:tables_edit', pk=proposal.pk)
        posted_rows = _extract_recipients_from_post(request.POST, include_empty=True)
        recipients_ctx = posted_rows if posted_rows else _default_recipient_rows()
    else:
        form = ProposalDocumentationForm(instance=proposal)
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
            'editor_tables': _build_tables_context(
                proposal=proposal,
                request_post=request.POST if request.method == 'POST' else None,
            ),
            'recipients': recipients_ctx,
            'norm_presets': NormPreset.objects.all(),
            'intro_modalities': INTRO_MODALITY_CHOICES,
            'composition_presets': COMPOSITION_PRESETS,
            'existing_clients': Client.objects.all(),
            'existing_builders': ConstructionCompany.objects.all(),
            'existing_enterprises': Enterprise.objects.select_related('construction_company').all(),
        },
    )


def proposal_tables_edit(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('tables__items', 'items'),
        pk=pk,
    )
    if proposal.is_service_order or proposal.status == 'approved':
        messages.info(
            request,
            f'A proposta "{proposal.reference_code}" já foi aprovada e não pode ser editada. Você pode visualizá-la ou duplicá-la.',
        )
        return redirect('proposals:service_order_preview', pk=proposal.pk)

    if request.method == 'POST':
        with transaction.atomic():
            _sync_proposal_items(proposal, request.POST)
            if request.user.is_authenticated:
                proposal.updated_by = request.user
                proposal.save(update_fields=['updated_by', 'updated_at'])
            _record_proposal_log(
                request,
                'updated',
                proposal=proposal,
                details='Tabelas e itens atualizados',
            )
        messages.success(request, f'Tabelas de "{proposal.reference_code}" salvas com sucesso.')
        after_save = request.POST.get('after_save', '')
        if after_save == 'edit':
            return redirect('proposals:edit', pk=proposal.pk)
        if after_save == 'preview':
            return redirect('proposals:preview', pk=proposal.pk)
        return redirect('proposals:payment_edit', pk=proposal.pk)

    return render(
        request,
        'proposals/proposal_tables_form.html',
        {
            'proposal': proposal,
            'editor_tables': _build_tables_context(proposal=proposal),
            'entry_percent_int': int(round(proposal.entry_percent or 0)),
            'installments_count_int': max(1, int(proposal.installments_count or 1)),
            'cash_discount_int': int(round(proposal.cash_discount_percent or 0)),
            'custom_cash_str': (
                format_decimal_ptbr(proposal.custom_cash_value, 2)
                if proposal.custom_cash_value is not None
                else ''
            ),
        },
    )


def proposal_payment_edit(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items', 'tables__items'),
        pk=pk,
    )
    if proposal.is_service_order or proposal.status == 'approved':
        messages.info(
            request,
            f'A proposta "{proposal.reference_code}" já foi aprovada e não pode ser editada. Você pode visualizá-la ou duplicá-la.',
        )
        return redirect('proposals:service_order_preview', pk=proposal.pk)

    if request.method == 'POST':
        form = ProposalPaymentForm(request.POST, instance=proposal)
        if form.is_valid():
            is_approving = request.POST.get('approve_proposal') == '1'
            with transaction.atomic():
                proposal = form.save(commit=False)
                if request.user.is_authenticated:
                    proposal.updated_by = request.user
                if is_approving:
                    proposal.status = 'approved'
                    proposal.is_service_order = True
                    if not proposal.acceptance_date:
                        proposal.acceptance_date = timezone.localdate()
                proposal.save()
                if is_approving:
                    _record_proposal_log(
                        request,
                        'approved',
                        proposal=proposal,
                        details='Proposta aprovada e convertida em Ordem de Serviço',
                    )
                else:
                    _record_proposal_log(
                        request,
                        'updated',
                        proposal=proposal,
                        details='Condições de pagamento e prazos atualizados',
                    )
            if is_approving:
                messages.success(
                    request,
                    f'Proposta "{proposal.reference_code}" aprovada e convertida em Ordem de Serviço.',
                )
                return redirect('proposals:service_order_preview', pk=proposal.pk)
            after_save = request.POST.get('after_save', '')
            if after_save == 'tables':
                messages.success(request, f'Condições de pagamento de "{proposal.reference_code}" salvas.')
                return redirect('proposals:tables_edit', pk=proposal.pk)
            if after_save == 'edit':
                messages.success(request, f'Condições de pagamento de "{proposal.reference_code}" salvas.')
                return redirect('proposals:edit', pk=proposal.pk)
            messages.success(request, f'Proposta "{proposal.reference_code}" atualizada com sucesso.')
            return redirect('proposals:preview', pk=proposal.pk)
    else:
        form = ProposalPaymentForm(instance=proposal)

    return render(
        request,
        'proposals/proposal_payment_form.html',
        {
            'form': form,
            'proposal': proposal,
            'option_scenarios': get_proposal_option_scenarios(proposal, ignore_manual=True),
            'total_value_raw': f'{proposal.tables_total_value:.2f}',
            'formatted_total': format_brl(proposal.total_value),
            'formatted_entry': format_brl(proposal.entry_value),
            'formatted_cash': format_brl(proposal.cash_value),
            'issue_date_iso': proposal.issue_date.strftime('%Y-%m-%d') if proposal.issue_date else '',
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
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients', 'tables'),
        pk=pk,
    )
    source_ref = original.reference_code
    with transaction.atomic():
        items_copy = list(original.items.all())
        recipients_copy = list(original.recipients.all())
        tables_copy = list(original.tables.all())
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
        table_map = {}
        for tbl in tables_copy:
            old_tbl_id = tbl.pk
            tbl.pk = None
            tbl.proposal = original
            tbl.save()
            table_map[old_tbl_id] = tbl
        for item in items_copy:
            old_item_tbl_id = item.table_id
            item.pk = None
            item.proposal = original
            item.table = table_map.get(old_item_tbl_id)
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


def _format_preview_tables(proposal, include_prices=True):
    formatted = []
    for tbl_data in get_proposal_tables(proposal):
        tbl_items = []
        for item in tbl_data['items']:
            row = {
                'order': item.order,
                'width': format_decimal_ptbr(item.width, 3) if item.width is not None else '-',
                'height': format_decimal_ptbr(item.height, 3) if item.height is not None else '-',
                'quantity': item.quantity,
                'area_m2': format_decimal_ptbr(item.area_m2, 2) if item.area_m2 is not None else '-',
                'description': item.description,
            }
            if include_prices:
                row['total_price'] = format_brl(item.total_price)
            tbl_items.append(row)
        formatted.append({
            'title': tbl_data['title'],
            'role': tbl_data.get('role', 'main'),
            'has_dimensions_columns': tbl_data['has_dimensions_columns'],
            'items': tbl_items,
            'formatted_subtotal': format_brl(tbl_data['subtotal']),
        })
    return formatted


def proposal_preview(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients', 'tables__items'),
        pk=pk,
    )
    company = CompanySettings.get_solo()
    tables = _format_preview_tables(proposal, include_prices=True)
    items = [item for tbl in tables for item in tbl['items']]
    remaining_percent = Decimal('100') - proposal.entry_percent
    option_scenarios = get_proposal_option_scenarios(proposal)
    simplified_installment_html, simplified_cash_html = format_simplified_payment_lines(
        proposal,
        html=True,
        has_variations=bool(option_scenarios),
    )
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
            'tables': tables,
            'option_scenarios': option_scenarios,
            'simplified_installment_html': simplified_installment_html,
            'simplified_cash_html': simplified_cash_html,
            'has_multiple_tables': len(tables) > 1,
            'has_manual_total': proposal.custom_cash_value is not None,
            'formatted_tables_total': format_brl(proposal.tables_total_value),
            'formatted_manual_total': (
                format_brl(proposal.custom_cash_value)
                if proposal.custom_cash_value is not None
                else ''
            ),
        },
    )


def proposal_pdf(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients', 'tables__items'), pk=pk
    )
    company = CompanySettings.get_solo()
    pdf_bytes = generate_proposal_pdf(proposal, company)
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = build_proposal_download_header(proposal, 'pdf', doc_label='Proposta')
    return response


def proposal_docx(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients', 'tables__items'), pk=pk
    )
    company = CompanySettings.get_solo()
    docx_bytes = generate_proposal_docx(proposal, company)
    response = HttpResponse(
        docx_bytes,
        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    )
    response['Content-Disposition'] = build_proposal_download_header(proposal, 'docx', doc_label='Proposta')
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
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients', 'tables__items'),
        pk=pk,
    )
    company = CompanySettings.get_solo()
    tables = _format_preview_tables(proposal, include_prices=False)
    items = [item for tbl in tables for item in tbl['items']]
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
            'rendered_os_observations': [
                line
                for line in render_proposal_text(proposal.service_order_observations, proposal, company).splitlines()
                if line.strip()
            ],
            'items': items,
            'tables': tables,
            'has_multiple_tables': len(tables) > 1,
        },
    )


@require_POST
def service_order_update_observations(request, pk):
    proposal = get_object_or_404(Proposal, pk=pk)
    proposal.service_order_observations = (request.POST.get('service_order_observations') or '').strip()
    if request.user.is_authenticated:
        proposal.updated_by = request.user
        proposal.save(update_fields=['service_order_observations', 'updated_by', 'updated_at'])
    else:
        proposal.save(update_fields=['service_order_observations', 'updated_at'])
    _record_proposal_log(
        request,
        'updated',
        proposal=proposal,
        details='Observações da Ordem de Serviço atualizadas',
    )
    messages.success(request, 'Observações da Ordem de Serviço atualizadas com sucesso.')
    return redirect('proposals:service_order_preview', pk=proposal.pk)


def service_order_pdf(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients', 'tables__items'), pk=pk
    )
    company = CompanySettings.get_solo()
    pdf_bytes = generate_service_order_pdf(proposal, company)
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = build_proposal_download_header(proposal, 'pdf', doc_label='Ordem de Serviço')
    return response


def service_order_docx(request, pk):
    proposal = get_object_or_404(
        Proposal.objects.select_related('client').prefetch_related('items', 'recipients', 'tables__items'), pk=pk
    )
    company = CompanySettings.get_solo()
    docx_bytes = generate_service_order_docx(proposal, company)
    response = HttpResponse(
        docx_bytes,
        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    )
    response['Content-Disposition'] = build_proposal_download_header(proposal, 'docx', doc_label='Ordem de Serviço')
    return response
