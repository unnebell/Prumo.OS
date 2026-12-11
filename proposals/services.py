import csv
import io
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape

MONTHS_PT = {
    1: 'janeiro',
    2: 'fevereiro',
    3: 'março',
    4: 'abril',
    5: 'maio',
    6: 'junho',
    7: 'julho',
    8: 'agosto',
    9: 'setembro',
    10: 'outubro',
    11: 'novembro',
    12: 'dezembro',
}


def _parse_number_cell(raw):
    text = str(raw or '').strip()
    if not text:
        return None
    cleaned = re.sub(r'[R$\s]', '', text)
    if not cleaned:
        return None
    if ',' in cleaned and '.' in cleaned:
        cleaned = cleaned.replace('.', '').replace(',', '.')
    elif ',' in cleaned:
        cleaned = cleaned.replace(',', '.')
    try:
        val = Decimal(cleaned)
        return max(Decimal('0.00'), val)
    except InvalidOperation:
        return None


def parse_spreadsheet_rows(rows):
    """Converts 2D table rows (from Excel/CSV/clipboard) into proposal item dicts."""
    items = []
    next_order = 1
    header_keywords = {'item', 'largura', 'altura', 'qtd', 'quantidade', 'descrição', 'descricao', 'valor total', 'esquadrias'}

    for raw_row in rows:
        cells = [str(c or '').strip() for c in raw_row]
        while cells and cells[-1] == '':
            cells.pop()
        if not any(cells):
            continue

        joined_lower = ' '.join(c.lower() for c in cells)
        first_lower = cells[0].lower()
        if first_lower in header_keywords or ('largura' in joined_lower and 'altura' in joined_lower):
            continue
        if 'total' in joined_lower and len([c for c in cells if c]) <= 2:
            continue
        if any(c.lower() == 'total' for c in cells[:-1]):
            continue

        parsed = {
            'order': next_order,
            'width': '',
            'height': '',
            'quantity': 1,
            'description': '',
            'total_price': '0,00',
        }

        if len(cells) >= 7:
            # Item | Largura | Altura | Qtd | m² | Descrição | Valor Total
            ord_num = _parse_number_cell(cells[0])
            w = _parse_number_cell(cells[1])
            h = _parse_number_cell(cells[2])
            q = _parse_number_cell(cells[3])
            desc = cells[5]
            price = _parse_number_cell(cells[6])
            if ord_num is not None and ord_num >= 1:
                parsed['order'] = int(ord_num)
            if w is not None:
                parsed['width'] = format_decimal_ptbr(w, 3)
            if h is not None:
                parsed['height'] = format_decimal_ptbr(h, 3)
            if q is not None and q >= 1:
                parsed['quantity'] = int(q)
            parsed['description'] = desc
            if price is not None:
                parsed['total_price'] = format_decimal_ptbr(price, 2)
        elif len(cells) >= 5:
            # Largura | Altura | Qtd | Descrição | Valor Total (ou com Item no início)
            c0 = _parse_number_cell(cells[0])
            c1 = _parse_number_cell(cells[1])
            c2 = _parse_number_cell(cells[2])
            if len(cells) == 6 and c0 is not None and c1 is not None and c2 is not None:
                parsed['order'] = max(1, int(c0))
                parsed['width'] = format_decimal_ptbr(c1, 3)
                parsed['height'] = format_decimal_ptbr(c2, 3)
                q = _parse_number_cell(cells[3])
                if q is not None and q >= 1:
                    parsed['quantity'] = int(q)
                parsed['description'] = cells[4]
                price = _parse_number_cell(cells[5])
                if price is not None:
                    parsed['total_price'] = format_decimal_ptbr(price, 2)
            else:
                if c0 is not None:
                    parsed['width'] = format_decimal_ptbr(c0, 3)
                if c1 is not None:
                    parsed['height'] = format_decimal_ptbr(c1, 3)
                if c2 is not None and c2 >= 1:
                    parsed['quantity'] = int(c2)
                parsed['description'] = cells[3]
                price = _parse_number_cell(cells[4])
                if price is not None:
                    parsed['total_price'] = format_decimal_ptbr(price, 2)
        elif len(cells) == 4:
            # Item | Qtd | Descrição | Valor Total
            ord_num = _parse_number_cell(cells[0])
            q = _parse_number_cell(cells[1])
            if ord_num is not None and ord_num >= 1:
                parsed['order'] = int(ord_num)
            if q is not None and q >= 1:
                parsed['quantity'] = int(q)
            parsed['description'] = cells[2]
            price = _parse_number_cell(cells[3])
            if price is not None:
                parsed['total_price'] = format_decimal_ptbr(price, 2)
        elif len(cells) == 3:
            # Qtd | Descrição | Valor Total  OR  Descrição | Qtd | Valor Total
            q0 = _parse_number_cell(cells[0])
            price = _parse_number_cell(cells[2])
            if q0 is not None and q0 >= 1:
                parsed['quantity'] = int(q0)
                parsed['description'] = cells[1]
            else:
                parsed['description'] = cells[0]
                q1 = _parse_number_cell(cells[1])
                if q1 is not None and q1 >= 1:
                    parsed['quantity'] = int(q1)
            if price is not None:
                parsed['total_price'] = format_decimal_ptbr(price, 2)
        elif len(cells) == 2:
            parsed['description'] = cells[0]
            price = _parse_number_cell(cells[1])
            if price is not None:
                parsed['total_price'] = format_decimal_ptbr(price, 2)
        else:
            parsed['description'] = cells[0]

        if parsed['description'] or parsed['total_price'] != '0,00':
            items.append(parsed)
            next_order += 1

    return items


def _xlsx_col_index(cell_ref):
    letters = ''.join(ch for ch in (cell_ref or '') if ch.isalpha())
    idx = 0
    for ch in letters.upper():
        idx = idx * 26 + (ord(ch) - ord('A') + 1)
    return max(0, idx - 1)


def _read_xlsx_rows(raw_bytes):
    rows = []
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        shared_strings = []
        if 'xl/sharedStrings.xml' in zf.namelist():
            root = ET.fromstring(zf.read('xl/sharedStrings.xml'))
            ns = {'s': root.tag.split('}')[0].strip('{')} if '}' in root.tag else {}
            si_tag = f'{{{ns["s"]}}}si' if ns else 'si'
            t_tag = f'{{{ns["s"]}}}t' if ns else 't'
            for si in root.findall(si_tag):
                parts = [t.text or '' for t in si.iter(t_tag)]
                shared_strings.append(''.join(parts))

        sheet_name = 'xl/worksheets/sheet1.xml'
        if sheet_name not in zf.namelist():
            candidates = sorted(n for n in zf.namelist() if n.startswith('xl/worksheets/sheet') and n.endswith('.xml'))
            if not candidates:
                return rows
            sheet_name = candidates[0]

        sheet_root = ET.fromstring(zf.read(sheet_name))
        ns_uri = sheet_root.tag.split('}')[0].strip('{') if '}' in sheet_root.tag else ''
        qname = lambda tag: f'{{{ns_uri}}}{tag}' if ns_uri else tag

        for row_el in sheet_root.iter(qname('row')):
            row_map = {}
            max_col = -1
            for c_el in row_el.findall(qname('c')):
                col_idx = _xlsx_col_index(c_el.attrib.get('r', ''))
                c_type = c_el.attrib.get('t', '')
                val = ''
                if c_type == 'inlineStr':
                    is_el = c_el.find(qname('is'))
                    if is_el is not None:
                        val = ''.join(t.text or '' for t in is_el.iter(qname('t')))
                else:
                    v_el = c_el.find(qname('v'))
                    if v_el is not None and v_el.text is not None:
                        if c_type == 's':
                            idx = int(v_el.text)
                            val = shared_strings[idx] if 0 <= idx < len(shared_strings) else ''
                        else:
                            val = v_el.text
                row_map[col_idx] = val
                if col_idx > max_col:
                    max_col = col_idx
            if max_col >= 0:
                rows.append([row_map.get(i, '') for i in range(max_col + 1)])
    return rows


def parse_spreadsheet_text(raw_text):
    text = (raw_text or '').strip()
    if not text:
        return []
    first_line = text.splitlines()[0]
    if '\t' in first_line:
        delimiter = '\t'
    elif ';' in first_line:
        delimiter = ';'
    else:
        delimiter = ','
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return parse_spreadsheet_rows(list(reader))


def parse_spreadsheet_file(uploaded_file):
    name = (getattr(uploaded_file, 'name', '') or '').lower()
    raw_bytes = uploaded_file.read()
    if name.endswith('.xlsx'):
        return parse_spreadsheet_rows(_read_xlsx_rows(raw_bytes))
    for enc in ('utf-8-sig', 'utf-8', 'latin-1'):
        try:
            text = raw_bytes.decode(enc)
            return parse_spreadsheet_text(text)
        except UnicodeDecodeError:
            continue
    return []


def format_decimal_ptbr(value, places=2):
    if value is None:
        return ''
    dec = Decimal(str(value))
    formatted = f'{dec:,.{places}f}'
    return formatted.replace(',', 'X').replace('.', ',').replace('X', '.')


def format_brl(value):
    if value is None:
        value = Decimal('0.00')
    return f'R$ {format_decimal_ptbr(value, 2)}'


def format_date_ptbr(date_obj):
    if not date_obj:
        return ''
    month_name = MONTHS_PT.get(date_obj.month, '')
    return f'{date_obj.day} de {month_name} de {date_obj.year}'


def add_business_days(start_date, business_days):
    """Adds business days (Mon-Fri) to start_date."""
    if not start_date:
        return None
    days_left = max(0, int(business_days or 0))
    current = start_date
    while days_left > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            days_left -= 1
    return current


def format_material_deadline_text(proposal):
    return f'{proposal.material_deadline_days} dias úteis após o aceite.'


def format_installation_deadline_text(proposal):
    return (
        f'{proposal.installation_deadline_days} dias úteis após recebimento de material, '
        'de acordo com o cronograma da obra e vãos prontos.'
    )


def format_entry_payment_plain(proposal):
    pct_val = proposal.entry_percent or Decimal('0')
    installments = max(1, int(proposal.installments_count or 1))
    if pct_val <= 0:
        inst = format_brl(proposal.installment_value)
        vez_word = 'vez' if installments == 1 else 'vezes'
        return f'2.1 Pagamento parcelado em {installments} {vez_word} no valor de {inst}.'

    pct = format_decimal_ptbr(pct_val, 0)
    entry = format_brl(proposal.entry_value)
    rem = format_brl(proposal.remaining_value)
    is_half = pct_val == Decimal('50')
    if installments > 1:
        inst = format_brl(proposal.installment_value)
        if is_half:
            return (
                f'2.1 Entrada de {pct}% no ato do aceite no valor de {entry} '
                f'e restante dividido em {installments}x de {inst}.'
            )
        return (
            f'2.1 Entrada de {pct}% no ato do aceite no valor de {entry} '
            f'e restante ({rem}) dividido em {installments}x de {inst}.'
        )
    if is_half:
        return f'2.1 Entrada de {pct}% no ato do aceite no valor de {entry} e restante na entrega.'
    return f'2.1 Entrada de {pct}% no ato do aceite no valor de {entry} e restante ({rem}) na entrega.'


def format_entry_payment_html(proposal):
    pct_val = proposal.entry_percent or Decimal('0')
    installments = max(1, int(proposal.installments_count or 1))
    if pct_val <= 0:
        inst = f'<b>{format_brl(proposal.installment_value)}</b>'
        vez_word = 'vez' if installments == 1 else 'vezes'
        return f'2.1 Pagamento parcelado em <b>{installments}</b> {vez_word} no valor de {inst}.'

    pct = f'<b>{format_decimal_ptbr(pct_val, 0)}%</b>'
    entry = f'<b>{format_brl(proposal.entry_value)}</b>'
    rem = f'<b>{format_brl(proposal.remaining_value)}</b>'
    is_half = pct_val == Decimal('50')
    if installments > 1:
        inst = f'<b>{format_brl(proposal.installment_value)}</b>'
        if is_half:
            return (
                f'2.1 Entrada de {pct} no ato do aceite no valor de {entry} '
                f'e restante dividido em <b>{installments}x</b> de {inst}.'
            )
        return (
            f'2.1 Entrada de {pct} no ato do aceite no valor de {entry} '
            f'e restante ({rem}) dividido em <b>{installments}x</b> de {inst}.'
        )
    if is_half:
        return f'2.1 Entrada de {pct} no ato do aceite no valor de {entry} e restante na entrega.'
    return f'2.1 Entrada de {pct} no ato do aceite no valor de {entry} e restante ({rem}) na entrega.'


