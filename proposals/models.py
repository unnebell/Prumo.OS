from decimal import Decimal
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from clients.models import Client

from .services import add_business_days


DEFAULT_INTRO_TEXT = (
    'Atendendo à vossa solicitação, segue nossa proposta técnica e comercial para '
    'fornecimento e instalação de esquadrias de acordo com os projetos e planilhas anexo '
    'a esta proposta, assim como estabelece as Normas da ABNT – Associação Brasileira de '
    'Normas Técnica.'
)

INTRO_MODALITY_CHOICES = [
    ('fornecimento e instalação', 'Fornecimento e Instalação'),
    ('somente fornecimento', 'Somente Fornecimento'),
    ('somente instalação', 'Somente Instalação'),
]

COMPOSITION_PRESETS = {
    'hydro_lines': [
        'GoldSlim',
        'Universal',
        'Produtiva 25',
        'Master',
        'Contact',
        'Nova Gold',
        'Cittá II',
        'Única',
    ],
    'glass_systems': [
        'Sistema Versatik TecVidro',
        'Euroglass - OlgaColor',
        'SlideGlass - OlgaColor',
    ],
    'box_lines': [
        'Ideia Glass Nobre',
        'Ideia Glass Elegance',
    ],
    'finish_types': [
        'Pintura Eletrostática',
        'Anodizado',
    ],
    'finish_colors': [
        'Preto',
        'Branco',
        'Dourado',
        'Fosco',
        'Natural',
        'Cromado',
    ],
    'accessories': [
        'Hydro',
        'Fermax',
        'Udinese',
        'BrazilianKits',
    ],
}

DEFAULT_COMPOSITION_TEXT = (
    '1. Linha Especificada Utilizada: Alumínio Hydro linha GoldSlim.\n'
    '2. Acabamento Superficial: Pintura Eletrostática - Fosco.\n'
    '3. Acessórios Utilizados: Hydro, Fermax, Udinese.'
)

DEFAULT_IMPORTANT_NOTES = (
    '1. A EBBEL oferece garantia de 1 ano (um ano) de seus produtos e serviços a contar da data da entrega;\n'
    '2. A garantia não se aplica aos danos materiais e pessoais, diretos ou indiretos, causados ao cliente ou a terceiros, decorrentes da inadequada aplicação, guarda e conservação do produto pelo cliente;\n'
    '3. Caso ocorram alterações no projeto (medidas ou quantidades) esta proposta deverá ser revisada para nova condição. Pois o material é comprado para as esquadrias especificas na proposta e as modificações de medidas é de responsabilidade do contratante não havendo compensação de credito.\n'
    '4. Solicitamos que na aprovação da nossa proposta esteja anexada a planilha de Custo contendo as especificações das esquadrias devidamente conferida e endossada;\n'
    '5. A conferência das medidas e as Instalações dos materiais, serão executados quando todos os vãos estiverem prontos e limpos;\n'
    '6. Reservamo-nos o direito de efetuar o fornecimento dos materiais discriminados neste orçamento, no total ou em partes, respeitando os prazos estabelecidos.\n'
    '7. Fornecimento de Energia 127V/220V por conta do cliente.\n'
    '8. Sistema de elevação (Andaimes, e JAU) cabos de segurança por conta do cliente.\n'
    '9. A seguinte proposta fechada tem validade 12 meses, além disso a proposta será atualizada aos valores de mercado.'
)


class NormPreset(models.Model):
    name = models.CharField('Tópico do Projeto', max_length=100)
    slug = models.SlugField('Identificador', max_length=60, unique=True)
    norms_text = models.TextField('Normas ABNT Associadas')
    order = models.PositiveIntegerField('Ordem', default=0)

    class Meta:
        ordering = ['order', 'name']
        verbose_name = 'Pré-definição de Norma'
        verbose_name_plural = 'Pré-definições de Normas'

    def __str__(self):
        return self.name


