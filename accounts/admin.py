from django.contrib import admin
from .models import UserProfile, SavedColorPreset


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'department', 'color_scheme')
    list_filter = ('role', 'department', 'color_scheme')
    search_fields = ('user__username', 'user__email', 'department')


@admin.register(SavedColorPreset)
class SavedColorPresetAdmin(admin.ModelAdmin):
    list_display = ('name', 'user', 'updated_at')
    list_filter = ('user',)
    search_fields = ('name', 'user__username')
