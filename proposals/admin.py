from django.contrib import admin
from .models import NormPreset, Proposal, ProposalItem


class ProposalItemInline(admin.TabularInline):
    model = ProposalItem
    extra = 1


@admin.register(Proposal)
class ProposalAdmin(admin.ModelAdmin):
    list_display = ('reference_code', 'client', 'title', 'status', 'issue_date')
    list_filter = ('status', 'issue_date')
    search_fields = ('reference_code', 'client__name', 'title')
    inlines = [ProposalItemInline]


@admin.register(NormPreset)
class NormPresetAdmin(admin.ModelAdmin):
    list_display = ('order', 'name', 'slug')
    ordering = ('order', 'name')
