from django.urls import path

from apps.attendance import views

app_name = 'attendance'

urlpatterns = [
    path('teacher/', views.teacher_attendance_dashboard_view, name='teacher_dashboard'),
    path('teacher/mark/', views.teacher_mark_attendance_view, name='teacher_mark'),
    path('teacher/history/', views.teacher_attendance_history_view, name='teacher_history'),
    path('teacher/session/<int:pk>/toggle/', views.teacher_toggle_session_view, name='teacher_toggle_session'),
    path('student/', views.student_attendance_dashboard_view, name='student_dashboard'),
    path('admin/', views.admin_attendance_dashboard_view, name='admin_dashboard'),
    path('admin/session/<int:pk>/', views.admin_session_detail_view, name='admin_session_detail'),
]
