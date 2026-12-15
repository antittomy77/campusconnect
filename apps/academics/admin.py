from django.contrib import admin

from apps.academics.models import Department


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'is_active', 'created_by', 'created_at')
    list_filter = ('is_active',)
    search_fields = ('code', 'name')