def format_simplified_payment_lines(proposal, html=False, has_variations=False):
    """Returns simplified (installment_line, cash_line), showing values when there are no variations."""
    pct_val = proposal.entry_percent if proposal.entry_percent is not None else Decimal('50')
    installments = max(1, int(proposal.installments_count or 1))
    disc_val = proposal.cash_discount_percent if proposal.cash_discount_percent is not None else Decimal('5')

    pct_txt = format_decimal_ptbr(pct_val, 0)
    disc_txt = format_decimal_ptbr(disc_val, 0)
    bold = (lambda s: f'<b>{s}</b>') if html else (lambda s: str(s))

    if has_variations:
        if pct_val <= 0:
            vez_word = 'vez' if installments == 1 else 'vezes'
            installment_line = f'- Pagamento parcelado em {bold(installments)} {vez_word}.'
        elif installments > 1:
            installment_line = f'- Entrada de {bold(pct_txt + "%")} e restante em {bold(installments)} parcelas.'
        else:
            installment_line = f'- Entrada de {bold(pct_txt + "%")} e restante na entrega.'

        if disc_val > 0:
            cash_line = f'- Pagamento à vista no ato do aceite com {bold(disc_txt + "%")} de desconto.'
        else:
            cash_line = ''
        return installment_line, cash_line

    entry_str = format_brl(proposal.entry_value)
    rem_str = format_brl(proposal.remaining_value)
    inst_str = format_brl(proposal.installment_value)
    cash_str = format_brl(proposal.cash_value)

    if pct_val <= 0:
        vez_word = 'vez' if installments == 1 else 'vezes'
        installment_line = f'- Pagamento parcelado em {bold(installments)} {vez_word} de {bold(inst_str)}.'
    elif installments > 1:
        installment_line = (
            f'- Entrada de {bold(pct_txt + "%")} ({bold(entry_str)}) '
            f'e restante em {bold(installments)} parcelas de {bold(inst_str)}.'
        )
    elif pct_val == Decimal('50'):
        installment_line = f'- Entrada de {bold(pct_txt + "%")} ({bold(entry_str)}) e restante na entrega.'
    else:
        installment_line = (
            f'- Entrada de {bold(pct_txt + "%")} ({bold(entry_str)}) '
            f'e restante ({bold(rem_str)}) na entrega.'
        )

    if disc_val > 0:
        cash_line = f'- Pagamento à vista no ato do aceite com {bold(disc_txt + "%")} de desconto: {bold(cash_str)}.'
    else:
        cash_line = ''

    return installment_line, cash_line


def build_proposal_download_header(proposal, extension, doc_label='Proposta'):
    """Builds RFC 5987 Content-Disposition header with company or first recipient name + title + reference."""
    comp_name = (getattr(proposal, 'responsible_company_name', '') or '').strip()
    if comp_name:
        target_name = comp_name
    else:
        recipients = list(proposal.recipients.all())
        first_rec = next((r.name.strip() for r in recipients if (r.name or '').strip()), '')
        if first_rec:
            target_name = first_rec
        elif proposal.client_id and (proposal.client.name or '').strip():
            target_name = proposal.client.name.strip()
        else:
            target_name = ''

    head = f'{doc_label} {target_name}'.strip() if target_name else doc_label
    parts = [head]
    title = (proposal.title or '').strip()
    ref = (proposal.reference_code or '').strip()
    if title:
        parts.append(title)
    if ref:
        parts.append(ref)

    raw_stem = ' - '.join(parts)
    safe_stem = re.sub(r'[\\/:*?"<>|\r\n]+', ' ', raw_stem)
    safe_stem = re.sub(r'\s+', ' ', safe_stem).strip(' .') or doc_label
    ext_clean = extension.lstrip('.')
    full_name = f'{safe_stem}.{ext_clean}'

    ascii_name = unicodedata.normalize('NFKD', full_name).encode('ascii', 'ignore').decode('ascii')
    ascii_name = ascii_name.replace('"', '').strip() or f'documento.{ext_clean}'
    utf8_name = quote(full_name)
    return f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{utf8_name}'


def build_variable_context(proposal, company):
    """Builds the dictionary of built-in proposal variables."""
    return {
        'cliente_nome': proposal.client.name if proposal.client_id else '',
        'empresa_nome': company.company_name if company else '',
        'referencia': proposal.reference_code or '',
        'valor_total': format_brl(proposal.total_value),
        'valor_entrada': format_brl(proposal.entry_value),
        'valor_avista': format_brl(proposal.cash_value),
        'validade_dias': str(proposal.validity_days),
        'cidade': proposal.city or '',
        'data_extenso': format_date_ptbr(proposal.issue_date),
        'modalidade_servico': 'fornecimento e instalação',
    }


_VAR_PATTERN = re.compile(r'\{\{\s*([a-zA-Z0-9_]+)\s*\}\}')


def render_proposal_text(text, proposal, company):
    """Replaces {{variable}} placeholders with values from proposal & company."""
    if not text:
        return ''
    ctx = build_variable_context(proposal, company)

    def _replace(match):
        key = match.group(1)
        return ctx.get(key, match.group(0))

    return _VAR_PATTERN.sub(_replace, text)


def _split_lines(text):
    return [line.rstrip() for line in (text or '').splitlines() if line.strip()]


def format_recipient_line(prefix, name, phone='', email=''):
    """Formats a proposal recipient line with optional prefix, phone, and email."""
    prefix_clean = (prefix or '').strip()
    name_clean = (name or '').strip()
    lead = f'{prefix_clean} {name_clean}'.strip() if prefix_clean else name_clean
    contacts = []
    phone_clean = (phone or '').strip()
    email_clean = (email or '').strip()
    if phone_clean:
        contacts.append(f'TEL.: {phone_clean}')
    if email_clean:
        contacts.append(f'E-MAIL: {email_clean}')
    if contacts:
        return f'{lead} - {" | ".join(contacts)}'
    return lead


def get_proposal_recipient_lines(proposal):
    """Returns formatted recipient lines for a proposal, falling back to legacy client."""
    recipients = list(proposal.recipients.all())
    lines = [
        format_recipient_line(r.prefix, r.name, r.phone, r.email)
        for r in recipients
        if (r.name or '').strip()
    ]
    if lines:
        return lines
    if proposal.client_id and (proposal.client.name or '').strip():
        return [format_recipient_line('AT.', proposal.client.name)]
    return []


def get_proposal_header_lines(proposal):
    """Returns ordered header lines: optional company, optional work/obra, recipients, address, city/state."""
    lines = []
    comp_name = (getattr(proposal, 'responsible_company_name', '') or '').strip()
    comp_cnpj = (getattr(proposal, 'responsible_company_cnpj', '') or '').strip()
    if comp_name and comp_cnpj:
        lines.append(f'{comp_name} - CNPJ: {comp_cnpj}')
    elif comp_name:
        lines.append(comp_name)
    elif comp_cnpj:
        lines.append(f'CNPJ: {comp_cnpj}')

    client = proposal.client if proposal.client_id else None
    if client:
        obra = (client.building_or_reference or '').strip()
        if obra:
            if obra.lower().startswith('obra:'):
                lines.append(obra)
            else:
                lines.append(f'OBRA: {obra}')

    lines.extend(get_proposal_recipient_lines(proposal))

    condo = (getattr(proposal, 'condominium_name', '') or '').strip()
    apt = (getattr(proposal, 'apartment_number', '') or '').strip()
    loc_parts = []
    if condo:
        loc_parts.append(condo)
    if apt:
        if re.match(r'^ap(t|to|artamento)?\.?\b', apt, re.IGNORECASE):
            loc_parts.append(apt)
        else:
            loc_parts.append(f'APT. {apt}')
    if loc_parts:
        lines.append(' - '.join(loc_parts))

    if client:
        address = (client.address or '').strip()
        if address:
            lines.append(f'END.: {address}')
        city_state = (client.full_city_state or '').strip()
        if city_state:
            lines.append(city_state)
    return lines


def get_proposal_tables(proposal):
    """Returns list of table dicts with title, role, has_dimensions_columns, items, and subtotal."""
    db_tables = list(proposal.tables.prefetch_related('items').all())
    if db_tables:
        result = []
        for tbl in db_tables:
            items = list(tbl.items.all())
            subtotal = sum((item.total_price for item in items), Decimal('0.00'))
            result.append({
                'title': tbl.title or proposal.table_title or 'Esquadrias',
                'role': tbl.role or 'main',
                'has_dimensions_columns': tbl.has_dimensions_columns,
                'items': items,
                'subtotal': subtotal,
            })
        orphan_items = [item for item in proposal.items.all() if item.table_id is None]
        if orphan_items:
            result[0]['items'].extend(orphan_items)
            result[0]['subtotal'] += sum((item.total_price for item in orphan_items), Decimal('0.00'))
        return result
    items = list(proposal.items.all())
    return [{
        'title': proposal.table_title or 'Esquadrias',
        'role': 'main',
        'has_dimensions_columns': proposal.has_dimensions_columns,
        'items': items,
        'subtotal': sum((item.total_price for item in items), Decimal('0.00')),
    }]


def format_scenario_entry_payment(proposal, sc, html=False):
    pct_val = proposal.entry_percent if proposal.entry_percent is not None else Decimal('50')
    installments = max(1, int(proposal.installments_count or 1))
    head = sc['heading_html'] if html else sc['heading_plain']
    is_half = pct_val == Decimal('50')

    if pct_val <= 0:
        inst = f'<b>{sc["formatted_installment"]}</b>' if html else sc['formatted_installment']
        vez_word = 'vez' if installments == 1 else 'vezes'
        inst_count = f'<b>{installments}</b>' if html else str(installments)
        return f'{head} Pagamento parcelado em {inst_count} {vez_word} no valor de {inst}.'

    pct_txt = format_decimal_ptbr(pct_val, 0)
    pct = f'<b>{pct_txt}%</b>' if html else f'{pct_txt}%'
    entry = f'<b>{sc["formatted_entry"]}</b>' if html else sc['formatted_entry']
    rem = f'<b>{sc["formatted_remaining"]}</b>' if html else sc['formatted_remaining']
    if installments > 1:
        inst = f'<b>{sc["formatted_installment"]}</b>' if html else sc['formatted_installment']
        inst_txt = f'<b>{installments}x</b>' if html else f'{installments}x'
        if is_half:
            return f'{head} Entrada de {pct} no ato do aceite no valor de {entry} e restante dividido em {inst_txt} de {inst}.'
        return f'{head} Entrada de {pct} no ato do aceite no valor de {entry} e restante ({rem}) dividido em {inst_txt} de {inst}.'
    if is_half:
        return f'{head} Entrada de {pct} no ato do aceite no valor de {entry} e restante na entrega.'
    return f'{head} Entrada de {pct} no ato do aceite no valor de {entry} e restante ({rem}) na entrega.'


def get_proposal_option_scenarios(proposal, ignore_manual=False):
    """Returns combined scenarios (main tables + each option table) when option tables exist."""
    if not ignore_manual and proposal.custom_cash_value is not None:
        return []
    tables = get_proposal_tables(proposal)
    main_tables = [t for t in tables if t.get('role') != 'option']
    option_tables = [t for t in tables if t.get('role') == 'option']
    if not option_tables:
        return []

    base_total = sum((t['subtotal'] for t in main_tables), Decimal('0.00'))
    base_label = ' + '.join(t['title'] for t in main_tables)
    entry_pct = proposal.entry_percent if proposal.entry_percent is not None else Decimal('50')
    installments = max(1, int(proposal.installments_count or 1))
    cash_disc = proposal.cash_discount_percent if proposal.cash_discount_percent is not None else Decimal('5')
    cash_factor = Decimal('1') - (cash_disc / Decimal('100'))

    scenarios = []
    for idx, opt in enumerate(option_tables, start=1):
        total = base_total + opt['subtotal']
        label = f'{base_label} + {opt["title"]}' if base_label else opt['title']
        opt_upper = opt['title'].upper()
        base_upper = base_label.upper()
        if base_upper:
            heading_html = (
                f'<u><b>OPÇÃO {idx}</b> - {xml_escape(base_upper)} + <b>{xml_escape(opt_upper)}</b>:</u>'
            )
        else:
            heading_html = f'<u><b>OPÇÃO {idx}</b> - <b>{xml_escape(opt_upper)}</b>:</u>'
        heading_plain = f'OPÇÃO {idx} - {label.upper()}:'

        entry_value = (total * (entry_pct / Decimal('100'))).quantize(Decimal('0.01'))
        remaining_value = max(Decimal('0.00'), (total - entry_value).quantize(Decimal('0.01')))
        installment_value = (remaining_value / Decimal(installments)).quantize(Decimal('0.01'))
        cash_value = max(Decimal('0.00'), (total * cash_factor).quantize(Decimal('0.01')))
        sc = {
            'index': idx,
            'label': label,
            'base_label': base_label,
            'option_title': opt['title'],
            'heading_html': heading_html,
            'heading_plain': heading_plain,
            'total': total,
            'total_raw': f'{total:.2f}',
            'entry_value': entry_value,
            'remaining_value': remaining_value,
            'installment_value': installment_value,
            'cash_value': cash_value,
            'formatted_total': format_brl(total),
            'formatted_entry': format_brl(entry_value),
            'formatted_remaining': format_brl(remaining_value),
            'formatted_installment': format_brl(installment_value),
            'formatted_cash': format_brl(cash_value),
        }
        sc['entry_payment_plain'] = format_scenario_entry_payment(proposal, sc, html=False)
        sc['entry_payment_html'] = format_scenario_entry_payment(proposal, sc, html=True)
        scenarios.append(sc)
    return scenarios


def _load_logo_png_bytes(company):
    """Loads company logo (PNG/JPG/WebP/RGBA) and converts to clean RGB PNG BytesIO."""
    if not company or not company.logo:
        return None
    try:
        from PIL import Image as PILImage
        path = company.logo.path
        if not os.path.exists(path):
            return None
        with PILImage.open(path) as img:
            if img.mode in ('RGBA', 'LA') or (img.mode == 'P' and 'transparency' in img.info):
                rgba = img.convert('RGBA')
                bg = PILImage.new('RGB', rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[3])
                out_img = bg
            else:
                out_img = img.convert('RGB')
            buf = io.BytesIO()
            out_img.save(buf, format='PNG')
            buf.seek(0)
            return buf
    except Exception:
        return None


