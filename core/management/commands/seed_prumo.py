from datetime import date
from decimal import Decimal
from django.core.management.base import BaseCommand

from clients.models import Client
from core.models import CompanySettings
from proposals.models import (
    DEFAULT_COMPOSITION_TEXT,
    DEFAULT_IMPORTANT_NOTES,
    DEFAULT_INTRO_TEXT,
    NormPreset,
    Proposal,
    ProposalItem,
)


NORM_NBR_7199 = '- ABNT NBR 7199 - Vidros na Construção Civil – Projeto, execução e aplicações.'
NORM_NBR_10821 = '- ABNT NBR 10821 - Esquadrias externas para edificações.'
NORM_NBR_14697 = '- ABNT NBR 14697/2001 – Vidro Laminado.'

NORM_PRESETS_DATA = [
    (
        1,
        'fechamento_sacada',
        'Fechamento de Sacada',
        '\n'.join([
            '- ABNT NBR 16259 - Sistemas de envidraçamento de sacadas – Requisitos e métodos de ensaio.',
            NORM_NBR_7199,
            NORM_NBR_14697,
        ]),
    ),
    (
        2,
        'guarda_corpo',
        'Guarda-Corpo',
        '\n'.join([
            '- ABNT NBR 14718 - Guarda-corpos para edificação – Requisitos, procedimentos e métodos de ensaio.',
            NORM_NBR_7199,
            NORM_NBR_14697,
        ]),
    ),
    (
        3,
        'portas_janelas_externas',
        'Portas e Janelas Externas',
        '\n'.join([
            NORM_NBR_10821,
            NORM_NBR_7199,
        ]),
    ),
    (
        4,
        'portas_janelas_internas',
        'Portas e Janelas Internas',
        '\n'.join([
            NORM_NBR_10821,
            NORM_NBR_7199,
        ]),
    ),
    (
        5,
        'pele_de_vidro',
        'Pele de Vidro',
        '\n'.join([
            NORM_NBR_10821,
            NORM_NBR_7199,
            NORM_NBR_14697,
        ]),
    ),
    (
        6,
        'brise',
        'Brise',
        '\n'.join([
            NORM_NBR_10821,
        ]),
    ),
    (
        7,
        'box_banheiro',
        'Box de Banheiro',
        '\n'.join([
            '- ABNT NBR 14207 - Boxes de banheiro fabricados com vidros de segurança.',
            NORM_NBR_7199,
        ]),
    ),
    (
        8,
        'vidro_laminado',
        'Vidro Laminado',
        '\n'.join([
            NORM_NBR_14697,
        ]),
    ),
]


class Command(BaseCommand):
    help = 'Popula o Prumo.OS com configurações iniciais, normas ABNT e proposta exemplo.'

    def handle(self, *args, **options):
        company = CompanySettings.get_solo()

        for order, slug, name, norms_text in NORM_PRESETS_DATA:
            NormPreset.objects.update_or_create(
                slug=slug,
                defaults={
                    'name': name,
                    'norms_text': norms_text,
                    'order': order,
                },
            )

        # Cliente e Proposta exemplo (260K_26)
        client, _ = Client.objects.get_or_create(
            name='SR. IGOR FLORENZANO',
            defaults={
                'building_or_reference': 'VILLAGE MOON, APT 702',
                'address': 'AV. VISC. DE SOUZA FRANCO, 625',
                'neighborhood': 'UMARIZAL',
                'city': 'BELÉM',
                'state': 'PA',
            },
        )

        proposal, p_created = Proposal.objects.get_or_create(
            reference_code='260K_26',
            defaults={
                'client': client,
                'title': 'FORNECIMENTO DE BOX',
                'city': company.default_city,
                'issue_date': date(2026, 10, 13),
                'status': 'sent',
                'intro_text': DEFAULT_INTRO_TEXT,
                'regulatory_norms': '\n'.join([
                    NORM_NBR_7199,
                    NORM_NBR_10821,
                ]),
                'technical_composition': DEFAULT_COMPOSITION_TEXT,
                'important_notes': DEFAULT_IMPORTANT_NOTES,
                'entry_percent': Decimal('50.00'),
                'cash_discount_percent': Decimal('5.00'),
                'custom_cash_value': Decimal('7260.00'),
                'material_deadline_days': 20,
                'installation_deadline_days': 15,
                'validity_days': 5,
                'table_title': 'Esquadrias',
                'has_dimensions_columns': True,
            },
        )
        if p_created:
            ProposalItem.objects.create(
                proposal=proposal,
                order=1,
                width=Decimal('1.400'),
                height=Decimal('1.900'),
                quantity=1,
                description='Fornecimento e instalação de Box Modelo Nobre, vidro temperado incolor 8mm com película de segurança.',
                total_price=Decimal('4130.00'),
            )
            ProposalItem.objects.create(
                proposal=proposal,
                order=2,
                width=Decimal('1.000'),
                height=Decimal('1.900'),
                quantity=1,
                description='Fornecimento e instalação de Box Modelo Nobre, vidro temperado incolor 8mm com película de segurança.',
                total_price=Decimal('3520.00'),
            )

        self.stdout.write(self.style.SUCCESS('Seed do Prumo.OS executado com sucesso!'))
