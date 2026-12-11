import io
import re
import tempfile
import zipfile
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image as PILImage

from clients.models import Client, ConstructionCompany, Enterprise
from core.models import CompanySettings
from proposals.forms import ProposalForm
from proposals.models import (
    DEFAULT_COMPOSITION_TEXT,
    DEFAULT_IMPORTANT_NOTES,
    DEFAULT_INTRO_TEXT,
    NormPreset,
    Proposal,
    ProposalItem,
    ProposalLog,
)
from proposals.services import add_business_days

User = get_user_model()


class PrumoSystemTests(TestCase):
    def setUp(self):
        call_command('seed_prumo')
        self.auth_user = User.objects.get(username='Kauã')
        self.client.force_login(self.auth_user)

    def _create_sample_proposal(self):
        client = Client.objects.create(
            name='SR. IGOR FLORENZANO',
            building_or_reference='EDIFICIO TESTE',
            address='RUA TESTE, 100',
            neighborhood='CENTRO',
            city='BELÉM',
            state='PA',
        )
        proposal = Proposal.objects.create(
            reference_code='260K_26',
            client=client,
            title='FORNECIMENTO DE BOX',
            city='Ananindeua',
            issue_date=date(2026, 10, 13),
            status='sent',
            intro_text=DEFAULT_INTRO_TEXT,
            regulatory_norms='- ABNT NBR 7199 - Vidros na Construção Civil – Projeto, execução e aplicações.',
            technical_composition=DEFAULT_COMPOSITION_TEXT,
            important_notes=DEFAULT_IMPORTANT_NOTES,
            entry_percent=Decimal('50.00'),
            cash_discount_percent=Decimal('5.00'),
            custom_cash_value=None,
            material_deadline_days=20,
            installation_deadline_days=15,
            validity_days=5,
            table_title='Esquadrias',
            has_dimensions_columns=True,
        )
        ProposalItem.objects.create(
            proposal=proposal,
            order=1,
            width=Decimal('1.400'),
            height=Decimal('1.900'),
            quantity=1,
            description='Item teste 1',
            total_price=Decimal('4130.00'),
        )
        ProposalItem.objects.create(
            proposal=proposal,
            order=2,
            width=Decimal('1.000'),
            height=Decimal('1.900'),
            quantity=1,
            description='Item teste 2',
            total_price=Decimal('3520.00'),
        )
        return client, proposal

    def test_seed_creates_norms_without_sample_clients_or_proposals(self):
        self.assertGreaterEqual(NormPreset.objects.count(), 8)
        self.assertEqual(Client.objects.count(), 0)
        self.assertEqual(Proposal.objects.count(), 0)
        _, proposal = self._create_sample_proposal()
        self.assertEqual(proposal.tables_total_value, Decimal('7650.00'))
        self.assertEqual(proposal.total_value, Decimal('7650.00'))
        self.assertEqual(proposal.entry_value, Decimal('3825.00'))
        self.assertEqual(proposal.cash_value, Decimal('7267.50'))
        items = list(proposal.items.all())
        self.assertEqual(items[0].area_m2, Decimal('2.66'))
        self.assertEqual(items[1].area_m2, Decimal('1.90'))

    def test_dashboard_and_theme_switching(self):
        resp = self.client.get(reverse('core:dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Bem-vindo ao Prumo.OS')
        self.assertNotContains(resp, 'Galeria de Templates')
        self.assertContains(resp, 'title="Tema Claro"')
        self.assertContains(resp, 'title="Tema Escuro"')
        self.assertNotContains(resp, 'value="custom"')

        resp_theme = self.client.post(reverse('core:switch_theme'), {'theme_mode': 'dark'})
        self.assertEqual(resp_theme.status_code, 302)
        self.auth_user.profile.refresh_from_db()
        self.assertEqual(self.auth_user.profile.theme_mode, 'dark')
        # Outro usuário continua no tema padrão branco ('light')
        silvio = User.objects.get(username='Silvio')
        self.assertEqual(silvio.profile.theme_mode, 'light')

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
        igor, _ = self._create_sample_proposal()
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

        resp_list = self.client.get(reverse('clients:list'))
        self.assertEqual(resp_list.status_code, 200)
        self.assertContains(resp_list, reverse('clients:delete', args=[client.pk]))
        self.assertContains(resp_list, 'action-btn-danger')

        # Exclui cliente sem propostas pela listagem
        resp_del_ok = self.client.post(
            reverse('clients:delete', args=[client.pk]),
            {'next': reverse('clients:list')},
        )
        self.assertRedirects(resp_del_ok, reverse('clients:list'))
        self.assertFalse(Client.objects.filter(pk=client.pk).exists())

        # Cliente com proposta vinculada não é excluído e volta para clients:list quando next=list
        resp_del_blocked = self.client.post(
            reverse('clients:delete', args=[igor.pk]),
            {'next': reverse('clients:list')},
        )
        self.assertRedirects(resp_del_blocked, reverse('clients:list'))
        self.assertTrue(Client.objects.filter(pk=igor.pk).exists())

    def test_proposal_create_and_price_per_m2(self):
        client, _ = self._create_sample_proposal()
        resp_get = self.client.get(reverse('proposals:create'))
        self.assertEqual(resp_get.status_code, 200)
        self.assertNotContains(resp_get, 'Inserir dado automático no texto')
        self.assertNotContains(resp_get, 'intro-modality-selected')
        self.assertNotContains(resp_get, 'endverbatim')
        self.assertNotContains(resp_get, 'name="status"')
        self.assertContains(resp_get, 'name="client_name"')
        self.assertContains(resp_get, DEFAULT_COMPOSITION_TEXT)
        self.assertContains(resp_get, 'Sistema Versatik TecVidro')
        self.assertContains(resp_get, 'Ideia Glass Nobre')
        self.assertContains(resp_get, 'Ideia Glass Elegance')
        self.assertContains(resp_get, 'data-line-filter="box"')
        self.assertContains(resp_get, 'comp-tab-btn')
        self.assertContains(resp_get, '9. A seguinte proposta fechada tem validade 12 meses')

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

        resp_edit_m2 = self.client.get(reverse('proposals:tables_edit', args=[created_prop.pk]))
        self.assertContains(resp_edit_m2, 'Valor / m² (R$)')
        self.assertContains(resp_edit_m2, 'name="item_price_m2[]"')
        self.assertContains(resp_edit_m2, 'placeholder="Ex: Esquadrias, Pele de Vidro..."')
        self.assertNotContains(resp_edit_m2, 'live-avg-m2-display')
        self.assertContains(resp_edit_m2, '625,00')

        resp_payment_step = self.client.get(reverse('proposals:payment_edit', args=[created_prop.pk]))
        self.assertContains(resp_payment_step, 'name="installments_count"')

        # Criação com cliente novo digitado diretamente e sem colunas de dimensões (via Etapa 2)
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
            },
        )
        self.assertEqual(resp_blank.status_code, 302)
        blank_prop = Proposal.objects.get(reference_code='ZERO_01')
        resp_blank_tbl = self.client.post(
            reverse('proposals:tables_edit', args=[blank_prop.pk]),
            {
                'table_key[]': ['t1'],
                'table_title[]': ['Serviços'],
                'table_role[]': ['main'],
                'table_has_dims[]': ['0'],
                'item_table_key[]': ['t1'],
                'item_order[]': ['1'],
                'item_qty[]': ['1'],
                'item_desc[]': ['Projeto técnico'],
                'item_price[]': ['1200,00'],
            },
        )
        self.assertEqual(resp_blank_tbl.status_code, 302)
        blank_prop.refresh_from_db()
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
        _, proposal = self._create_sample_proposal()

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
                self.assertNotContains(resp_preview, 'Logo / Empresa')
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
                self.assertContains(
                    resp_preview,
                    '- Entrada de <b>50%</b> (<b>R$ 3.825,00</b>) e restante na entrega.',
                )
                self.assertContains(
                    resp_preview,
                    '- Pagamento à vista no ato do aceite com <b>5%</b> de desconto: <b>R$ 7.267,50</b>.',
                )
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
                    xml_plain = re.sub(r'<[^>]+>', '', xml_content)
                    self.assertIn('COMPOSIÇÃO/ESPECIFICAÇÕES TÉCNICAS:', xml_content)
                    self.assertIn('- Entrada de 50% (R$ 3.825,00) e restante na entrega.', xml_plain)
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
        self.assertContains(
            resp_inst,
            '- Entrada de <b>30%</b> (<b>R$ 2.295,00</b>) e restante em <b>3</b> parcelas de <b>R$ 1.785,00</b>.',
        )

        resp_inst_docx = self.client.get(reverse('proposals:docx', args=[proposal.pk]))
        with zipfile.ZipFile(io.BytesIO(resp_inst_docx.content)) as zf:
            xml_inst = re.sub(r'<[^>]+>', '', zf.read('word/document.xml').decode('utf-8'))
            self.assertIn('3 parcelas de R$ 1.785,00.', xml_inst)

        # Entrada 0% com 4 parcelas -> Pagamento parcelado em 4 vezes de R$ ...
        proposal.entry_percent = Decimal('0.00')
        proposal.installments_count = 4
        proposal.save()
        self.assertEqual(proposal.installment_value, Decimal('1912.50'))
        resp_zero = self.client.get(reverse('proposals:preview', args=[proposal.pk]))
        self.assertContains(
            resp_zero,
            '- Pagamento parcelado em <b>4</b> vezes de <b>R$ 1.912,50</b>.',
        )

        resp_zero_docx = self.client.get(reverse('proposals:docx', args=[proposal.pk]))
        with zipfile.ZipFile(io.BytesIO(resp_zero_docx.content)) as zf:
            xml_zero = re.sub(r'<[^>]+>', '', zf.read('word/document.xml').decode('utf-8'))
            self.assertIn('Pagamento parcelado em 4 vezes de R$ 1.912,50.', xml_zero)

        # Listagens e dashboard formatados com separador de milhar
        resp_list = self.client.get(reverse('proposals:list'))
        self.assertContains(resp_list, 'R$ 7.650,00')
        resp_dash = self.client.get(reverse('core:dashboard'))
        self.assertContains(resp_dash, 'R$ 7.650,00')

    def test_non_negative_validation_business_days_and_norm_presets(self):
        client, proposal = self._create_sample_proposal()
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
        proposal.entry_percent = Decimal('17.00')
        proposal.cash_discount_percent = Decimal('2.00')
        proposal.save()
        resp_edit = self.client.get(reverse('proposals:payment_edit', args=[proposal.pk]))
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
        _, proposal = self._create_sample_proposal()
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

    def test_auth_fixed_users_new_user_and_audit_logs(self):
        # Visitante não autenticado é redirecionado para a tela de login
        self.client.logout()
        resp_anon = self.client.get(reverse('core:dashboard'))
        self.assertEqual(resp_anon.status_code, 302)
        self.assertIn(reverse('core:login'), resp_anon['Location'])

        resp_login_page = self.client.get(reverse('core:login'))
        self.assertEqual(resp_login_page.status_code, 200)
        self.assertContains(resp_login_page, 'prumo_logo.png')
        self.assertContains(resp_login_page, 'data-theme="light"')
        self.assertContains(resp_login_page, 'toggle-password-btn')
        self.assertContains(resp_login_page, 'data-login-theme="dark"')
        self.assertNotContains(resp_login_page, 'Acesso ao Sistema')
        self.assertNotContains(resp_login_page, 'Ex: 00 ou Silvio')
        self.assertContains(resp_login_page, 'Usuário não encontrado')
        self.assertContains(resp_login_page, 'login-users-map')
        self.assertContains(resp_login_page, 'login-user-preview')
        self.assertContains(resp_login_page, '"00": "admin"')
        self.assertContains(resp_login_page, '"01": "Silvio"')
        self.assertContains(resp_login_page, '"02": "Marcilene"')

        resp_missing_user = self.client.post(
            reverse('core:login'),
            {'identifier': '99', 'password': '123'},
        )
        self.assertContains(resp_missing_user, 'ID ou usuário não encontrado.')

        # Os usuários fixos conseguem acessar por ID e por usuário
        for identifier, password in [
            ('00', '@Admin2026'),
            ('01', '@Silvio2026'),
            ('Marcilene', '@Marcilene2026'),
            ('03', '@Kauã2026'),
            ('Solange', '@Solange2026'),
        ]:
            resp_login = self.client.post(
                reverse('core:login'),
                {'identifier': identifier, 'password': password},
            )
            self.assertRedirects(resp_login, reverse('core:dashboard'))
            self.client.post(reverse('core:logout'))

        # Usuário comum não cria usuários; apenas o admin (00 - admin) cria, edita e exclui
        silvio = User.objects.get(username='Silvio')
        self.client.force_login(silvio)
        self.client.post(
            reverse('core:users'),
            {'code': '05', 'username': 'Visitante05', 'password': '@User2026'},
        )
        self.assertFalse(User.objects.filter(username='Visitante05').exists())

        admin = User.objects.get(username='admin')
        self.client.force_login(admin)
        resp_new_user = self.client.post(
            reverse('core:users'),
            {'code': '05', 'username': 'Visitante05', 'password': '@User2026'},
        )
        self.assertRedirects(resp_new_user, reverse('core:users'))
        visitante = User.objects.get(username='Visitante05')
        self.client.post(reverse('core:logout'))

        resp_new_login = self.client.post(
            reverse('core:login'),
            {'identifier': '05', 'password': '@User2026'},
        )
        self.assertRedirects(resp_new_login, reverse('core:dashboard'))

        # Admin edita e exclui o usuário criado (Silvio não consegue excluir)
        self.client.force_login(silvio)
        self.client.post(reverse('core:user_delete', args=[visitante.pk]))
        self.assertTrue(User.objects.filter(pk=visitante.pk).exists())

        self.client.force_login(admin)
        resp_edit_user = self.client.post(
            reverse('core:user_edit', args=[visitante.pk]),
            {'code': '05', 'username': 'Visitante05Editado', 'is_active': 'on'},
        )
        self.assertRedirects(resp_edit_user, reverse('core:users'))
        visitante.refresh_from_db()
        self.assertEqual(visitante.username, 'Visitante05Editado')

        resp_del_user = self.client.post(reverse('core:user_delete', args=[visitante.pk]))
        self.assertRedirects(resp_del_user, reverse('core:users'))
        self.assertFalse(User.objects.filter(pk=visitante.pk).exists())

        # Separação por usuário criador e logs de criação, atualização, duplicação e exclusão
        self.client.force_login(silvio)
        resp_create = self.client.post(
            reverse('proposals:create'),
            {
                'reference_code': 'LOG_01',
                'client_name': 'Cliente Auditoria',
                'title': 'ESQUADRIAS LOG',
                'city': 'Ananindeua',
                'issue_date': '2026-10-25',
                'intro_text': DEFAULT_INTRO_TEXT,
                'entry_percent': '50',
                'cash_discount_percent': '5',
                'material_deadline_days': '20',
                'installation_deadline_days': '15',
                'validity_days': '5',
                'table_title': 'Esquadrias',
                'has_dimensions_columns': 'on',
                'item_order[]': ['1'],
                'item_width[]': ['1,000'],
                'item_height[]': ['1,000'],
                'item_qty[]': ['1'],
                'item_desc[]': ['Item log'],
                'item_price[]': ['1000,00'],
            },
        )
        self.assertEqual(resp_create.status_code, 302)
        prop = Proposal.objects.get(reference_code='LOG_01')
        self.assertEqual(prop.created_by, silvio)

        # Filtro por usuário criador na lista de propostas
        resp_filter = self.client.get(reverse('proposals:list'), {'user': str(silvio.pk)})
        self.assertContains(resp_filter, 'LOG_01')
        self.assertContains(resp_filter, '01 - Silvio')

        # Kauã atualiza a proposta
        kaua = User.objects.get(username='Kauã')
        self.client.force_login(kaua)
        resp_edit = self.client.post(
            reverse('proposals:edit', args=[prop.pk]),
            {
                'reference_code': 'LOG_01',
                'client_name': 'Cliente Auditoria',
                'title': 'ESQUADRIAS LOG EDITADA',
                'city': 'Ananindeua',
                'issue_date': '2026-10-25',
                'intro_text': DEFAULT_INTRO_TEXT,
                'entry_percent': '50',
                'cash_discount_percent': '5',
                'material_deadline_days': '20',
                'installation_deadline_days': '15',
                'validity_days': '5',
                'table_title': 'Esquadrias',
                'has_dimensions_columns': 'on',
                'item_order[]': ['1'],
                'item_width[]': ['1,000'],
                'item_height[]': ['1,000'],
                'item_qty[]': ['1'],
                'item_desc[]': ['Item log editado'],
                'item_price[]': ['1500,00'],
            },
        )
        self.assertEqual(resp_edit.status_code, 302)
        prop.refresh_from_db()
        self.assertEqual(prop.updated_by, kaua)

        # Marcilene duplica a proposta
        marcilene = User.objects.get(username='Marcilene')
        self.client.force_login(marcilene)
        self.client.post(reverse('proposals:duplicate', args=[prop.pk]))

        # Solange exclui a proposta original
        solange = User.objects.get(username='Solange')
        self.client.force_login(solange)
        self.client.post(reverse('proposals:delete', args=[prop.pk]))
        self.assertFalse(Proposal.objects.filter(pk=prop.pk).exists())

        # Logs preservados inclusive após exclusão
        actions_by_user = list(
            ProposalLog.objects.order_by('id').values_list('action', 'user_label', 'proposal_reference')
        )
        self.assertIn(('created', '01 - Silvio', 'LOG_01'), actions_by_user)
        self.assertIn(('updated', '03 - Kauã', 'LOG_01'), actions_by_user)
        self.assertTrue(any(a == 'duplicated' and u == '02 - Marcilene' for a, u, _ in actions_by_user))
        self.assertIn(('deleted', '04 - Solange', 'LOG_01'), actions_by_user)

        resp_logs = self.client.get(reverse('proposals:logs'))
        self.assertEqual(resp_logs.status_code, 200)
        self.assertContains(resp_logs, '01 - Silvio')
        self.assertContains(resp_logs, '03 - Kauã')
        self.assertContains(resp_logs, '04 - Solange')

        # Usuário comum não limpa logs; apenas admin limpa tudo
        self.client.force_login(silvio)
        self.client.post(reverse('proposals:logs_clear'))
        self.assertGreater(ProposalLog.objects.count(), 0)

        self.client.force_login(admin)
        resp_clear = self.client.post(reverse('proposals:logs_clear'))
        self.assertRedirects(resp_clear, reverse('proposals:logs'))
        self.assertEqual(ProposalLog.objects.count(), 0)

    def test_multiple_recipients_prefixes_and_optional_contacts(self):
        resp_form = self.client.get(reverse('proposals:create'))
        self.assertEqual(resp_form.status_code, 200)
        self.assertNotContains(resp_form, 'data-comp-count')
        self.assertContains(resp_form, 'class="proposal-editor" autocomplete="off"')
        self.assertContains(resp_form, 'class="req-star"')
        self.assertContains(resp_form, 'Solicitante responsável')
        self.assertContains(resp_form, 'Telefone e e-mail são opcionais, se ficarem em branco, não aparecem na proposta.')
        self.assertContains(resp_form, 'id="recipients-validation-alert"')
        self.assertContains(resp_form, 'name="responsible_company_name"')
        self.assertContains(resp_form, 'name="responsible_company_cnpj"')
        self.assertContains(resp_form, 'name="recipient_prefix[]"')
        self.assertContains(resp_form, 'name="recipient_name[]"')
        self.assertContains(resp_form, 'name="recipient_phone[]"')
        self.assertContains(resp_form, 'name="recipient_email[]"')
        self.assertContains(resp_form, 'add-recipient-btn')
        self.assertContains(resp_form, 'value="At."')

        resp_create = self.client.post(
            reverse('proposals:create'),
            {
                'reference_code': 'MULTI_01',
                'responsible_company_name': 'Construtora Alfa Ltda',
                'responsible_company_cnpj': '12.345.678/0001-99',
                'title': 'ESQUADRIAS MULTI',
                'city': 'Belém',
                'issue_date': '2026-10-26',
                'intro_text': DEFAULT_INTRO_TEXT,
                'entry_percent': '50',
                'cash_discount_percent': '5',
                'material_deadline_days': '20',
                'installation_deadline_days': '15',
                'validity_days': '5',
                'table_title': 'Esquadrias',
                'has_dimensions_columns': 'on',
                'recipient_prefix[]': ['At.', 'ARQ.', 'ENG.', 'At.', ''],
                'recipient_name[]': [
                    'João Silva',
                    'Marina Costa',
                    'Carlos Souza',
                    'Ana Lima',
                    'Construtora Norte',
                ],
                'recipient_phone[]': ['(91) 99999-1111', '', '(91) 98888-2222', '', ''],
                'recipient_email[]': ['', 'marina@arq.com', 'carlos@eng.com', '', ''],
                'client_building': 'Residencial Horizon',
                'client_address': 'Av. Gentil, 500',
                'client_city': 'Belém',
                'client_state': 'PA',
                'item_order[]': ['1'],
                'item_width[]': ['1,200'],
                'item_height[]': ['1,500'],
                'item_qty[]': ['1'],
                'item_desc[]': ['Janela'],
                'item_price[]': ['2000,00'],
            },
        )
        self.assertEqual(resp_create.status_code, 302)
        prop = Proposal.objects.get(reference_code='MULTI_01')
        resp_tables = self.client.get(reverse('proposals:tables_edit', args=[prop.pk]))
        self.assertContains(resp_tables, 'name="item_qty[]"')
        self.assertEqual(prop.recipients.count(), 5)
        self.assertEqual(prop.client.name, 'João Silva')
        self.assertEqual(prop.client.phone, '(91) 99999-1111')
        self.assertEqual(prop.responsible_company_name, 'Construtora Alfa Ltda')
        self.assertEqual(prop.responsible_company_cnpj, '12.345.678/0001-99')

        expected_lines = [
            'Construtora Alfa Ltda - CNPJ: 12.345.678/0001-99',
            'OBRA: Residencial Horizon',
            'At. João Silva - TEL.: (91) 99999-1111',
            'ARQ. Marina Costa - E-MAIL: marina@arq.com',
            'ENG. Carlos Souza - TEL.: (91) 98888-2222 | E-MAIL: carlos@eng.com',
            'At. Ana Lima',
            'Construtora Norte',
        ]

        resp_preview = self.client.get(reverse('proposals:preview', args=[prop.pk]))
        self.assertEqual(resp_preview.status_code, 200)
        preview_html = resp_preview.content.decode('utf-8')
        for line in expected_lines:
            self.assertContains(resp_preview, line)
        # Empresa Responsável -> Obra -> Primeiro Cliente (nessa ordem)
        pos_comp = preview_html.index('Construtora Alfa Ltda - CNPJ: 12.345.678/0001-99')
        pos_obra = preview_html.index('OBRA: Residencial Horizon')
        pos_client = preview_html.index('At. João Silva - TEL.: (91) 99999-1111')
        self.assertLess(pos_comp, pos_obra)
        self.assertLess(pos_obra, pos_client)

        # PDF
        resp_pdf = self.client.get(reverse('proposals:pdf', args=[prop.pk]))
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertTrue(resp_pdf.content.startswith(b'%PDF'))

        # DOCX
        resp_docx = self.client.get(reverse('proposals:docx', args=[prop.pk]))
        self.assertEqual(resp_docx.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(resp_docx.content)) as zf:
            xml_content = zf.read('word/document.xml').decode('utf-8')
            for line in expected_lines:
                self.assertIn(line.upper(), xml_content)
            self.assertLess(
                xml_content.index('CONSTRUTORA ALFA LTDA - CNPJ: 12.345.678/0001-99'),
                xml_content.index('OBRA: RESIDENCIAL HORIZON'),
            )
            self.assertLess(
                xml_content.index('OBRA: RESIDENCIAL HORIZON'),
                xml_content.index('AT. JOÃO SILVA - TEL.: (91) 99999-1111'),
            )

        # Busca na listagem encontra por destinatário secundário
        resp_search = self.client.get(reverse('proposals:list'), {'q': 'Marina Costa'})
        self.assertContains(resp_search, 'MULTI_01')

        # Edição mantém e atualiza destinatários e empresa/obra opcionais (apenas nome da empresa, sem CNPJ e sem Obra)
        resp_edit_get = self.client.get(reverse('proposals:edit', args=[prop.pk]))
        self.assertContains(resp_edit_get, 'Marina Costa')
        self.assertContains(resp_edit_get, 'ARQ.')

        resp_edit_post = self.client.post(
            reverse('proposals:edit', args=[prop.pk]),
            {
                'reference_code': 'MULTI_01',
                'responsible_company_name': 'Somente Nome Ltda',
                'responsible_company_cnpj': '',
                'title': 'ESQUADRIAS MULTI',
                'city': 'Belém',
                'issue_date': '2026-10-26',
                'intro_text': DEFAULT_INTRO_TEXT,
                'entry_percent': '50',
                'cash_discount_percent': '5',
                'material_deadline_days': '20',
                'installation_deadline_days': '15',
                'validity_days': '5',
                'table_title': 'Esquadrias',
                'has_dimensions_columns': 'on',
                'recipient_prefix[]': ['ENG.'],
                'recipient_name[]': ['Pedro Rocha'],
                'recipient_phone[]': [''],
                'recipient_email[]': ['pedro@rocha.com'],
                'client_building': '',
                'item_order[]': ['1'],
                'item_width[]': ['1,200'],
                'item_height[]': ['1,500'],
                'item_qty[]': ['1'],
                'item_desc[]': ['Janela'],
                'item_price[]': ['2000,00'],
            },
        )
        self.assertEqual(resp_edit_post.status_code, 302)
        prop.refresh_from_db()
        self.assertEqual(prop.recipients.count(), 1)
        self.assertEqual(prop.recipients.first().prefix, 'ENG.')
        self.assertEqual(prop.recipients.first().name, 'Pedro Rocha')
        self.assertEqual(prop.responsible_company_name, 'Somente Nome Ltda')
        self.assertEqual(prop.responsible_company_cnpj, '')

        resp_preview_after = self.client.get(reverse('proposals:preview', args=[prop.pk]))
        self.assertContains(resp_preview_after, 'Somente Nome Ltda')
        self.assertNotContains(resp_preview_after, 'CNPJ:')
        self.assertContains(resp_preview_after, 'ENG. Pedro Rocha - E-MAIL: pedro@rocha.com')
        self.assertNotContains(resp_preview_after, 'TEL.:')

        # Duplicação copia os destinatários e empresa responsável
        resp_dup = self.client.post(reverse('proposals:duplicate', args=[prop.pk]))
        self.assertEqual(resp_dup.status_code, 302)
        dup_prop = Proposal.objects.exclude(pk=prop.pk).order_by('-id').first()
        self.assertEqual(dup_prop.recipients.count(), 1)
        self.assertEqual(dup_prop.recipients.first().name, 'Pedro Rocha')
        self.assertEqual(dup_prop.recipients.first().prefix, 'ENG.')
        self.assertEqual(dup_prop.responsible_company_name, 'Somente Nome Ltda')

    def test_client_and_user_same_name_separation(self):
        kaua = User.objects.get(username='Kauã')
        silvio = User.objects.get(username='Silvio')

        # Proposta 1: cliente se chama "Silvio", mas foi criada pelo usuário Kauã
        self.client.force_login(kaua)
        resp1 = self.client.post(
            reverse('proposals:create'),
            {
                'reference_code': 'PROP_CLI_01',
                'title': 'ESQUADRIAS PORTA',
                'city': 'Belém',
                'issue_date': '2026-10-27',
                'intro_text': DEFAULT_INTRO_TEXT,
                'entry_percent': '50',
                'cash_discount_percent': '5',
                'material_deadline_days': '20',
                'installation_deadline_days': '15',
                'validity_days': '5',
                'table_title': 'Esquadrias',
                'recipient_prefix[]': ['At.'],
                'recipient_name[]': ['Silvio'],
                'item_order[]': ['1'],
                'item_qty[]': ['1'],
                'item_desc[]': ['Porta'],
                'item_price[]': ['1000,00'],
            },
            follow=True,
        )
        self.assertEqual(resp1.status_code, 200)

        # Proposta 2: cliente se chama "Outro Cliente", criada pelo usuário Silvio
        self.client.force_login(silvio)
        resp2 = self.client.post(
            reverse('proposals:create'),
            {
                'reference_code': 'PROP_USR_02',
                'title': 'ESQUADRIAS JANELA',
                'city': 'Belém',
                'issue_date': '2026-10-27',
                'intro_text': DEFAULT_INTRO_TEXT,
                'entry_percent': '50',
                'cash_discount_percent': '5',
                'material_deadline_days': '20',
                'installation_deadline_days': '15',
                'validity_days': '5',
                'table_title': 'Esquadrias',
                'recipient_prefix[]': ['At.'],
                'recipient_name[]': ['Outro Cliente'],
                'item_order[]': ['1'],
                'item_qty[]': ['1'],
                'item_desc[]': ['Janela'],
                'item_price[]': ['2000,00'],
            },
            follow=True,
        )
        self.assertEqual(resp2.status_code, 200)

        # Busca textual "Silvio" em proposals:list retorna apenas o cliente Silvio
        resp_list_q = self.client.get(reverse('proposals:list'), {'q': 'Silvio'})
        self.assertContains(resp_list_q, 'PROP_CLI_01')
        self.assertNotContains(resp_list_q, 'PROP_USR_02')
        self.assertContains(resp_list_q, 'user-pill-sm')

        # Filtro por usuário Silvio em proposals:list retorna apenas a proposta criada pelo usuário Silvio
        resp_list_user = self.client.get(reverse('proposals:list'), {'user': str(silvio.pk)})
        self.assertContains(resp_list_user, 'PROP_USR_02')
        self.assertNotContains(resp_list_user, 'PROP_CLI_01')

        # Busca textual "Silvio" em proposals:logs retorna apenas logs do cliente Silvio
        resp_logs_q = self.client.get(reverse('proposals:logs'), {'q': 'Silvio'})
        self.assertContains(resp_logs_q, 'PROP_CLI_01')
        self.assertNotContains(resp_logs_q, 'PROP_USR_02')
        self.assertContains(resp_logs_q, 'user-pill-sm')

        # Filtro por usuário Silvio em proposals:logs retorna apenas logs do usuário Silvio
        resp_logs_user = self.client.get(reverse('proposals:logs'), {'user': str(silvio.pk)})
        self.assertContains(resp_logs_user, 'PROP_USR_02')
        self.assertNotContains(resp_logs_user, 'PROP_CLI_01')

    def test_manual_value_priority_discount_row_and_zero_cash_discount(self):
        _, proposal = self._create_sample_proposal()
        proposal.custom_cash_value = Decimal('7000.00')
        proposal.entry_percent = Decimal('50.00')
        proposal.cash_discount_percent = Decimal('5.00')
        proposal.save()

        self.assertEqual(proposal.tables_total_value, Decimal('7650.00'))
        self.assertEqual(proposal.total_value, Decimal('7000.00'))
        self.assertEqual(proposal.entry_value, Decimal('3500.00'))
        self.assertEqual(proposal.cash_value, Decimal('6650.00'))

        resp_preview = self.client.get(reverse('proposals:preview', args=[proposal.pk]))
        self.assertEqual(resp_preview.status_code, 200)
        self.assertContains(resp_preview, 'Total com desconto')
        self.assertContains(resp_preview, 'R$ 7.000,00')

        resp_pdf = self.client.get(reverse('proposals:pdf', args=[proposal.pk]))
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertTrue(resp_pdf.content.startswith(b'%PDF'))

        resp_docx = self.client.get(reverse('proposals:docx', args=[proposal.pk]))
        self.assertEqual(resp_docx.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(resp_docx.content)) as zf:
            xml_content = zf.read('word/document.xml').decode('utf-8')
            self.assertIn('Total com desconto', xml_content)
            self.assertIn('R$ 7.000,00', xml_content)

        # Desconto à vista 0% oculta a linha de pagamento à vista
        proposal.cash_discount_percent = Decimal('0.00')
        proposal.save()
        resp_zero_disc = self.client.get(reverse('proposals:preview', args=[proposal.pk]))
        self.assertNotContains(resp_zero_disc, 'Pagamento à vista no ato do aceite')

        resp_zero_docx = self.client.get(reverse('proposals:docx', args=[proposal.pk]))
        with zipfile.ZipFile(io.BytesIO(resp_zero_docx.content)) as zf:
            xml_zero_disc = zf.read('word/document.xml').decode('utf-8')
            self.assertNotIn('Pagamento à vista no ato do aceite', xml_zero_disc)

    def test_service_order_approval_observations_and_exports(self):
        _, proposal = self._create_sample_proposal()
        resp_approve = self.client.post(reverse('proposals:approve', args=[proposal.pk]))
        self.assertRedirects(resp_approve, reverse('proposals:service_order_preview', args=[proposal.pk]))

        proposal.refresh_from_db()
        self.assertTrue(proposal.is_service_order)
        self.assertEqual(proposal.status, 'approved')

        # Proposta já aprovada redireciona edições para a visualização da OS
        resp_edit_redirect = self.client.get(reverse('proposals:edit', args=[proposal.pk]))
        self.assertRedirects(resp_edit_redirect, reverse('proposals:service_order_preview', args=[proposal.pk]))
        resp_tables_redirect = self.client.get(reverse('proposals:tables_edit', args=[proposal.pk]))
        self.assertRedirects(resp_tables_redirect, reverse('proposals:service_order_preview', args=[proposal.pk]))

        # Atualiza observações da OS e valida preview, PDF e DOCX
        resp_obs = self.client.post(
            reverse('proposals:service_order_observations', args=[proposal.pk]),
            {'service_order_observations': 'CONSULTAR MEDIDAS ANTES DE FABRICAR'},
        )
        self.assertRedirects(resp_obs, reverse('proposals:service_order_preview', args=[proposal.pk]))

        resp_os_preview = self.client.get(reverse('proposals:service_order_preview', args=[proposal.pk]))
        self.assertEqual(resp_os_preview.status_code, 200)
        self.assertContains(resp_os_preview, 'OBSERVAÇÕES DA ORDEM DE SERVIÇO:')
        self.assertContains(resp_os_preview, 'CONSULTAR MEDIDAS ANTES DE FABRICAR')
        self.assertContains(resp_os_preview, '>OBS<')
        self.assertNotContains(resp_os_preview, 'CONDIÇÃO DE PAGAMENTO')
        self.assertNotContains(resp_os_preview, 'R$ 7.650,00')

        resp_os_pdf = self.client.get(reverse('proposals:service_order_pdf', args=[proposal.pk]))
        self.assertEqual(resp_os_pdf.status_code, 200)
        self.assertEqual(resp_os_pdf['Content-Type'], 'application/pdf')
        self.assertTrue(resp_os_pdf.content.startswith(b'%PDF'))

        resp_os_docx = self.client.get(reverse('proposals:service_order_docx', args=[proposal.pk]))
        self.assertEqual(resp_os_docx.status_code, 200)
        self.assertIn('wordprocessingml.document', resp_os_docx['Content-Type'])
        with zipfile.ZipFile(io.BytesIO(resp_os_docx.content)) as zf:
            xml_os = zf.read('word/document.xml').decode('utf-8')
            self.assertIn('CONSULTAR MEDIDAS ANTES DE FABRICAR', xml_os)
            self.assertNotIn('CONDIÇÃO DE PAGAMENTO', xml_os)

    def test_builders_and_enterprises_crud(self):
        resp_builder = self.client.post(
            reverse('builders:create'),
            {
                'name': 'Quadra Engenharia',
                'cnpj': '11.222.333/0001-44',
                'city': 'Belém',
                'state': 'PA',
            },
        )
        self.assertEqual(resp_builder.status_code, 302)
        builder = ConstructionCompany.objects.get(name='Quadra Engenharia')

        resp_ent = self.client.post(
            reverse('builders:enterprise_create', args=[builder.pk]),
            {
                'name': 'Residencial Solaris',
                'city': 'Belém',
                'state': 'PA',
            },
        )
        self.assertRedirects(resp_ent, reverse('builders:detail', args=[builder.pk]))
        self.assertTrue(
            Enterprise.objects.filter(construction_company=builder, name='Residencial Solaris').exists()
        )

        resp_builders_list = self.client.get(reverse('builders:list'))
        self.assertEqual(resp_builders_list.status_code, 200)
        self.assertContains(resp_builders_list, 'Quadra Engenharia')

        resp_builder_detail = self.client.get(reverse('builders:detail', args=[builder.pk]))
        self.assertEqual(resp_builder_detail.status_code, 200)
        self.assertContains(resp_builder_detail, 'Quadra Engenharia')
        self.assertContains(resp_builder_detail, 'Residencial Solaris')

        resp_clients_list = self.client.get(reverse('clients:list'))
        self.assertEqual(resp_clients_list.status_code, 200)
        self.assertNotContains(resp_clients_list, 'Quadra Engenharia')
