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
        help_text='Ex.: VILLAGE MOON, APT 702',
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
