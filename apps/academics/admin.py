from django.contrib import admin

from apps.academics.models import ClassDivision, Department, Subject, TeachingAssignment


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'is_active', 'created_by', 'created_at')
    list_filter = ('is_active',)
    search_fields = ('code', 'name')


@admin.register(ClassDivision)
class ClassDivisionAdmin(admin.ModelAdmin):
    list_display = ('department', 'academic_year', 'year_of_study', 'semester', 'division_name', 'is_active')
    list_filter = ('department', 'academic_year', 'year_of_study', 'is_active')
    search_fields = ('department__code', 'division_name')


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'department', 'semester', 'is_active')
    list_filter = ('department', 'semester', 'is_active')
    search_fields = ('code', 'name')


@admin.register(TeachingAssignment)
class TeachingAssignmentAdmin(admin.ModelAdmin):
    list_display = ('teacher', 'subject', 'class_division', 'academic_year', 'is_active')
    list_filter = ('academic_year', 'is_active', 'subject__department')
    search_fields = ('teacher__full_name', 'teacher__username', 'subject__code')