def _wrap_text(text, max_chars=92):
    lines = []
    for raw_line in (text or '').splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            lines.append('')
            continue
        words = raw_line.split()
        current = []
        length = 0
        for word in words:
            if current and length + 1 + len(word) > max_chars:
                lines.append(' '.join(current))
                current = [word]
                length = len(word)
            else:
                current.append(word)
                length += (1 if length else 0) + len(word)
        if current:
            lines.append(' '.join(current))
    return lines


def _pdf_escape(text):
    latin = (text or '').encode('latin-1', 'replace').decode('latin-1')
    return latin.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')


def _generate_pure_pdf_bytes(proposal, company):
    """Zero-dependency fallback PDF generator producing valid A4 PDF bytes."""
    pages = []
    current_ops = []
    y = 800

    def new_page():
        nonlocal current_ops, y
        if current_ops:
            pages.append('\n'.join(current_ops))
        current_ops = []
        y = 800
        draw_line(f'Ref.: Proposta Técnica/Comercial. nº {proposal.reference_code}', bold=True, size=12.5)
        y -= 6

    def ensure_space(needed=18):
        if y - needed < 50:
            new_page()

    def draw_line(text, bold=False, size=10, x=48, step=14):
        nonlocal y
        ensure_space(step)
        font = '/F2' if bold else '/F1'
        current_ops.append(f'BT {font} {size} Tf 1 0 0 1 {x} {y} Tm ({_pdf_escape(text)}) Tj ET')
        y -= step

    def draw_wrapped(text, bold=False, size=10, x=48, max_chars=92):
        for line in _wrap_text(text, max_chars=max_chars):
            if not line:
                draw_line('', size=size, step=8)
            else:
                draw_line(line, bold=bold, size=size, x=x, step=14)

    new_page()

    draw_line(f'Empresa: {company.company_name}', bold=True, size=11)
    for line in get_proposal_header_lines(proposal):
        draw_line(line.upper(), bold=True, size=10)
    y -= 6
    draw_line(f'{proposal.city}, {format_date_ptbr(proposal.issue_date)}.', size=10)
    y -= 6

    draw_line(proposal.title.upper(), bold=True, size=11)
    y -= 4

    intro = render_proposal_text(proposal.intro_text, proposal, company)
    if intro:
        draw_wrapped(intro)
        y -= 4

    norms = render_proposal_text(proposal.regulatory_norms, proposal, company)
    if norms:
        draw_line('NORMAS REGULAMENTADORAS EXIGIDAS:', bold=True, size=10)
        draw_wrapped(norms)
        y -= 4

    comp = render_proposal_text(proposal.technical_composition, proposal, company)
    if comp:
        draw_line('COMPOSIÇÃO/ESPECIFICAÇÕES TÉCNICAS:', bold=True, size=10)
        draw_wrapped(comp)
        y -= 4

    scenarios = get_proposal_option_scenarios(proposal)
    inst_plain, cash_plain = format_simplified_payment_lines(proposal, html=False, has_variations=bool(scenarios))
    draw_line('CONDIÇÃO DE PAGAMENTO', bold=True, size=10)
    if scenarios:
        draw_line('1. VALOR DA PROPOSTA:', bold=True, size=10)
        for sc in scenarios:
            draw_line(f'- {sc["heading_plain"]} {sc["formatted_total"]}.', bold=True, size=9.5, x=60)
    else:
        draw_line(f'1. VALOR DA PROPOSTA: {format_brl(proposal.total_value)}.', bold=True, size=10)
    draw_line('2. FORMA DE PAGAMENTO:', size=10)
    draw_line(inst_plain, x=60)
    if cash_plain:
        draw_line(cash_plain, x=60)
    draw_line(f'3. PRAZO PARA RECEBIMENTO DE MATERIAL: {format_material_deadline_text(proposal)}')
    draw_line(f'4. PRAZO DE INSTALAÇÃO/ENTREGA: {format_installation_deadline_text(proposal)}')
    draw_line(f'5. VALIDADE DA PROPOSTA: {proposal.validity_days} dias.')
    y -= 4

    notes = render_proposal_text(proposal.important_notes, proposal, company)
    if notes:
        draw_line('INFORMAÇÕES IMPORTANTES:', bold=True, size=10)
        draw_wrapped(notes, size=9.5)
        y -= 6

    observations = render_proposal_text(proposal.observations, proposal, company)
    if observations:
        draw_line('OBSERVAÇÕES:', bold=True, size=10)
        draw_wrapped(observations.upper(), bold=True, size=9.5)
        y -= 6

    new_page()
    tables = get_proposal_tables(proposal)
    multi = len(tables) > 1
    for tbl_idx, tbl_data in enumerate(tables):
        if tbl_idx > 0:
            y -= 8
        draw_line(tbl_data['title'].upper(), bold=True, size=11)
        for item in tbl_data['items']:
            if tbl_data['has_dimensions_columns']:
                dims = (
                    f'Larg: {format_decimal_ptbr(item.width, 3)} | '
                    f'Alt: {format_decimal_ptbr(item.height, 3)} | '
                    f'Qtd: {item.quantity} | m²: {format_decimal_ptbr(item.area_m2, 2)}'
                )
                draw_line(f'Item {item.order} ({dims}) - {format_brl(item.total_price)}', bold=True, size=9)
            else:
                draw_line(f'Item {item.order} (Qtd: {item.quantity}) - {format_brl(item.total_price)}', bold=True, size=9)
            draw_wrapped(item.description, size=9, x=60, max_chars=86)
            y -= 2
        label = 'SUBTOTAL' if multi else 'TOTAL'
        draw_line(f'{label}: {format_brl(tbl_data["subtotal"])}', bold=True, size=10.5 if multi else 11)
        if not multi and proposal.custom_cash_value is not None:
            draw_line(f'TOTAL COM DESCONTO: {format_brl(proposal.custom_cash_value)}', bold=True, size=11)

    if scenarios:
        y -= 6
        draw_line('RESUMO DAS OPÇÕES DA PROPOSTA:', bold=True, size=11)
        for sc in scenarios:
            draw_line(f'Opção {sc["index"]} ({sc["label"]}): {sc["formatted_total"]}', bold=True, size=10.5)
    elif multi:
        y -= 4
        if proposal.custom_cash_value is not None:
            draw_line(f'TOTAL GERAL: {format_brl(proposal.tables_total_value)}', bold=True, size=11)
            draw_line(f'TOTAL COM DESCONTO: {format_brl(proposal.custom_cash_value)}', bold=True, size=11)
        else:
            draw_line(f'TOTAL GERAL: {format_brl(proposal.total_value)}', bold=True, size=11)
    y -= 20
    ensure_space(30)
    draw_line('_______________________________                    _______________________________', size=10)
    draw_line(f'            CLIENTE                                            {company.signature_label}', bold=True, size=10)

    if current_ops:
        pages.append('\n'.join(current_ops))

    objects = []
    # 1: Catalog, 2: Pages, 3: Helvetica, 4: Helvetica-Bold
    objects.append('1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj')
    page_ids = []
    next_id = 5
    page_objs = []
    for content in pages:
        content_bytes = content.encode('latin-1', 'replace')
        page_id = next_id
        content_id = next_id + 1
        next_id += 2
        page_ids.append(f'{page_id} 0 R')
        page_objs.append(
            f'{page_id} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] '
            f'/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >> endobj'
        )
        page_objs.append(
            f'{content_id} 0 obj << /Length {len(content_bytes)} >> stream\n{content}\nendstream endobj'
        )

    objects.append(f'2 0 obj << /Type /Pages /Kids [{" ".join(page_ids)}] /Count {len(page_ids)} >> endobj')
    objects.append('3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >> endobj')
    objects.append('4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >> endobj')
    objects.extend(page_objs)

    buf = io.BytesIO()
    buf.write(b'%PDF-1.4\n')
    offsets = []
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj.encode('latin-1', 'replace') + b'\n')
    xref_pos = buf.tell()
    buf.write(f'xref\n0 {len(objects) + 1}\n'.encode('ascii'))
    buf.write(b'0000000000 65535 f \n')
    for off in offsets:
        buf.write(f'{off:010d} 00000 n \n'.encode('ascii'))
    buf.write(
        f'trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF'.encode('ascii')
    )
    return buf.getvalue()


def _register_pdf_fonts():
    """Registers Calibri (matching print.css) when available, falling back to Helvetica."""
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.pdfmetrics import registerFontFamily
        from reportlab.pdfbase.ttfonts import TTFont

        if 'Calibri' in pdfmetrics.getRegisteredFontNames():
            return 'Calibri', 'Calibri-Bold'

        fonts_dir = r'C:\Windows\Fonts'
        regular_path = os.path.join(fonts_dir, 'calibri.ttf')
        bold_path = os.path.join(fonts_dir, 'calibrib.ttf')
        if os.path.exists(regular_path) and os.path.exists(bold_path):
            pdfmetrics.registerFont(TTFont('Calibri', regular_path))
            pdfmetrics.registerFont(TTFont('Calibri-Bold', bold_path))
            italic_path = os.path.join(fonts_dir, 'calibrii.ttf')
            bold_italic_path = os.path.join(fonts_dir, 'calibriz.ttf')
            kwargs = {'normal': 'Calibri', 'bold': 'Calibri-Bold'}
            if os.path.exists(italic_path):
                pdfmetrics.registerFont(TTFont('Calibri-Italic', italic_path))
                kwargs['italic'] = 'Calibri-Italic'
            if os.path.exists(bold_italic_path):
                pdfmetrics.registerFont(TTFont('Calibri-BoldItalic', bold_italic_path))
                kwargs['boldItalic'] = 'Calibri-BoldItalic'
            registerFontFamily('Calibri', **kwargs)
            return 'Calibri', 'Calibri-Bold'
    except Exception:
        pass
    return 'Helvetica', 'Helvetica-Bold'


