from django.db import models
from django.contrib.auth.models import User

class Role(models.TextChoices):
    ADMINISTRATOR = 'Administrator', 'Administrator'
    MANAGER = 'Manager', 'Manager'
    SUPERVISOR = 'Supervisor', 'Supervisor'
    EMPLOYEE = 'Employee', 'Employee'

class ColorScheme(models.TextChoices):
    SLATE_BLUE = 'slate-blue', 'Classic Slate'
    CALM_TEAL = 'calm-teal', 'Ocean Teal'
    FOREST_SAGE = 'forest-sage', 'Forest Sage'
    ROYAL_PLUM = 'royal-plum', 'Soft Plum'
    WARM_SAND = 'warm-sand', 'Warm Stone'
    CUSTOM = 'custom', 'Custom'

class SavedColorPreset(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='color_presets')
    name = models.CharField(max_length=60)
    colors = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['user', 'name'], name='unique_user_color_preset_name'),
        ]

    def __str__(self):
        return f"{self.name} ({self.user.username})"


class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.EMPLOYEE)
    department = models.CharField(max_length=100, blank=True, default='General')
    color_scheme = models.CharField(max_length=20, choices=ColorScheme.choices, default=ColorScheme.SLATE_BLUE)
    custom_colors = models.JSONField(default=dict, blank=True)
    active_preset = models.ForeignKey(
        SavedColorPreset,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
    )

    def __str__(self):
        return f"{self.user.username} ({self.role})"

    @property
    def is_administrator(self):
        return self.role == Role.ADMINISTRATOR or self.user.is_superuser

    @property
    def is_manager(self):
        return self.role in [Role.ADMINISTRATOR, Role.MANAGER] or self.user.is_superuser

    @property
    def is_supervisor(self):
        return self.role in [Role.ADMINISTRATOR, Role.MANAGER, Role.SUPERVISOR] or self.user.is_superuser
