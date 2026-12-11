from django.contrib import admin
from .models import Client, ConstructionCompany, Enterprise


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ('name', 'city', 'state', 'phone', 'email')
    search_fields = ('name', 'document', 'city', 'building_or_reference')


@admin.register(ConstructionCompany)
class ConstructionCompanyAdmin(admin.ModelAdmin):
    list_display = ('name', 'cnpj', 'city', 'state', 'phone', 'email')
    search_fields = ('name', 'cnpj', 'city')


@admin.register(Enterprise)
class EnterpriseAdmin(admin.ModelAdmin):
    list_display = ('name', 'construction_company', 'city', 'state')
    list_filter = ('construction_company',)
    search_fields = ('name', 'construction_company__name', 'city')
