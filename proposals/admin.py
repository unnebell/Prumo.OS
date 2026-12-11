from django.contrib import admin
from .models import NormPreset, Proposal, ProposalItem, ProposalLog, ProposalRecipient, ProposalTable


class ProposalItemInline(admin.TabularInline):
    model = ProposalItem
    extra = 1


class ProposalTableInline(admin.TabularInline):
    model = ProposalTable
    extra = 1


class ProposalRecipientInline(admin.TabularInline):
    model = ProposalRecipient
    extra = 1


@admin.register(Proposal)
class ProposalAdmin(admin.ModelAdmin):
    list_display = ('reference_code', 'client', 'title', 'status', 'created_by', 'issue_date')
    list_filter = ('status', 'issue_date', 'created_by')
    search_fields = ('reference_code', 'client__name', 'title')
    inlines = [ProposalRecipientInline, ProposalTableInline, ProposalItemInline]


@admin.register(NormPreset)
class NormPresetAdmin(admin.ModelAdmin):
    list_display = ('order', 'name', 'slug')
    ordering = ('order', 'name')


@admin.register(ProposalLog)
class ProposalLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'action', 'proposal_reference', 'user_label', 'client_name')
    list_filter = ('action', 'created_at')
    search_fields = ('proposal_reference', 'proposal_title', 'client_name', 'user_label')
    readonly_fields = (
        'proposal',
        'proposal_reference',
        'proposal_title',
        'client_name',
        'action',
        'user',
        'user_label',
        'details',
        'created_at',
    )
