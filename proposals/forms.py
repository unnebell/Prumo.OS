import re
from decimal import Decimal, InvalidOperation
from django import forms
from .models import Proposal
from .services import format_decimal_ptbr


def _parse_br_currency_input(raw):
    text = (raw or '').strip()
    if not text:
        return None
    cleaned = text.replace('R$', '').replace(' ', '')
    if ',' in cleaned and '.' in cleaned:
        cleaned = cleaned.replace('.', '').replace(',', '.')
    elif ',' in cleaned:
        cleaned = cleaned.replace(',', '.')
    elif re.match(r'^\d{1,3}(\.\d{3})+$', cleaned):
        cleaned = cleaned.replace('.', '')
    try:
        val = Decimal(cleaned)
    except InvalidOperation:
        raise forms.ValidationError('Informe um valor válido.')
    if val < 0:
        raise forms.ValidationError('O valor não pode ser negativo.')
    return val.quantize(Decimal('0.01'))


def _integer_percent_field(label, initial):
    return forms.IntegerField(
        label=label,
        min_value=0,
        max_value=100,
        initial=initial,
        error_messages={'invalid': 'Informe apenas números inteiros (ex: 0, 5, 15, 50).'},
        widget=forms.NumberInput(attrs={
            'min': '0',
            'max': '100',
            'step': '1',
            'inputmode': 'numeric',
            'data-integer-only': '1',
        }),
    )