def generate_proposal_pdf(proposal, company):
    """Generates an A4 PDF matching the EBBEL technical/commercial proposal layout."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_RIGHT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.pdfgen import canvas as rl_canvas
        from reportlab.platypus import (
            Image as RLImage,
            KeepInFrame,
            PageBreak,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )
    except ImportError:
        return _generate_pure_pdf_bytes(proposal, company)

    font_regular, font_bold = _register_pdf_fonts()
    ref_header_text = f'Ref.: Proposta Técnica/Comercial. nº {proposal.reference_code}'

    class _NumberedCanvas(rl_canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_page_states = []

        def showPage(self):
            self._saved_page_states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            num_pages = len(self._saved_page_states)
            for state in self._saved_page_states:
                self.__dict__.update(state)
                self._draw_page_header(num_pages)
                super().showPage()
            super().save()

        def _draw_page_header(self, page_count):
            page_w, page_h = A4
            y_pos = page_h - 11.5 * mm
            self.saveState()
            self.setFillColor(colors.HexColor('#111111'))
            self.setFont(font_bold, 11.5)
            self.drawString(10 * mm, y_pos, ref_header_text)
            text_w = self.stringWidth(ref_header_text, font_bold, 11.5)
            self.setLineWidth(0.75)
            self.line(10 * mm, y_pos - 1.6, 10 * mm + text_w, y_pos - 1.6)

            page_label = f'{self._pageNumber}-{page_count}'
            self.setFillColor(colors.HexColor('#334155'))
            self.setFont(font_bold, 9.5)
            self.drawRightString(page_w - 10 * mm, y_pos, page_label)
            self.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=16.5 * mm,
        bottomMargin=11 * mm,
        title=f'Proposta {proposal.reference_code}',
    )

    styles = getSampleStyleSheet()
    normal = ParagraphStyle(
        'PrumoNormal',
        parent=styles['Normal'],
        fontName=font_regular,
        fontSize=10,
        leading=13.8,
        textColor=colors.HexColor('#111111'),
    )
    justify_style = ParagraphStyle(
        'PrumoJustify',
        parent=normal,
        alignment=TA_JUSTIFY,
        spaceAfter=4,
    )
    intro_style = ParagraphStyle(
        'PrumoIntro',
        parent=justify_style,
        firstLineIndent=12.5 * mm,
    )
    notes_style = ParagraphStyle(
        'PrumoNotes',
        parent=normal,
        fontSize=9.5,
        leading=10.2,
        alignment=TA_JUSTIFY,
        spaceBefore=0,
        spaceAfter=1,
    )
    norm_bullet_style = ParagraphStyle(
        'PrumoNormBullet',
        parent=normal,
        leftIndent=10,
        bulletIndent=0,
        spaceAfter=2.5,
    )
    bold_style = ParagraphStyle(
        'PrumoBold',
        parent=normal,
        fontName=font_bold,
    )
    right_bold_style = ParagraphStyle(
        'PrumoRightBold',
        parent=bold_style,
        fontSize=9.2,
        alignment=TA_RIGHT,
    )
    center_bold_style = ParagraphStyle(
        'PrumoCenterBold',
        parent=bold_style,
        alignment=TA_CENTER,
    )
    center_banner_style = ParagraphStyle(
        'PrumoCenterBanner',
        parent=center_bold_style,
        fontSize=10.5,
        textColor=colors.HexColor('#1e3a8a'),
    )
    table_desc_style = ParagraphStyle(
        'PrumoTableDesc',
        parent=normal,
        fontName=font_regular,
        fontSize=9.2,
        leading=11.6,
    )
    table_opt_label_style = ParagraphStyle(
        'PrumoTableOptLabel',
        parent=table_desc_style,
    )
    payment_style = ParagraphStyle(
        'PrumoPayment',
        parent=normal,
        leading=13.8,
        spaceBefore=2,
        spaceAfter=3,
    )
    payment_sub_style = ParagraphStyle(
        'PrumoPaymentSub',
        parent=normal,
        leftIndent=14,
        leading=13.8,
        spaceBefore=0.5,
        spaceAfter=3,
    )
    heading_style = ParagraphStyle(
        'PrumoHeading',
        parent=normal,
        fontName=font_bold,
        fontSize=10,
        spaceBefore=7,
        spaceAfter=3,
    )
    ref_style = ParagraphStyle(
        'PrumoRef',
        parent=normal,
        fontName=font_bold,
        fontSize=11,
        textColor=colors.HexColor('#1e3a8a'),
        spaceAfter=6,
    )

    def safe_p(txt, style=normal):
        return Paragraph(xml_escape(txt).replace('\n', '<br/>'), style)

    story = []
    scope_story = []

    client_lines = [f'<b>{xml_escape(line.upper())}</b>' for line in get_proposal_header_lines(proposal)]
    client_block = Paragraph('<br/>'.join(client_lines), normal)

    logo_cell = Paragraph(f'<b>{xml_escape(company.company_name)}</b>', ref_style)
    logo_buf = _load_logo_png_bytes(company)
    if logo_buf is not None:
        try:
            logo_cell = RLImage(logo_buf, width=28 * mm, height=22 * mm, kind='proportional')
        except Exception:
            pass

    header_table = Table([[logo_cell, client_block]], colWidths=[34 * mm, 156 * mm])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
    ]))
    scope_story.append(header_table)
    scope_story.append(Spacer(1, 7))

    scope_story.append(safe_p(f'{proposal.city}, {format_date_ptbr(proposal.issue_date)}.'))
    scope_story.append(Spacer(1, 6))
    scope_story.append(Paragraph(f'<u><b>{xml_escape(proposal.title.upper())}</b></u>', heading_style))
    scope_story.append(Spacer(1, 3))

    intro = render_proposal_text(proposal.intro_text, proposal, company)
    if intro:
        scope_story.append(safe_p(intro, intro_style))
        scope_story.append(Spacer(1, 5))

    norms = render_proposal_text(proposal.regulatory_norms, proposal, company)
    if norms:
        scope_story.append(Paragraph('<u>NORMAS REGULAMENTADORAS EXIGIDAS:</u>', heading_style))
        for line in _split_lines(norms):
            clean = line.lstrip('-• ').strip()
            scope_story.append(Paragraph(xml_escape(clean), norm_bullet_style, bulletText='-'))
        scope_story.append(Spacer(1, 5))

    comp = render_proposal_text(proposal.technical_composition, proposal, company)
    if comp:
        scope_story.append(Paragraph('<u>COMPOSIÇÃO/ESPECIFICAÇÕES TÉCNICAS:</u>', heading_style))
        for line in _split_lines(comp):
            scope_story.append(safe_p(line, justify_style))
        scope_story.append(Spacer(1, 5))

    scenarios = get_proposal_option_scenarios(proposal)
    inst_html, cash_html = format_simplified_payment_lines(proposal, html=True, has_variations=bool(scenarios))
    scope_story.append(Paragraph('<u><b>CONDIÇÃO DE PAGAMENTO</b></u>', heading_style))
    if scenarios:
        scope_story.append(Paragraph('1. <u>VALOR DA PROPOSTA:</u>', payment_style))
        for sc in scenarios:
            scope_story.append(
                Paragraph(
                    f'- {sc["heading_html"]} <b>{xml_escape(sc["formatted_total"])}</b>.',
                    payment_sub_style,
                )
            )
        scope_story.append(Spacer(1, 0.5))
    else:
        scope_story.append(Paragraph(f'1. <u>VALOR DA PROPOSTA:</u> <b>{format_brl(proposal.total_value)}</b>.', payment_style))
    scope_story.append(Paragraph('2. <u>FORMA DE PAGAMENTO:</u>', payment_style))
    scope_story.append(Paragraph(inst_html, payment_sub_style))
    if cash_html:
        scope_story.append(Paragraph(cash_html, payment_sub_style))
    scope_story.append(Paragraph(f'3. <u>PRAZO PARA RECEBIMENTO DE MATERIAL:</u> {xml_escape(format_material_deadline_text(proposal))}', payment_style))
    scope_story.append(Spacer(1, 0.5))
    scope_story.append(Paragraph(f'4. <u>PRAZO DE INSTALAÇÃO DAS ESQUADRIAS:</u> {xml_escape(format_installation_deadline_text(proposal))}', payment_style))
    scope_story.append(Spacer(1, 0.5))
    scope_story.append(Paragraph(f'5. <u>VALIDADE DA PROPOSTA:</u> {proposal.validity_days} dias.', payment_style))
    scope_story.append(Spacer(1, 6))

    notes = render_proposal_text(proposal.important_notes, proposal, company)
    if notes:
        scope_story.append(Paragraph('<u><b>INFORMAÇÕES IMPORTANTES:</b></u>', heading_style))
        for line in _split_lines(notes):
            scope_story.append(safe_p(line, notes_style))

    observations = render_proposal_text(proposal.observations, proposal, company)
    if observations:
        obs_style = ParagraphStyle(
            'PrumoObservations',
            parent=normal,
            fontName=font_bold,
            fontSize=9.5,
            leading=11.8,
            alignment=TA_JUSTIFY,
            spaceBefore=0,
            spaceAfter=2,
        )
        scope_story.append(Paragraph('<u><b>OBSERVAÇÕES:</b></u>', heading_style))
        for line in _split_lines(observations):
            scope_story.append(safe_p(line.upper(), obs_style))

    story.append(KeepInFrame(doc.width, doc.height, scope_story, mode='shrink', hAlign='LEFT', vAlign='TOP'))
    story.append(PageBreak())

    tables = get_proposal_tables(proposal)
    multi = len(tables) > 1
    has_manual = proposal.custom_cash_value is not None
    has_discount_row = (not multi) and has_manual
    total_label = 'Subtotal' if multi else 'Total'
    for tbl_idx, tbl_data in enumerate(tables):
        if tbl_idx > 0:
            story.append(Spacer(1, 9))
        items = tbl_data['items']
        item_end_row = -3 if has_discount_row else -2
        footer_start_row = -2 if has_discount_row else -1
        if tbl_data['has_dimensions_columns']:
            rows = [
                [Paragraph(f'<b>{xml_escape(tbl_data["title"])}</b>', center_banner_style), '', '', '', '', '', ''],
                ['Item', 'Largura', 'Altura', 'Qtd', 'm²', 'Descrição', 'Valor Total'],
            ]
            for item in items:
                rows.append([
                    str(item.order),
                    format_decimal_ptbr(item.width, 3) if item.width is not None else '-',
                    format_decimal_ptbr(item.height, 3) if item.height is not None else '-',
                    str(item.quantity),
                    format_decimal_ptbr(item.area_m2, 2) if item.area_m2 is not None else '-',
                    safe_p(item.description, table_desc_style),
                    format_brl(item.total_price),
                ])
            rows.append(['', '', '', '', '', Paragraph(f'<b>{total_label}</b>', center_bold_style), Paragraph(f'<b>{format_brl(tbl_data["subtotal"])}</b>', right_bold_style)])
            if has_discount_row:
                rows.append(['', '', '', '', '', Paragraph('<b>Total com desconto</b>', center_bold_style), Paragraph(f'<b>{format_brl(proposal.custom_cash_value)}</b>', right_bold_style)])
            col_widths = [12 * mm, 18 * mm, 18 * mm, 12 * mm, 15 * mm, 86 * mm, 29 * mm]
            table_style = [
                ('SPAN', (0, 0), (-1, 0)),
                ('SPAN', (0, footer_start_row), (4, footer_start_row)),
                *( [('SPAN', (0, -1), (4, -1))] if has_discount_row else [] ),
                ('ALIGN', (0, 0), (-1, 1), 'CENTER'),
                ('ALIGN', (0, 2), (4, item_end_row), 'CENTER'),
                ('ALIGN', (6, 2), (6, -1), 'RIGHT'),
                ('ALIGN', (5, footer_start_row), (5, -1), 'CENTER'),
            ]
        else:
            rows = [
                [Paragraph(f'<b>{xml_escape(tbl_data["title"])}</b>', center_banner_style), '', '', ''],
                ['Item', 'Qtd', 'Descrição', 'Valor Total'],
            ]
            for item in items:
                rows.append([str(item.order), str(item.quantity), safe_p(item.description, table_desc_style), format_brl(item.total_price)])
            rows.append(['', '', Paragraph(f'<b>{total_label}</b>', center_bold_style), Paragraph(f'<b>{format_brl(tbl_data["subtotal"])}</b>', right_bold_style)])
            if has_discount_row:
                rows.append(['', '', Paragraph('<b>Total com desconto</b>', center_bold_style), Paragraph(f'<b>{format_brl(proposal.custom_cash_value)}</b>', right_bold_style)])
            col_widths = [14 * mm, 16 * mm, 128 * mm, 32 * mm]
            table_style = [
                ('SPAN', (0, 0), (-1, 0)),
                ('SPAN', (0, footer_start_row), (1, footer_start_row)),
                *( [('SPAN', (0, -1), (1, -1))] if has_discount_row else [] ),
                ('ALIGN', (0, 0), (-1, 1), 'CENTER'),
                ('ALIGN', (0, 2), (1, item_end_row), 'CENTER'),
                ('ALIGN', (3, 2), (3, -1), 'RIGHT'),
                ('ALIGN', (2, footer_start_row), (2, -1), 'CENTER'),
            ]

        items_table = Table(rows, colWidths=col_widths, repeatRows=2)
        items_table.setStyle(TableStyle([
            *table_style,
            ('GRID', (0, 0), (-1, -1), 0.6, colors.black),
            ('FONTNAME', (0, 1), (-1, -1), font_regular),
            ('FONTNAME', (0, 1), (-1, 1), font_bold),
            ('FONTSIZE', (0, 0), (-1, -1), 9.2),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f1f5f9')),
            ('TOPPADDING', (0, 0), (-1, 0), 4),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 4),
            ('TOPPADDING', (0, 1), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 3),
            ('LEFTPADDING', (0, 0), (-1, -1), 5),
            ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(items_table)

    if scenarios:
        story.append(Spacer(1, 10))
        opt_rows = [
            [Paragraph('<b>RESUMO DAS OPÇÕES DA PROPOSTA</b>', center_banner_style), '']
        ]
        for sc in scenarios:
            opt_rows.append([
                Paragraph(f'<b>Opção {sc["index"]}</b> — {xml_escape(sc["label"])}', table_opt_label_style),
                Paragraph(f'<b>{xml_escape(sc["formatted_total"])}</b>', right_bold_style),
            ])
        opt_tbl = Table(opt_rows, colWidths=[150 * mm, 40 * mm])
        opt_tbl.setStyle(TableStyle([
            ('SPAN', (0, 0), (-1, 0)),
            ('GRID', (0, 0), (-1, -1), 0.6, colors.black),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f1f5f9')),
            ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
            ('ALIGN', (1, 1), (1, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(opt_tbl)
    elif multi:
        story.append(Spacer(1, 10))
        if has_manual:
            grand_rows = [
                [Paragraph('<b>TOTAL GERAL DA PROPOSTA</b>', bold_style), Paragraph(f'<b>{format_brl(proposal.tables_total_value)}</b>', right_bold_style)],
                [Paragraph('<b>TOTAL COM DESCONTO</b>', bold_style), Paragraph(f'<b>{format_brl(proposal.custom_cash_value)}</b>', right_bold_style)],
            ]
        else:
            grand_rows = [
                [Paragraph('<b>TOTAL GERAL DA PROPOSTA</b>', bold_style), Paragraph(f'<b>{format_brl(proposal.total_value)}</b>', right_bold_style)],
            ]
        grand_tbl = Table(grand_rows, colWidths=[150 * mm, 40 * mm])
        grand_tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.7, colors.black),
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f1f5f9')),
            ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(grand_tbl)

    story.append(Spacer(1, 42))

    sig_table = Table(
        [
            [
                Paragraph('<b>CLIENTE</b>', center_bold_style),
                '',
                Paragraph(f'<b>{xml_escape(company.signature_label)}</b>', center_bold_style),
            ],
        ],
        colWidths=[62 * mm, 46 * mm, 62 * mm],
    )
    sig_table.setStyle(TableStyle([
        ('LINEABOVE', (0, 0), (0, 0), 0.8, colors.black),
        ('LINEABOVE', (2, 0), (2, 0), 0.8, colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(sig_table)

    doc.build(story, canvasmaker=_NumberedCanvas)
    return buf.getvalue()


def _generate_pure_docx_bytes(proposal, company):
    """Zero-dependency fallback OOXML (.docx) generator using zipfile."""
    paragraphs = [
        (f'Ref.: Proposta Técnica/Comercial. nº {proposal.reference_code}', True),
        (f'Empresa: {company.company_name}', True),
        *[(line.upper(), True) for line in get_proposal_header_lines(proposal)],
    ]

    paragraphs.extend([
        (f'{proposal.city}, {format_date_ptbr(proposal.issue_date)}.', False),
        (proposal.title.upper(), True),
    ])
    for label, raw in [
        ('', proposal.intro_text),
        ('NORMAS REGULAMENTADORAS EXIGIDAS:', proposal.regulatory_norms),
        ('COMPOSIÇÃO/ESPECIFICAÇÕES TÉCNICAS:', proposal.technical_composition),
    ]:
        rendered = render_proposal_text(raw, proposal, company)
        if rendered:
            if label:
                paragraphs.append((label, True))
            for line in _split_lines(rendered):
                paragraphs.append((line, False))

    scenarios = get_proposal_option_scenarios(proposal)
    inst_plain, cash_plain = format_simplified_payment_lines(proposal, html=False, has_variations=bool(scenarios))
    paragraphs.append(('CONDIÇÃO DE PAGAMENTO', True))
    if scenarios:
        paragraphs.append(('1. VALOR DA PROPOSTA:', True))
        for sc in scenarios:
            paragraphs.append((f'   - {sc["heading_plain"]} {sc["formatted_total"]}.', True))
    else:
        paragraphs.append((f'1. VALOR DA PROPOSTA: {format_brl(proposal.total_value)}.', True))
    paragraphs.extend([
        ('2. FORMA DE PAGAMENTO:', False),
        (f'   {inst_plain}', False),
    ])
    if cash_plain:
        paragraphs.append((f'   {cash_plain}', False))
    paragraphs.extend([
        (f'3. PRAZO PARA RECEBIMENTO DE MATERIAL: {format_material_deadline_text(proposal)}', False),
        (f'4. PRAZO DE INSTALAÇÃO/ENTREGA: {format_installation_deadline_text(proposal)}', False),
        (f'5. VALIDADE DA PROPOSTA: {proposal.validity_days} dias.', False),
    ])

    notes = render_proposal_text(proposal.important_notes, proposal, company)
    if notes:
        paragraphs.append(('INFORMAÇÕES IMPORTANTES:', True))
        for line in _split_lines(notes):
            paragraphs.append((line, False))

    observations = render_proposal_text(proposal.observations, proposal, company)
    if observations:
        paragraphs.append(('OBSERVAÇÕES:', True))
        for line in _split_lines(observations):
            paragraphs.append((line.upper(), True))

    p_xml = []
    for text, is_bold in paragraphs:
        rpr = '<w:rPr><w:b/></w:rPr>' if is_bold else ''
        p_xml.append(f'<w:p><w:r>{rpr}<w:t xml:space="preserve">{xml_escape(text)}</w:t></w:r></w:p>')
    p_xml.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')

    def make_row(cells, bold=False):
        rpr = '<w:rPr><w:b/></w:rPr>' if bold else ''
        cells_xml = ''.join(
            f'<w:tc><w:p><w:r>{rpr}<w:t xml:space="preserve">{xml_escape(c)}</w:t></w:r></w:p></w:tc>'
            for c in cells
        )
        return f'<w:tr>{cells_xml}</w:tr>'

    tables = get_proposal_tables(proposal)
    multi = len(tables) > 1
    has_manual = proposal.custom_cash_value is not None
    has_discount_row = (not multi) and has_manual
    total_label = 'Subtotal' if multi else 'Total'
    tables_xml = []
    for tbl_data in tables:
        if tbl_data['has_dimensions_columns']:
            headers = ['Item', 'Largura', 'Altura', 'Qtd', 'm²', 'Descrição', 'Valor Total']
            rows_data = [
                [
                    str(i.order),
                    format_decimal_ptbr(i.width, 3) if i.width is not None else '-',
                    format_decimal_ptbr(i.height, 3) if i.height is not None else '-',
                    str(i.quantity),
                    format_decimal_ptbr(i.area_m2, 2) if i.area_m2 is not None else '-',
                    i.description,
                    format_brl(i.total_price),
                ]
                for i in tbl_data['items']
            ]
            rows_data.append(['', '', '', '', '', total_label, format_brl(tbl_data['subtotal'])])
            if has_discount_row:
                rows_data.append(['', '', '', '', '', 'Total com desconto', format_brl(proposal.custom_cash_value)])
        else:
            headers = ['Item', 'Qtd', 'Descrição', 'Valor Total']
            rows_data = [
                [str(i.order), str(i.quantity), i.description, format_brl(i.total_price)]
                for i in tbl_data['items']
            ]
            rows_data.append(['', '', total_label, format_brl(tbl_data['subtotal'])])
            if has_discount_row:
                rows_data.append(['', '', 'Total com desconto', format_brl(proposal.custom_cash_value)])

        footer_count = 2 if has_discount_row else 1
        tables_xml.append(
            f'<w:p><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">{xml_escape(tbl_data["title"])}</w:t></w:r></w:p>'
            + '<w:tbl><w:tblPr><w:tblBorders>'
            '<w:top w:val="single" w:sz="4"/><w:left w:val="single" w:sz="4"/>'
            '<w:bottom w:val="single" w:sz="4"/><w:right w:val="single" w:sz="4"/>'
            '<w:insideH w:val="single" w:sz="4"/><w:insideV w:val="single" w:sz="4"/>'
            '</w:tblBorders></w:tblPr>'
            + make_row(headers, bold=True)
            + ''.join(make_row(r, bold=(idx >= len(rows_data) - footer_count)) for idx, r in enumerate(rows_data))
            + '</w:tbl>'
        )
    if scenarios:
        tables_xml.append(
            '<w:p><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">RESUMO DAS OPÇÕES DA PROPOSTA</w:t></w:r></w:p>'
            + '<w:tbl><w:tblPr><w:tblBorders>'
            '<w:top w:val="single" w:sz="4"/><w:left w:val="single" w:sz="4"/>'
            '<w:bottom w:val="single" w:sz="4"/><w:right w:val="single" w:sz="4"/>'
            '<w:insideH w:val="single" w:sz="4"/><w:insideV w:val="single" w:sz="4"/>'
            '</w:tblBorders></w:tblPr>'
            + ''.join(
                make_row([f'Opção {sc["index"]} — {sc["label"]}', sc['formatted_total']], bold=True)
                for sc in scenarios
            )
            + '</w:tbl>'
        )
    elif multi:
        if has_manual:
            tables_xml.append(
                f'<w:p><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">TOTAL GERAL: {xml_escape(format_brl(proposal.tables_total_value))}</w:t></w:r></w:p>'
                f'<w:p><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">TOTAL COM DESCONTO: {xml_escape(format_brl(proposal.custom_cash_value))}</w:t></w:r></w:p>'
            )
        else:
            tables_xml.append(
                f'<w:p><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">TOTAL GERAL: {xml_escape(format_brl(proposal.total_value))}</w:t></w:r></w:p>'
            )
    tbl_xml = ''.join(tables_xml)

    sig_xml = (
        f'<w:p><w:r><w:t xml:space="preserve">_________________________                    _________________________</w:t></w:r></w:p>'
        f'<w:p><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">CLIENTE                                              {xml_escape(company.signature_label)}</w:t></w:r></w:p>'
    )

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(p_xml)}{tbl_xml}{sig_xml}<w:sectPr/></w:body></w:document>'
    )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        '</Relationships>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', content_types)
        zf.writestr('_rels/.rels', rels)
        zf.writestr('word/document.xml', document_xml)
    return buf.getvalue()


def _add_docx_field(paragraph, field_name):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    run = paragraph.add_run()
    run.bold = True
    fld_begin = OxmlElement('w:fldChar')
    fld_begin.set(qn('w:fldCharType'), 'begin')
    instr = OxmlElement('w:instrText')
    instr.set(qn('xml:space'), 'preserve')
    instr.text = f' {field_name} '
    fld_sep = OxmlElement('w:fldChar')
    fld_sep.set(qn('w:fldCharType'), 'separate')
    fld_end = OxmlElement('w:fldChar')
    fld_end.set(qn('w:fldCharType'), 'end')
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_sep)
    run._r.append(fld_end)


def generate_proposal_docx(proposal, company):
    """Generates an editable Word (.docx) proposal document."""
    try:
        from docx import Document
        from docx.enum.table import WD_TABLE_ALIGNMENT
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Mm, Pt
    except ImportError:
        return _generate_pure_docx_bytes(proposal, company)

    doc = Document()
    for section in doc.sections:
        section.page_width = Mm(210)
        section.page_height = Mm(297)
        section.top_margin = Mm(10)
        section.bottom_margin = Mm(10)
        section.left_margin = Mm(10)
        section.right_margin = Mm(10)
        section.header_distance = Mm(6)

        hdr = section.header
        hdr_tbl = hdr.add_table(rows=1, cols=2, width=Mm(190))
        hdr_left, hdr_right = hdr_tbl.rows[0].cells
        hp_l = hdr_left.paragraphs[0]
        r_ref = hp_l.add_run(f'Ref.: Proposta Técnica/Comercial. nº {proposal.reference_code}')
        r_ref.bold = True
        r_ref.underline = True
        r_ref.font.size = Pt(11.5)

        hp_r = hdr_right.paragraphs[0]
        hp_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        _add_docx_field(hp_r, 'PAGE')
        r_dash = hp_r.add_run('-')
        r_dash.bold = True
        _add_docx_field(hp_r, 'NUMPAGES')

    normal_style = doc.styles['Normal']
    normal_style.font.name = 'Calibri'
    normal_style.font.size = Pt(9.5)
    normal_style.paragraph_format.space_before = Pt(0)
    normal_style.paragraph_format.space_after = Pt(2.5)
    normal_style.paragraph_format.line_spacing = 1.08

    header_tbl = doc.add_table(rows=1, cols=2)
    left_cell, right_cell = header_tbl.rows[0].cells
    logo_buf = _load_logo_png_bytes(company)
    if logo_buf is not None:
        try:
            left_cell.paragraphs[0].add_run().add_picture(logo_buf, width=Mm(26))
        except Exception:
            left_cell.paragraphs[0].add_run(company.company_name).bold = True
    else:
        left_cell.paragraphs[0].add_run(company.company_name).bold = True

    rp = right_cell.paragraphs[0]
    for line in get_proposal_header_lines(proposal):
        if line:
            run = rp.add_run(line.upper() + '\n')
            run.bold = True

    doc.add_paragraph(f'{proposal.city}, {format_date_ptbr(proposal.issue_date)}.')

    p_title = doc.add_paragraph()
    p_title.paragraph_format.space_before = Pt(3)
    p_title.paragraph_format.space_after = Pt(2)
    r_title = p_title.add_run(proposal.title.upper())
    r_title.bold = True
    r_title.underline = True

    intro = render_proposal_text(proposal.intro_text, proposal, company)
    if intro:
        p_intro = doc.add_paragraph(intro)
        p_intro.paragraph_format.first_line_indent = Mm(12.5)

    norms = render_proposal_text(proposal.regulatory_norms, proposal, company)
    if norms:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(2)
        p.add_run('NORMAS REGULAMENTADORAS EXIGIDAS:').underline = True
        for line in _split_lines(norms):
            clean = line.lstrip('-• ').strip()
            p_norm = doc.add_paragraph(f'-  {clean}')
            p_norm.paragraph_format.left_indent = Mm(4.5)
            p_norm.paragraph_format.first_line_indent = Mm(-4.5)
            p_norm.paragraph_format.space_after = Pt(1.5)

    comp = render_proposal_text(proposal.technical_composition, proposal, company)
    if comp:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(2)
        p.add_run('COMPOSIÇÃO/ESPECIFICAÇÕES TÉCNICAS:').underline = True
        for line in _split_lines(comp):
            doc.add_paragraph(line)

    p_cond = doc.add_paragraph()
    p_cond.paragraph_format.space_before = Pt(4)
    p_cond.paragraph_format.space_after = Pt(2)
    r_cond = p_cond.add_run('CONDIÇÃO DE PAGAMENTO')
    r_cond.bold = True
    r_cond.underline = True

    def add_pay_p(text=None, indent=0):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(2.5)
        p.paragraph_format.line_spacing = 1.1
        if indent:
            p.paragraph_format.left_indent = Mm(indent)
        if text:
            p.add_run(text)
        return p

    def add_scenario_heading_runs(p, sc):
        r_opt = p.add_run(f'OPÇÃO {sc["index"]}')
        r_opt.bold = True
        r_opt.underline = True
        base_upper = (sc.get('base_label') or '').upper()
        opt_upper = (sc.get('option_title') or '').upper()
        if base_upper:
            r_open = p.add_run(f' - {base_upper} + ')
            r_open.underline = True
        else:
            r_open = p.add_run(' - ')
            r_open.underline = True
        r_var = p.add_run(opt_upper)
        r_var.bold = True
        r_var.underline = True
        r_close = p.add_run(':')
        r_close.underline = True

    scenarios = get_proposal_option_scenarios(proposal)
    if scenarios:
        p_val = add_pay_p('1. VALOR DA PROPOSTA:')
        for sc in scenarios:
            p_sc = add_pay_p(indent=6)
            p_sc.add_run('- ')
            add_scenario_heading_runs(p_sc, sc)
            p_sc.add_run(f' {sc["formatted_total"]}.').bold = True
    else:
        p_val = add_pay_p()
        p_val.add_run('1. VALOR DA PROPOSTA: ')
        p_val.add_run(f'{format_brl(proposal.total_value)}.').bold = True

    p_fp = add_pay_p('2. FORMA DE PAGAMENTO:')
    if scenarios:
        p_fp.paragraph_format.space_before = Pt(1.5)
    pct_val = proposal.entry_percent if proposal.entry_percent is not None else Decimal('50')
    installments = max(1, int(proposal.installments_count or 1))
    disc_val = proposal.cash_discount_percent if proposal.cash_discount_percent is not None else Decimal('5')
    pct_txt = format_decimal_ptbr(pct_val, 0)
    disc_txt = format_decimal_ptbr(disc_val, 0)

    p_inst_line = add_pay_p(indent=6)
    if scenarios:
        if pct_val <= 0:
            vez_word = 'vez' if installments == 1 else 'vezes'
            p_inst_line.add_run('- Pagamento parcelado em ')
            p_inst_line.add_run(str(installments)).bold = True
            p_inst_line.add_run(f' {vez_word}.')
        elif installments > 1:
            p_inst_line.add_run('- Entrada de ')
            p_inst_line.add_run(f'{pct_txt}%').bold = True
            p_inst_line.add_run(' e restante em ')
            p_inst_line.add_run(str(installments)).bold = True
            p_inst_line.add_run(' parcelas.')
        else:
            p_inst_line.add_run('- Entrada de ')
            p_inst_line.add_run(f'{pct_txt}%').bold = True
            p_inst_line.add_run(' e restante na entrega.')

        if disc_val > 0:
            p_cash_line = add_pay_p(indent=6)
            p_cash_line.add_run('- Pagamento à vista no ato do aceite com ')
            p_cash_line.add_run(f'{disc_txt}%').bold = True
            p_cash_line.add_run(' de desconto.')
    else:
        entry_str = format_brl(proposal.entry_value)
        rem_str = format_brl(proposal.remaining_value)
        inst_str = format_brl(proposal.installment_value)
        cash_str = format_brl(proposal.cash_value)
        if pct_val <= 0:
            vez_word = 'vez' if installments == 1 else 'vezes'
            p_inst_line.add_run('- Pagamento parcelado em ')
            p_inst_line.add_run(str(installments)).bold = True
            p_inst_line.add_run(f' {vez_word} de ')
            p_inst_line.add_run(inst_str).bold = True
            p_inst_line.add_run('.')
        elif installments > 1:
            p_inst_line.add_run('- Entrada de ')
            p_inst_line.add_run(f'{pct_txt}%').bold = True
            p_inst_line.add_run(' (')
            p_inst_line.add_run(entry_str).bold = True
            p_inst_line.add_run(') e restante em ')
            p_inst_line.add_run(str(installments)).bold = True
            p_inst_line.add_run(' parcelas de ')
            p_inst_line.add_run(inst_str).bold = True
            p_inst_line.add_run('.')
        elif pct_val == Decimal('50'):
            p_inst_line.add_run('- Entrada de ')
            p_inst_line.add_run(f'{pct_txt}%').bold = True
            p_inst_line.add_run(' (')
            p_inst_line.add_run(entry_str).bold = True
            p_inst_line.add_run(') e restante na entrega.')
        else:
            p_inst_line.add_run('- Entrada de ')
            p_inst_line.add_run(f'{pct_txt}%').bold = True
            p_inst_line.add_run(' (')
            p_inst_line.add_run(entry_str).bold = True
            p_inst_line.add_run(') e restante (')
            p_inst_line.add_run(rem_str).bold = True
            p_inst_line.add_run(') na entrega.')

        if disc_val > 0:
            p_cash_line = add_pay_p(indent=6)
            p_cash_line.add_run('- Pagamento à vista no ato do aceite com ')
            p_cash_line.add_run(f'{disc_txt}%').bold = True
            p_cash_line.add_run(' de desconto: ')
            p_cash_line.add_run(cash_str).bold = True
            p_cash_line.add_run('.')
    add_pay_p(f'3. PRAZO PARA RECEBIMENTO DE MATERIAL: {format_material_deadline_text(proposal)}')
    p_inst = add_pay_p(f'4. PRAZO DE INSTALAÇÃO/ENTREGA: {format_installation_deadline_text(proposal)}')
    p_inst.paragraph_format.space_before = Pt(1.5)
    p_val_days = add_pay_p(f'5. VALIDADE DA PROPOSTA: {proposal.validity_days} dias.')
    p_val_days.paragraph_format.space_before = Pt(1.5)

    notes = render_proposal_text(proposal.important_notes, proposal, company)
    if notes:
        p_n = doc.add_paragraph()
        p_n.paragraph_format.space_before = Pt(4)
        p_n.paragraph_format.space_after = Pt(2)
        r_n = p_n.add_run('INFORMAÇÕES IMPORTANTES:')
        r_n.bold = True
        r_n.underline = True
        for line in _split_lines(notes):
            pn_line = doc.add_paragraph()
            pn_line.paragraph_format.space_before = Pt(0)
            pn_line.paragraph_format.space_after = Pt(1)
            pn_line.paragraph_format.line_spacing = 1.0
            rn_line = pn_line.add_run(line)
            rn_line.font.size = Pt(9.5)

    observations = render_proposal_text(proposal.observations, proposal, company)
    if observations:
        p_obs = doc.add_paragraph()
        p_obs.paragraph_format.space_before = Pt(4)
        p_obs.paragraph_format.space_after = Pt(2)
        r_obs = p_obs.add_run('OBSERVAÇÕES:')
        r_obs.bold = True
        r_obs.underline = True
        for line in _split_lines(observations):
            po_line = doc.add_paragraph()
            po_line.paragraph_format.space_before = Pt(0)
            po_line.paragraph_format.space_after = Pt(1.5)
            po_line.paragraph_format.line_spacing = 1.05
            ro_line = po_line.add_run(line.upper())
            ro_line.bold = True
            ro_line.font.size = Pt(9.5)

    doc.add_page_break()
    tables = get_proposal_tables(proposal)
    multi = len(tables) > 1
    total_label = 'Subtotal' if multi else 'Total'
    for tbl_idx, tbl_data in enumerate(tables):
        if tbl_idx > 0:
            doc.add_paragraph('')
        items = tbl_data['items']
        cols = 7 if tbl_data['has_dimensions_columns'] else 4
        tbl = doc.add_table(rows=2, cols=cols)
        tbl.style = 'Table Grid'
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

        title_cell = tbl.rows[0].cells[0]
        title_cell.merge(tbl.rows[0].cells[-1])
        tp = title_cell.paragraphs[0]
        tp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        tp.add_run(tbl_data['title']).bold = True

        headers = (
            ['Item', 'Largura', 'Altura', 'Qtd', 'm²', 'Descrição', 'Valor Total']
            if tbl_data['has_dimensions_columns']
            else ['Item', 'Qtd', 'Descrição', 'Valor Total']
        )
        for idx, h in enumerate(headers):
            cp = tbl.rows[1].cells[idx].paragraphs[0]
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cp.add_run(h).bold = True

        for item in items:
            row_cells = tbl.add_row().cells
            if tbl_data['has_dimensions_columns']:
                vals = [
                    str(item.order),
                    format_decimal_ptbr(item.width, 3) if item.width is not None else '-',
                    format_decimal_ptbr(item.height, 3) if item.height is not None else '-',
                    str(item.quantity),
                    format_decimal_ptbr(item.area_m2, 2) if item.area_m2 is not None else '-',
                    item.description,
                    format_brl(item.total_price),
                ]
            else:
                vals = [str(item.order), str(item.quantity), item.description, format_brl(item.total_price)]
            for idx, v in enumerate(vals):
                row_cells[idx].text = v

        total_cells = tbl.add_row().cells
        total_cells[0].merge(total_cells[cols - 3])
        total_cells[cols - 2].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        total_cells[cols - 2].paragraphs[0].add_run(total_label).bold = True
        total_cells[cols - 1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        total_cells[cols - 1].paragraphs[0].add_run(format_brl(tbl_data['subtotal'])).bold = True

        if not multi and proposal.custom_cash_value is not None:
            disc_cells = tbl.add_row().cells
            disc_cells[0].merge(disc_cells[cols - 3])
            disc_cells[cols - 2].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            disc_cells[cols - 2].paragraphs[0].add_run('Total com desconto').bold = True
            disc_cells[cols - 1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
            disc_cells[cols - 1].paragraphs[0].add_run(format_brl(proposal.custom_cash_value)).bold = True

    if scenarios:
        doc.add_paragraph('')
        opt_tbl = doc.add_table(rows=1 + len(scenarios), cols=2)
        opt_tbl.style = 'Table Grid'
        opt_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        hdr_cell = opt_tbl.rows[0].cells[0]
        hdr_cell.merge(opt_tbl.rows[0].cells[1])
        hp = hdr_cell.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        hp.add_run('RESUMO DAS OPÇÕES DA PROPOSTA').bold = True
        for row_idx, sc in enumerate(scenarios, start=1):
            c0, c1 = opt_tbl.rows[row_idx].cells
            p0 = c0.paragraphs[0]
            p0.add_run(f'Opção {sc["index"]} — ').bold = True
            p0.add_run(sc['label'])
            p1 = c1.paragraphs[0]
            p1.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p1.add_run(sc['formatted_total']).bold = True
    elif multi:
        if proposal.custom_cash_value is not None:
            p_gt = doc.add_paragraph()
            p_gt.paragraph_format.space_before = Pt(6)
            p_gt.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p_gt.add_run(f'TOTAL GERAL: {format_brl(proposal.tables_total_value)}').bold = True
            p_gd = doc.add_paragraph()
            p_gd.paragraph_format.space_before = Pt(2)
            p_gd.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p_gd.add_run(f'TOTAL COM DESCONTO: {format_brl(proposal.custom_cash_value)}').bold = True
        else:
            p_gt = doc.add_paragraph()
            p_gt.paragraph_format.space_before = Pt(6)
            p_gt.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p_gt.add_run(f'TOTAL GERAL: {format_brl(proposal.total_value)}').bold = True

    doc.add_paragraph('')
    sig_tbl = doc.add_table(rows=1, cols=3)
    sig_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    sig_widths = [Mm(70), Mm(50), Mm(70)]
    for idx, width in enumerate(sig_widths):
        sig_tbl.rows[0].cells[idx].width = width
    for cell_idx, label in [(0, 'CLIENTE'), (2, company.signature_label)]:
        sp = sig_tbl.rows[0].cells[cell_idx].paragraphs[0]
        sp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        sp.add_run('__________________________\n')
        sp.add_run(label).bold = True

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def format_acceptance_date_br(proposal):
    date_obj = getattr(proposal, 'acceptance_date', None) or getattr(proposal, 'issue_date', None)
    return date_obj.strftime('%d/%m/%Y') if date_obj else '-'


def _generate_pure_service_order_pdf_bytes(proposal, company):
    """Zero-dependency fallback PDF generator for Service Orders (continuous flow)."""
    pages = []
    current_ops = []
    y = 800

    def new_page():
        nonlocal current_ops, y
        if current_ops:
            pages.append('\n'.join(current_ops))
        current_ops = []
        y = 800
        draw_line(f'Ref.: Ordem de Serviço nº {proposal.reference_code}', bold=True, size=12.5)
        y -= 6

    def ensure_space(needed=18):
        if y - needed < 50:
            new_page()

    def draw_line(text, bold=False, size=10, x=48, step=14):
        nonlocal y
        ensure_space(step)
        font = '/F2' if bold else '/F1'
        current_ops.append(f'BT {font} {size} Tf 1 0 0 1 {x} {y} Tm ({_pdf_escape(text)}) Tj ET')
        y -= step

    def draw_wrapped(text, bold=False, size=10, x=48, max_chars=92):
        for line in _wrap_text(text, max_chars=max_chars):
            if not line:
                draw_line('', size=size, step=8)
            else:
                draw_line(line, bold=bold, size=size, x=x, step=14)

    new_page()
    draw_line(f'Empresa: {company.company_name}', bold=True, size=11)
    for line in get_proposal_header_lines(proposal):
        draw_line(line.upper(), bold=True, size=10)
    y -= 6
    draw_line(f'{proposal.city}, {format_date_ptbr(proposal.issue_date)}.', size=10)
    y -= 6
    draw_line(proposal.title.upper(), bold=True, size=11)
    y -= 4

    intro = render_proposal_text(proposal.intro_text, proposal, company)
    if intro:
        draw_wrapped(intro)
        y -= 4

    norms = render_proposal_text(proposal.regulatory_norms, proposal, company)
    if norms:
        draw_line('NORMAS REGULAMENTADORAS EXIGIDAS:', bold=True, size=10)
        draw_wrapped(norms)
        y -= 4

    comp = render_proposal_text(proposal.technical_composition, proposal, company)
    if comp:
        draw_line('COMPOSIÇÃO/ESPECIFICAÇÕES TÉCNICAS:', bold=True, size=10)
        draw_wrapped(comp)
        y -= 4

    draw_line(f'DATA DO ACEITE: {format_acceptance_date_br(proposal)}', bold=True, size=10)
    draw_line(f'PRAZO DE RECEBIMENTO DO MATERIAL: {format_material_deadline_text(proposal)}', size=10)
    draw_line(f'PRAZO DE INSTALAÇÃO: {format_installation_deadline_text(proposal)}', size=10)
    os_obs = render_proposal_text(proposal.service_order_observations, proposal, company)
    if os_obs:
        y -= 4
        draw_line('OBSERVAÇÕES DA ORDEM DE SERVIÇO:', bold=True, size=10)
        draw_wrapped(os_obs.upper(), bold=True, size=9.5)
    y -= 6

    for tbl_idx, tbl_data in enumerate(get_proposal_tables(proposal)):
        if tbl_idx > 0:
            y -= 8
        draw_line(tbl_data['title'].upper(), bold=True, size=11)
        for item in tbl_data['items']:
            if tbl_data['has_dimensions_columns']:
                dims = (
                    f'Larg: {format_decimal_ptbr(item.width, 3)} | '
                    f'Alt: {format_decimal_ptbr(item.height, 3)} | '
                    f'Qtd: {item.quantity} | m²: {format_decimal_ptbr(item.area_m2, 2)}'
                )
                draw_line(f'Item {item.order} ({dims})', bold=True, size=9)
            else:
                draw_line(f'Item {item.order} (Qtd: {item.quantity})', bold=True, size=9)
            draw_wrapped(item.description, size=9, x=60, max_chars=86)
            y -= 2

    if current_ops:
        pages.append('\n'.join(current_ops))

    objects = ['1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj']
    page_ids = []
    next_id = 5
    page_objs = []
    for content in pages:
        content_bytes = content.encode('latin-1', 'replace')
        page_id = next_id
        content_id = next_id + 1
        next_id += 2
        page_ids.append(f'{page_id} 0 R')
        page_objs.append(
            f'{page_id} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] '
            f'/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >> endobj'
        )
        page_objs.append(
            f'{content_id} 0 obj << /Length {len(content_bytes)} >> stream\n{content}\nendstream endobj'
        )

    objects.append(f'2 0 obj << /Type /Pages /Kids [{" ".join(page_ids)}] /Count {len(page_ids)} >> endobj')
    objects.append('3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >> endobj')
    objects.append('4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >> endobj')
    objects.extend(page_objs)

    buf = io.BytesIO()
    buf.write(b'%PDF-1.4\n')
    offsets = []
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj.encode('latin-1', 'replace') + b'\n')
    xref_pos = buf.tell()
    buf.write(f'xref\n0 {len(objects) + 1}\n'.encode('ascii'))
    buf.write(b'0000000000 65535 f \n')
    for off in offsets:
        buf.write(f'{off:010d} 00000 n \n'.encode('ascii'))
    buf.write(
        f'trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF'.encode('ascii')
    )
    return buf.getvalue()


def generate_service_order_pdf(proposal, company):
    """Generates a continuous A4 Service Order PDF (no prices, no payment, no signature)."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.pdfgen import canvas as rl_canvas
        from reportlab.platypus import (
            Image as RLImage,
            KeepInFrame,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )
    except ImportError:
        return _generate_pure_service_order_pdf_bytes(proposal, company)

    font_regular, font_bold = _register_pdf_fonts()
    ref_header_text = f'Ref.: Ordem de Serviço nº {proposal.reference_code}'

    class _OSNumberedCanvas(rl_canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_page_states = []

        def showPage(self):
            self._saved_page_states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            num_pages = len(self._saved_page_states)
            for state in self._saved_page_states:
                self.__dict__.update(state)
                self._draw_page_header(num_pages)
                super().showPage()
            super().save()

        def _draw_page_header(self, page_count):
            page_w, page_h = A4
            y_pos = page_h - 11.5 * mm
            self.saveState()
            self.setFillColor(colors.HexColor('#111111'))
            self.setFont(font_bold, 11.5)
            self.drawString(10 * mm, y_pos, ref_header_text)
            text_w = self.stringWidth(ref_header_text, font_bold, 11.5)
            self.setLineWidth(0.75)
            self.line(10 * mm, y_pos - 1.6, 10 * mm + text_w, y_pos - 1.6)

            page_label = f'{self._pageNumber}-{page_count}'
            self.setFillColor(colors.HexColor('#334155'))
            self.setFont(font_bold, 9.5)
            self.drawRightString(page_w - 10 * mm, y_pos, page_label)
            self.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=16 * mm,
        bottomMargin=10.5 * mm,
        title=f'Ordem de Serviço {proposal.reference_code}',
    )

    styles = getSampleStyleSheet()
    logo_buf = _load_logo_png_bytes(company)
    header_lines_upper = [f'<b>{xml_escape(line.upper())}</b>' for line in get_proposal_header_lines(proposal)]
    intro = render_proposal_text(proposal.intro_text, proposal, company)
    norms = render_proposal_text(proposal.regulatory_norms, proposal, company)
    comp = render_proposal_text(proposal.technical_composition, proposal, company)
    os_obs = render_proposal_text(proposal.service_order_observations, proposal, company)
    tables_list = get_proposal_tables(proposal)

    def _build_os_story(density, extra_row_pad=0.0):
        if density == 0:
            body_sz, body_ld = 10, 13.4
            tbl_sz, tbl_ld, pad_v = 9.0, 11.2, 3
            sp_sm, sp_md, sp_tbl = 5, 7, 9
            meta_sz, meta_ld, meta_pad = 9.3, 12.8, 5
            logo_w, logo_h = 27 * mm, 21 * mm
        elif density == 1:
            body_sz, body_ld = 9.5, 12.2
            tbl_sz, tbl_ld, pad_v = 8.7, 10.6, 2.5
            sp_sm, sp_md, sp_tbl = 3.5, 5, 7
            meta_sz, meta_ld, meta_pad = 9.0, 12.0, 4.5
            logo_w, logo_h = 25 * mm, 20 * mm
        else:
            body_sz, body_ld = 9.1, 11.4
            tbl_sz, tbl_ld, pad_v = 8.3, 10.0, 2
            sp_sm, sp_md, sp_tbl = 2.5, 4, 5
            meta_sz, meta_ld, meta_pad = 8.7, 11.2, 4
            logo_w, logo_h = 23 * mm, 18 * mm

        normal = ParagraphStyle(
            f'PrumoOSNormal_{density}',
            parent=styles['Normal'],
            fontName=font_regular,
            fontSize=body_sz,
            leading=body_ld,
            textColor=colors.HexColor('#111111'),
        )
        justify_style = ParagraphStyle(
            f'PrumoOSJustify_{density}',
            parent=normal,
            alignment=TA_JUSTIFY,
            spaceAfter=sp_sm * 0.6,
        )
        intro_style = ParagraphStyle(
            f'PrumoOSIntro_{density}',
            parent=justify_style,
            firstLineIndent=12.5 * mm,
        )
        norm_bullet_style = ParagraphStyle(
            f'PrumoOSNormBullet_{density}',
            parent=normal,
            leftIndent=10,
            bulletIndent=0,
            spaceAfter=1.5,
        )
        bold_style = ParagraphStyle(
            f'PrumoOSBold_{density}',
            parent=normal,
            fontName=font_bold,
        )
        center_banner_style = ParagraphStyle(
            f'PrumoOSCenterBanner_{density}',
            parent=bold_style,
            alignment=TA_CENTER,
            fontSize=tbl_sz + 1.0,
            textColor=colors.HexColor('#1e3a8a'),
        )
        table_desc_style = ParagraphStyle(
            f'PrumoOSTableDesc_{density}',
            parent=normal,
            fontName=font_regular,
            fontSize=tbl_sz,
            leading=tbl_ld,
        )
        heading_style = ParagraphStyle(
            f'PrumoOSHeading_{density}',
            parent=normal,
            fontName=font_bold,
            fontSize=body_sz,
            spaceBefore=sp_md * 0.7,
            spaceAfter=2,
        )
        ref_style = ParagraphStyle(
            f'PrumoOSRef_{density}',
            parent=normal,
            fontName=font_bold,
            fontSize=11,
            textColor=colors.HexColor('#1e3a8a'),
            spaceAfter=5,
        )
        meta_style = ParagraphStyle(
            f'PrumoOSMeta_{density}',
            parent=normal,
            fontSize=meta_sz,
            leading=meta_ld,
            spaceBefore=0,
            spaceAfter=1,
        )

        def safe_p(txt, style=normal):
            return Paragraph(xml_escape(txt).replace('\n', '<br/>'), style)

        s = []
        client_block = Paragraph('<br/>'.join(header_lines_upper), normal)
        logo_cell = Paragraph(f'<b>{xml_escape(company.company_name)}</b>', ref_style)
        if logo_buf is not None:
            try:
                logo_buf.seek(0)
                logo_cell = RLImage(logo_buf, width=logo_w, height=logo_h, kind='proportional')
            except Exception:
                pass

        header_table = Table([[logo_cell, client_block]], colWidths=[32 * mm, 158 * mm])
        header_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ]))
        s.append(header_table)
        s.append(Spacer(1, sp_md))

        s.append(safe_p(f'{proposal.city}, {format_date_ptbr(proposal.issue_date)}.'))
        s.append(Spacer(1, sp_sm))
        s.append(Paragraph(f'<u><b>{xml_escape(proposal.title.upper())}</b></u>', heading_style))
        s.append(Spacer(1, 2))

        if intro:
            s.append(safe_p(intro, intro_style))
            s.append(Spacer(1, sp_sm))

        if norms:
            s.append(Paragraph('<u>NORMAS REGULAMENTADORAS EXIGIDAS:</u>', heading_style))
            for line in _split_lines(norms):
                clean = line.lstrip('-• ').strip()
                s.append(Paragraph(xml_escape(clean), norm_bullet_style, bulletText='-'))
            s.append(Spacer(1, sp_sm))

        if comp:
            s.append(Paragraph('<u>COMPOSIÇÃO/ESPECIFICAÇÕES TÉCNICAS:</u>', heading_style))
            for line in _split_lines(comp):
                s.append(safe_p(line, justify_style))
            s.append(Spacer(1, sp_sm))

        meta_rows = [[
            Paragraph(
                f'<b>DATA DO ACEITE:</b> {xml_escape(format_acceptance_date_br(proposal))}<br/>'
                f'<b>PRAZO DE RECEBIMENTO DO MATERIAL:</b> {xml_escape(format_material_deadline_text(proposal))}<br/>'
                f'<b>PRAZO DE INSTALAÇÃO:</b> {xml_escape(format_installation_deadline_text(proposal))}',
                meta_style,
            )
        ]]
        meta_table = Table(meta_rows, colWidths=[190 * mm])
        meta_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f8fafc')),
            ('BOX', (0, 0), (-1, -1), 0.6, colors.HexColor('#cbd5e1')),
            ('TOPPADDING', (0, 0), (-1, -1), meta_pad),
            ('BOTTOMPADDING', (0, 0), (-1, -1), meta_pad),
            ('LEFTPADDING', (0, 0), (-1, -1), 7),
            ('RIGHTPADDING', (0, 0), (-1, -1), 7),
        ]))
        s.append(meta_table)
        s.append(Spacer(1, sp_md))

        if os_obs:
            os_obs_style = ParagraphStyle(
                f'PrumoOSObservations_{density}',
                parent=normal,
                fontName=font_bold,
                fontSize=meta_sz,
                leading=meta_ld,
                alignment=TA_JUSTIFY,
                spaceBefore=0,
                spaceAfter=1.5,
            )
            s.append(Paragraph('<u><b>OBSERVAÇÕES DA ORDEM DE SERVIÇO:</b></u>', heading_style))
            for line in _split_lines(os_obs):
                s.append(safe_p(line.upper(), os_obs_style))
            s.append(Spacer(1, sp_sm))

        for tbl_idx, tbl_data in enumerate(tables_list):
            if tbl_idx > 0:
                s.append(Spacer(1, sp_tbl))
            items = tbl_data['items']
            if tbl_data['has_dimensions_columns']:
                rows = [
                    [Paragraph(f'<b>{xml_escape(tbl_data["title"])}</b>', center_banner_style), '', '', '', '', '', ''],
                    ['Item', 'Largura', 'Altura', 'Qtd', 'm²', 'Descrição', 'OBS'],
                ]
                for item in items:
                    rows.append([
                        str(item.order),
                        format_decimal_ptbr(item.width, 3) if item.width is not None else '-',
                        format_decimal_ptbr(item.height, 3) if item.height is not None else '-',
                        str(item.quantity),
                        format_decimal_ptbr(item.area_m2, 2) if item.area_m2 is not None else '-',
                        safe_p(item.description, table_desc_style),
                        '',
                    ])
                col_widths = [10 * mm, 15 * mm, 15 * mm, 10 * mm, 13 * mm, 101 * mm, 26 * mm]
                table_style = [
                    ('SPAN', (0, 0), (-1, 0)),
                    ('ALIGN', (0, 0), (-1, 1), 'CENTER'),
                    ('ALIGN', (0, 2), (4, -1), 'CENTER'),
                ]
            else:
                rows = [
                    [Paragraph(f'<b>{xml_escape(tbl_data["title"])}</b>', center_banner_style), '', '', ''],
                    ['Item', 'Qtd', 'Descrição', 'OBS'],
                ]
                for item in items:
                    rows.append([str(item.order), str(item.quantity), safe_p(item.description, table_desc_style), ''])
                col_widths = [12 * mm, 14 * mm, 136 * mm, 28 * mm]
                table_style = [
                    ('SPAN', (0, 0), (-1, 0)),
                    ('ALIGN', (0, 0), (-1, 1), 'CENTER'),
                    ('ALIGN', (0, 2), (1, -1), 'CENTER'),
                ]

            items_table = Table(rows, colWidths=col_widths, repeatRows=2)
            items_table.setStyle(TableStyle([
                *table_style,
                ('GRID', (0, 0), (-1, -1), 0.6, colors.black),
                ('FONTNAME', (0, 1), (-1, -1), font_regular),
                ('FONTNAME', (0, 1), (-1, 1), font_bold),
                ('FONTSIZE', (0, 0), (-1, -1), tbl_sz),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f1f5f9')),
                ('TOPPADDING', (0, 0), (-1, 0), pad_v + 1),
                ('BOTTOMPADDING', (0, 0), (-1, 0), pad_v + 1),
                ('TOPPADDING', (0, 1), (-1, -1), pad_v),
                ('BOTTOMPADDING', (0, 1), (-1, -1), pad_v),
                ('LEFTPADDING', (0, 0), (-1, -1), 4),
                ('RIGHTPADDING', (0, 0), (-1, -1), 4),
            ] + ([
                ('TOPPADDING', (0, 2), (-1, -1), pad_v + extra_row_pad),
                ('BOTTOMPADDING', (0, 2), (-1, -1), pad_v + extra_row_pad),
            ] if extra_row_pad > 0 and len(rows) > 2 else [])))
            s.append(items_table)
        return s

    frame_w = doc.width - 12.0
    frame_h = doc.height - 12.0
    usable_h = frame_h - 2.0

    def _measure_story_height(story_items):
        total = 0.0
        prev_after = 0.0
        for idx, flw in enumerate(story_items):
            if idx > 0:
                curr_before = float(flw.getSpaceBefore() or 0.0) if hasattr(flw, 'getSpaceBefore') else 0.0
                total += max(prev_after, curr_before)
            _, fh = flw.wrap(frame_w, frame_h)
            total += float(fh or 0.0)
            prev_after = float(flw.getSpaceAfter() or 0.0) if hasattr(flw, 'getSpaceAfter') else 0.0
        return total

    chosen_story = None
    for level in (0, 1, 2):
        candidate = _build_os_story(level)
        h = _measure_story_height(candidate)
        if h <= usable_h:
            if level == 0 and (usable_h - h) > 10:
                total_item_rows = sum(len(t['items']) for t in tables_list)
                if total_item_rows > 0:
                    extra_pad = min(10.0, (usable_h - h - 6.0) / (total_item_rows * 2.0))
                    if extra_pad >= 0.5:
                        expanded = _build_os_story(0, extra_row_pad=extra_pad)
                        h_exp = _measure_story_height(expanded)
                        if h_exp <= usable_h:
                            candidate = expanded
            chosen_story = candidate
            break
    if chosen_story is None:
        compact = _build_os_story(2)
        h2 = _measure_story_height(compact)
        if h2 <= usable_h * 1.16:
            chosen_story = [KeepInFrame(frame_w, frame_h, compact, mode='shrink', hAlign='LEFT', vAlign='TOP')]
        else:
            chosen_story = _build_os_story(1)

    doc.build(chosen_story, canvasmaker=_OSNumberedCanvas)
    return buf.getvalue()


