from django.contrib import admin

from apps.results.models import ResultAuditLog, SemesterResult


class ResultAuditLogInline(admin.TabularInline):
    model = ResultAuditLog
    extra = 0
    readonly_fields = ('previous_status', 'new_status', 'changed_by', 'reason', 'changed_at')


@admin.register(SemesterResult)
class SemesterResultAdmin(admin.ModelAdmin):
    list_display = ('student', 'subject', 'semester', 'academic_year', 'status', 'entered_by', 'updated_at')
    list_filter = ('status', 'semester', 'academic_year', 'subject__department')
    search_fields = ('student__register_number', 'student__user__full_name', 'subject__code')
    inlines = [ResultAuditLogInline]


@admin.register(ResultAuditLog)
class ResultAuditLogAdmin(admin.ModelAdmin):
    list_display = ('changed_at', 'result', 'previous_status', 'new_status', 'changed_by', 'reason')
    list_filter = ('new_status', 'previous_status')
    readonly_fields = ('result', 'previous_status', 'new_status', 'changed_by', 'reason', 'changed_at')
