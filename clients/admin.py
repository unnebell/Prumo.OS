from django.contrib import admin
from .models import Client


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ('name', 'city', 'state', 'phone', 'email')
    search_fields = ('name', 'document', 'city', 'building_or_reference')
