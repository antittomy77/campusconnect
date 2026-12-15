from django.urls import path

from apps.results import views

app_name = 'results'

urlpatterns = [
    path('teacher/', views.teacher_results_dashboard_view, name='teacher_dashboard'),
    path('teacher/enter/', views.teacher_enter_results_view, name='teacher_enter'),
    path('teacher/history/', views.teacher_results_history_view, name='teacher_history'),
    path('student/', views.student_results_dashboard_view, name='student_dashboard'),
    path('admin/', views.admin_results_dashboard_view, name='admin_dashboard'),
    path('audit/<int:pk>/', views.result_audit_detail_view, name='result_audit'),
]
