from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.accounts.models import RoleAssignment, SecurityAuditLog, User


class RoleAssignmentInline(admin.TabularInline):
    model = RoleAssignment
    fk_name = 'user'
    extra = 0


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'email', 'full_name', 'account_status', 'is_activated', 'is_staff')
    list_filter = ('account_status', 'is_activated', 'is_staff', 'is_superuser')
    search_fields = ('username', 'email', 'full_name')
    fieldsets = BaseUserAdmin.fieldsets + (
        ('CampusConnect Profile', {'fields': ('full_name', 'phone', 'account_status', 'is_activated')}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('CampusConnect Profile', {'fields': ('email', 'full_name', 'phone', 'account_status', 'is_activated')}),
    )
    inlines = [RoleAssignmentInline]


@admin.register(RoleAssignment)
class RoleAssignmentAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'department', 'status', 'approved_by', 'approved_at')
    list_filter = ('role', 'status', 'department')
    search_fields = ('user__username', 'user__email', 'user__full_name')


@admin.register(SecurityAuditLog)
class SecurityAuditLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'actor', 'action', 'target_model', 'target_id', 'ip_address')
    list_filter = ('action', 'target_model')
    search_fields = ('actor__username', 'action', 'target_id')
    readonly_fields = ('actor', 'action', 'target_model', 'target_id', 'details', 'ip_address', 'created_at')