class Proposal(models.Model):
    STATUS_CHOICES = [
        ('draft', 'Rascunho'),
        ('sent', 'Enviada'),
        ('approved', 'Aprovada'),
        ('rejected', 'Recusada'),
    ]

    reference_code = models.CharField(
        'Nº de Referência', max_length=50, unique=True
    )
    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name='proposals', verbose_name='Cliente'
    )
    construction_company = models.ForeignKey(
        'clients.ConstructionCompany',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='proposals',
        verbose_name='Construtora',
    )
    enterprise = models.ForeignKey(
        'clients.Enterprise',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='proposals',
        verbose_name='Empreendimento / Obra',
    )
    responsible_company_name = models.CharField('Empresa Responsável', max_length=200, blank=True)
    responsible_company_cnpj = models.CharField('CNPJ da Empresa', max_length=30, blank=True)
    condominium_name = models.CharField('Condomínio', max_length=200, blank=True)
    apartment_number = models.CharField('Apartamento', max_length=50, blank=True)

    title = models.CharField('Título da Proposta', max_length=200)
    city = models.CharField('Cidade', max_length=100, default='Ananindeua')
    issue_date = models.DateField('Data de Emissão', default=timezone.localdate)
    status = models.CharField('Status', max_length=20, choices=STATUS_CHOICES, default='draft')
    is_service_order = models.BooleanField('Ordem de Serviço', default=False)
    acceptance_date = models.DateField('Data do Aceite', null=True, blank=True)

    intro_text = models.TextField('Introdução', blank=True, default=DEFAULT_INTRO_TEXT)
    regulatory_norms = models.TextField('Normas Regulamentadoras', blank=True)
    technical_composition = models.TextField(
        'Composição / Especificações Técnicas', blank=True, default=DEFAULT_COMPOSITION_TEXT
    )
    important_notes = models.TextField(
        'Informações Importantes', blank=True, default=DEFAULT_IMPORTANT_NOTES
    )
    observations = models.TextField('Observações', blank=True)
    service_order_observations = models.TextField('Observações da Ordem de Serviço', blank=True)

    entry_percent = models.DecimalField(
        'Entrada (%)',
        max_digits=5,
        decimal_places=2,
        default=50,
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
    )
    installments_count = models.PositiveIntegerField(
        'Parcelas do Restante',
        default=1,
        validators=[MinValueValidator(1)],
    )
    cash_discount_percent = models.DecimalField(
        'Desconto à Vista (%)',
        max_digits=5,
        decimal_places=2,
        default=5,
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
    )
    custom_cash_value = models.DecimalField(
        'Valor à Vista Manual (opcional)',
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Se preenchido, sobrescreve o cálculo automático de desconto à vista.',
    )
    material_deadline_days = models.PositiveIntegerField(
        'Prazo de Material (dias úteis)', default=20
    )
    installation_deadline_days = models.PositiveIntegerField(
        'Prazo de Instalação (dias úteis)', default=15
    )
    material_deadline = models.CharField('Prazo de Material', max_length=150, blank=True)
    installation_deadline = models.CharField('Prazo de Instalação/Entrega', max_length=150, blank=True)
    validity_days = models.PositiveIntegerField('Validade (dias)', default=5)

    table_title = models.CharField('Título da Tabela', max_length=100, default='Esquadrias')
    has_dimensions_columns = models.BooleanField('Exibir Largura, Altura e m²?', default=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_proposals',
        verbose_name='Criado por',
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='updated_proposals',
        verbose_name='Atualizado por',
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Proposta'
        verbose_name_plural = 'Propostas'

    def save(self, *args, **kwargs):
        self.entry_percent = Decimal(max(0, min(100, int(round(self.entry_percent if self.entry_percent is not None else 50)))))
        self.cash_discount_percent = Decimal(
            max(0, min(100, int(round(self.cash_discount_percent if self.cash_discount_percent is not None else 5))))
        )
        self.material_deadline = f'{self.material_deadline_days} dias úteis após o aceite.'
        self.installation_deadline = (
            f'{self.installation_deadline_days} dias úteis após recebimento de material, '
            'de acordo com o cronograma da obra e vãos prontos.'
        )
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.reference_code} - {self.client.name}'

    @property
    def material_estimated_date(self):
        if not self.issue_date:
            return None
        return add_business_days(self.issue_date, self.material_deadline_days)

    @property
    def installation_estimated_date(self):
        mat_date = self.material_estimated_date
        if not mat_date:
            return None
        return add_business_days(mat_date, self.installation_deadline_days)

    @property
    def tables_total_value(self) -> Decimal:
        db_tables = list(self.tables.prefetch_related('items').all())
        if db_tables and any(t.role == 'option' for t in db_tables):
            main_sum = sum(
                (t.subtotal_value for t in db_tables if t.role != 'option'),
                Decimal('0.00'),
            )
            orphan_sum = sum(
                (item.total_price for item in self.items.all() if item.table_id is None),
                Decimal('0.00'),
            )
            first_option = next((t for t in db_tables if t.role == 'option'), None)
            opt_sum = first_option.subtotal_value if first_option else Decimal('0.00')
            return main_sum + orphan_sum + opt_sum
        return sum((item.total_price for item in self.items.all()), Decimal('0.00'))

    @property
    def total_value(self) -> Decimal:
        if self.custom_cash_value is not None:
            return self.custom_cash_value
        return self.tables_total_value

    @property
    def entry_value(self) -> Decimal:
        return (self.total_value * (self.entry_percent / Decimal('100'))).quantize(Decimal('0.01'))

    @property
    def remaining_value(self) -> Decimal:
        rem = (self.total_value - self.entry_value).quantize(Decimal('0.01'))
        return max(Decimal('0.00'), rem)

    @property
    def installment_value(self) -> Decimal:
        count = max(1, int(self.installments_count or 1))
        return (self.remaining_value / Decimal(count)).quantize(Decimal('0.01'))

    @property
    def cash_value(self) -> Decimal:
        factor = Decimal('1') - (self.cash_discount_percent / Decimal('100'))
        return (self.total_value * factor).quantize(Decimal('0.01'))