class ProposalForm(forms.ModelForm):
    entry_percent = _integer_percent_field('Entrada (%)', 50)
    cash_discount_percent = _integer_percent_field('Desconto à Vista (%)', 5)
    custom_cash_value = forms.CharField(
        label='Valor Manual da Proposta (opcional)',
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': '0,00',
            'data-thousands': '2',
            'inputmode': 'decimal',
        }),
    )
    client_name = forms.CharField(
        label='Cliente',
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Nome do cliente ou empresa',
            'list': 'clients-datalist',
            'autocomplete': 'off',
        }),
    )
    client_building = forms.CharField(
        label='Obra',
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Obra, empreendimento ou referência (opcional)',
            'list': 'enterprises-datalist',
            'autocomplete': 'off',
        }),
    )
    client_address = forms.CharField(
        label='Endereço',
        max_length=255,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'Rua, avenida e número'}),
    )
    client_neighborhood = forms.CharField(
        label='Bairro',
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'Bairro'}),
    )
    client_city = forms.CharField(
        label='Cidade do Cliente',
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'Cidade'}),
    )
    client_state = forms.CharField(
        label='UF',
        max_length=2,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'UF'}),
    )

    class Meta:
        model = Proposal
        fields = [
            'reference_code',
            'responsible_company_name',
            'responsible_company_cnpj',
            'condominium_name',
            'apartment_number',
            'title',
            'city',
            'issue_date',
            'intro_text',
            'regulatory_norms',
            'technical_composition',
            'important_notes',
            'observations',
            'entry_percent',
            'installments_count',
            'cash_discount_percent',
            'custom_cash_value',
            'material_deadline_days',
            'installation_deadline_days',
            'validity_days',
            'acceptance_date',
            'table_title',
            'has_dimensions_columns',
        ]
        widgets = {
            'responsible_company_name': forms.TextInput(attrs={
                'placeholder': 'Nome da construtora / empresa responsável (opcional)',
                'list': 'builders-datalist',
                'autocomplete': 'off',
            }),
            'responsible_company_cnpj': forms.TextInput(attrs={'placeholder': '00.000.000/0001-00 (opcional)'}),
            'condominium_name': forms.TextInput(attrs={'placeholder': 'Nome do condomínio ou edifício (opcional)'}),
            'apartment_number': forms.TextInput(attrs={'placeholder': 'Ex: 1402, Bloco A (opcional)'}),
            'title': forms.TextInput(attrs={'placeholder': 'Ex: Esquadrias'}),
            'issue_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'acceptance_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'intro_text': forms.Textarea(attrs={'rows': 3}),
            'regulatory_norms': forms.Textarea(attrs={'rows': 4}),
            'technical_composition': forms.Textarea(attrs={'rows': 4}),
            'important_notes': forms.Textarea(attrs={'rows': 6}),
            'observations': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Observações adicionais (opcional)'}),
            'installments_count': forms.NumberInput(attrs={'min': '1', 'step': '1'}),
            'material_deadline_days': forms.NumberInput(attrs={'min': '0', 'step': '1'}),
            'installation_deadline_days': forms.NumberInput(attrs={'min': '0', 'step': '1'}),
            'validity_days': forms.NumberInput(attrs={'min': '0', 'step': '1'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('autocomplete', 'off')
        self.fields['issue_date'].input_formats = ['%Y-%m-%d', '%d/%m/%Y']
        self.fields['acceptance_date'].input_formats = ['%Y-%m-%d', '%d/%m/%Y']
        self.fields['acceptance_date'].required = False
        self.fields['table_title'].required = False
        self.fields['installments_count'].required = False
        for pct_field in ('entry_percent', 'cash_discount_percent'):
            val = self.initial.get(pct_field)
            if (val is None or val == '') and self.instance and self.instance.pk:
                val = getattr(self.instance, pct_field, None)
            if val is not None and val != '':
                try:
                    self.initial[pct_field] = int(round(Decimal(str(val))))
                except (InvalidOperation, ValueError):
                    pass
        if self.instance and self.instance.pk and self.instance.custom_cash_value is not None:
            self.initial['custom_cash_value'] = format_decimal_ptbr(self.instance.custom_cash_value, 2)
        if self.instance and self.instance.pk:
            if self.instance.construction_company_id and not self.initial.get('responsible_company_name'):
                self.fields['responsible_company_name'].initial = self.instance.construction_company.name
                if not self.initial.get('responsible_company_cnpj'):
                    self.fields['responsible_company_cnpj'].initial = self.instance.construction_company.cnpj
            if self.instance.client_id:
                c = self.instance.client
                self.fields['client_name'].initial = c.name
                self.fields['client_building'].initial = (
                    self.instance.enterprise.name
                    if self.instance.enterprise_id
                    else c.building_or_reference
                )
                self.fields['client_address'].initial = c.address
                self.fields['client_neighborhood'].initial = c.neighborhood
                self.fields['client_city'].initial = c.city
                self.fields['client_state'].initial = c.state

    def clean_custom_cash_value(self):
        return _parse_br_currency_input(self.cleaned_data.get('custom_cash_value'))

    def clean_installments_count(self):
        val = self.cleaned_data.get('installments_count')
        return max(1, int(val)) if val else 1

    def clean(self):
        cleaned = super().clean()
        name = (cleaned.get('client_name') or '').strip()
        if not name and hasattr(self, 'data') and hasattr(self.data, 'getlist'):
            recipient_names = [n.strip() for n in self.data.getlist('recipient_name[]') if n.strip()]
            if recipient_names:
                name = recipient_names[0]
                cleaned['client_name'] = name
        legacy_client = self.data.get('client') if hasattr(self, 'data') and self.data else None
        if not name and not legacy_client:
            self.add_error('client_name', 'Informe o nome do cliente.')
        return cleaned


class ProposalDocumentationForm(ProposalForm):
    entry_percent = None
    cash_discount_percent = None
    custom_cash_value = None

    class Meta(ProposalForm.Meta):
        fields = [
            'reference_code',
            'responsible_company_name',
            'responsible_company_cnpj',
            'condominium_name',
            'apartment_number',
            'title',
            'city',
            'issue_date',
            'intro_text',
            'regulatory_norms',
            'technical_composition',
            'important_notes',
            'observations',
        ]

    def __init__(self, *args, **kwargs):
        super(ProposalForm, self).__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('autocomplete', 'off')
        self.fields['issue_date'].input_formats = ['%Y-%m-%d', '%d/%m/%Y']
        if self.instance and self.instance.pk:
            if self.instance.construction_company_id and not self.initial.get('responsible_company_name'):
                self.fields['responsible_company_name'].initial = self.instance.construction_company.name
                if not self.initial.get('responsible_company_cnpj'):
                    self.fields['responsible_company_cnpj'].initial = self.instance.construction_company.cnpj
            if self.instance.client_id:
                c = self.instance.client
                self.fields['client_name'].initial = c.name
                self.fields['client_building'].initial = (
                    self.instance.enterprise.name
                    if self.instance.enterprise_id
                    else c.building_or_reference
                )
                self.fields['client_address'].initial = c.address
                self.fields['client_neighborhood'].initial = c.neighborhood
                self.fields['client_city'].initial = c.city
                self.fields['client_state'].initial = c.state


class ProposalPaymentForm(forms.ModelForm):
    entry_percent = _integer_percent_field('Entrada (%)', 50)
    cash_discount_percent = _integer_percent_field('Desconto à Vista (%)', 5)
    custom_cash_value = forms.CharField(
        label='Valor Manual da Proposta (opcional)',
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': '0,00',
            'data-thousands': '2',
            'inputmode': 'decimal',
        }),
    )

    class Meta:
        model = Proposal
        fields = [
            'entry_percent',
            'installments_count',
            'cash_discount_percent',
            'custom_cash_value',
            'material_deadline_days',
            'installation_deadline_days',
            'validity_days',
            'acceptance_date',
            'service_order_observations',
        ]
        widgets = {
            'acceptance_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'service_order_observations': forms.Textarea(attrs={
                'rows': 3,
                'placeholder': 'Observações específicas para produção/instalação na Ordem de Serviço (opcional)',
            }),
            'installments_count': forms.NumberInput(attrs={'min': '1', 'step': '1'}),
            'material_deadline_days': forms.NumberInput(attrs={'min': '0', 'step': '1'}),
            'installation_deadline_days': forms.NumberInput(attrs={'min': '0', 'step': '1'}),
            'validity_days': forms.NumberInput(attrs={'min': '0', 'step': '1'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('autocomplete', 'off')
        self.fields['acceptance_date'].input_formats = ['%Y-%m-%d', '%d/%m/%Y']
        self.fields['acceptance_date'].required = False
        self.fields['installments_count'].required = False
        for pct_field in ('entry_percent', 'cash_discount_percent'):
            val = self.initial.get(pct_field)
            if (val is None or val == '') and self.instance and self.instance.pk:
                val = getattr(self.instance, pct_field, None)
            if val is not None and val != '':
                try:
                    self.initial[pct_field] = int(round(Decimal(str(val))))
                except (InvalidOperation, ValueError):
                    pass
        if self.instance and self.instance.pk and self.instance.custom_cash_value is not None:
            self.initial['custom_cash_value'] = format_decimal_ptbr(self.instance.custom_cash_value, 2)

    def clean_custom_cash_value(self):
        return _parse_br_currency_input(self.cleaned_data.get('custom_cash_value'))

    def clean_installments_count(self):
        val = self.cleaned_data.get('installments_count')
        return max(1, int(val)) if val else 1