def _generate_pure_service_order_docx_bytes(proposal, company):
    """Zero-dependency fallback OOXML (.docx) generator for Service Orders."""
    paragraphs = [
        (f'Ref.: Ordem de Serviço nº {proposal.reference_code}', True),
        (f'Empresa: {company.company_name}', True),
        *[(line.upper(), True) for line in get_proposal_header_lines(proposal)],
        (f'{proposal.city}, {format_date_ptbr(proposal.issue_date)}.', False),
        (proposal.title.upper(), True),
    ]
    for label, raw in [
        ('', proposal.intro_text),
        ('NORMAS REGULAMENTADORAS EXIGIDAS:', proposal.regulatory_norms),
        ('COMPOSIÇÃO/ESPECIFICAÇÕES TÉCNICAS:', proposal.technical_composition),
    ]:
        rendered = render_proposal_text(raw, proposal, company)
        if rendered:
            if label:
                paragraphs.append((label, True))
            for line in _split_lines(rendered):
                paragraphs.append((line, False))

    paragraphs.extend([
        (f'DATA DO ACEITE: {format_acceptance_date_br(proposal)}', True),
        (f'PRAZO DE RECEBIMENTO DO MATERIAL: {format_material_deadline_text(proposal)}', False),
        (f'PRAZO DE INSTALAÇÃO: {format_installation_deadline_text(proposal)}', False),
    ])
    os_obs = render_proposal_text(proposal.service_order_observations, proposal, company)
    if os_obs:
        paragraphs.append(('OBSERVAÇÕES DA ORDEM DE SERVIÇO:', True))
        for line in _split_lines(os_obs):
            paragraphs.append((line.upper(), True))

    p_xml = []
    for text, is_bold in paragraphs:
        rpr = '<w:rPr><w:b/></w:rPr>' if is_bold else ''
        p_xml.append(f'<w:p><w:r>{rpr}<w:t xml:space="preserve">{xml_escape(text)}</w:t></w:r></w:p>')

    def make_row(cells, bold=False):
        rpr = '<w:rPr><w:b/></w:rPr>' if bold else ''
        cells_xml = ''.join(
            f'<w:tc><w:p><w:r>{rpr}<w:t xml:space="preserve">{xml_escape(c)}</w:t></w:r></w:p></w:tc>'
            for c in cells
        )
        return f'<w:tr>{cells_xml}</w:tr>'

    os_tables_xml = []
    for tbl_data in get_proposal_tables(proposal):
        if tbl_data['has_dimensions_columns']:
            headers = ['Item', 'Largura', 'Altura', 'Qtd', 'm²', 'Descrição', 'OBS']
            rows_data = [
                [
                    str(i.order),
                    format_decimal_ptbr(i.width, 3) if i.width is not None else '-',
                    format_decimal_ptbr(i.height, 3) if i.height is not None else '-',
                    str(i.quantity),
                    format_decimal_ptbr(i.area_m2, 2) if i.area_m2 is not None else '-',
                    i.description,
                    '',
                ]
                for i in tbl_data['items']
            ]
        else:
            headers = ['Item', 'Qtd', 'Descrição', 'OBS']
            rows_data = [
                [str(i.order), str(i.quantity), i.description, '']
                for i in tbl_data['items']
            ]

        os_tables_xml.append(
            f'<w:p><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">{xml_escape(tbl_data["title"])}</w:t></w:r></w:p>'
            + '<w:tbl><w:tblPr><w:tblBorders>'
            '<w:top w:val="single" w:sz="4"/><w:left w:val="single" w:sz="4"/>'
            '<w:bottom w:val="single" w:sz="4"/><w:right w:val="single" w:sz="4"/>'
            '<w:insideH w:val="single" w:sz="4"/><w:insideV w:val="single" w:sz="4"/>'
            '</w:tblBorders></w:tblPr>'
            + make_row(headers, bold=True)
            + ''.join(make_row(r) for r in rows_data)
            + '</w:tbl>'
        )
    tbl_xml = ''.join(os_tables_xml)

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(p_xml)}{tbl_xml}<w:sectPr/></w:body></w:document>'
    )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        '</Relationships>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', content_types)
        zf.writestr('_rels/.rels', rels)
        zf.writestr('word/document.xml', document_xml)
    return buf.getvalue()