class ProposalTable(models.Model):
    ROLE_CHOICES = [
        ('main', 'Principal (soma fixa)'),
        ('option', 'Variação / Opção'),
    ]

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name='tables')
    order = models.PositiveIntegerField('Ordem', default=1)
    title = models.CharField('Título da Tabela', max_length=120, default='Esquadrias')
    role = models.CharField('Tipo da Tabela', max_length=20, choices=ROLE_CHOICES, default='main')
    has_dimensions_columns = models.BooleanField('Exibir Largura, Altura e m²?', default=True)

    class Meta:
        ordering = ['order', 'id']
        verbose_name = 'Tabela da Proposta'
        verbose_name_plural = 'Tabelas da Proposta'

    @property
    def subtotal_value(self) -> Decimal:
        return sum((item.total_price for item in self.items.all()), Decimal('0.00'))

    def __str__(self):
        return f'{self.title} - {self.proposal.reference_code}'


class ProposalItem(models.Model):
    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name='items')
    table = models.ForeignKey(
        ProposalTable, on_delete=models.CASCADE, null=True, blank=True, related_name='items'
    )
    order = models.PositiveIntegerField('Item', default=1, validators=[MinValueValidator(1)])
    width = models.DecimalField(
        'Largura (m)',
        max_digits=8,
        decimal_places=3,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.000'))],
    )
    height = models.DecimalField(
        'Altura (m)',
        max_digits=8,
        decimal_places=3,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.000'))],
    )
    quantity = models.PositiveIntegerField('Qtd', default=1, validators=[MinValueValidator(1)])
    area_m2 = models.DecimalField('m²', max_digits=10, decimal_places=2, null=True, blank=True)
    description = models.TextField('Descrição')
    total_price = models.DecimalField(
        'Valor Total (R$)',
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.00'))],
    )

    class Meta:
        ordering = ['order', 'id']
        verbose_name = 'Item da Proposta'
        verbose_name_plural = 'Itens da Proposta'

    def save(self, *args, **kwargs):
        if self.width is not None and self.width < 0:
            self.width = Decimal('0.000')
        if self.height is not None and self.height < 0:
            self.height = Decimal('0.000')
        if self.total_price is not None and self.total_price < 0:
            self.total_price = Decimal('0.00')
        if self.width is not None and self.height is not None:
            self.area_m2 = (self.width * self.height * Decimal(self.quantity)).quantize(Decimal('0.01'))
        else:
            self.area_m2 = None
        super().save(*args, **kwargs)

    @property
    def price_per_m2(self):
        if self.area_m2 and self.area_m2 > 0 and self.total_price is not None:
            return (self.total_price / self.area_m2).quantize(Decimal('0.01'))
        return None

    def __str__(self):
        return f'Item {self.order} - {self.proposal.reference_code}'


class ProposalRecipient(models.Model):
    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name='recipients')
    order = models.PositiveIntegerField('Ordem', default=1)
    prefix = models.CharField('Prefixo', max_length=30, blank=True, default='At.')
    name = models.CharField('Nome / Destinatário', max_length=200)
    phone = models.CharField('Telefone', max_length=50, blank=True)
    email = models.CharField('E-mail', max_length=150, blank=True)

    class Meta:
        ordering = ['order', 'id']
        verbose_name = 'Destinatário da Proposta'
        verbose_name_plural = 'Destinatários da Proposta'

    def __str__(self):
        return f'{self.prefix} {self.name}'.strip()


class ProposalLog(models.Model):
    ACTION_CHOICES = [
        ('created', 'Criada'),
        ('updated', 'Atualizada'),
        ('approved', 'Aprovada (OS)'),
        ('duplicated', 'Duplicada'),
        ('deleted', 'Excluída'),
    ]

    proposal = models.ForeignKey(
        Proposal,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='logs',
        verbose_name='Proposta',
    )
    proposal_reference = models.CharField('Referência', max_length=50)
    proposal_title = models.CharField('Título', max_length=200, blank=True)
    client_name = models.CharField('Cliente', max_length=200, blank=True)
    action = models.CharField('Ação', max_length=20, choices=ACTION_CHOICES)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='proposal_logs',
        verbose_name='Usuário',
    )
    user_label = models.CharField('Usuário (Registro)', max_length=150)
    details = models.CharField('Detalhes', max_length=255, blank=True)
    created_at = models.DateTimeField('Data / Hora', auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Log de Proposta'
        verbose_name_plural = 'Logs de Propostas'

    def __str__(self):
        return f'{self.get_action_display()} - {self.proposal_reference} ({self.user_label})'
