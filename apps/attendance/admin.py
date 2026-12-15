from django.contrib import admin

from apps.attendance.models import AttendanceRecord, AttendanceSession


class AttendanceRecordInline(admin.TabularInline):
    model = AttendanceRecord
    extra = 0


@admin.register(AttendanceSession)
class AttendanceSessionAdmin(admin.ModelAdmin):
    list_display = ('date', 'session_number', 'class_division', 'subject', 'teacher', 'status', 'is_scheduled')
    list_filter = ('status', 'is_scheduled', 'date', 'class_division__department')
    search_fields = ('subject__code', 'teacher__full_name', 'class_division__division_name')
    inlines = [AttendanceRecordInline]


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ('session', 'student', 'status', 'marked_at')
    list_filter = ('status', 'session__status')
    search_fields = ('student__register_number', 'student__user__full_name')