def generate_service_order_docx(proposal, company):
    """Generates an editable Word (.docx) Service Order document (continuous flow, no prices)."""
    try:
        from docx import Document
        from docx.enum.table import WD_TABLE_ALIGNMENT
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Mm, Pt
    except ImportError:
        return _generate_pure_service_order_docx_bytes(proposal, company)

    doc = Document()
    for section in doc.sections:
        section.page_width = Mm(210)
        section.page_height = Mm(297)
        section.top_margin = Mm(10)
        section.bottom_margin = Mm(10)
        section.left_margin = Mm(10)
        section.right_margin = Mm(10)
        section.header_distance = Mm(6)

        hdr = section.header
        hdr_tbl = hdr.add_table(rows=1, cols=2, width=Mm(190))
        hdr_left, hdr_right = hdr_tbl.rows[0].cells
        hp_l = hdr_left.paragraphs[0]
        r_ref = hp_l.add_run(f'Ref.: Ordem de Serviço nº {proposal.reference_code}')
        r_ref.bold = True
        r_ref.underline = True
        r_ref.font.size = Pt(11.5)

        hp_r = hdr_right.paragraphs[0]
        hp_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        _add_docx_field(hp_r, 'PAGE')
        r_dash = hp_r.add_run('-')
        r_dash.bold = True
        _add_docx_field(hp_r, 'NUMPAGES')

    normal_style = doc.styles['Normal']
    normal_style.font.name = 'Calibri'
    normal_style.font.size = Pt(9.5)
    normal_style.paragraph_format.space_before = Pt(0)
    normal_style.paragraph_format.space_after = Pt(2.5)
    normal_style.paragraph_format.line_spacing = 1.08

    header_tbl = doc.add_table(rows=1, cols=2)
    left_cell, right_cell = header_tbl.rows[0].cells
    logo_buf = _load_logo_png_bytes(company)
    if logo_buf is not None:
        try:
            left_cell.paragraphs[0].add_run().add_picture(logo_buf, width=Mm(26))
        except Exception:
            left_cell.paragraphs[0].add_run(company.company_name).bold = True
    else:
        left_cell.paragraphs[0].add_run(company.company_name).bold = True

    rp = right_cell.paragraphs[0]
    for line in get_proposal_header_lines(proposal):
        if line:
            run = rp.add_run(line.upper() + '\n')
            run.bold = True

    doc.add_paragraph(f'{proposal.city}, {format_date_ptbr(proposal.issue_date)}.')

    p_title = doc.add_paragraph()
    p_title.paragraph_format.space_before = Pt(3)
    p_title.paragraph_format.space_after = Pt(2)
    r_title = p_title.add_run(proposal.title.upper())
    r_title.bold = True
    r_title.underline = True

    intro = render_proposal_text(proposal.intro_text, proposal, company)
    if intro:
        p_intro = doc.add_paragraph(intro)
        p_intro.paragraph_format.first_line_indent = Mm(12.5)

    norms = render_proposal_text(proposal.regulatory_norms, proposal, company)
    if norms:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(2)
        p.add_run('NORMAS REGULAMENTADORAS EXIGIDAS:').underline = True
        for line in _split_lines(norms):
            clean = line.lstrip('-• ').strip()
            p_norm = doc.add_paragraph(f'-  {clean}')
            p_norm.paragraph_format.left_indent = Mm(4.5)
            p_norm.paragraph_format.first_line_indent = Mm(-4.5)
            p_norm.paragraph_format.space_after = Pt(1.5)

    comp = render_proposal_text(proposal.technical_composition, proposal, company)
    if comp:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(2)
        p.add_run('COMPOSIÇÃO/ESPECIFICAÇÕES TÉCNICAS:').underline = True
        for line in _split_lines(comp):
            doc.add_paragraph(line)

    meta_tbl = doc.add_table(rows=1, cols=1)
    meta_tbl.style = 'Table Grid'
    meta_cell = meta_tbl.rows[0].cells[0]
    mp = meta_cell.paragraphs[0]
    mp.paragraph_format.space_before = Pt(2)
    mp.paragraph_format.space_after = Pt(2)
    mp.add_run('DATA DO ACEITE: ').bold = True
    mp.add_run(f'{format_acceptance_date_br(proposal)}\n')
    mp.add_run('PRAZO DE RECEBIMENTO DO MATERIAL: ').bold = True
    mp.add_run(f'{format_material_deadline_text(proposal)}\n')
    mp.add_run('PRAZO DE INSTALAÇÃO: ').bold = True
    mp.add_run(format_installation_deadline_text(proposal))

    os_obs = render_proposal_text(proposal.service_order_observations, proposal, company)
    if os_obs:
        p_obs = doc.add_paragraph()
        p_obs.paragraph_format.space_before = Pt(4)
        p_obs.paragraph_format.space_after = Pt(2)
        r_obs = p_obs.add_run('OBSERVAÇÕES DA ORDEM DE SERVIÇO:')
        r_obs.bold = True
        r_obs.underline = True
        for line in _split_lines(os_obs):
            po_line = doc.add_paragraph()
            po_line.paragraph_format.space_before = Pt(0)
            po_line.paragraph_format.space_after = Pt(1.5)
            po_line.paragraph_format.line_spacing = 1.05
            ro_line = po_line.add_run(line.upper())
            ro_line.bold = True
            ro_line.font.size = Pt(9.5)

    doc.add_paragraph('')

    for tbl_idx, tbl_data in enumerate(get_proposal_tables(proposal)):
        if tbl_idx > 0:
            doc.add_paragraph('')
        items = tbl_data['items']
        cols = 7 if tbl_data['has_dimensions_columns'] else 4
        tbl = doc.add_table(rows=2, cols=cols)
        tbl.style = 'Table Grid'
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

        title_cell = tbl.rows[0].cells[0]
        title_cell.merge(tbl.rows[0].cells[-1])
        tp = title_cell.paragraphs[0]
        tp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        tp.add_run(tbl_data['title']).bold = True

        headers = (
            ['Item', 'Largura', 'Altura', 'Qtd', 'm²', 'Descrição', 'OBS']
            if tbl_data['has_dimensions_columns']
            else ['Item', 'Qtd', 'Descrição', 'OBS']
        )
        for idx, h in enumerate(headers):
            cp = tbl.rows[1].cells[idx].paragraphs[0]
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cp.add_run(h).bold = True

        for item in items:
            row_cells = tbl.add_row().cells
            if tbl_data['has_dimensions_columns']:
                vals = [
                    str(item.order),
                    format_decimal_ptbr(item.width, 3) if item.width is not None else '-',
                    format_decimal_ptbr(item.height, 3) if item.height is not None else '-',
                    str(item.quantity),
                    format_decimal_ptbr(item.area_m2, 2) if item.area_m2 is not None else '-',
                    item.description,
                    '',
                ]
            else:
                vals = [str(item.order), str(item.quantity), item.description, '']
            for idx, v in enumerate(vals):
                row_cells[idx].text = v

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
