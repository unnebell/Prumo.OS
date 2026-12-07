import io
import tempfile
import zipfile
from datetime import date
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image as PILImage

from clients.models import Client
from core.models import CompanySettings
from proposals.forms import ProposalForm
from proposals.models import (
    DEFAULT_COMPOSITION_TEXT,
    DEFAULT_IMPORTANT_NOTES,
    DEFAULT_INTRO_TEXT,
    NormPreset,
    Proposal,
    ProposalItem,
)
from proposals.services import add_business_days


class PrumoSystemTests(TestCase):
    def setUp(self):
        call_command('seed_prumo')

    def test_seed_creates_norms_and_sample_proposal(self):
        self.assertGreaterEqual(NormPreset.objects.count(), 8)
        proposal = Proposal.objects.get(reference_code='260K_26')
        self.assertEqual(proposal.total_value, Decimal('7650.00'))
        self.assertEqual(proposal.entry_value, Decimal('3825.00'))
        self.assertEqual(proposal.cash_value, Decimal('7260.00'))
        items = list(proposal.items.all())
        self.assertEqual(items[0].area_m2, Decimal('2.66'))
        self.assertEqual(items[1].area_m2, Decimal('1.90'))

    def test_dashboard_and_theme_switching(self):
        resp = self.client.get(reverse('core:dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Bem-vindo ao Prumo.OS')
        self.assertNotContains(resp, 'Galeria de Templates')

        resp_theme = self.client.post(reverse('core:switch_theme'), {'theme_mode': 'dark'})
        self.assertEqual(resp_theme.status_code, 302)
        self.assertEqual(CompanySettings.get_solo().theme_mode, 'dark')

        resp_custom = self.client.post(
            reverse('core:settings'),
            {
                'company_name': 'Prumo Vidros',
                'default_city': 'Belém',
                'signature_label': 'PRUMO',
                'theme_mode': 'custom',
                'primary_color': '#0f766e',
                'secondary_color': '#134e4a',
                'background_color': '#f0fdfa',
                'text_color': '#042f2e',
            },
        )
        self.assertEqual(resp_custom.status_code, 302)
        cfg = CompanySettings.get_solo()
        self.assertEqual(cfg.theme_mode, 'custom')
        self.assertEqual(cfg.primary_color, '#0f766e')

        resp_settings = self.client.get(reverse('core:settings'))
        self.assertEqual(resp_settings.status_code, 200)
        self.assertContains(resp_settings, reverse('core:reset_custom_theme'))

        resp_reset = self.client.post(reverse('core:reset_custom_theme'))
        self.assertEqual(resp_reset.status_code, 302)
        cfg.refresh_from_db()
        self.assertEqual(cfg.theme_mode, 'custom')
        for field, default_val in CompanySettings.DEFAULT_CUSTOM_COLORS.items():
            self.assertEqual(getattr(cfg, field), default_val)

    def test_client_crud(self):
        resp = self.client.post(
            reverse('clients:create'),
            {
                'name': 'Construtora Horizonte',
                'city': 'Belém',
                'state': 'PA',
                'address': 'Av. Nazaré, 100',
            },
        )
        self.assertEqual(resp.status_code, 302)
        client = Client.objects.get(name='Construtora Horizonte')
        resp_detail = self.client.get(reverse('clients:detail', args=[client.pk]))
        self.assertEqual(resp_detail.status_code, 200)

    def test_proposal_create_and_price_per_m2(self):
        resp_get = self.client.get(reverse('proposals:create'))
        self.assertEqual(resp_get.status_code, 200)
        self.assertNotContains(resp_get, 'Inserir dado automático no texto')
        self.assertNotContains(resp_get, 'intro-modality-selected')
        self.assertNotContains(resp_get, 'endverbatim')
        self.assertNotContains(resp_get, 'name="status"')
        self.assertContains(resp_get, 'placeholder="Ex: Esquadrias"')
        self.assertContains(resp_get, 'name="client_name"')
        self.assertContains(resp_get, DEFAULT_COMPOSITION_TEXT)
        self.assertContains(resp_get, 'Sistema Versatik TecVidro')
        self.assertContains(resp_get, 'Ideia Glass Nobre')
        self.assertContains(resp_get, 'Ideia Glass Elegance')
        self.assertContains(resp_get, 'data-line-filter="box"')
        self.assertContains(resp_get, 'comp-tab-btn')
        self.assertContains(resp_get, 'name="installments_count"')
        self.assertContains(resp_get, '9. A seguinte proposta fechada tem validade 12 meses')

        client = Client.objects.first()

        resp_prop = self.client.post(
            reverse('proposals:create'),
            {
                'reference_code': '261K_26',
                'client_name': client.name,
                'title': 'FORNECIMENTO DE BOX SUITE',
                'city': 'Belém',
                'issue_date': '2026-10-20',
                'intro_text': 'Proposta para {{cliente_nome}}.',
                'entry_percent': '50',
                'cash_discount_percent': '10',
                'material_deadline_days': '20',
                'installation_deadline_days': '15',
                'validity_days': '7',
                'table_title': 'Esquadrias',
                'has_dimensions_columns': 'on',
                'item_order[]': ['1'],
                'item_width[]': ['2,000'],
                'item_height[]': ['2,000'],
                'item_qty[]': ['2'],
                'item_desc[]': ['Box Elegance 8mm'],
                'item_price[]': ['5000,00'],
            },
        )
        self.assertEqual(resp_prop.status_code, 302)
        created_prop = Proposal.objects.get(reference_code='261K_26')
        self.assertEqual(created_prop.total_value, Decimal('5000.00'))
        self.assertEqual(created_prop.items.first().area_m2, Decimal('8.00'))
        self.assertEqual(created_prop.items.first().price_per_m2, Decimal('625.00'))

        resp_edit_m2 = self.client.get(reverse('proposals:edit', args=[created_prop.pk]))
        self.assertContains(resp_edit_m2, 'Valor / m² (R$)')
        self.assertContains(resp_edit_m2, 'name="item_price_m2[]"')
        self.assertContains(resp_edit_m2, 'live-avg-m2-display')
        self.assertContains(resp_edit_m2, '625,00')

        # Criação com cliente novo digitado diretamente e sem colunas de dimensões
        resp_blank = self.client.post(
            reverse('proposals:create'),
            {
                'reference_code': 'ZERO_01',
                'client_name': 'Cliente Novo Digitado',
                'client_building': 'Edifício Central',
                'client_address': 'Rua A, 10',
                'client_city': 'Belém',
                'client_state': 'PA',
                'title': 'CONSULTORIA AVULSA',
                'city': 'Ananindeua',
                'issue_date': '2026-10-21',
                'intro_text': 'Escopo livre para {{cliente_nome}}.',
                'entry_percent': '50',
                'cash_discount_percent': '5',
                'material_deadline_days': '10',
                'installation_deadline_days': '5',
                'validity_days': '15',
                'table_title': 'Serviços',
                'item_order[]': ['1'],
                'item_qty[]': ['1'],
                'item_desc[]': ['Projeto técnico'],
                'item_price[]': ['1200,00'],
            },
        )
        self.assertEqual(resp_blank.status_code, 302)
        blank_prop = Proposal.objects.get(reference_code='ZERO_01')
        self.assertFalse(blank_prop.has_dimensions_columns)
        self.assertEqual(blank_prop.client.name, 'Cliente Novo Digitado')
        self.assertEqual(blank_prop.client.building_or_reference, 'Edifício Central')
        self.assertIsNone(blank_prop.items.first().price_per_m2)

        # Fallback no backend calculando Valor Total a partir de item_price_m2[] quando item_price[] vem vazio
        resp_m2_calc = self.client.post(
            reverse('proposals:create'),
            {
                'reference_code': 'M2_CALC_01',
                'client_name': client.name,
                'title': 'TESTE M2',
                'city': 'Belém',
                'issue_date': '2026-10-22',
                'intro_text': 'Escopo m2.',
                'entry_percent': '50',
                'cash_discount_percent': '5',
                'material_deadline_days': '10',
                'installation_deadline_days': '5',
                'validity_days': '15',
                'table_title': 'Esquadrias',
                'has_dimensions_columns': 'on',
                'item_order[]': ['1'],
                'item_width[]': ['2,000'],
                'item_height[]': ['1,500'],
                'item_qty[]': ['2'],
                'item_desc[]': ['Painel vidro'],
                'item_price_m2[]': ['500,00'],
                'item_price[]': [''],
            },
        )
        self.assertEqual(resp_m2_calc.status_code, 302)
        m2_prop = Proposal.objects.get(reference_code='M2_CALC_01')
        self.assertEqual(m2_prop.total_value, Decimal('3000.00'))
        self.assertEqual(m2_prop.items.first().price_per_m2, Decimal('500.00'))

    def test_preview_pdf_and_docx_exports(self):
        proposal = Proposal.objects.get(reference_code='260K_26')

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                img_buf = io.BytesIO()
                PILImage.new('RGBA', (80, 80), (30, 64, 175, 255)).save(img_buf, format='PNG')
                logo_file = SimpleUploadedFile('ebbel_logo.png', img_buf.getvalue(), content_type='image/png')
                resp_logo = self.client.post(
                    reverse('core:settings'),
                    {
                        'company_name': 'EBBEL',
                        'default_city': 'Ananindeua',
                        'signature_label': 'EBBEL',
                        'theme_mode': 'light',
                        'primary_color': '#1e40af',
                        'secondary_color': '#0f172a',
                        'background_color': '#f8fafc',
                        'text_color': '#0f172a',
                        'logo': logo_file,
                    },
                )
                self.assertEqual(resp_logo.status_code, 302)
                cfg = CompanySettings.get_solo()
                self.assertTrue(bool(cfg.logo.name))

                resp_preview = self.client.get(reverse('proposals:preview', args=[proposal.pk]))
                self.assertEqual(resp_preview.status_code, 200)
                self.assertContains(resp_preview, 'SR. IGOR FLORENZANO')
                self.assertContains(resp_preview, 'Alumínio Hydro linha GoldSlim')
                self.assertContains(resp_preview, 'COMPOSIÇÃO/ESPECIFICAÇÕES TÉCNICAS:')
                self.assertContains(resp_preview, 'a4-intro')
                self.assertContains(resp_preview, 'a4-note-item')
                self.assertContains(resp_preview, 'a4-norm-item')
                self.assertContains(resp_preview, 'a4-norm-dash')
                self.assertContains(resp_preview, 'a4-pages-container')
                self.assertContains(resp_preview, 'data-ref-code="260K_26"')
                self.assertContains(resp_preview, cfg.logo.url)
                self.assertContains(resp_preview, 'R$ 7.650,00')
                self.assertContains(resp_preview, '20 dias úteis após o aceite.')
                self.assertContains(
                    resp_preview,
                    '15 dias úteis após recebimento de material, de acordo com o cronograma da obra e vãos prontos.',
                )
                self.assertNotContains(resp_preview, '(previsão:')

                resp_pdf = self.client.get(reverse('proposals:pdf', args=[proposal.pk]))
                self.assertEqual(resp_pdf.status_code, 200)
                self.assertEqual(resp_pdf['Content-Type'], 'application/pdf')
                self.assertTrue(resp_pdf.content.startswith(b'%PDF'))
                self.assertIn(b'/Count 2', resp_pdf.content)

                resp_docx = self.client.get(reverse('proposals:docx', args=[proposal.pk]))
                self.assertEqual(resp_docx.status_code, 200)
                self.assertIn('wordprocessingml.document', resp_docx['Content-Type'])
                with zipfile.ZipFile(io.BytesIO(resp_docx.content)) as zf:
                    names = zf.namelist()
                    self.assertIn('word/document.xml', names)
                    self.assertTrue(any(n.startswith('word/media/') for n in names))
                    xml_content = zf.read('word/document.xml').decode('utf-8')
                    self.assertIn('COMPOSIÇÃO/ESPECIFICAÇÕES TÉCNICAS:', xml_content)
                    self.assertIn('IGOR FLORENZANO', xml_content)
                    self.assertIn(
                        '15 dias úteis após recebimento de material, de acordo com o cronograma da obra e vãos prontos.',
                        xml_content,
                    )
                    self.assertNotIn('(previsão:', xml_content)
                    self.assertIn('w:val="19"', xml_content)
                    self.assertIn('<w:br w:type="page"/>', xml_content)
                    br_pos = xml_content.index('<w:br w:type="page"/>')
                    self.assertLess(xml_content.index('INFORMAÇÕES IMPORTANTES:'), br_pos)
                    self.assertGreater(xml_content.rindex(proposal.table_title), br_pos)
                    self.assertIn('<w:tbl>', xml_content[br_pos:])
                    header_xml = zf.read('word/header1.xml').decode('utf-8')
                    self.assertIn('260K_26', header_xml)
                    self.assertIn('PAGE', header_xml)
                    self.assertIn('NUMPAGES', header_xml)

                # Mesmo com escopo longo, o PDF mantém o escopo inteiro na página 1 e a tabela na página 2
                orig_norms = proposal.regulatory_norms
                orig_notes = proposal.important_notes
                proposal.regulatory_norms = '\n'.join([f'- ABNT NBR {10000 + i} - Norma técnica extendida item {i}.' for i in range(18)])
                proposal.important_notes = orig_notes + '\n' + '\n'.join([f'{10 + i}. Cláusula adicional extensa número {i}.' for i in range(10)])
                proposal.save()
                resp_long_pdf = self.client.get(reverse('proposals:pdf', args=[proposal.pk]))
                self.assertEqual(resp_long_pdf.status_code, 200)
                self.assertIn(b'/Count 2', resp_long_pdf.content)
                proposal.regulatory_norms = orig_norms
                proposal.important_notes = orig_notes
                proposal.save()

        # Parcelamento do restante (entrada 30% + restante em 3x)
        proposal.entry_percent = Decimal('30.00')
        proposal.installments_count = 3
        proposal.save()
        self.assertEqual(proposal.entry_value, Decimal('2295.00'))
        self.assertEqual(proposal.remaining_value, Decimal('5355.00'))
        self.assertEqual(proposal.installment_value, Decimal('1785.00'))

        resp_inst = self.client.get(reverse('proposals:preview', args=[proposal.pk]))
        self.assertContains(resp_inst, 'dividido em')
        self.assertContains(resp_inst, '3x')
        self.assertContains(resp_inst, 'R$ 1.785,00')

        resp_inst_docx = self.client.get(reverse('proposals:docx', args=[proposal.pk]))
        with zipfile.ZipFile(io.BytesIO(resp_inst_docx.content)) as zf:
            xml_inst = zf.read('word/document.xml').decode('utf-8')
            self.assertIn('3x de R$ 1.785,00', xml_inst)

        # Entrada 0% com 4 parcelas -> Pagamento parcelado em 4 vezes no valor de R$ ...
        proposal.entry_percent = Decimal('0.00')
        proposal.installments_count = 4
        proposal.save()
        self.assertEqual(proposal.installment_value, Decimal('1912.50'))
        resp_zero = self.client.get(reverse('proposals:preview', args=[proposal.pk]))
        self.assertContains(resp_zero, 'Pagamento parcelado em')
        self.assertContains(resp_zero, 'vezes no valor de')
        self.assertContains(resp_zero, 'R$ 1.912,50')

        resp_zero_docx = self.client.get(reverse('proposals:docx', args=[proposal.pk]))
        with zipfile.ZipFile(io.BytesIO(resp_zero_docx.content)) as zf:
            xml_zero = zf.read('word/document.xml').decode('utf-8')
            self.assertIn('Pagamento parcelado em 4 vezes no valor de R$ 1.912,50', xml_zero)

        # Listagens e dashboard formatados com separador de milhar
        resp_list = self.client.get(reverse('proposals:list'))
        self.assertContains(resp_list, 'R$ 7.650,00')
        resp_dash = self.client.get(reverse('core:dashboard'))
        self.assertContains(resp_dash, 'R$ 7.650,00')

    def test_non_negative_validation_business_days_and_norm_presets(self):
        client = Client.objects.first()
        # Rejeita valores negativos no formulário
        bad_form = ProposalForm(data={
            'reference_code': 'NEG_01',
            'client': client.pk,
            'title': 'Teste Negativo',
            'city': 'Belém',
            'issue_date': '2026-10-13',
            'status': 'draft',
            'entry_percent': '50',
            'cash_discount_percent': '5',
            'custom_cash_value': '-0.04',
            'material_deadline_days': '20',
            'installation_deadline_days': '15',
            'validity_days': '5',
            'table_title': 'Esquadrias',
        })
        self.assertFalse(bad_form.is_valid())
        self.assertIn('custom_cash_value', bad_form.errors)

        # Aceita valor formatado com pontuação de milhar brasileira
        good_form = ProposalForm(data={
            'reference_code': 'MIL_01',
            'client_name': client.name,
            'title': 'Teste Milhar',
            'city': 'Belém',
            'issue_date': '2026-10-13',
            'entry_percent': '50',
            'installments_count': '1',
            'cash_discount_percent': '5',
            'custom_cash_value': '7.260,00',
            'material_deadline_days': '20',
            'installation_deadline_days': '15',
            'validity_days': '5',
            'table_title': 'Esquadrias',
        })
        self.assertTrue(good_form.is_valid(), good_form.errors)
        self.assertEqual(good_form.cleaned_data['custom_cash_value'], Decimal('7260.00'))

        # Porcentagens aceitam apenas números inteiros (rejeita 0.0005 / 5.5)
        frac_form = ProposalForm(data={
            'reference_code': 'FRAC_01',
            'client_name': client.name,
            'title': 'Teste Decimal',
            'city': 'Belém',
            'issue_date': '2026-10-13',
            'entry_percent': '0.0005',
            'installments_count': '1',
            'cash_discount_percent': '5.5',
            'material_deadline_days': '20',
            'installation_deadline_days': '15',
            'validity_days': '5',
            'table_title': 'Esquadrias',
        })
        self.assertFalse(frac_form.is_valid())
        self.assertIn('entry_percent', frac_form.errors)
        self.assertIn('cash_discount_percent', frac_form.errors)

        int_form = ProposalForm(data={
            'reference_code': 'INT_01',
            'client_name': client.name,
            'title': 'Teste Inteiro',
            'city': 'Belém',
            'issue_date': '2026-10-13',
            'entry_percent': '17',
            'installments_count': '2',
            'cash_discount_percent': '2',
            'material_deadline_days': '20',
            'installation_deadline_days': '15',
            'validity_days': '5',
            'table_title': 'Esquadrias',
        })
        self.assertTrue(int_form.is_valid(), int_form.errors)
        self.assertEqual(int_form.cleaned_data['entry_percent'], 17)
        self.assertEqual(int_form.cleaned_data['cash_discount_percent'], 2)

        # Item nunca fica negativo mesmo se salvo diretamente
        proposal = Proposal.objects.get(reference_code='260K_26')
        proposal.entry_percent = Decimal('17.00')
        proposal.cash_discount_percent = Decimal('2.00')
        proposal.save()
        resp_edit = self.client.get(reverse('proposals:edit', args=[proposal.pk]))
        self.assertContains(resp_edit, 'value="17"')
        self.assertContains(resp_edit, 'step="1"')
        self.assertContains(resp_edit, 'data-integer-only="1"')
        item = ProposalItem.objects.create(
            proposal=proposal,
            order=9,
            width=Decimal('-1.500'),
            height=Decimal('2.000'),
            quantity=1,
            description='Teste clamp',
            total_price=Decimal('-100.00'),
        )
        self.assertEqual(item.width, Decimal('0.000'))
        self.assertEqual(item.total_price, Decimal('0.00'))

        # Cálculo de dias úteis (sexta 16/10/2026 + 2 dias úteis = terça 20/10/2026)
        self.assertEqual(add_business_days(date(2026, 10, 16), 2), date(2026, 10, 20))
        self.assertEqual(proposal.material_estimated_date, date(2026, 11, 10))
        self.assertEqual(proposal.installation_estimated_date, date(2026, 12, 1))

        # Presets de normas ABNT populados e renderizados na criação de proposta
        slugs = set(NormPreset.objects.values_list('slug', flat=True))
        for expected in [
            'fechamento_sacada',
            'guarda_corpo',
            'portas_janelas_externas',
            'portas_janelas_internas',
            'pele_de_vidro',
            'brise',
            'vidro_laminado',
        ]:
            self.assertIn(expected, slugs)

        all_norms_text = '\n'.join(NormPreset.objects.values_list('norms_text', flat=True))
        for removed_code in ['14125', '15575', '12609', '6123']:
            self.assertNotIn(removed_code, all_norms_text)
        self.assertIn('- ABNT NBR 14697/2001 – Vidro Laminado.', all_norms_text)

        # Normas compartilhadas devem ter texto idêntico entre serviços (sem duplicação)
        sacada = NormPreset.objects.get(slug='fechamento_sacada')
        guarda = NormPreset.objects.get(slug='guarda_corpo')
        nbr7199_sacada = [l for l in sacada.norms_text.splitlines() if '7199' in l][0]
        nbr7199_guarda = [l for l in guarda.norms_text.splitlines() if '7199' in l][0]
        self.assertEqual(nbr7199_sacada, nbr7199_guarda)

        resp_new = self.client.get(reverse('proposals:create'))
        self.assertContains(resp_new, 'Fechamento de Sacada')
        self.assertContains(resp_new, 'Brise')
        self.assertContains(resp_new, 'Vidro Laminado')
        self.assertContains(resp_new, '- ABNT NBR 14697/2001 – Vidro Laminado.')
        self.assertContains(resp_new, DEFAULT_INTRO_TEXT)
        self.assertContains(resp_new, DEFAULT_IMPORTANT_NOTES[:50])
        self.assertContains(resp_new, 'Somente Fornecimento')
        self.assertContains(resp_new, 'Somente Instalação')
        self.assertContains(resp_new, 'Fornecimento e Instalação')
        self.assertNotContains(resp_new, 'intro-modality-selected')

    def test_import_spreadsheet_clipboard_and_xlsx(self):
        tsv_text = (
            "Item\tLargura\tAltura\tQtd\tm²\tDescrição\tValor Total\n"
            "1\t1,400\t1,900\t1\t2,66\tBox Nobre 8mm\tR$ 4.130,00\n"
            "Total\t\t\t\t\t\tR$ 4.130,00\n"
        )
        resp_paste = self.client.post(reverse('proposals:import_spreadsheet'), {'raw_text': tsv_text})
        self.assertEqual(resp_paste.status_code, 200)
        items = resp_paste.json()['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['width'], '1,400')
        self.assertEqual(items[0]['description'], 'Box Nobre 8mm')
        self.assertEqual(items[0]['total_price'], '4.130,00')

        # Cria um .xlsx mínimo em memória e testa o upload
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as zf:
            zf.writestr(
                'xl/sharedStrings.xml',
                '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<si><t>Janela Maxiar</t></si>'
                '</sst>',
            )
            zf.writestr(
                'xl/worksheets/sheet1.xml',
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                '<row r="1">'
                '<c r="A1"><v>1</v></c>'
                '<c r="B1"><v>1.2</v></c>'
                '<c r="C1"><v>1.5</v></c>'
                '<c r="D1"><v>2</v></c>'
                '<c r="E1"><v>3.6</v></c>'
                '<c r="F1" t="s"><v>0</v></c>'
                '<c r="G1"><v>2500</v></c>'
                '</row>'
                '</sheetData></worksheet>',
            )
        xlsx_file = SimpleUploadedFile('orcamento.xlsx', buf.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        resp_xlsx = self.client.post(reverse('proposals:import_spreadsheet'), {'file': xlsx_file})
        self.assertEqual(resp_xlsx.status_code, 200)
        xlsx_items = resp_xlsx.json()['items']
        self.assertEqual(len(xlsx_items), 1)
        self.assertEqual(xlsx_items[0]['description'], 'Janela Maxiar')
        self.assertEqual(xlsx_items[0]['total_price'], '2.500,00')

    def test_proposal_delete_flow_and_action_bar(self):
        proposal = Proposal.objects.get(reference_code='260K_26')
        delete_url = reverse('proposals:delete', args=[proposal.pk])

        for page_url in [
            reverse('proposals:list'),
            reverse('core:dashboard'),
            reverse('clients:detail', args=[proposal.client.pk]),
            reverse('proposals:preview', args=[proposal.pk]),
        ]:
            resp = self.client.get(page_url)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, delete_url)
            if page_url != reverse('proposals:preview', args=[proposal.pk]):
                self.assertContains(resp, 'proposal-actions')

        # Redirecionamento seguro quando next é externo deve voltar para proposals:list
        client = proposal.client
        temp1 = Proposal.objects.create(reference_code='DEL_01', client=client, title='Para excluir 1')
        resp_ext = self.client.post(
            reverse('proposals:delete', args=[temp1.pk]),
            {'next': 'https://evil.example/phish'},
        )
        self.assertRedirects(resp_ext, reverse('proposals:list'))
        self.assertFalse(Proposal.objects.filter(pk=temp1.pk).exists())

        # Redirecionamento para next local válido deve ser respeitado
        temp2 = Proposal.objects.create(reference_code='DEL_02', client=client, title='Para excluir 2')
        dash_url = reverse('core:dashboard')
        resp_local = self.client.post(
            reverse('proposals:delete', args=[temp2.pk]),
            {'next': dash_url},
        )
        self.assertRedirects(resp_local, dash_url)
        self.assertFalse(Proposal.objects.filter(pk=temp2.pk).exists())
