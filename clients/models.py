import re

from django.db import models


class Client(models.Model):
    name = models.CharField('Nome / Razão Social', max_length=200)
    document = models.CharField('CPF / CNPJ', max_length=20, blank=True)
    email = models.EmailField('E-mail', blank=True)
    phone = models.CharField('Telefone / WhatsApp', max_length=30, blank=True)

    building_or_reference = models.CharField(
        'Empreendimento / Complemento',
        max_length=200,
        blank=True,
    )
    address = models.CharField('Endereço', max_length=255, blank=True)
    neighborhood = models.CharField('Bairro', max_length=100, blank=True)
    city = models.CharField('Cidade', max_length=100, blank=True)
    state = models.CharField('UF', max_length=2, blank=True)

    notes = models.TextField('Observações', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Cliente'
        verbose_name_plural = 'Clientes'

    def __str__(self):
        return self.name

    @property
    def full_city_state(self):
        parts = [p for p in [self.neighborhood, self.city] if p]
        location = ', '.join(parts)
        if self.state:
            return f'{location} - {self.state}' if location else self.state
        return location

    @property
    def reference_display(self):
        """Returns Obra > Condomínio/Apartamento (from latest proposal) > Rua."""
        obra = (self.building_or_reference or '').strip()
        if obra:
            return obra

        proposals = sorted(
            self.proposals.all(),
            key=lambda p: (p.updated_at, p.pk or 0),
            reverse=True,
        )
        for prop in proposals:
            condo = (getattr(prop, 'condominium_name', '') or '').strip()
            apt = (getattr(prop, 'apartment_number', '') or '').strip()
            parts = []
            if condo:
                parts.append(condo)
            if apt:
                if re.match(r'^ap(t|to|artamento)?\.?\b', apt, re.IGNORECASE):
                    parts.append(apt)
                else:
                    parts.append(f'APT. {apt}')
            if parts:
                return ' - '.join(parts)

        return (self.address or '').strip()


class ConstructionCompany(models.Model):
    name = models.CharField('Nome da Construtora', max_length=200)
    cnpj = models.CharField('CNPJ', max_length=30, blank=True)
    email = models.EmailField('E-mail', blank=True)
    phone = models.CharField('Telefone / WhatsApp', max_length=30, blank=True)
    address = models.CharField('Endereço', max_length=255, blank=True)
    neighborhood = models.CharField('Bairro', max_length=100, blank=True)
    city = models.CharField('Cidade', max_length=100, blank=True)
    state = models.CharField('UF', max_length=2, blank=True)
    notes = models.TextField('Observações', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Construtora'
        verbose_name_plural = 'Construtoras'

    def __str__(self):
        return self.name

    @property
    def full_city_state(self):
        parts = [p for p in [self.neighborhood, self.city] if p]
        location = ', '.join(parts)
        if self.state:
            return f'{location} - {self.state}' if location else self.state
        return location


class Enterprise(models.Model):
    construction_company = models.ForeignKey(
        ConstructionCompany,
        on_delete=models.CASCADE,
        related_name='enterprises',
        verbose_name='Construtora',
    )
    name = models.CharField('Nome do Empreendimento / Obra', max_length=200)
    address = models.CharField('Endereço', max_length=255, blank=True)
    neighborhood = models.CharField('Bairro', max_length=100, blank=True)
    city = models.CharField('Cidade', max_length=100, blank=True)
    state = models.CharField('UF', max_length=2, blank=True)
    notes = models.TextField('Observações', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Empreendimento'
        verbose_name_plural = 'Empreendimentos'

    def __str__(self):
        return f'{self.name} ({self.construction_company.name})'

    @property
    def full_city_state(self):
        parts = [p for p in [self.neighborhood, self.city] if p]
        location = ', '.join(parts)
        if self.state:
            return f'{location} - {self.state}' if location else self.state
        return location
