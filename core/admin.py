from django.contrib import admin
from .models import CompanySettings, UserProfile

admin.site.register(CompanySettings)


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('code', 'user')
    ordering = ('code',)
